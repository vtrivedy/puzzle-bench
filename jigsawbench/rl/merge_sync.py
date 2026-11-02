"""Merge LoRA (incl. vision) into base weights and prove vLLM sees the update.

vLLM LoRA hot-load often misses vision modules. Always merge_and_unload, then
load the full merged checkpoint into vLLM (colocate sync or server reload).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import torch as torch  # noqa: F401


def _torch():
    import torch
    return torch


def adaptive_gpu_utilization(free_bytes: int, total_bytes: int, *, target: float = 0.5,
                             headroom: float = 0.03, min_working_bytes: int = 24 << 30) -> float:
    """Budget from free memory, reserving headroom; reject an unusable budget."""
    if total_bytes <= 0 or not 0 <= free_bytes <= total_bytes or not 0.05 <= target <= 1:
        raise ValueError('invalid GPU memory budget')
    util = min(target, free_bytes / total_bytes - headroom)
    if util < 0.05 or util * total_bytes < min_working_bytes:
        raise RuntimeError(f'insufficient free GPU memory: free={free_bytes}, total={total_bytes}, '
                           f'min_working_bytes={min_working_bytes}, headroom={headroom}')
    return util


def measured_gpu_utilization(target: float = 0.5) -> float:
    import gc
    torch = _torch()
    for attempt in range(2):
        gc.collect()
        torch.cuda.empty_cache()
        free, total = torch.cuda.mem_get_info()
        try:
            return adaptive_gpu_utilization(free, total, target=target)
        except RuntimeError:
            if attempt:
                raise


def safetensors_digest(directory: Path) -> str:
    """Hash names and streaming content of every shard; reject missing weights."""
    import hashlib
    root = Path(directory)
    files = sorted(root.rglob('*.safetensors'))
    if not files:
        raise ValueError(f'no safetensors in {root}')
    h = hashlib.sha256()
    for path in files:
        h.update(str(path.relative_to(root)).encode() + b'\0')
        shard = hashlib.sha256()
        with path.open('rb') as f:
            for chunk in iter(lambda: f.read(1 << 20), b''):
                shard.update(chunk)
        h.update(shard.digest())
    return h.hexdigest()


def verify_merge_link(adapter_dir: Path, merged_dir: Path) -> dict:
    link = json.loads((Path(merged_dir) / 'merge_link.json').read_text())
    expected = {'adapter_trained_sha256': safetensors_digest(adapter_dir),
                'merged_sha256': safetensors_digest(merged_dir)}
    if link != expected:
        raise RuntimeError('adapter/merged hash link mismatch')
    return expected


def require_checked_adapter(adapter_dir: Path, merged_dir: Path, proof: dict) -> dict:
    """Publication gate: the adapter must be the source of the checked merge."""
    link = verify_merge_link(adapter_dir, merged_dir)
    if not proof.get('ok') or any(proof.get(k) != v for k, v in link.items()):
        raise RuntimeError('adapter has no matching successful sync proof')
    return link


def merge_lora_to_dir(peft_model, out_dir: Path, processing_class=None, *, adapter_dir: Path) -> Path:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    adapter_sha = safetensors_digest(adapter_dir)
    merged = peft_model.merge_and_unload()
    merged.save_pretrained(str(out_dir), safe_serialization=True)
    if processing_class is not None:
        processing_class.save_pretrained(str(out_dir))
    write_sync_report(out_dir / 'merge_link.json', {
        'adapter_trained_sha256': adapter_sha, 'merged_sha256': safetensors_digest(out_dir),
    })
    return out_dir


def hf_vision_embedding_fingerprint(model, processor, image) -> list[float]:
    torch = _torch()
    from jigsawbench.rl.vision_probe import _get_visual, unwrap_vision_tensor
    was_training = bool(getattr(model, 'training', False))
    model.eval()
    with torch.no_grad():
        visual = _get_visual(model)
        device = next(visual.parameters()).device
        inputs = processor(images=[image], return_tensors='pt')
        pixel_values = inputs['pixel_values'].to(device)
        kwargs = {}
        if 'image_grid_thw' in inputs and inputs['image_grid_thw'] is not None:
            kwargs['grid_thw'] = inputs['image_grid_thw'].to(device)
        try:
            out = visual(pixel_values, **kwargs)
        except TypeError:
            out = visual(pixel_values)
        out = unwrap_vision_tensor(out)
        if out.ndim == 3:
            pooled = out.float().mean(dim=1).squeeze(0)
        elif out.ndim == 2:
            pooled = out.float().mean(dim=0)
        else:
            pooled = out.float().reshape(-1)
        pooled = torch.nn.functional.normalize(pooled, dim=0)
        out_list = pooled.cpu().tolist()
    if was_training:
        model.train()
    return out_list


def cosine(a: list[float], b: list[float]) -> float:
    torch = _torch()
    ta = torch.tensor(a, dtype=torch.float32)
    tb = torch.tensor(b, dtype=torch.float32)
    if ta.numel() != tb.numel():
        # HF vs vLLM vision towers can surface different pooled widths
        # (e.g. pre- vs post-merger). Compare on the shared prefix.
        n = min(ta.numel(), tb.numel())
        if n == 0:
            return float('nan')
        ta = ta[:n]
        tb = tb[:n]
        ta = torch.nn.functional.normalize(ta, dim=0)
        tb = torch.nn.functional.normalize(tb, dim=0)
    return float(torch.nn.functional.cosine_similarity(ta, tb, dim=0).item())


def try_vllm_vision_embedding(llm, image, processor) -> list[float] | None:
    torch = _torch()
    """Best-effort: reach into vLLM worker for .visual forward on a fixed image."""
    try:
        engine = getattr(llm, 'llm_engine', None) or getattr(llm, 'engine', None)
        if engine is None:
            return None
        # v0 / v1 executor paths differ; probe a few
        model = None
        for path in (
            lambda: engine.model_executor.driver_worker.model_runner.model,
            lambda: engine.model_executor.driver_worker.worker.model_runner.model,
            lambda: engine.compiler.get_model(),
        ):
            try:
                model = path()
                if model is not None:
                    break
            except Exception:
                continue
        if model is None:
            return None
        from jigsawbench.rl.vision_probe import _get_visual
        visual = _get_visual(model)
        device = next(visual.parameters()).device
        inputs = processor(images=[image], return_tensors='pt')
        pixel_values = inputs['pixel_values'].to(device)
        kwargs = {}
        if 'image_grid_thw' in inputs and inputs['image_grid_thw'] is not None:
            kwargs['grid_thw'] = inputs['image_grid_thw'].to(device)
        try:
            out = visual(pixel_values, **kwargs)
        except TypeError:
            out = visual(pixel_values)
        from jigsawbench.rl.vision_probe import unwrap_vision_tensor
        out = unwrap_vision_tensor(out)
        if out.ndim == 3:
            pooled = out.float().mean(dim=1).squeeze(0)
        elif out.ndim == 2:
            pooled = out.float().mean(dim=0)
        else:
            pooled = out.float().reshape(-1)
        pooled = torch.nn.functional.normalize(pooled, dim=0)
        return pooled.detach().float().cpu().tolist()
    except Exception as exc:
        return None


def multimodal_mean_logprob_vllm(client, model: str, image_path: Path, text: str) -> float | None:
    """OpenAI-compatible chat with one image; return mean of token logprobs if available."""
    import base64
    raw = Path(image_path).read_bytes()
    b64 = base64.b64encode(raw).decode()
    try:
        resp = client.chat.completions.create(
            model=model,
            messages=[{
                'role': 'user',
                'content': [
                    {'type': 'image_url', 'image_url': {'url': f'data:image/png;base64,{b64}'}},
                    {'type': 'text', 'text': text},
                ],
            }],
            max_tokens=8,
            temperature=0.0,
            logprobs=True,
            top_logprobs=1,
        )
        choice = resp.choices[0]
        content = choice.logprobs.content if choice.logprobs else None
        if not content:
            return None
        vals = [float(t.logprob) for t in content if t.logprob is not None]
        if not vals:
            return None
        return sum(vals) / len(vals)
    except Exception:
        return None


def write_sync_report(path: Path, report: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2) + '\n')


def vision_safetensors_l2_delta(base_dir, merged_dir) -> dict:
    torch = _torch()  # noqa: F841 — safetensors framework=pt
    """L2 delta of visual.* tensors between two HF checkpoints (fail-closed proof)."""
    from safetensors import safe_open
    base_dir = Path(base_dir)
    merged_dir = Path(merged_dir)

    def _st_files(d: Path) -> list[Path]:
        files = sorted(d.glob('*.safetensors'))
        if not files:
            single = d / 'model.safetensors'
            if single.is_file():
                files = [single]
        return files

    def _load_visual(d: Path) -> dict:
        out = {}
        for f in _st_files(d):
            with safe_open(str(f), framework='pt') as st:
                for k in st.keys():
                    if 'visual' in k:
                        out[k] = st.get_tensor(k).float()
        return out

    b = _load_visual(base_dir)
    m = _load_visual(merged_dir)
    common = sorted(set(b) & set(m))
    blocks_sq = 0.0
    merger_sq = 0.0
    all_sq = 0.0
    n_changed = 0
    for k in common:
        d = (m[k] - b[k]).norm().item()
        if d > 0:
            n_changed += 1
        all_sq += d * d
        if 'merger' in k:
            merger_sq += d * d
        elif 'blocks' in k:
            blocks_sq += d * d
    import math
    return {
        'n_visual_keys_compared': len(common),
        'n_visual_keys_changed': n_changed,
        'vision_all_l2': math.sqrt(all_sq),
        'vision_blocks_l2': math.sqrt(blocks_sq),
        'vision_merger_l2': math.sqrt(merger_sq),
        'base_only': sorted(set(b) - set(m))[:8],
        'merged_only': sorted(set(m) - set(b))[:8],
    }


def evaluate_sync_gate(
    *,
    vision_mode: str,
    hf_vision_changed: bool,
    safetensors_delta: dict | None,
    image_logprob_changed: bool | None,
    vllm_merged_ready: bool | None,
    sync_error: str | None,
    embed_dims_match: bool | None = None,
    vllm_vision_changed_same_dim: bool | None = None,
) -> dict:
    """Pure fail-closed gate. vLLM must observe the merge; LoRA delta alone is not enough."""
    if vision_mode == 'frozen':
        return {'ok': True, 'reason': 'frozen_ablation'}
    reasons = []
    st = safetensors_delta or {}
    st_ok = float(st.get('vision_all_l2') or 0.0) > 1e-4 and int(st.get('n_visual_keys_changed') or 0) > 0
    if not st_ok:
        reasons.append('merged_safetensors_vision_unchanged')
    if not hf_vision_changed and not st_ok:
        reasons.append('hf_vision_fingerprint_unchanged')
    if not vllm_merged_ready:
        reasons.append('vllm_merged_not_ready')
    if not image_logprob_changed:
        reasons.append('image_logprob_unchanged')
    if sync_error:
        reasons.append(f'sync_error:{sync_error}')
    # Same-dim embed change is supporting evidence only
    ok = st_ok and bool(image_logprob_changed) and bool(vllm_merged_ready) and not sync_error
    return {
        'ok': ok,
        'reasons_failed': reasons,
        'safetensors_ok': st_ok,
        'image_logprob_ok': bool(image_logprob_changed),
        'vllm_ready': bool(vllm_merged_ready),
        'supporting_same_dim_embed_changed': bool(vllm_vision_changed_same_dim),
    }

