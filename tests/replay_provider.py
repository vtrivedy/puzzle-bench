"""Controlled Responses fixture for the real stock Codex integration probe."""

from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import json
import re
spec = json.loads(Path('/tmp/replay-provider.json').read_text())
count = 0
image_requests = 0

class Handler(BaseHTTPRequestHandler):

    def log_message(self, *args):
        pass

    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"data":[]}')

    def do_POST(self):
        global count, image_requests
        payload = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        raw = json.dumps(payload)
        Path('/logs/agent/provider-request-summary.json').write_text(json.dumps({'path': self.path, 'keys': list(payload), 'tools': payload.get('tools'), 'generate': payload.get('generate'), 'input_tools': [i for i in payload.get('input', []) if i.get('type') == 'additional_tools'], 'input_types': [i.get('type') for i in payload.get('input', []) if isinstance(i, dict)]}))
        image_requests += raw.count('data:image/')
        tools = [t.get('name') for t in payload.get('tools', []) if t.get('name')]
        cid = 'fixture-' + str(count)
        if count == 0:
            name = 'exec_command'
            args = {'cmd': 'jigsaw view ' + spec['piece_args'] + ' --out /workspace/jigsaw-images'}
        elif count == 1:
            match = re.search('/workspace/jigsaw-images/[a-f0-9]+\\.png', raw)
            if not match:
                raise RuntimeError('CLI observation path missing')
            name = 'view_image'
            args = {'path': match.group(0)}
        elif count == 2:
            name = 'exec'
            args = {'target': 'board', 'cells': [0, 0, 1, 2], 'rotate_cw': 90, 'zoom': 2}
        elif count == 3:
            name = 'exec_command'
            args = {'cmd': 'jigsaw edit_board ' + spec['edit_args']}
        elif count == 4:
            name = 'exec'
            args = {}
        else:
            name = None
        if name == 'exec':
            target = 'view' if count == 2 else 'submit'
            code = "const t = ALL_TOOLS.find(t => t.name.includes('jigsaw') && t.name.endsWith('" + target + "')); if (!t) throw new Error('Jigsaw MCP tool unavailable'); const r = await tools[t.name](" + json.dumps(args) + "); for (const p of r.content || []) { if (p.type === 'image') image(p); else if (p.type === 'text') text(p.text); }"
            item = {'id': 'custom_' + cid, 'type': 'custom_tool_call', 'name': 'exec', 'call_id': cid, 'input': code, 'status': 'completed'}
        elif name:
            item = {'id': 'fc_' + cid, 'type': 'function_call', 'name': name, 'call_id': cid, 'arguments': json.dumps(args), 'status': 'completed'}
        else:
            item = {'id': 'msg_' + cid, 'type': 'message', 'role': 'assistant', 'status': 'completed', 'content': [{'type': 'output_text', 'text': 'Controlled Codex integration fixture completed.', 'annotations': []}]}
        response = {'id': 'resp_' + cid, 'object': 'response', 'created_at': 1, 'model': 'gpt-5.6-sol', 'status': 'completed', 'output': [item], 'usage': {'input_tokens': 0, 'output_tokens': 0, 'total_tokens': 0}}
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.end_headers()

        def event(typ, **value):
            self.wfile.write(('event: ' + typ + '\ndata: ' + json.dumps({'type': typ, **value}) + '\n\n').encode())
            self.wfile.flush()
        event('response.created', response={**response, 'status': 'in_progress', 'output': []})
        event('response.output_item.added', output_index=0, item={**item, 'arguments': ''} if item['type'] == 'function_call' else item)
        if item['type'] == 'function_call':
            event('response.function_call_arguments.delta', item_id=item['id'], output_index=0, delta=item['arguments'])
            event('response.function_call_arguments.done', item_id=item['id'], output_index=0, arguments=item['arguments'])
        elif item['type'] == 'message':
            event('response.output_text.delta', item_id=item['id'], output_index=0, content_index=0, delta=item['content'][0]['text'])
        event('response.output_item.done', output_index=0, item=item)
        event('response.completed', response=response)
        count += 1
        Path('/logs/agent/provider-fixture.json').write_text(json.dumps({'requests': count, 'image_inputs': image_requests, 'tools': tools}))
HTTPServer(('127.0.0.1', 8766), Handler).serve_forever()
