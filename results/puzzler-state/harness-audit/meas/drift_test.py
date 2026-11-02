"""Chat-template / tokenization drift tests for Qwen3.5-9B, thinking off (CPU only).

  venv/bin/python -I meas/drift_test.py > meas/drift_test.log
Uses the real hub processor (meas/hf/Qwen3.5-9B) and installed trl==1.17.0 helpers.
Questions:
  A. Is the hub template prefix-preserving (TRL check)? Which template does TRL swap in?
  B. Tool-call round trip: model-emitted XML -> parse_response(tools) -> re-render. Same tokens?
  C. TRL token-concatenation episode vs. a server that re-renders the whole message list every turn
     (vLLM /v1/chat/completions style, i.e. what NativeAgent+OpenAI-compatible eval would do).
  D. NativeAgent-style 'Run clock' user message between turns: does it change how earlier turns render?
"""
import json
from pathlib import Path

from PIL import Image
from transformers import AutoProcessor
from trl.chat_template_utils import (add_response_schema, get_training_chat_template,
                                     is_chat_template_prefix_preserving, parse_response)

HERE = Path(__file__).resolve().parent
proc = AutoProcessor.from_pretrained(HERE / 'hf/Qwen3.5-9B')
tok = proc.tokenizer
manifest = json.loads((HERE / 'views/manifest.json').read_text())
TOOLS = [{'type': 'function', 'function': {'name': t['name'], 'description': t['description'],
                                           'parameters': t['inputSchema']}} for t in manifest['assembly-t06']['tools']]
KW = {'enable_thinking': False}
HUB = tok.chat_template
TRAIN = get_training_chat_template(proc)
add_response_schema(proc)
print('A. hub template prefix-preserving:', is_chat_template_prefix_preserving(proc))
print('A. TRL swaps in training template:', TRAIN is not None and TRAIN != HUB,
      '| starts with:', (TRAIN or '')[:60].replace('\n', ' '))


def ids(messages, template, gen=True, images=None):
    text = proc.apply_chat_template(messages, tools=TOOLS, chat_template=template, tokenize=False,
                                    add_generation_prompt=gen, **KW)
    if images:
        return proc(text=[text], images=images)['input_ids'][0], text
    return tok(text, add_special_tokens=False)['input_ids'], text


# B. Plausible model outputs for our tools (Qwen3-Coder XML format, thinking off).
CALLS = {
    'view_board': '<tool_call>\n<function=view>\n<parameter=target>\nboard\n</parameter>\n</function>\n</tool_call>',
    'view_grid_bool': '<tool_call>\n<function=view>\n<parameter=target>\nboard\n</parameter>\n<parameter=cells>\n[0,0,2,2]\n</parameter>\n<parameter=grid>\ntrue\n</parameter>\n</function>\n</tool_call>',
    'view_pieces_zoom_float': '<tool_call>\n<function=view>\n<parameter=target>\npieces\n</parameter>\n<parameter=ids>\n["P001", "P002"]\n</parameter>\n<parameter=layout>\nsheet\n</parameter>\n<parameter=zoom>\n2.0\n</parameter>\n</function>\n</tool_call>',
    'edit_compact_json': '<tool_call>\n<function=edit_board>\n<parameter=placements>\n[{"id":"P001","row":0,"col":1,"rotate_cw":90}]\n</parameter>\n</function>\n</tool_call>',
    'undo_bool': '<tool_call>\n<function=edit_board>\n<parameter=undo>\ntrue\n</parameter>\n</function>\n</tool_call>',
    'text_then_call': 'I will look at the tray first.\n\n<tool_call>\n<function=view>\n<parameter=target>\ntray\n</parameter>\n<parameter=page>\n0\n</parameter>\n</function>\n</tool_call>',
    'submit_noargs': '<tool_call>\n<function=submit>\n</function>\n</tool_call>',
}
user = [{'role': 'system', 'content': 'You are solving a picture puzzle.'}, {'role': 'user', 'content': 'Solve it.'}]
prompt_ids, _ = ids(user, HUB)
results_b = {}
for name, text in CALLS.items():
    emitted = tok(text + '<|im_end|>', add_special_tokens=False)['input_ids']
    parsed = parse_response(tok, emitted, prefix=prompt_ids, tools=TOOLS)
    row = {'parsed_args': [c['function']['arguments'] for c in parsed.get('tool_calls', [])]}
    for tname, template in (('hub', HUB), ('trl_training', TRAIN)):
        full, rendered = ids(user + [parsed], template, gen=False)
        gen_prompt, _ = ids(user, template)
        tail = full[len(gen_prompt):] if full[:len(gen_prompt)] == gen_prompt else None
        # Re-rendered assistant turn vs. what the model actually emitted (+ '\n' the template appends).
        row[tname] = {'prompt_is_prefix': tail is not None,
                      'tokens_equal': tail is not None and tail[:len(emitted)] == emitted,
                      'rerendered': tok.decode(tail) if tail is not None else rendered[-300:]}
    results_b[name] = row
    print(f"B. {name:24s} args={row['parsed_args']} hub_equal={row['hub']['tokens_equal']} "
          f"train_equal={row['trl_training']['tokens_equal']}")
    if not row['hub']['tokens_equal']:
        print('   emitted   :', repr(text))
        print('   hub render:', repr(row['hub']['rerendered'][:260]))

# C. Three-turn episode with two tool images: TRL concatenation vs. full re-render each turn.
view_pngs = [Image.open(HERE / 'views/assembly-t06/board_overview_1.png').convert('RGB'),
             Image.open(HERE / 'views/assembly-t06/tray_page0_1.png').convert('RGB')]
turns = [CALLS['text_then_call'], CALLS['view_grid_bool']]
tool_texts = manifest['assembly-t06']['views'][0]['texts']


def trl_concat(template):
    """Mimic GRPOTrainer._tool_call_loop: prompt + sampled ids + template-diff suffix (no re-tokenization)."""
    seq, _ = ids(user, template)
    for i, t in enumerate(turns):
        seq = list(seq) + tok(t + '<|im_end|>', add_special_tokens=False)['input_ids']
        dummy = [{'role': 'user', 'content': 'dummy'},
                 {'role': 'assistant', 'content': '', 'tool_calls': [{'type': 'function', 'function': {'name': 'view', 'arguments': {}}}]}]
        tool_msg = [{'role': 'tool', 'name': 'view', 'content': [{'type': 'text', 'text': tool_texts[0]},
                                                                 {'type': 'image', 'image': view_pngs[i]},
                                                                 {'type': 'text', 'text': tool_texts[1]}]}]
        pre = proc.apply_chat_template(dummy, chat_template=template, tokenize=True, return_dict=False, **KW)[0]
        full = proc.apply_chat_template(dummy + tool_msg, chat_template=template, tokenize=True, return_dict=False,
                                        add_generation_prompt=True, **KW)[0]
        eos = max(j for j, x in enumerate(pre) if x == tok.eos_token_id)
        pre = pre[:eos + 1]
        assert full[:len(pre)] == pre
        seq += full[len(pre):]
    return seq


def rerender(template, clock=False):
    """Mimic an OpenAI-compatible server: parse each reply, keep messages, re-apply the template every turn."""
    msgs = list(user)
    for i, t in enumerate(turns):
        emitted = tok(t + '<|im_end|>', add_special_tokens=False)['input_ids']
        prefix, _ = ids(msgs, template, images=view_pngs[:i] or None)
        msgs.append(parse_response(tok, emitted, prefix=list(prefix), tools=TOOLS))
        msgs.append({'role': 'tool', 'name': 'view', 'content': [{'type': 'text', 'text': tool_texts[0]},
                                                                 {'type': 'image', 'image': view_pngs[i]},
                                                                 {'type': 'text', 'text': tool_texts[1]}]})
        if clock:
            msgs.append({'role': 'user', 'content': 'Run clock: {"elapsed_sec": 12.3, "remaining_sec": 3587.7}'})
    out, text = ids(msgs, template, images=view_pngs)
    return list(out), text


concat = trl_concat(TRAIN)
for label, template, clock in (('hub', HUB, False), ('trl_training', TRAIN, False), ('hub+run_clock', HUB, True)):
    other, text = rerender(template, clock)
    first_diff = next((k for k, (a, b) in enumerate(zip(concat, other)) if a != b), min(len(concat), len(other)))
    print(f'C. concat(train tmpl) len={len(concat)} vs rerender[{label}] len={len(other)} identical={concat == other} '
          f'first_diff_at={first_diff}')
    if concat != other:
        print('   concat  :', repr(tok.decode(concat[max(0, first_diff - 30):first_diff + 40])))
        print('   rerender:', repr(tok.decode(other[max(0, first_diff - 30):first_diff + 40])))
    if clock:
        n_think = text.count('<think>')
        print(f'D. with Run-clock user messages: assistant turns rendered with <think> block = {n_think} of {len(turns)} '
              f'(+1 for generation prompt)')
(HERE / 'drift_test.json').write_text(json.dumps(results_b, indent=1, default=str))
