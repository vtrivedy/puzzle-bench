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
    fail_closed: bool = False,
) -> dict[str, Any]:
    """TRL-2721 style: drop vision kwargs when image-pad count ≠ feature count.

    Also drops when vision tensors are empty. Mutates and returns ``local``.
    When ``fail_closed`` is True, a nonempty vision tensor with pad/feature
    mismatch raises instead of silently dropping (E2 certify / recipe).
    """
    if image_pad_id is None and fail_closed and any(
        isinstance(local.get(key), torch.Tensor) and local[key].numel() > 0
        for key in ('pixel_values', 'image_grid_thw')
    ):
        raise RuntimeError('nonempty vision requires an image-pad token id (fail-closed)')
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
        if fail_closed:
            raise RuntimeError(
                f'vision image-pad/feature mismatch (fail-closed): '
                f'tokens={sample_tokens} features={sample_features}'
            )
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


def install_rope_safe_logps(trainer) -> None:
    """Monkeypatch GRPOTrainer logps to per-sample full-width forwards.

    Observed crash (launch10): ``get_rope_index`` raised shape mismatch
    (e.g. positions width 3189 vs mask 2805) inside a GRPO group with
    divergent completion lengths / vision token counts. Empty vision
    tensors (``repeats.size(0)=0``, launch12) are a second crash path.

    Mitigations: force ``batch_size=1`` with correctly sliced vision kwargs;
    omit vision for zero-image samples; drop vision on image-pad vs feature
    count mismatch **raises** (fail-closed; counts via ``trainer._n_vision_dropped``
    only if a caller opts out). No left-trim (launch11).
    """
    import types

    from jigsawbench.rl.rope_safe import (
        as_int_list,
        drop_vision_if_token_feature_mismatch,
        slice_vision_for_sample,
    )

    orig = trainer._get_per_token_logps_and_entropies
    if getattr(trainer, '_image_pad_token_id', None) is None:
        processor = getattr(trainer, 'processing_class', None)
        tok = getattr(processor, 'tokenizer', processor) if processor is not None else None
        if tok is not None:
            for cand in ('<|image_pad|>', '<|image|>'):
                try:
                    tid = tok.convert_tokens_to_ids(cand)
                except Exception:
                    continue
                unk = getattr(tok, 'unk_token_id', None)
                if tid is not None and tid != unk:
                    trainer._image_pad_token_id = int(tid)
                    break

    if getattr(trainer, '_image_pad_token_id', None) is None:
        raise RuntimeError('vision training requires an image-pad token id at install time')

    def _rope_safe_logps(
        self, model, input_ids, attention_mask, logits_to_keep,
        batch_size=None, compute_entropy=False, compute_aux_loss=False,
        pixel_values=None, image_grid_thw=None, num_images=None,
        pixel_attention_mask=None, spatial_shapes=None, num_tiles=None,
        image_sizes=None, token_type_ids=None, mm_token_type_ids=None,
        image_position_ids=None, sampling_mask=None,
    ):
        B = input_ids.size(0)
        merge_length = 4
        try:
            merge_length = int(getattr(self.processing_class.image_processor, 'merge_size', 2)) ** 2
        except Exception:
            merge_length = 4
        image_pad_id = getattr(self, '_image_pad_token_id', None)
        if not hasattr(self, '_n_vision_dropped'):
            self._n_vision_dropped = 0

        def _one(ids_i, mask_i, local):
            before = 'pixel_values' in local
            local = drop_vision_if_token_feature_mismatch(
                local, ids_i, image_pad_id=image_pad_id, merge_length=merge_length,
                fail_closed=True,
            )
            if before and 'pixel_values' not in local:
                self._n_vision_dropped += 1
            # TRL grpo_trainer's drop-all block (~2719) pops vision on pad /
            # feature mismatch. Required pad id + fail-closed precheck above
            # gate that path; orig's private kwargs cannot be inspected after it.
            return orig(
                model, ids_i, mask_i, logits_to_keep,
                batch_size=1, compute_entropy=compute_entropy,
                compute_aux_loss=compute_aux_loss, **local,
            )

        if B <= 1:
            local: dict[str, Any] = {}
            has_vision = (
                pixel_values is not None
                and pixel_values.numel() > 0
                and (image_grid_thw is None or image_grid_thw.shape[0] > 0)
            )
            if has_vision:
                local['pixel_values'] = pixel_values
                if image_grid_thw is not None:
                    local['image_grid_thw'] = image_grid_thw
                if num_images is not None:
                    local['num_images'] = as_int_list(num_images)
                if image_sizes is not None:
                    local['image_sizes'] = image_sizes
                if image_position_ids is not None:
                    local['image_position_ids'] = image_position_ids
            if pixel_attention_mask is not None:
                local['pixel_attention_mask'] = pixel_attention_mask
            if spatial_shapes is not None:
                local['spatial_shapes'] = spatial_shapes
            if num_tiles is not None:
                local['num_tiles'] = num_tiles
            if token_type_ids is not None:
                local['token_type_ids'] = token_type_ids
            if mm_token_type_ids is not None:
                local['mm_token_type_ids'] = mm_token_type_ids
            if sampling_mask is not None:
                local['sampling_mask'] = sampling_mask
            return _one(input_ids, attention_mask, local)

        all_logps, all_ents, all_aux = [], [], []
        for i in range(B):
            ids_i = input_ids[i:i + 1]
            mask_i = attention_mask[i:i + 1]
            local = slice_vision_for_sample(
                i, i + 1,
                pixel_values=pixel_values,
                image_grid_thw=image_grid_thw,
                num_images=num_images,
                pixel_attention_mask=pixel_attention_mask,
                spatial_shapes=spatial_shapes,
                num_tiles=num_tiles,
                image_sizes=image_sizes,
                token_type_ids=token_type_ids,
                mm_token_type_ids=mm_token_type_ids,
                image_position_ids=image_position_ids,
                sampling_mask=sampling_mask,
            )
            logps_i, ent_i, aux_i = _one(ids_i, mask_i, local)
            all_logps.append(logps_i)
            if compute_entropy:
                all_ents.append(ent_i)
            if compute_aux_loss and aux_i is not None:
                all_aux.append(aux_i)
        logps = torch.cat(all_logps, dim=0)
        ents = torch.cat(all_ents, dim=0) if compute_entropy else None
        aux = torch.stack(all_aux).mean() if all_aux else None
        return logps, ents, aux

    trainer._get_per_token_logps_and_entropies = types.MethodType(_rope_safe_logps, trainer)
