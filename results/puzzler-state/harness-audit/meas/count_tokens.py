"""Measure Qwen3.5-9B image + text token counts for the rendered PuzzleBench views (CPU only).

  venv/bin/python -I meas/count_tokens.py
Inputs: meas/views/manifest.json (from render_views.py), meas/hf/Qwen3.5-9B (processor/tokenizer only, no weights).
Output: meas/tokens.json + stdout tables.
"""
import json
import math
from pathlib import Path

from PIL import Image
from transformers import AutoProcessor

HERE = Path(__file__).resolve().parent
MODEL = HERE / 'hf/Qwen3.5-9B'
proc = AutoProcessor.from_pretrained(MODEL)
tok = proc.tokenizer
ip = proc.image_processor
merge = ip.merge_size
IMAGE_PAD = tok.convert_tokens_to_ids('<|image_pad|>')


def image_tokens(img, **kw):
    out = ip(images=[img], return_tensors='pt', **kw)
    t, h, w = out['image_grid_thw'][0].tolist()
    return t * h * w // (merge ** 2), [t, h, w]


def chat_image_pad_count(img):
    """Cross-check: count <|image_pad|> ids produced by the full processor on a chat with this image."""
    msgs = [{'role': 'user', 'content': [{'type': 'image'}, {'type': 'text', 'text': 'x'}]}]
    text = proc.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True, enable_thinking=False)
    ids = proc(text=[text], images=[img], return_tensors='pt')['input_ids'][0].tolist()
    return ids.count(IMAGE_PAD), len(ids)


def n_text(s):
    return len(tok(s, add_special_tokens=False)['input_ids'])


manifest = json.loads((HERE / 'views/manifest.json').read_text())
caps = {'default(16.7M px)': {}, 'max_pixels=768^2': {'size': {'longest_edge': 768 * 768, 'shortest_edge': 65536}},
        'max_pixels=1024^2': {'size': {'longest_edge': 1024 * 1024, 'shortest_edge': 65536}},
        'max_pixels=512^2': {'size': {'longest_edge': 512 * 512, 'shortest_edge': 65536}}}
report = {'processor': {'class': type(proc).__name__, 'image_processor': type(ip).__name__,
                        'patch_size': ip.patch_size, 'merge_size': merge, 'temporal_patch_size': ip.temporal_patch_size,
                        'size': dict(ip.size)}, 'synthetic': {}, 'views': {}, 'text': {}}

# Synthetic squares (sanity vs the plan's (side/32)^2 rule).
for side in (128, 160, 192, 256, 320, 384, 512, 576, 768, 800, 1024, 1536, 2048, 3072, 4096):
    img = Image.new('RGB', (side, side), (40, 50, 60))
    n, thw = image_tokens(img)
    report['synthetic'][side] = {'tokens': n, 'thw': thw, 'plan_rule': (side // 32) ** 2}
pad, total = chat_image_pad_count(Image.new('RGB', (768, 768)))
report['synthetic']['chat_crosscheck_768'] = {'image_pad_ids': pad, 'total_ids_incl_template': total}
print('synthetic', json.dumps(report['synthetic']))

for task_id, entry in manifest.items():
    rows = []
    for view in entry['views']:
        for im in view['images']:
            with Image.open(im['path']) as opened:
                img = opened.convert('RGB')
            row = {'view': view['name'], 'size': im['size'], 'png_bytes': im['png_bytes']}
            for cap, kw in caps.items():
                row[cap] = image_tokens(img, **kw)[0]
            row['text_tokens'] = sum(n_text(t) for t in view['texts'])
            rows.append(row)
        if view['is_error']:
            rows.append({'view': view['name'], 'error': view['texts']})
    report['views'][task_id] = rows
    tools_openai = [{'type': 'function', 'function': {'name': t['name'], 'description': t['description'],
                                                       'parameters': t['inputSchema']}} for t in entry['tools']]
    sys_msgs = [{'role': 'system', 'content': 'You are solving a picture puzzle. Use the available tools to inspect it and arrange the pieces.'},
                {'role': 'user', 'content': entry['instruction']}]
    first = tok.apply_chat_template(sys_msgs, tools=tools_openai, tokenize=True, add_generation_prompt=True,
                                    enable_thinking=False)
    first = first['input_ids'] if isinstance(first, dict) or hasattr(first, 'keys') else first
    no_tools = tok.apply_chat_template(sys_msgs, tokenize=True, add_generation_prompt=True, enable_thinking=False)
    no_tools = no_tools['input_ids'] if hasattr(no_tools, 'keys') else no_tools
    report['text'][task_id] = {'first_prompt_tokens_with_tools': len(first),
                               'without_tools': len(no_tools),
                               'tool_schema_tokens': len(first) - len(no_tools),
                               'instruction_tokens': n_text(entry['instruction']),
                               'status_result_tokens': sum(n_text(t) for t in entry['status_text'])}
    print(f'\n== {task_id} text', report['text'][task_id])
    print(f"{'view':26s} {'size':>11s} " + ' '.join(f'{c:>18s}' for c in caps) + '  text_tok')
    for r in rows:
        if 'error' in r:
            print(f"{r['view']:26s} ERROR {r['error'][0][:80]}")
            continue
        print(f"{r['view']:26s} {str(r['size'][0])+'x'+str(r['size'][1]):>11s} " +
              ' '.join(f'{r[c]:>18d}' for c in caps) + f"  {r['text_tokens']:>7d}")

(HERE / 'tokens.json').write_text(json.dumps(report, indent=1))
