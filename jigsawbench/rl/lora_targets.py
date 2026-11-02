"""LoRA / vision-trainable target discovery for Qwen3.5 VLM.

Default (Vivek override 2026-11-01): vision tower ViT blocks (attn+MLP) +
merger/projector are TRAINABLE via LoRA alongside the LM (incl. GDN).
Frozen vision is an optional ablation arm, not the default.

Module names verified against transformers Qwen3_5VisionBlock / Merger:
  visual.blocks.{i}.attn.qkv | .attn.proj
  visual.blocks.{i}.mlp.linear_fc1 | .linear_fc2
  visual.merger.linear_fc1 | .linear_fc2
Language (anchored under language_model to avoid MTP / accidental hits):
  language_model.layers.{i}.self_attn.{q,k,v,o}_proj
  language_model.layers.{i}.linear_attn.{in_proj_qkv,in_proj_z,in_proj_a,in_proj_b,out_proj}
  language_model.layers.{i}.mlp.{gate,up,down}_proj
"""
from __future__ import annotations

import re
from typing import Any

# Anchored regexes matched against full module names from named_modules().
LM_LINEAR_RE = re.compile(
    r'(?:^|\.)language_model\.layers\.\d+\.'
    r'(?:self_attn\.(?:q_proj|k_proj|v_proj|o_proj)'
    r'|linear_attn\.(?:in_proj_qkv|in_proj_z|in_proj_a|in_proj_b|out_proj)'
    r'|mlp\.(?:gate_proj|up_proj|down_proj))$'
)
VISION_LORA_RE = re.compile(
    r'(?:^|\.)visual\.'
    r'(?:blocks\.\d+\.(?:attn\.(?:qkv|proj)|mlp\.linear_fc[12])'
    r'|merger\.linear_fc[12])$'
)
# Full fine-tune of vision: every Linear/Conv with weight under visual.blocks|merger
VISION_FULL_RE = re.compile(
    r'(?:^|\.)visual\.(?:blocks\.|merger\.)'
)

# Leaf names used in tasks.json for documentation / gate (not PEFT exclude list).
LM_LEAF_TARGETS = [
    'q_proj', 'k_proj', 'v_proj', 'o_proj',
    'in_proj_qkv', 'in_proj_z', 'in_proj_a', 'in_proj_b', 'out_proj',
    'gate_proj', 'up_proj', 'down_proj',
]
VISION_LEAF_TARGETS = ['qkv', 'proj', 'linear_fc1', 'linear_fc2']


def _is_linearish(mod) -> bool:
    w = getattr(mod, 'weight', None)
    return w is not None and getattr(w, 'ndim', 0) >= 2


def discover_module_names(model) -> list[str]:
    return [n for n, m in model.named_modules() if n and _is_linearish(m)]


def select_lora_targets(
    model,
    *,
    vision_trainable: bool = True,
    vision_mode: str = 'lora',  # 'lora' | 'full_ft' | 'frozen'
    include_lm: bool = True,
) -> dict[str, Any]:
    """Return exact module names to pass to LoraConfig.target_modules (+ full-FT list)."""
    all_names = discover_module_names(model)
    lm = [n for n in all_names if LM_LINEAR_RE.search(n)] if include_lm else []
    vision_lora = [n for n in all_names if VISION_LORA_RE.search(n)]
    vision_full = [n for n in all_names if VISION_FULL_RE.search(n)]

    if vision_mode == 'frozen' or not vision_trainable:
        lora_targets = lm
        full_ft = []
        mode = 'frozen'
    elif vision_mode == 'full_ft':
        lora_targets = lm  # LoRA on LM only; vision full FT via requires_grad
        full_ft = vision_full
        mode = 'full_ft'
    else:
        lora_targets = lm + vision_lora
        full_ft = []
        mode = 'lora'

    # Deduplicate preserving order
    seen = set()
    lora_targets = [n for n in lora_targets if not (n in seen or seen.add(n))]

    return {
        'vision_mode': mode,
        'lora_target_modules': lora_targets,
        'vision_full_ft_modules': full_ft,
        'counts': {
            'lm_lora': len(lm),
            'vision_lora': len(vision_lora),
            'vision_full_ft': len(full_ft),
            'lora_total': len(lora_targets),
            'all_linearish': len(all_names),
        },
        'examples': {
            'lm': lm[:3],
            'vision_lora': vision_lora[:3],
            'vision_full_ft': full_ft[:3],
        },
    }


def apply_vision_full_ft(model, module_names: list[str]) -> int:
    """Mark listed modules' weights/biases trainable (for vision_mode=full_ft)."""
    name_set = set(module_names)
    n = 0
    for pname, p in model.named_parameters():
        # parameter names are like 'visual.blocks.0.attn.qkv.weight'
        mod = pname.rsplit('.', 1)[0]
        if mod in name_set:
            p.requires_grad_(True)
            n += 1
    return n


def partition_param_groups(model, *, vision_lr: float, lm_lr: float) -> list[dict]:
    """AdamW param groups: lower LR for vision.* params (standard VL practice)."""
    vision, lm, other = [], [], []
    for n, p in model.named_parameters():
        if not p.requires_grad:
            continue
        if '.visual.' in f'.{n}.' or n.startswith('visual.') or '.visual.' in n:
            vision.append(p)
        elif 'language_model' in n or 'lm_head' in n:
            lm.append(p)
        else:
            # adapters under base_model.model.visual vs language — peft prefixes
            if 'visual' in n:
                vision.append(p)
            else:
                lm.append(p)
    groups = []
    if vision:
        groups.append({'params': vision, 'lr': vision_lr, 'name': 'vision'})
    if lm:
        groups.append({'params': lm, 'lr': lm_lr, 'name': 'lm'})
    if other:
        groups.append({'params': other, 'lr': lm_lr, 'name': 'other'})
    return groups


def trainable_param_report(model) -> dict[str, Any]:
    """Count trainable params by bucket for GO_NO_GO / smoke reports."""
    buckets = {
        'vision_blocks': 0,
        'vision_merger': 0,
        'vision_other': 0,
        'language_model': 0,
        'other': 0,
        'total_trainable': 0,
        'total_params': 0,
    }
    for n, p in model.named_parameters():
        buckets['total_params'] += p.numel()
        if not p.requires_grad:
            continue
        buckets['total_trainable'] += p.numel()
        if 'visual.blocks' in n or 'visual.base_model' in n and 'blocks' in n:
            buckets['vision_blocks'] += p.numel()
        elif 'visual.merger' in n or ('.visual.' in n and 'merger' in n):
            buckets['vision_merger'] += p.numel()
        elif 'visual' in n:
            buckets['vision_other'] += p.numel()
        elif 'language_model' in n or 'lm_head' in n:
            buckets['language_model'] += p.numel()
        else:
            buckets['other'] += p.numel()
    return buckets


def build_peft_lora_config(
    target_modules: list[str],
    *,
    r: int = 16,
    lora_alpha: int | None = None,
    lora_dropout: float = 0.05,
):
    from peft import LoraConfig, TaskType
    if lora_alpha is None:
        lora_alpha = 2 * r
    return LoraConfig(
        task_type=TaskType.CAUSAL_LM,
        r=r,
        lora_alpha=lora_alpha,
        lora_dropout=lora_dropout,
        target_modules=target_modules,
        bias='none',
    )
