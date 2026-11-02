"""Render Qwen3.5-9B chat_template.jinja with HF-like sandbox to check thinking/history/args behavior."""
import json, sys
from jinja2.sandbox import ImmutableSandboxedEnvironment
tpl_path = sys.argv[1]
env = ImmutableSandboxedEnvironment(trim_blocks=True, lstrip_blocks=True)
env.globals['raise_exception'] = lambda m: (_ for _ in ()).throw(Exception(m))
env.filters['tojson'] = lambda x, **k: json.dumps(x, ensure_ascii=False)
t = env.from_string(open(tpl_path).read())
tools = [{'type': 'function', 'function': {'name': 'view', 'parameters': {'type': 'object'}}}]
base = [{'role': 'system', 'content': 'sys'}, {'role': 'user', 'content': 'solve'}]
def r(msgs, **kw):
    try:
        return t.render(messages=msgs, tools=tools, add_generation_prompt=True, **kw)
    except Exception as e:
        return f'ERROR {type(e).__name__}: {e}'
call_str = {'id': 'a', 'type': 'function', 'function': {'name': 'view', 'arguments': json.dumps({'target': 'board'})}}
call_dict = {'id': 'a', 'type': 'function', 'function': {'name': 'view', 'arguments': {'target': 'board'}}}
tool = {'role': 'tool', 'tool_call_id': 'a', 'content': [{'type': 'text', 'text': 'ok'}, {'type': 'image_url', 'image_url': {'url': 'x'}}]}
print('== A: agent_loop history (content only, reasoning dropped, args=json string) ==')
print(r(base + [{'role': 'assistant', 'content': '', 'tool_calls': [call_str]}, tool], enable_thinking=True)[-400:])
print('== B: args dict, reasoning dropped ==')
print(r(base + [{'role': 'assistant', 'content': '', 'tool_calls': [call_dict]}, tool], enable_thinking=True)[-400:])
print('== C: args dict, reasoning_content kept ==')
print(r(base + [{'role': 'assistant', 'content': '', 'reasoning_content': 'I should look at the board.', 'tool_calls': [call_dict]}, tool], enable_thinking=True)[-400:])
print('== D: two user turns: earlier assistant reasoning ==')
print(r(base + [{'role': 'assistant', 'content': 'x', 'reasoning_content': 'R1'}, {'role': 'user', 'content': 'again'}], enable_thinking=True)[-200:])
