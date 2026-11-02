"""Server-side image pixel cap + Qwen3.5 image-token estimator.

Cap every view PNG before the model / trainer sees it (identical for all arms).
Tokens follow Qwen2/3-VL smart_resize: factor=32 (=patch16*merge2),
min_pixels=65536, max_pixels=IMAGE_MAX_PIXELS after the cap.
"""
from __future__ import annotations

import io
import math
from typing import Any

from PIL import Image

# Chosen C0/training policy: ≤768² (AUDIT recommendation).
IMAGE_MAX_SIDE = 768
IMAGE_MAX_PIXELS = IMAGE_MAX_SIDE * IMAGE_MAX_SIDE  # 589_824
MIN_PIXELS = 65_536  # processor shortest_edge default
PATCH_FACTOR = 32  # patch_size 16 * merge_size 2


def smart_resize(
    height: int,
    width: int,
    *,
    factor: int = PATCH_FACTOR,
    min_pixels: int = MIN_PIXELS,
    max_pixels: int = IMAGE_MAX_PIXELS,
) -> tuple[int, int]:
    """Match Qwen2VLImageProcessorFast.smart_resize (factor-aligned H/W)."""
    if height < 1 or width < 1:
        return factor, factor
    h_bar = max(factor, round(height / factor) * factor)
    w_bar = max(factor, round(width / factor) * factor)
    if h_bar * w_bar > max_pixels:
        beta = math.sqrt((height * width) / max_pixels)
        h_bar = max(factor, math.floor(height / beta / factor) * factor)
        w_bar = max(factor, math.floor(width / beta / factor) * factor)
    elif h_bar * w_bar < min_pixels:
        beta = math.sqrt(min_pixels / (height * width))
        h_bar = max(factor, math.ceil(height * beta / factor) * factor)
        w_bar = max(factor, math.ceil(width * beta / factor) * factor)
    return int(h_bar), int(w_bar)


def estimate_image_tokens(
    width: int,
    height: int,
    *,
    max_pixels: int = IMAGE_MAX_PIXELS,
    min_pixels: int = MIN_PIXELS,
) -> int:
    """Tokens after smart_resize under the server-side cap. Includes min_pixels upscale."""
    h, w = smart_resize(height, width, min_pixels=min_pixels, max_pixels=max_pixels)
    return (h // PATCH_FACTOR) * (w // PATCH_FACTOR)


def cap_pil(im: Image.Image, *, max_pixels: int = IMAGE_MAX_PIXELS) -> Image.Image:
    """Resize so H*W ≤ max_pixels, preserving aspect; then factor-align via LANCZOS."""
    im = im.convert('RGB')
    w, h = im.size
    if w * h > max_pixels:
        scale = math.sqrt(max_pixels / (w * h))
        w = max(1, int(w * scale))
        h = max(1, int(h * scale))
        im = im.resize((w, h), Image.Resampling.LANCZOS)
    # Align to factor for stable token counts (optional but keeps estimator exact)
    th, tw = smart_resize(im.size[1], im.size[0], max_pixels=max_pixels)
    if (tw, th) != im.size:
        im = im.resize((tw, th), Image.Resampling.LANCZOS)
    return im


def cap_png_bytes(raw: bytes, *, max_pixels: int = IMAGE_MAX_PIXELS) -> tuple[bytes, tuple[int, int], tuple[int, int], int]:
    """Return (capped_png, orig_size, capped_size, estimated_tokens)."""
    orig = Image.open(io.BytesIO(raw))
    orig_size = orig.size
    capped = cap_pil(orig, max_pixels=max_pixels)
    buf = io.BytesIO()
    capped.save(buf, format='PNG')
    toks = estimate_image_tokens(capped.size[0], capped.size[1], max_pixels=max_pixels)
    return buf.getvalue(), orig_size, capped.size, toks


def measure_with_processor(im: Image.Image, processor: Any, *, max_pixels: int | None = None) -> dict:
    """Real image_grid_thw token count via Qwen3VLProcessor / image_processor."""
    kw = {}
    if max_pixels is not None:
        kw['size'] = {'longest_edge': max_pixels, 'shortest_edge': MIN_PIXELS}
    ip = processor.image_processor if hasattr(processor, 'image_processor') else processor
    merge = getattr(ip, 'merge_size', 2)
    out = ip(images=[im.convert('RGB')], return_tensors='pt', **kw)
    t, h, w = out['image_grid_thw'][0].tolist()
    tokens = int(t * h * w // (merge ** 2))
    return {'tokens': tokens, 'image_grid_thw': [int(t), int(h), int(w)], 'merge_size': int(merge)}
