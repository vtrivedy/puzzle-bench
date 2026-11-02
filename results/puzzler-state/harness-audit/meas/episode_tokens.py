"""Exact per-episode token accounting for Qwen3.5-9B (thinking off) on scripted PuzzleBench episodes (CPU).

  venv/bin/python -I meas/episode_tokens.py > meas/episode_tokens.log
Ground truth: builds the TRL GRPOTrainer._tool_call_loop sequence (prompt ids + sampled assistant ids + template-diff
tool suffix with real PNGs through the real Qwen3.5 processor) and counts tokens. Then replays the same per-turn
components under alternative context policies:
  keep_all        : TRL 1.17 behaviour (images never dropped; whole episode is one sequence)
  native_trim     : jigsawbench providers.py trim_images() hysteresis (>20 imgs or >12 MiB -> trim to <=8 / <=4 MiB)
  keep_last_k     : strict sliding window of k images (k=4, 8)
and two pixel budgets: processor default (longest_edge=16,777,216 px) and max_pixels=768*768.
Writes meas/episode_tokens.json.
"""
import json
from pathlib import Path

from PIL import Image
from transformers import AutoProcessor

HERE = Path(__file__).resolve().parent
proc = AutoProcessor.from_pretrained(HERE / 'hf/Qwen3.5-9B')
tok = proc.tokenizer
ip = proc.image_processor
PAD = tok.convert_tokens_to_ids('<|image_pad|>')
KW = {'enable_thinking': False}
SYSTEM = 'You are solving a picture puzzle. Use the available tools to inspect it and arrange the pieces.'
PLACEHOLDER = 'Earlier image removed from history. Use view to inspect it again.'
PREFACE = 'Let me look at this next.'  # short thinking-off preface; decode is dominated by the XML call


def xml_call(name, args):
    """Qwen3-Coder XML as the model emits it: compact JSON for arrays/objects, lowercase JSON booleans."""
    body = ''.join(f'<parameter={k}>\n{json.dumps(v, separators=(",", ":")) if not isinstance(v, str) else v}\n</parameter>\n'
                   for k, v in args.items())
    return f'{PREFACE}\n\n<tool_call>\n<function={name}>\n{body}</function>\n</tool_call>'


def img_tokens(img, cap=None):
    kw = {'size': {'longest_edge': cap, 'shortest_edge': 65536}} if cap else {}
    t, h, w = ip(images=[img], return_tensors='pt', **kw)['image_grid_thw'][0].tolist()
    return t * h * w // 4


def suffix_ids(tool_msg, name):
    dummy = [{'role': 'user', 'content': [{'type': 'text', 'text': 'dummy'}]},
             {'role': 'assistant', 'content': [{'type': 'text', 'text': ''}],
              'tool_calls': [{'type': 'function', 'function': {'name': name, 'arguments': {}}}]}]
    pre = proc.apply_chat_template(dummy, tokenize=True, return_dict=False, **KW)[0]
    full = proc.apply_chat_template(dummy + [tool_msg], tokenize=True, return_dict=False, add_generation_prompt=True, **KW)[0]
    pre = pre[:max(i for i, x in enumerate(pre) if x == tok.eos_token_id) + 1]
    assert full[:len(pre)] == pre
    return full[len(pre):]


def build(ep):
    tools = [{'type': 'function', 'function': {'name': t['name'], 'description': t['description'],
                                               'parameters': t['inputSchema']}} for t in ep['tools']]
    msgs = [{'role': 'system', 'content': [{'type': 'text', 'text': SYSTEM}]},
            {'role': 'user', 'content': [{'type': 'text', 'text': ep['instruction']}]}]
    prompt = proc.apply_chat_template(msgs, tools=tools, tokenize=True, return_dict=False, add_generation_prompt=True, **KW)[0]
    seq, turns = list(prompt), []
    for step in ep['steps']:
        out = tok(xml_call(step['tool'], step['args']) + '<|im_end|>', add_special_tokens=False)['input_ids']
        content, images = [], []
        for part in step['content']:
            if part['type'] == 'text':
                content.append({'type': 'text', 'text': part['text']})
            else:
                img = Image.open(part['path']).convert('RGB')
                images.append({'default': img_tokens(img), 'cap768': img_tokens(img, 768 * 768),
                               'png_bytes': Path(part['path']).stat().st_size, 'size': list(img.size)})
                content.append({'type': 'image', 'image': img})
        suf = suffix_ids({'role': 'tool', 'name': step['tool'], 'content': content}, step['tool'])
        n_img = suf.count(PAD)
        assert n_img == sum(i['default'] for i in images), (n_img, images)
        turns.append({'tool': step['tool'], 'decode': len(out), 'env_text': len(suf) - n_img, 'images': images})
        seq += out + suf
    return len(prompt), turns, seq


def replay(prompt_len, turns, policy, budget):
    """Context length at each generation under a retention policy. Returns per-turn contexts."""
    ctx_text, imgs, contexts = prompt_len, [], []
    placeholder = len(tok(PLACEHOLDER, add_special_tokens=False)['input_ids'])
    sent = 0  # images already seen by the model at least once (native trim never drops unsent results)
    for turn in turns:
        # Before generation: apply trimming.
        if policy == 'native_trim':
            count, nbytes = len(imgs), sum(i['png_bytes'] for i in imgs)
            if count > 1 and (count > 20 or nbytes > 12 * 1024 * 1024):
                while imgs and sent > 0 and (count > 8 or nbytes > 4 * 1024 * 1024):
                    old = imgs.pop(0); sent -= 1; count -= 1; nbytes -= old['png_bytes']; ctx_text += placeholder - 2
        elif policy.startswith('keep_last_'):
            k = int(policy.rsplit('_', 1)[1])
            while len(imgs) > k:
                imgs.pop(0); ctx_text += placeholder - 2
        contexts.append(ctx_text + sum(i[budget] + 2 for i in imgs))
        sent = len(imgs)
        ctx_text += turn['decode'] + turn['env_text'] - 2 * len(turn['images'])
        imgs.extend(turn['images'])
    final = ctx_text + sum(i[budget] + 2 for i in imgs)
    return contexts, final


report = {}
for path in sorted((HERE / 'episodes').glob('*/*.json')):
    ep = json.loads(path.read_text())
    prompt_len, turns, seq = build(ep)
    key = f"{ep['task']}/{ep['policy']}"
    row = {'n_turns': len(turns), 'n_images': sum(len(t['images']) for t in turns), 'prompt_tokens': prompt_len,
           'decode_tokens': sum(t['decode'] for t in turns), 'env_text_tokens': sum(t['env_text'] for t in turns),
           'image_tokens_default': sum(i['default'] for t in turns for i in t['images']),
           'image_tokens_cap768': sum(i['cap768'] for t in turns for i in t['images']),
           'trl_sequence_len_exact': len(seq), 'policies': {},
           'turns': [{'tool': t['tool'], 'decode': t['decode'], 'env_text': t['env_text'],
                      'images': [{k: i[k] for k in ('default', 'cap768', 'size', 'png_bytes')} for i in t['images']]}
                     for t in turns]}
    if len(turns) >= 12:  # PLAN-v3 comparison point: n=12 turns
        c12, f12 = replay(prompt_len, turns[:12], 'keep_all', 'default')
        row['first12_keep_all_default'] = {'sum_prefill_no_cache': sum(c12), 'final_len': f12,
                                           'decode': sum(t['decode'] for t in turns[:12]),
                                           'images': sum(len(t['images']) for t in turns[:12])}
        print(f"   first 12 turns ({key}): images={row['first12_keep_all_default']['images']} "
              f"sum_prefill={sum(c12)} final={f12} decode={row['first12_keep_all_default']['decode']}")
    for budget in ('default', 'cap768'):
        for policy in ('keep_all', 'native_trim', 'keep_last_8', 'keep_last_4'):
            contexts, final = replay(prompt_len, turns, policy, budget)
            row['policies'][f'{policy}/{budget}'] = {'max_context': max(contexts + [final]), 'final_len': final,
                                                     'sum_prefill_no_cache': sum(contexts),
                                                     'append_only': policy == 'keep_all' or max(len(t['images']) for t in turns) == 0}
    assert row['policies']['keep_all/default']['final_len'] == len(seq), (row['policies']['keep_all/default'], len(seq))
    report[key] = row
    p = row['policies']
    print(f"{key:30s} turns={row['n_turns']:2d} imgs={row['n_images']:2d} prompt={prompt_len} decode={row['decode_tokens']:5d} "
          f"envtext={row['env_text_tokens']:5d} img(def/768)={row['image_tokens_default']:6d}/{row['image_tokens_cap768']:5d} "
          f"| keep_all final={p['keep_all/default']['final_len']:6d} sumprefill={p['keep_all/default']['sum_prefill_no_cache']:7d} "
          f"| cap768 keep_all final={p['keep_all/cap768']['final_len']:6d} sumprefill={p['keep_all/cap768']['sum_prefill_no_cache']:7d} "
          f"| native_trim/def max={p['native_trim/default']['max_context']:6d} sum={p['native_trim/default']['sum_prefill_no_cache']:7d} "
          f"| keep8/768 max={p['keep_last_8/cap768']['max_context']:6d} sum={p['keep_last_8/cap768']['sum_prefill_no_cache']:7d}")
(HERE / 'episode_tokens.json').write_text(json.dumps(report, indent=1))
