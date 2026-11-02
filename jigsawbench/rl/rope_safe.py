"""Qwen3.5 multimodal RoPE-safe per-sample vision slicing for GRPO logps.

Qwen3.5 crashes when a batched forward mixes divergent completion lengths
(multimodal get_rope_index shape mismatch) OR when empty pixel_values /
image_grid_thw tensors are passed into the vision tower
(``repeats.size(0)=0`` in get_vision_interpolation_indices_and_weights).

TRL's ``_get_per_token_logps_and_entropies`` already microbatches, but a
microbatch of size >1 still hits the RoPE bug. Callers should forward
batch_size=1 with correctly sliced vision kwargs, and **omit** vision
kwargs entirely when a sample has zero images (empty tensors are poison).
"""
from __future__ import annotations

from typing import Any

import torch


def as_int_list(num_images) -> list[int]:
    """Normalize TRL ``num_images`` (list or 1-d tensor) to a Python list of ints."""
    if num_images is None:
        return []
    if isinstance(num_images, torch.Tensor):
        return [int(x) for x in num_images.tolist()]
    return [int(x) for x in list(num_images)]


def slice_vision_for_sample(
    start: int,
    end: int,
    *,
    pixel_values: torch.Tensor | None,
    image_grid_thw: torch.Tensor | None,
    num_images,
    pixel_attention_mask=None,
    spatial_shapes=None,
    num_tiles=None,
    image_sizes=None,
    token_type_ids=None,
    mm_token_type_ids=None,
    image_position_ids=None,
    sampling_mask=None,
) -> dict[str, Any]:
    """Slice concatenated Qwen-style vision tensors for samples ``[start:end)``.

    Returns a kwargs dict suitable for ``_get_per_token_logps_and_entropies``.
    If the slice has zero images, vision keys are **omitted** (not empty tensors).
    ``num_images`` in the result is always a Python ``list[int]`` when present.
    """
    nimg = as_int_list(num_images)
    local: dict[str, Any] = {}

    if not nimg:
        # No per-sample image counts — only safe to pass sample-aligned tensors.
        if pixel_values is not None and image_grid_thw is None:
            # Ambiguous layout; omit rather than mis-slice concatenated patches.
            pass
        if token_type_ids is not None:
            local['token_type_ids'] = token_type_ids[start:end]
        if mm_token_type_ids is not None:
            local['mm_token_type_ids'] = mm_token_type_ids[start:end]
        if sampling_mask is not None:
            local['sampling_mask'] = sampling_mask[start:end]
        return local

    cum = [0]
    for n in nimg:
        cum.append(cum[-1] + n)
    a, b = cum[start], cum[end]
    sample_n = nimg[start:end]

    if image_grid_thw is not None and pixel_values is not None and b > a:
        rows_per_image = image_grid_thw.prod(dim=-1)
        # split expects a list of section sizes matching rows_per_image.shape[0]
        rows_per_sample = torch.split(rows_per_image, nimg)
        rows_per_sample_sum = torch.stack([s.sum() for s in rows_per_sample])
        cum_rows = torch.cat([
            torch.zeros(1, device=rows_per_sample_sum.device, dtype=rows_per_sample_sum.dtype),
            rows_per_sample_sum.cumsum(0),
        ])
        rs, re = int(cum_rows[start].item()), int(cum_rows[end].item())
        if re > rs and sample_n and sum(sample_n) > 0:
            local['pixel_values'] = pixel_values[rs:re]
            local['image_grid_thw'] = image_grid_thw[a:b]
            local['num_images'] = sample_n
        # else: omit vision (zero-image sample in a multi-image batch)
    elif pixel_values is not None and image_grid_thw is None:
        # Non-Qwen layout: sample-indexed pixels only when batch dim matches.
        if pixel_values.size(0) == len(nimg):
            local['pixel_values'] = pixel_values[start:end]
            local['num_images'] = sample_n

    if image_sizes is not None and b > a and sum(sample_n) > 0:
        local['image_sizes'] = image_sizes[a:b]
    if image_position_ids is not None and b > a and sum(sample_n) > 0:
        local['image_position_ids'] = image_position_ids[a:b]
    if pixel_attention_mask is not None:
        local['pixel_attention_mask'] = pixel_attention_mask[start:end]
    if spatial_shapes is not None:
        local['spatial_shapes'] = spatial_shapes[start:end]
    if num_tiles is not None:
        local['num_tiles'] = num_tiles[start:end]
    if token_type_ids is not None:
        local['token_type_ids'] = token_type_ids[start:end]
    if mm_token_type_ids is not None:
        local['mm_token_type_ids'] = mm_token_type_ids[start:end]
    if sampling_mask is not None:
        local['sampling_mask'] = sampling_mask[start:end]
    return local


def drop_vision_if_token_feature_mismatch(
    local: dict[str, Any],
    input_ids: torch.Tensor,
    *,
    image_pad_id: int | None,
    merge_length: int = 4,
) -> dict[str, Any]:
    """TRL-2721 style: drop vision kwargs when image-pad count ≠ feature count.

    Also drops when vision tensors are empty. Mutates and returns ``local``.
    """
    grid = local.get('image_grid_thw')
    pix = local.get('pixel_values')
    if grid is None or pix is None:
        # Ensure we never leave empty tensors around
        if pix is not None and pix.numel() == 0:
            local.pop('pixel_values', None)
            local.pop('image_grid_thw', None)
            local.pop('num_images', None)
        return local
    if grid.shape[0] == 0 or pix.numel() == 0:
        for k in (
            'pixel_values', 'image_grid_thw', 'num_images',
            'image_sizes', 'image_position_ids',
        ):
            local.pop(k, None)
        if 'mm_token_type_ids' in local:
            local['mm_token_type_ids'] = torch.zeros_like(local['mm_token_type_ids'])
        if 'token_type_ids' in local:
            local['token_type_ids'] = torch.zeros_like(local['token_type_ids'])
        return local

    if image_pad_id is None:
        return local

    sample_tokens = int((input_ids == image_pad_id).sum().item())
    sample_features = int(grid.prod(dim=-1).sum().item() // max(1, merge_length))
    if sample_tokens != sample_features:
        for k in (
            'pixel_values', 'image_grid_thw', 'num_images',
            'image_sizes', 'image_position_ids',
        ):
            local.pop(k, None)
        if 'mm_token_type_ids' in local:
            local['mm_token_type_ids'] = torch.zeros_like(local['mm_token_type_ids'])
        if 'token_type_ids' in local:
            local['token_type_ids'] = torch.zeros_like(local['token_type_ids'])
    return local
