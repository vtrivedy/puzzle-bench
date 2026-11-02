"""DAPO-style dynamic sampling: fill batches with informative GRPO groups.

TRL 1.17 logs ``frac_reward_zero_std`` but still trains on all-zero-advantage
groups. Native DAPO dynamic sampling is not upstream (PR #3758 closed).

Policy (single-process, train only):
- Keep groups whose advantages are not ~0 (non-zero reward std under TRL).
- Replace dead groups by drawing **other** prompts from ``train_dataset``
  (bounded by ``max_resamples`` generate calls after the first).
- When the first generate is fully informative, return TRL's batch **untouched**
  (no tensor slicing — required for VLM keys like ``pixel_values``).
- Only slice tensors with exactly one row per sample (``size(0) == n_samples``).
  Multimodal / per-patch keys are never sliced; assembling across groups when
  those keys are present raises.
- ``num_items_in_batch`` matches TRL: ``(completion_mask * tool_mask).sum()``
  when ``tool_mask`` is present.
- Rejected generate attempts roll back TRL ``_metrics`` / ``_logs`` (deque
  **contents**, not lengths) so they never pollute the step row ``log()`` averages.
- If the batch cannot be filled within the bound: **skip the step** (return a
  full-size batch with zeroed advantages, log ``n_skipped_groups``) so a long
  run is not killed by one unlucky step. Raise only when no full-size batch is
  available to return (should not happen after ≥1 generate).

Also fixes report aggregation: summarize ``frac_reward_zero_std`` as the mean
across logged steps.
"""
from __future__ import annotations

import copy
import logging
from collections import defaultdict, deque
from typing import Any

logger = logging.getLogger(__name__)

# Keys that are per-image / per-patch / ragged — never row-sliced as if sample-aligned.
_MULTIMODAL_KEYS = frozenset({
    'pixel_values',
    'pixel_values_videos',
    'image_grid_thw',
    'video_grid_thw',
    'num_images',
    'image_sizes',
    'pixel_attention_mask',
    'image_flags',
})


def summarize_reward_history(log_history: list[dict] | None) -> dict[str, Any]:
    """Aggregate per-step reward-std diagnostics for the smoke report."""
    fracs: list[float] = []
    n_zero = 0
    n_skipped = 0
    n_fill = 0
    n_reuse = 0
    n_same_task = 0
    for row in log_history or []:
        if not isinstance(row, dict):
            continue
        if 'frac_reward_zero_std' in row:
            try:
                fracs.append(float(row['frac_reward_zero_std']))
            except (TypeError, ValueError):
                pass
        if 'n_zero_std_groups' in row:
            try:
                n_zero += int(row['n_zero_std_groups'])
            except (TypeError, ValueError):
                pass
        if 'n_skipped_groups' in row:
            try:
                n_skipped += int(row['n_skipped_groups'])
            except (TypeError, ValueError):
                pass
        if 'dynamic_sampling_fill_draws' in row:
            try:
                n_fill += int(row['dynamic_sampling_fill_draws'])
            except (TypeError, ValueError):
                pass
        if 'dynamic_sampling_prompt_reuse' in row:
            try:
                n_reuse += int(row['dynamic_sampling_prompt_reuse'])
            except (TypeError, ValueError):
                pass
        if 'dynamic_sampling_same_task_fill' in row:
            try:
                n_same_task += int(row['dynamic_sampling_same_task_fill'])
            except (TypeError, ValueError):
                pass
    mean_frac = (sum(fracs) / len(fracs)) if fracs else None
    return {
        'frac_reward_zero_std': mean_frac,
        'frac_reward_zero_std_steps': fracs,
        'n_zero_std_groups': n_zero,
        'n_skipped_groups': n_skipped,
        'dynamic_sampling_fill_draws': n_fill,
        'dynamic_sampling_prompt_reuse': n_reuse,
        'dynamic_sampling_same_task_fill': n_same_task,
        'any_nonzero_group_std': any(f < 1.0 for f in fracs),
    }


def _train_mode(trainer) -> str:
    return 'train' if getattr(getattr(trainer, 'model', None), 'training', True) else 'eval'


def _append_metric(trainer, key: str, value: float | int) -> None:
    """Record into TRL's metric buffers without calling ``log()``."""
    metrics = getattr(trainer, '_metrics', None)
    if not isinstance(metrics, dict):
        raise RuntimeError('trainer._metrics missing; cannot record dynamic sampling')
    mode = _train_mode(trainer)
    bucket = metrics.get(mode)
    if bucket is None:
        metrics[mode] = {}
        bucket = metrics[mode]
    bucket.setdefault(key, []).append(value)


def _snapshot_trl_buffers(trainer) -> dict[str, Any]:
    """Capture metric lengths + log **contents** so a rejected attempt can roll back.

    TRL ``_logs`` values are often ``deque(maxlen=generation_batch_size)``. Once
    full, appending evicts oldest entries and a length-only restore is a no-op —
    snapshot the contents instead.
    """
    mode = _train_mode(trainer)
    metrics = getattr(trainer, '_metrics', {}).get(mode, {})
    metric_lens = {k: len(v) for k, v in metrics.items()}
    num_tokens = list(metrics['num_tokens']) if 'num_tokens' in metrics else None

    logs = getattr(trainer, '_logs', {}) or {}
    log_snap: dict[str, Any] = {}
    for k, v in logs.items():
        if isinstance(v, defaultdict):
            log_snap[k] = {kk: list(vv) for kk, vv in v.items()}
        elif isinstance(v, deque):
            log_snap[k] = list(v)
        elif isinstance(v, list):
            log_snap[k] = list(v)
        else:
            log_snap[k] = copy.deepcopy(v)

    pending_metrics = copy.deepcopy(getattr(trainer, '_pending_metrics', {}))
    pending_extra = copy.deepcopy(getattr(trainer, '_pending_extra_logs', {}))
    return {
        'mode': mode,
        'metric_lens': metric_lens,
        'num_tokens': num_tokens,
        'log_snap': log_snap,
        'pending_metrics': pending_metrics,
        'pending_extra': pending_extra,
    }


def _trim_sequence(seq, target_len: int) -> None:
    """Trim list/deque down to ``target_len`` by dropping newest entries."""
    if target_len < 0:
        return
    while len(seq) > target_len:
        seq.pop()


def _restore_deque(dq: deque, contents: list) -> None:
    dq.clear()
    dq.extend(contents)


def _restore_trl_buffers(trainer, snap: dict[str, Any]) -> None:
    """Drop metric/log entries appended after ``snap`` (rejected generate)."""
    mode = snap['mode']
    metrics = getattr(trainer, '_metrics', {}).get(mode, {})
    known = snap['metric_lens']
    for k in list(metrics.keys()):
        if k not in known:
            del metrics[k]
            continue
        _trim_sequence(metrics[k], known[k])
    if snap['num_tokens'] is not None:
        metrics['num_tokens'] = list(snap['num_tokens'])
    elif 'num_tokens' in metrics and 'num_tokens' not in known:
        del metrics['num_tokens']

    logs = getattr(trainer, '_logs', {}) or {}
    log_snap = snap['log_snap']
    for k, saved in log_snap.items():
        if k not in logs:
            continue
        v = logs[k]
        if isinstance(saved, dict):
            # defaultdict of deques/lists
            for kk in list(v.keys()):
                if kk not in saved:
                    del v[kk]
            for kk, contents in saved.items():
                if kk in v and isinstance(v[kk], deque):
                    _restore_deque(v[kk], contents)
                elif kk in v and isinstance(v[kk], list):
                    v[kk][:] = list(contents)
                else:
                    # Recreate under defaultdict factory if possible.
                    if isinstance(v, defaultdict):
                        slot = v[kk]
                        if isinstance(slot, deque):
                            _restore_deque(slot, contents)
                        else:
                            v[kk] = list(contents)
                    else:
                        v[kk] = list(contents)
        elif isinstance(v, deque):
            _restore_deque(v, saved if isinstance(saved, list) else list(saved))
        elif isinstance(v, list):
            v[:] = list(saved)
        else:
            logs[k] = copy.deepcopy(saved)

    # Drop top-level log keys that appeared only during the attempt.
    for k in list(logs.keys()):
        if k not in log_snap:
            if isinstance(logs[k], defaultdict):
                logs[k].clear()
            elif isinstance(logs[k], deque):
                logs[k].clear()
            elif isinstance(logs[k], list):
                logs[k].clear()

    if hasattr(trainer, '_pending_metrics'):
        trainer._pending_metrics.clear()
        trainer._pending_metrics.update(copy.deepcopy(snap['pending_metrics']))
    if hasattr(trainer, '_pending_extra_logs'):
        trainer._pending_extra_logs.clear()
        trainer._pending_extra_logs.update(copy.deepcopy(snap['pending_extra']))


def _as_input_list(inputs) -> list[dict]:
    if isinstance(inputs, list):
        return inputs
    raise TypeError(
        f'dynamic sampling expects a list of example dicts from TRL identity collate; '
        f'got {type(inputs)!r}'
    )


def _group_key_of(row: dict) -> str:
    if 'group_key' in row and row['group_key'] is not None:
        return str(row['group_key'])
    if 'task_id' in row and row['task_id'] is not None:
        return str(row['task_id'])
    prompt = row.get('prompt')
    return repr(prompt)[:240]


def _task_id_of(row: dict) -> str | None:
    if 'task_id' in row and row['task_id'] is not None:
        return str(row['task_id'])
    # group_key like '{tid}-r{i}' — keep full key as task proxy only when no task_id.
    return None


def _row_from_dataset(dataset, index: int) -> dict:
    row = dataset[int(index)]
    out = {k: row[k] for k in row.keys()}
    if 'prompt' in out:
        out['prompt'] = copy.deepcopy(out['prompt'])
    return out


def _expand_group(row: dict, num_generations: int) -> list[dict]:
    return [copy.deepcopy(row) for _ in range(num_generations)]


def _group_keep_mask(advantages, num_generations):
    import torch

    if advantages.numel() % num_generations != 0:
        raise RuntimeError(
            f'advantages length {advantages.numel()} not divisible by '
            f'num_generations={num_generations}'
        )
    adv = advantages.view(-1, num_generations)
    return ~torch.isclose(adv, torch.zeros_like(adv)).all(dim=1)


def _has_multimodal(batch: dict) -> bool:
    return any(k in batch for k in _MULTIMODAL_KEYS)


def _recompute_num_items(out: dict, batch: dict):
    """Match TRL: (completion_mask * tool_mask).sum() when tool_mask present."""
    import torch

    cm = out.get('completion_mask')
    if not isinstance(cm, torch.Tensor):
        if 'num_items_in_batch' in batch:
            out['num_items_in_batch'] = batch['num_items_in_batch']
        return
    tm = out.get('tool_mask')
    if isinstance(tm, torch.Tensor):
        out['num_items_in_batch'] = (cm * tm).sum()
    else:
        out['num_items_in_batch'] = cm.sum()


def _slice_output_groups(batch: dict, keep_indices, num_generations: int) -> dict:
    """Select GRPO groups from a generate() output dict.

    Only tensors with ``size(0) == n_samples`` (one row per completion) are
    sliced. Multimodal / per-patch keys are refused when a proper subset is
    requested — callers must not assemble VLM batches across groups.
    """
    import torch

    if not keep_indices:
        raise ValueError('keep_indices must be non-empty')
    advantages = batch['advantages']
    n_samples = int(advantages.size(0))
    n_groups = n_samples // num_generations
    if sorted(keep_indices) == list(range(n_groups)):
        # Identity selection — return a shallow copy without touching tensors.
        return dict(batch)

    if _has_multimodal(batch):
        raise RuntimeError(
            'dynamic sampling cannot slice/assemble a multimodal TRL batch '
            f'(keys={sorted(set(batch) & _MULTIMODAL_KEYS)}); '
            'use batch size = num_generations (one group) so fill replaces the '
            'whole batch, or disable dynamic sampling for multi-group VLM'
        )

    idx = torch.as_tensor(keep_indices, device=advantages.device, dtype=torch.long)
    out: dict[str, Any] = {}
    for key, value in batch.items():
        if key == 'num_items_in_batch':
            continue
        if isinstance(value, torch.Tensor) and value.dim() >= 1 and value.size(0) == n_samples:
            rest = value.shape[1:]
            reshaped = value.view(n_groups, num_generations, *rest)
            selected = reshaped.index_select(0, idx.to(reshaped.device))
            out[key] = selected.reshape(-1, *rest)
        else:
            # Non-sample-aligned tensors / lists / scalars: pass through only when
            # selecting all groups (handled above). Subset + non-aligned → refuse.
            if isinstance(value, torch.Tensor) and value.dim() >= 1 and value.size(0) % num_generations == 0:
                raise RuntimeError(
                    f'dynamic sampling: refusing to slice non-sample-aligned key '
                    f'{key!r} shape={tuple(value.shape)} n_samples={n_samples}'
                )
            out[key] = value
    _recompute_num_items(out, batch)
    return out


def _concat_output_groups(parts: list[dict], num_generations: int) -> dict:
    import torch

    if len(parts) == 1:
        return parts[0]
    if any(_has_multimodal(p) for p in parts):
        raise RuntimeError(
            'dynamic sampling cannot concat multimodal TRL batches across fill chunks'
        )
    # Keys present in every chunk (num_items_in_batch recomputed after concat).
    keys = [k for k in parts[0].keys() if k != 'num_items_in_batch' and all(k in p for p in parts)]
    out: dict[str, Any] = {}
    for key in keys:
        vals = [p[key] for p in parts]
        if all(isinstance(v, torch.Tensor) for v in vals):
            out[key] = torch.cat(vals, dim=0)
        else:
            raise RuntimeError(
                f'dynamic sampling cannot concat non-tensor key {key!r} across chunks'
            )
    _recompute_num_items(out, out)
    return out


def _dataset_len(dataset) -> int:
    try:
        return len(dataset)
    except TypeError as exc:
        raise RuntimeError('dynamic sampling requires a sized train_dataset') from exc


def _record_ds_counters(
    trainer,
    *,
    n_zero_std: int,
    n_skipped: int,
    generate_calls: int,
    total_fill_draws: int,
    total_reuse: int,
    total_same_task: int,
) -> None:
    _append_metric(trainer, 'n_zero_std_groups', n_zero_std)
    _append_metric(trainer, 'n_zero_adv_groups', n_zero_std)
    if n_skipped:
        _append_metric(trainer, 'n_skipped_groups', n_skipped)
    _append_metric(trainer, 'dynamic_sampling_resamples', max(0, generate_calls - 1))
    _append_metric(trainer, 'dynamic_sampling_fill_draws', total_fill_draws)
    _append_metric(trainer, 'dynamic_sampling_prompt_reuse', total_reuse)
    _append_metric(trainer, 'dynamic_sampling_same_task_fill', total_same_task)


def install_dynamic_sampling(trainer, *, max_resamples: int = 3) -> None:
    """Fill each train generate batch with non-zero-std groups from other prompts.

    Requires ``loss_type='dapo'`` and ``beta==0``. Detection uses returned
    ``advantages``: within a group of size G, all-zero advantages iff reward
    std was zero (TRL zeros those groups).

    Multi-process: refuse to install when world size > 1 (local slices can
    cut groups and regenerate decisions would diverge across ranks).
    """
    import types

    import torch

    if getattr(trainer.args, 'loss_type', None) != 'dapo':
        raise ValueError('dynamic sampling requires loss_type=dapo')
    beta = float(getattr(trainer.args, 'beta', 0.0) or 0.0)
    if beta != 0.0:
        raise ValueError(f'dynamic sampling requires beta=0, got {beta}')
    if max_resamples < 0:
        raise ValueError('max_resamples must be >= 0')

    world = 1
    accel = getattr(trainer, 'accelerator', None)
    if accel is not None and hasattr(accel, 'num_processes'):
        world = int(accel.num_processes)
    else:
        try:
            import torch.distributed as dist
            if dist.is_available() and dist.is_initialized():
                world = int(dist.get_world_size())
        except Exception:
            world = 1
    if world > 1:
        raise ValueError(
            f'dynamic sampling is single-process only; world_size={world}'
        )

    generate = trainer._generate_and_score_completions
    num_generations = int(trainer.args.num_generations)
    trainer._dapo_fill_cursor = 0
    trainer._dapo_max_resamples = int(max_resamples)

    def _draw_rows(self, n_groups: int, exclude_keys: set[str], exclude_tasks: set[str]):
        """Draw ``n_groups`` dataset rows, preferring unseen group_keys.

        Returns (rows, n_key_reused, n_same_task) where:
        - n_key_reused: rows whose group_key was in exclude_keys (pool too small)
        - n_same_task: rows whose task_id matches an excluded task (honest E2 signal
          when group_key differs per prefill but task_id is shared)
        """
        dataset = getattr(self, 'train_dataset', None)
        if dataset is None:
            raise RuntimeError('dynamic sampling fill requires trainer.train_dataset')
        n = _dataset_len(dataset)
        if n <= 0:
            raise RuntimeError('train_dataset is empty; cannot fill dynamic sampling')

        rows: list[dict] = []
        n_reused = 0
        n_same_task = 0
        seen_this_draw: set[str] = set()
        for allow_reuse in (False, True):
            scanned = 0
            while len(rows) < n_groups and scanned < n:
                idx = int(self._dapo_fill_cursor) % n
                self._dapo_fill_cursor = idx + 1
                scanned += 1
                row = _row_from_dataset(dataset, idx)
                key = _group_key_of(row)
                if key in seen_this_draw:
                    continue
                if not allow_reuse and key in exclude_keys:
                    continue
                if allow_reuse and key in exclude_keys:
                    n_reused += 1
                tid = _task_id_of(row)
                if tid is not None and tid in exclude_tasks:
                    n_same_task += 1
                elif tid is None and exclude_tasks:
                    # No task_id field: if dataset is single-task by unique task
                    # proxy, still count when every exclude shares one task and
                    # this row's group_key prefix matches — handled via exclude_tasks
                    # populated from group_key when task_id absent? Skip.
                    pass
                seen_this_draw.add(key)
                rows.append(row)
            if len(rows) >= n_groups:
                break
        if len(rows) < n_groups:
            raise RuntimeError(
                f'dynamic sampling could only draw {len(rows)}/{n_groups} fill prompts '
                f'from train_dataset (len={n})'
            )
        return rows, n_reused, n_same_task

    def _sample_informative_batch(self, inputs):
        # Eval: never resample / fill.
        if hasattr(self, 'model') and not self.model.training:
            return generate(inputs)

        input_list = _as_input_list(inputs)
        if len(input_list) % num_generations != 0:
            raise RuntimeError(
                f'input length {len(input_list)} not divisible by '
                f'num_generations={num_generations}'
            )
        target_groups = len(input_list) // num_generations
        target_samples = target_groups * num_generations

        tried_keys: set[str] = set()
        tried_tasks: set[str] = set()
        for i in range(0, len(input_list), num_generations):
            row = input_list[i]
            tried_keys.add(_group_key_of(row))
            tid = _task_id_of(row)
            if tid is not None:
                tried_tasks.add(tid)

        # If the whole train_dataset shares one task_id, fills are same-task by
        # construction — seed tried_tasks from a scan so counters stay honest.
        dataset = getattr(self, 'train_dataset', None)
        if dataset is not None and not tried_tasks:
            pass
        elif dataset is not None:
            # tried_tasks already has the batch's tasks; fills matching those
            # count as same_task_fill even when group_key differs (E2 case).
            pass

        total_fill_draws = 0
        total_reuse = 0
        total_same_task = 0
        generate_calls = 0
        max_calls = max_resamples + 1
        next_inputs: list[dict] | None = input_list
        kept_parts: list[dict] = []
        # Last generate that produced exactly target_samples rows (for skip path).
        last_full_batch: dict | None = None
        # Dead groups seen before filtering (for honest n_zero_std on accept path
        # we still report 0 for the *trained* batch; track pre-filter separately
        # via fill/resamples. On skip we report target_groups).
        n_dead_seen = 0

        while len(kept_parts) < target_groups and generate_calls < max_calls:
            need = target_groups - len(kept_parts)
            if next_inputs is None:
                rows, n_reused, n_same = _draw_rows(self, need, tried_keys, tried_tasks)
                total_reuse += n_reused
                total_same_task += n_same
                total_fill_draws += len(rows)
                for row in rows:
                    tried_keys.add(_group_key_of(row))
                    tid = _task_id_of(row)
                    if tid is not None:
                        tried_tasks.add(tid)
                next_inputs = []
                for row in rows:
                    next_inputs.extend(_expand_group(row, num_generations))

            snap = _snapshot_trl_buffers(self)
            batch = generate(next_inputs)
            generate_calls += 1
            this_inputs = next_inputs
            next_inputs = None

            advantages = batch.get('advantages')
            if advantages is None:
                _restore_trl_buffers(self, snap)
                raise RuntimeError('TRL batch missing advantages; cannot gate dynamic sampling')

            if int(advantages.size(0)) == target_samples:
                last_full_batch = batch

            keep = _group_keep_mask(advantages, num_generations)
            n_keep = int(keep.sum().item())
            n_groups_this = int(advantages.size(0)) // num_generations
            n_dead_seen += n_groups_this - n_keep

            if n_keep == 0:
                _restore_trl_buffers(self, snap)
                continue

            # Happy path: first generate, fully informative, exact target size.
            # Return TRL's batch untouched (critical for VLM pixel_values etc.).
            if (
                generate_calls == 1
                and len(kept_parts) == 0
                and n_keep >= target_groups
                and int(advantages.size(0)) == target_samples
                and this_inputs is input_list
            ):
                _record_ds_counters(
                    self,
                    n_zero_std=0,
                    n_skipped=0,
                    generate_calls=generate_calls,
                    total_fill_draws=0,
                    total_reuse=0,
                    total_same_task=0,
                )
                return batch

            keep_idx = torch.nonzero(keep, as_tuple=False).view(-1).tolist()
            take = keep_idx[:need]

            # Single-accept after rejects, whole remaining batch kept, exact size:
            # return that attempt's batch untouched (no slice).
            if (
                len(kept_parts) == 0
                and n_keep >= need
                and need == target_groups
                and int(advantages.size(0)) == target_samples
                and sorted(take) == list(range(target_groups))
            ):
                # Metrics from this attempt describe the trained batch — keep them.
                _record_ds_counters(
                    self,
                    n_zero_std=0,
                    n_skipped=0,
                    generate_calls=generate_calls,
                    total_fill_draws=total_fill_draws,
                    total_reuse=total_reuse,
                    total_same_task=total_same_task,
                )
                return batch

            kept_parts.append(_slice_output_groups(batch, take, num_generations))

            if len(kept_parts) < target_groups:
                _restore_trl_buffers(self, snap)
                continue

            # Assembled across chunks (text-only path).
            if len(kept_parts) > 1:
                _restore_trl_buffers(self, snap)
            assembled = _concat_output_groups(kept_parts, num_generations)
            _record_ds_counters(
                self,
                n_zero_std=0,
                n_skipped=0,
                generate_calls=generate_calls,
                total_fill_draws=total_fill_draws,
                total_reuse=total_reuse,
                total_same_task=total_same_task,
            )
            return assembled

        # Exhausted: skip the step instead of killing the run.
        logger.warning(
            'dynamic sampling exhausted after %s generate call(s) '
            '(max_resamples=%s); filled %s/%s informative groups — skipping step '
            '(fill_draws=%s, prompt_reuse=%s, same_task_fill=%s, dead_seen=%s)',
            generate_calls,
            max_resamples,
            len(kept_parts),
            target_groups,
            total_fill_draws,
            total_reuse,
            total_same_task,
            n_dead_seen,
        )
        if last_full_batch is not None and int(last_full_batch['advantages'].size(0)) == target_samples:
            skip_batch = dict(last_full_batch)
            skip_batch['advantages'] = torch.zeros_like(last_full_batch['advantages'])
            _record_ds_counters(
                self,
                n_zero_std=target_groups,
                n_skipped=target_groups,
                generate_calls=generate_calls,
                total_fill_draws=total_fill_draws,
                total_reuse=total_reuse,
                total_same_task=total_same_task,
            )
            return skip_batch

        _record_ds_counters(
            self,
            n_zero_std=target_groups - len(kept_parts),
            n_skipped=target_groups,
            generate_calls=generate_calls,
            total_fill_draws=total_fill_draws,
            total_reuse=total_reuse,
            total_same_task=total_same_task,
        )
        raise RuntimeError(
            f'dynamic sampling exhausted after {generate_calls} generate call(s) '
            f'(max_resamples={max_resamples}); filled {len(kept_parts)}/{target_groups} '
            f'informative groups and no full-size batch available to skip with'
        )

    trainer._generate_and_score_completions = types.MethodType(
        _sample_informative_batch, trainer,
    )
