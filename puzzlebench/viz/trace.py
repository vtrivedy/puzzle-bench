"""Import recorded harness evidence without executing commands or guessing attention."""

import base64
from datetime import datetime
import hashlib
from io import BytesIO
import json
from pathlib import Path

from PIL import Image


def read_file(root, name, expected=None):
    root = Path(root).resolve()
    path = root / name
    if not path.resolve().is_relative_to(root) or any(p.is_symlink() for p in (path, *path.parents)):
        raise ValueError('Rollout files must be contained regular files without symlinks')
    data = path.read_bytes()
    if expected and hashlib.sha256(data).hexdigest() != expected:
        raise ValueError('Rollout hash mismatch: ' + str(name))
    return data


def epoch(value):
    try:
        return datetime.fromisoformat(value.replace('Z', '+00:00')).timestamp()
    except (ValueError, TypeError, AttributeError):
        return None


def receipts(value):
    """Only explicit episode receipts link harness calls to authoritative events."""
    if isinstance(value, str):
        try:
            yield from receipts(json.loads(value))
        except (ValueError, TypeError):
            # CLI results can have a shell header before their JSON document.
            decoder = json.JSONDecoder()
            for i, char in enumerate(value):
                if char == '{':
                    try:
                        parsed, _ = decoder.raw_decode(value[i:])
                        yield from receipts(parsed)
                    except ValueError:
                        pass
    elif isinstance(value, list):
        for part in value:
            yield from receipts(part)
    elif isinstance(value, dict):
        e = value.get('episode')
        if isinstance(e, dict) and type(e.get('event_id')) is int:
            yield e['event_id']
        meta = value.get('_meta', {})
        if isinstance(meta, dict) and type(meta.get('event_id')) is int:
            yield meta['event_id']
        for key in ('content', 'text', 'output', 'result', 'structuredContent'):
            if key in value:
                yield from receipts(value[key])


def _parts(value):
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except ValueError:
            parsed = None
        files_only = isinstance(parsed, dict) and any(
            p.get('type') == 'image' and p.get('path') and not p.get('data')
            for p in parsed.get('content', []) if isinstance(p, dict))
        if isinstance(parsed, dict) and ('content' in parsed or 'result' in parsed) and not files_only:
            yield from _parts(parsed)
        elif isinstance(parsed, list) and all(isinstance(p, dict) and 'type' in p for p in parsed):
            yield from _parts(parsed)
        else:
            yield {'type': 'text', 'text': value}
    elif isinstance(value, list):
        for part in value:
            yield from _parts(part)
    elif isinstance(value, dict):
        if value.get('type') in ('text', 'input_text', 'output_text', 'summary_text', 'input_image', 'image'):
            yield value
        else:
            for key in ('content', 'result', 'output'):
                if key in value:
                    yield from _parts(value[key])


def store_image(stage, data, evidence, label, **fields):
    if len(data) > 32 * 1024 * 1024:
        raise ValueError('Recorded image exceeds 32 MiB')
    with Image.open(BytesIO(data)) as image:
        if image.width * image.height > 16_777_216:
            raise ValueError('Recorded image exceeds pixel limit')
        image.verify()
        extension = {'PNG': 'png', 'JPEG': 'jpg', 'WEBP': 'webp', 'GIF': 'gif'}.get(image.format)
        if extension is None:
            raise ValueError('Unsupported recorded image format')
        size = [image.width, image.height]
    digest = hashlib.sha256(data).hexdigest()
    name = 'images/' + digest + '.' + extension
    (stage / name).write_bytes(data)
    return {'path': name, 'sha256': digest, 'size': size, 'evidence': evidence, 'label': label, **fields}


def observations(content, root, stage, *, evidence='image_input', boundary=None):
    images, texts, warnings = [], [], []
    boundary = boundary or root
    prefix = Path(root).relative_to(boundary)
    receipt = {}
    for part in _parts(content):
        if part['type'] in ('text', 'input_text', 'output_text', 'summary_text'):
            text = part.get('text', '')
            texts.append(text)
            try:
                parsed = json.loads(text)
                if isinstance(parsed, dict) and 'image_size' in parsed:
                    receipt = parsed
            except (ValueError, TypeError):
                pass
            continue
        try:
            if part.get('data'):
                data = base64.b64decode(part['data'], validate=True)
            elif part.get('image_url', '').startswith('data:'):
                data = base64.b64decode(part['image_url'].split(',', 1)[1], validate=True)
            elif part.get('source', {}).get('path'):
                data = read_file(boundary, prefix / part['source']['path'])
            elif part.get('path') and part.get('sha256'):
                data = read_file(root, part['path'], part['sha256'])
            else:
                warnings.append('Image output has no recorded bytes; remote image URLs are not fetched.')
                continue
            receipt = part.get('receipt', receipt)
            label = receipt.get('id') or receipt.get('target') or 'Image ' + str(len(images) + 1)
            if not isinstance(label, str):
                label = 'Image ' + str(len(images) + 1)
            images.append(store_image(stage, data, evidence, label, receipt=receipt))
            receipt = {}
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            warnings.append('Image unavailable: ' + str(exc))
    return images, texts, warnings


def _arguments(value):
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return {'input': value}
    return value if isinstance(value, dict) else {}


def _atif(path, root, stage):
    trace = json.loads(read_file(root, path.relative_to(root)))
    rows = []
    for step in trace.get('steps', []):
        if step.get('source') != 'agent':
            continue
        extra = step.get('extra') or {}
        request = extra.get('request') or {}
        row = {'kind': 'model', 'tool': 'Model response', 'timestamp': step.get('timestamp'),
               'message': step.get('message') or '', 'reasoning_content': step.get('reasoning_content') or '',
               'metrics': step.get('metrics') or {}, 'request': request,
               'duration_sec': extra.get('request_duration_sec'),
               'requested_tools': [{'name': call.get('function_name', ''), 'arguments': call.get('arguments') or {}}
                                   for call in step.get('tool_calls') or []],
               'source': 'ATIF', 'source_ref': path.relative_to(root).as_posix() + ':' + str(step.get('step_id')),
               'observations': [], 'text': [], 'warnings': []}
        rows.append(row)
        if any(p.get('type') == 'compaction' for p in (extra.get('response') or {}).get('output', [])):
            rows.append({**row, 'kind': 'compaction', 'tool': 'Context compacted', 'message': '',
                         'reasoning_content': '', 'request': {}, 'metrics': {}, 'duration_sec': None})
        results = {r.get('source_call_id'): r.get('content', [])
                   for r in (step.get('observation') or {}).get('results', [])}
        for call in step.get('tool_calls') or []:
            content = results.get(call.get('tool_call_id'), [])
            images, texts, warnings = observations(content, path.parent, stage, boundary=root)
            rows.append({'kind': 'harness', 'tool': call.get('function_name', 'Tool call'),
                         'call_id': call.get('tool_call_id'), 'arguments': call.get('arguments') or {},
                         'timestamp': step.get('timestamp'), 'source': 'ATIF', 'source_ref': row['source_ref'],
                         'observations': images, 'text': texts, 'warnings': warnings,
                         'event_ids': sorted(set(receipts(content)))})
    return rows, {'format': trace.get('schema_version'), 'agent': trace.get('agent') or {},
                  'metrics': trace.get('final_metrics') or {},
                  'report': {k: (trace.get('extra') or {}).get(k) for k in
                             ('stop_reason', 'model_calls', 'compactions', 'usage_complete', 'error')}}


def _codex(paths, root, stage):
    rows, calls, warnings = [], {}, []
    usage, agents = {}, []
    for path in paths:
        session_id = path.name
        for line_number, line in enumerate(read_file(root, path.relative_to(root)).decode().splitlines(), 1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except ValueError:
                warnings.append(f'{path.name}:{line_number}: malformed record skipped')
                continue
            if not isinstance(record, dict) or not isinstance(record.get('payload', {}), dict):
                warnings.append(f'{path.name}:{line_number}: invalid record skipped')
                continue
            p = record.get('payload') or {}
            if record.get('type') == 'session_meta':
                session_id = p.get('id') or path.name
                agents.append({k: p.get(k) for k in ('cli_version', 'model_provider')})
                continue
            if record.get('type') == 'event_msg' and p.get('type') == 'token_count':
                tokens = (p.get('info') or {}).get('total_token_usage')
                if isinstance(tokens, dict):
                    usage[session_id] = tokens
                continue
            source = {'timestamp': record.get('timestamp'), 'source': 'Codex session',
                      'source_ref': path.relative_to(root).as_posix() + ':' + str(line_number),
                      'observations': [], 'text': [], 'warnings': []}
            if record.get('type') == 'compacted':
                rows.append({**source, 'kind': 'compaction', 'tool': 'Context compacted',
                             'message': p.get('message') or ''})
                continue
            if record.get('type') != 'response_item':
                continue
            typ = p.get('type')
            if typ in ('function_call', 'custom_tool_call', 'local_shell_call', 'tool_search_call'):
                name = p.get('name') or ('tool_search' if typ == 'tool_search_call' else 'shell')
                if p.get('namespace'):
                    name = p['namespace'] + '.' + name
                row = {**source, 'kind': 'harness', 'tool': name,
                       'call_id': p.get('call_id') or p.get('id'),
                       'arguments': _arguments(p.get('arguments', p.get('input', p.get('action', {})))),
                       'event_ids': []}
                # Calls can share IDs across sessions. The source file is part of their identity.
                calls[(path, row['call_id'])] = row
                rows.append(row)
            elif typ in ('function_call_output', 'custom_tool_call_output', 'mcp_tool_call_output', 'tool_search_output'):
                content = p.get('output', []) if typ != 'tool_search_output' else json.dumps({'tools': p.get('tools', [])})
                row = calls.get((path, p.get('call_id')))
                if row is None:
                    row = {**source, 'kind': 'harness', 'tool': 'Unmatched tool output',
                           'call_id': p.get('call_id'), 'arguments': {}, 'event_ids': []}
                    rows.append(row)
                    row['warnings'].append('The original tool call is absent from this session.')
                row['observations'], row['text'], more = observations(content, path.parent, stage)
                row['warnings'].extend(more)
                row['event_ids'] = sorted(set(receipts(content)))
                if isinstance(content, dict) and content.get('isError') or isinstance(content, str) and content.startswith('unsupported call:'):
                    row['is_error'] = True
                    row['warnings'].append('The native harness reported a tool error; inspect the recorded output.')
                row['output_timestamp'] = record.get('timestamp')
                if epoch(row.get('timestamp')) is not None and epoch(row.get('output_timestamp')) is not None:
                    row['duration_sec'] = max(0, epoch(row['output_timestamp']) - epoch(row['timestamp']))
                if 'view_image' in row['tool'] and not row['observations']:
                    snapshot = str(row['arguments'].get('path', ''))
                    if snapshot.startswith('/workspace/'):
                        relative = Path('artifacts/workspace') / snapshot.removeprefix('/workspace/')
                        try:
                            data = read_file(root, relative)
                            row['observations'].append(store_image(stage, data, 'workspace_snapshot', snapshot))
                        except (OSError, ValueError):
                            pass
                    row['warnings'].append('Exact native image bytes are absent from the session; a saved file, if shown, is only a collection-time snapshot.')
            elif typ in ('message', 'reasoning', 'agent_message'):
                if typ == 'message' and p.get('role') not in ('assistant', 'user'):
                    continue
                parts = p.get('summary', []) if typ == 'reasoning' else p.get('content', [])
                images, texts, more = observations(parts, path.parent, stage)
                if texts or images:
                    rows.append({**source, 'kind': 'model' if p.get('role', 'assistant') == 'assistant' else 'input',
                                 'tool': 'Reasoning summary' if typ == 'reasoning' else 'Agent message' if p.get('role', 'assistant') == 'assistant' else 'Harness input',
                                 'message': '\n'.join(texts), 'observations': images, 'warnings': more})
            elif typ not in ('compaction', 'additional_tools'):
                warnings.append(f'{path.name}:{line_number}: unsupported response item {typ}')
    metrics = {k: sum(v[source] for v in usage.values())
               if usage and all(type(v.get(source)) is int for v in usage.values()) else None for k, source in
               (('total_prompt_tokens', 'input_tokens'), ('total_completion_tokens', 'output_tokens'),
                ('total_cached_tokens', 'cached_input_tokens'), ('total_reasoning_tokens', 'reasoning_output_tokens'))}
    return rows, {'format': 'Codex session JSONL', 'warnings': warnings, 'agent': agents,
                  'metrics': metrics, 'session_usage': usage}


def _is_codex_session(path, root):
    for line in read_file(root, path.relative_to(root)).decode().splitlines():
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if (isinstance(record, dict) and isinstance(record.get('payload'), dict)
                and record.get('type') in ('session_meta', 'response_item', 'event_msg', 'compacted')):
            return True
    return False


def import_harness(root, stage):
    """Prefer original Codex image-bearing sessions over Harbor's lossy conversion."""
    paths = sorted((root / 'agent/sessions').rglob('*.jsonl'))
    if not paths:
        paths = sorted((root / 'sessions').rglob('*.jsonl'))
    codex_paths = [path for path in paths if _is_codex_session(path, root)]
    if codex_paths:
        return _codex(codex_paths, root, stage)
    path = next((root / p for p in ('agent/trajectory.json', 'trajectory.json') if (root / p).is_file()), None)
    rows, metadata = _atif(path, root, stage) if path else ([], {'format': None})
    if paths:
        metadata['warnings'] = ['Original non-Codex sessions are not imported; using the ATIF trace.'
                                if path else 'Saved sessions are not recognized as Codex, and no ATIF trace is available.']
    return rows, metadata


def title(event):
    tool, args = event.get('tool'), event.get('arguments') or {}
    if not isinstance(args, dict):
        args = {}
    if event.get('is_error'):
        return 'Rejected: ' + str(tool)
    if tool == 'view':
        target = args.get('target', 'image')
        if target == 'tray':
            return 'Inspect tray page ' + str(args.get('page', 0))
        if target == 'pieces':
            if 'ids' in args:
                return 'Inspect ' + str(len(args['ids'])) + ' pieces'
            return 'Inspect inventory page ' + str(args.get('page', 0))
        return 'Inspect ' + target + (' crop' if 'crop' in args or 'cells' in args else '')
    if tool == 'edit_board':
        return 'Undo board edit' if args.get('undo') else 'Edit ' + str(event.get('piece_changes', 0)) + ' pieces'
    if tool == 'read':
        return 'Read ' + str(args.get('target', 'data'))
    if tool == 'write':
        return 'Write note: ' + str(args.get('name', ''))
    if tool == 'submit':
        return 'Submit answer'
    return {'reset': 'Episode starts', 'end': 'Episode ends', 'final_file': 'Collected final answer'}.get(event['type'], tool or event['type'])
