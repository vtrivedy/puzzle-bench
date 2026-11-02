"""List Qwen3.5-9B module names (meta device, no weights) and check PLAN-v3 LoRA targets. CPU only.
  venv/bin/python -I meas/lora_targets.py"""
import collections, re
from pathlib import Path
import torch
from transformers import AutoConfig, AutoModelForImageTextToText
HERE = Path(__file__).resolve().parent
cfg = AutoConfig.from_pretrained(HERE / 'hf/Qwen3.5-9B')
with torch.device('meta'):
    model = AutoModelForImageTextToText.from_config(cfg)
print(type(model).__name__)
linear = [n for n, m in model.named_modules() if isinstance(m, torch.nn.Linear)]
kinds = collections.Counter(re.sub(r'\.\d+\.', '.N.', n) for n in linear)
for k, v in sorted(kinds.items()):
    print(f'{v:4d} {k}')
plan = ['q_proj', 'k_proj', 'v_proj', 'o_proj', 'linear_attn.in_proj_qkv', 'linear_attn.in_proj_z', 'linear_attn.out_proj']
# PEFT target_modules list semantics: a module matches if its name == t or endswith('.' + t)
hit = lambda t: [n for n in linear if n == t or n.endswith('.' + t)]
for t in plan:
    names = hit(t)
    print(f'{t:28s} matches {len(names):3d}  visual={sum("visual" in n for n in names)}')
lang = [n for n in linear if 'language_model' in n and 'layers' in n]
covered = {n for t in plan for n in hit(t)}
print('language-model Linear modules not covered by PLAN targets:',
      sorted(collections.Counter(re.sub(r'.*layers\.\d+\.', '', n) for n in lang if n not in covered).items()))
