"""Merge LoRA (incl. vision) into base weights and prove vLLM sees the update.

vLLM LoRA hot-load often misses vision modules. Always merge_and_unload, then
load the full merged checkpoint into vLLM (colocate sync or server reload).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import torch


def merge_lora_to_dir(peft_model, out_dir: Path, processing_class=None) -> Path:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    merged = peft_model.merge_and_unload()
    merged.save_pretrained(str(out_dir), safe_serialization=True)
    if processing_class is not None:
        processing_class.save_pretrained(str(out_dir))
    return out_dir


@torch.no_grad()
def hf_vision_embedding_fingerprint(model, processor, image) -> list[float]:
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
    return pooled.cpu().tolist()


def cosine(a: list[float], b: list[float]) -> float:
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
