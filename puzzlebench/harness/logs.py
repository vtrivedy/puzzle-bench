"""Which tools a Claude Code, Codex or Antigravity run called, read from the harness's own log."""
from collections import Counter
import json
from pathlib import Path

PUZZLE_TOOLS = ('status', 'view', 'edit_board', 'submit')
# Codex and Antigravity add these whenever an MCP server is configured, and no setting removes them.
# They only read MCP resources, and the puzzle server publishes none, so they return nothing.
RESOURCE_READERS = frozenset({'list_mcp_resources', 'list_mcp_resource_templates', 'read_mcp_resource',
                              'list_resources', 'read_resource'})
# Codex log items that are not tool calls.
_CODEX_NOT_CALLS = {'agent_message', 'reasoning', 'error'}


def _json_lines(path):
    for line in path.read_text(errors='replace').splitlines():
        try:
            value = json.loads(line)
        except ValueError:
            continue
        if isinstance(value, dict):
            yield value


def tools_called(trial):
    """Tools a run had, puzzle tools by their bare names: each counts its calls, and a tool the
    harness offered counts even if never called. A call the harness refused because no such tool
    exists does not count. None if the trial has no harness log."""
    agent, calls = Path(trial) / 'agent', Counter()
    if (agent / 'claude-code.txt').is_file():
        names, refused = {}, set()
        for event in _json_lines(agent / 'claude-code.txt'):
            if event.get('subtype') == 'init':
                for name in event.get('tools') or []:
                    calls[name.removeprefix('mcp__puzzle__')] += 0
            content = (event.get('message') or {}).get('content')
            for c in content if isinstance(content, list) else []:
                if c.get('type') == 'tool_use':
                    names[c.get('id')] = c['name'].removeprefix('mcp__puzzle__')
                elif c.get('type') == 'tool_result' and 'No such tool available' in str(c.get('content')):
                    refused.add(c.get('tool_use_id'))
        calls.update(name for id_, name in names.items() if id_ not in refused)
    elif (agent / 'codex.txt').is_file():
        for event in _json_lines(agent / 'codex.txt'):
            item = event.get('item') or {}
            if event.get('type') != 'item.completed' or item.get('type') in _CODEX_NOT_CALLS:
                continue
            if item.get('type') == 'mcp_tool_call':
                server = item.get('server')
                calls[item.get('tool') if server == 'puzzle' else f'{server}.{item.get("tool")}'] += 1
            else:
                calls[item.get('type')] += 1
    elif (agent / 'antigravity_sdk.txt').is_file() and (agent / 'trajectory.json').is_file():
        for step in json.loads((agent / 'trajectory.json').read_text()).get('steps', []):
            calls.update(c['function_name'] for c in step.get('tool_calls') or [])
    else:
        return None
    return calls


def other_tools(calls):
    """Tools called besides the puzzle tools and the MCP resource readers."""
    return sorted(name for name in calls or {} if name not in PUZZLE_TOOLS and name not in RESOURCE_READERS)
