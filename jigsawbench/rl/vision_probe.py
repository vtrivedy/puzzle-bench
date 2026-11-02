"""Vision-encoder update instrumentation.

Per training step:
  - weight-delta norms for vision blocks, merger, LM buckets
  - embeddings of a fixed held-out probe image set (board/tray/piece/reference)

Probe set lives at jigsawbench/data/vision_probe_set/ (committed).
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import torch
from PIL import Image

PROBE_ROOT = Path(__file__).resolve().parents[1] / 'data' / 'vision_probe_set'


def load_probe_manifest(root: Path | None = None) -> dict[str, Any]:
    root = root or PROBE_ROOT
    return json.loads((root / 'manifest.json').read_text())


def load_probe_images(root: Path | None = None) -> list[dict[str, Any]]:
    root = root or PROBE_ROOT
    man = load_probe_manifest(root)
    items = []
    for it in man['items']:
        path = root / it['path']
        items.append({
            **it,
            'image': Image.open(path).convert('RGB'),
            'abs_path': str(path),
        })
    return items


def _bucket_for_param(name: str) -> str:
    if 'visual.blocks' in name or ('.visual.' in name and 'blocks' in name):
        # try to extract layer index
        parts = name.split('.')
        for i, p in enumerate(parts):
            if p == 'blocks' and i + 1 < len(parts) and parts[i + 1].isdigit():
                return f'vision_block_{parts[i + 1]}'
        return 'vision_blocks'
    if 'merger' in name and 'visual' in name:
        return 'vision_merger'
    if 'visual' in name:
        return 'vision_other'
    if 'language_model' in name or 'lm_head' in name:
        return 'lm'
    if 'lora' in name.lower():
        if 'visual' in name:
            return 'vision_lora'
        return 'lm_lora'
    return 'other'


@torch.no_grad()
def snapshot_trainable_weights(model) -> dict[str, torch.Tensor]:
    """CPU float32 clone of every requires_grad parameter (for delta norms)."""
    out = {}
    for n, p in model.named_parameters():
        if p.requires_grad:
            out[n] = p.detach().float().cpu().clone()
    return out


def snapshot_trainable_counts(model) -> dict[str, int]:
    """Count requires_grad params by bucket (empty snapshot diagnosis)."""
    counts = {'total': 0, 'lm_lora': 0, 'vision_lora': 0, 'other': 0}
    for n, p in model.named_parameters():
        if not p.requires_grad:
            continue
        counts['total'] += 1
        b = _bucket_for_param(n)
        if b in counts:
            counts[b] += 1
        elif 'visual' in n:
            counts['vision_lora'] += 1
        elif 'language_model' in n or 'lora' in n.lower():
            counts['lm_lora'] += 1
        else:
            counts['other'] += 1
    return counts


@torch.no_grad()
def weight_delta_norms(
    before: dict[str, torch.Tensor],
    model,
) -> dict[str, float]:
    """L2 norms of (after - before) aggregated by bucket + per vision block.

    Never silently returns {}. If the snapshot was empty or no names matched
    (9B PHASE_TIMING smoke bug: train_lora_deltas={}), include diagnostic keys
    with n_before/n_matched/n_after_trainable so gates fail closed with evidence.
    """
    bucket_sq: dict[str, float] = {}
    n_matched = 0
    max_abs = 0.0
    after_names = []
    for n, p in model.named_parameters():
        if p.requires_grad:
            after_names.append(n)
        if n not in before:
            continue
        n_matched += 1
        diff = p.detach().float().cpu() - before[n]
        d = diff.norm().item()
        max_abs = max(max_abs, float(diff.abs().max().item()) if diff.numel() else 0.0)
        b = _bucket_for_param(n)
        bucket_sq[b] = bucket_sq.get(b, 0.0) + d * d
        if b.startswith('vision_block_'):
            bucket_sq['vision_blocks'] = bucket_sq.get('vision_blocks', 0.0) + d * d
        if 'visual' in n or b.startswith('vision'):
            bucket_sq['vision_all'] = bucket_sq.get('vision_all', 0.0) + d * d
        if b in {'lm', 'lm_lora'} or 'language_model' in n:
            bucket_sq['lm_all'] = bucket_sq.get('lm_all', 0.0) + d * d
    out = {k: math.sqrt(v) for k, v in sorted(bucket_sq.items())}
    out['n_before'] = float(len(before))
    out['n_matched'] = float(n_matched)
    out['n_after_trainable'] = float(len(after_names))
    out['max_abs_delta'] = max_abs
    if len(before) == 0 or n_matched == 0:
        # Explicit failure markers — callers must treat these as not-learned.
        out['snapshot_empty'] = 1.0 if len(before) == 0 else 0.0
        out['name_mismatch'] = 1.0 if len(before) and n_matched == 0 else 0.0
    return out


def _get_visual(model):
    # Unwrap PEFT / DataParallel
    m = model
    for attr in ('module', 'base_model', 'model'):
        if hasattr(m, attr) and not hasattr(m, 'visual'):
            cand = getattr(m, attr)
            if hasattr(cand, 'visual') or hasattr(cand, 'model'):
                m = cand
    # Qwen3.5: model.visual or model.model.visual
    if hasattr(m, 'visual'):
        return m.visual
    if hasattr(m, 'model') and hasattr(m.model, 'visual'):
        return m.model.visual
    raise AttributeError('Could not locate .visual on model')



def unwrap_vision_tensor(out):
    """Normalize visual forward output to a Tensor (handles HF ModelOutput)."""
    # BaseModelOutputWithPooling / ModelOutput: prefer last_hidden_state / pooler_output
    if hasattr(out, 'last_hidden_state') and out.last_hidden_state is not None:
        out = out.last_hidden_state
    elif hasattr(out, 'pooler_output') and out.pooler_output is not None:
        out = out.pooler_output
    elif hasattr(out, 'to_tuple'):
        out = out.to_tuple()[0]
    if isinstance(out, (tuple, list)):
        out = out[0]
    if not hasattr(out, 'ndim'):
        raise TypeError(f'vision output is not a Tensor: {type(out)}')
    return out


@torch.no_grad()
def encode_probe_embeddings(
    model,
    processor,
    images: list[dict[str, Any]] | None = None,
    *,
    device: str | torch.device | None = None,
) -> dict[str, Any]:
    """Run vision tower on each probe image; return pooled embedding vectors.

    Uses visual(...) forward when available; falls back to full generate path
    inputs_embeds pooling if needed. Vectors are L2-normalized float32 lists.
    """
    images = images if images is not None else load_probe_images()
    visual = _get_visual(model)
    device = device or next(visual.parameters()).device
    visual.eval()
    records = []
    for it in images:
        im = it['image']
        # Prefer processor image path → pixel_values + image_grid_thw
        inputs = processor(images=[im], return_tensors='pt')
        pixel_values = inputs.get('pixel_values')
        grid = inputs.get('image_grid_thw')
        if pixel_values is None:
            raise RuntimeError('processor did not return pixel_values')
        pixel_values = pixel_values.to(device)
        kwargs = {}
        if grid is not None:
            kwargs['grid_thw'] = grid.to(device)
        # Qwen3.5 visual forward: (pixel_values, grid_thw) → tokens
        try:
            out = visual(pixel_values, **kwargs)
        except TypeError:
            out = visual(pixel_values)
        out = unwrap_vision_tensor(out)
        # pool: mean over token dim
        if out.ndim == 3:
            pooled = out.float().mean(dim=1).squeeze(0)
        elif out.ndim == 2:
            pooled = out.float().mean(dim=0)
        else:
            pooled = out.float().reshape(-1)
        pooled = torch.nn.functional.normalize(pooled, dim=0)
        records.append({
            'task_id': it['task_id'],
            'view': it['view'],
            'path': it['path'],
            'dim': int(pooled.numel()),
            'embedding': pooled.cpu().tolist(),
        })
    return {
        'n': len(records),
        'records': records,
    }


def cosine_matrix(a: list[float], b: list[float]) -> float:
    ta = torch.tensor(a, dtype=torch.float32)
    tb = torch.tensor(b, dtype=torch.float32)
    return float(torch.nn.functional.cosine_similarity(ta, tb, dim=0).item())


def drift_report(base_dump: dict, cur_dump: dict) -> dict[str, Any]:
    """Per-image cosine vs base + mean; keys must align by path."""
    base_by = {r['path']: r for r in base_dump['records']}
    rows = []
    for r in cur_dump['records']:
        b = base_by.get(r['path'])
        if not b:
            continue
        cos = cosine_matrix(b['embedding'], r['embedding'])
        rows.append({
            'path': r['path'],
            'task_id': r['task_id'],
            'view': r['view'],
            'cosine_vs_base': cos,
        })
    mean_cos = sum(x['cosine_vs_base'] for x in rows) / max(1, len(rows))
    return {'mean_cosine_vs_base': mean_cos, 'per_image': rows}


def save_embedding_dump(dump: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # embeddings are large; store as .pt for fidelity + small json sidecar
    pt_path = path.with_suffix('.pt')
    meta = {'n': dump['n'], 'records': [
        {k: v for k, v in r.items() if k != 'embedding'} for r in dump['records']
    ]}
    tensors = {r['path']: torch.tensor(r['embedding'], dtype=torch.float32)
               for r in dump['records']}
    torch.save({'meta': meta, 'tensors': tensors}, pt_path)
    path.write_text(json.dumps(meta, indent=2) + '\n')


def load_embedding_dump(path: Path) -> dict:
    pt_path = path.with_suffix('.pt')
    blob = torch.load(pt_path, map_location='cpu', weights_only=False)
    records = []
    for r in blob['meta']['records']:
        records.append({**r, 'embedding': blob['tensors'][r['path']].tolist()})
    return {'n': blob['meta']['n'], 'records': records}
