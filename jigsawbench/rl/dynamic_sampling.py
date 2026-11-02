"""DAPO-style dynamic sampling: fill batches with informative GRPO groups.

TRL 1.17 logs ``frac_reward_zero_std`` but still trains on all-zero-advantage
groups. Native DAPO dynamic sampling is not upstream (PR #3758 closed).

Policy (fail-closed, single-process, train only):
- Keep groups whose advantages are not ~0 (non-zero reward std under TRL).
- Replace dead groups by drawing **other** prompts from ``train_dataset``
  (bounded by ``max_resamples`` generate calls after the first).
- Rejected generate attempts roll back TRL ``_metrics`` / ``_logs`` so they
  never pollute the step row that ``log()`` averages.
- If the batch cannot be filled with informative groups within the bound,
  raise (no silent train on an empty-signal batch).

Also fixes report aggregation: a last-row ``frac_reward_zero_std`` can hide
earlier informative steps — summarize as the mean across logged steps.
"""
from __future__ import annotations

import copy
from collections import defaultdict, deque
from typing import Any


def summarize_reward_history(log_history: list[dict] | None) -> dict[str, Any]:
    """Aggregate per-step reward-std diagnostics for the smoke report."""
    fracs: list[float] = []
    n_zero = 0
    n_skipped = 0
    n_fill = 0
    n_reuse = 0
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
    mean_frac = (sum(fracs) / len(fracs)) if fracs else None
    return {
        'frac_reward_zero_std': mean_frac,
        'frac_reward_zero_std_steps': fracs,
        'n_zero_std_groups': n_zero,
        'n_skipped_groups': n_skipped,
        'dynamic_sampling_fill_draws': n_fill,
        'dynamic_sampling_prompt_reuse': n_reuse,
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
    """Capture lengths (and ``num_tokens`` value) so a rejected attempt can roll back."""
    mode = _train_mode(trainer)
    metrics = getattr(trainer, '_metrics', {}).get(mode, {})
    metric_lens = {k: len(v) for k, v in metrics.items()}
    num_tokens = list(metrics['num_tokens']) if 'num_tokens' in metrics else None

    logs = getattr(trainer, '_logs', {}) or {}
    log_lens: dict[str, Any] = {}
    for k, v in logs.items():
        if isinstance(v, defaultdict):
            log_lens[k] = {kk: len(vv) for kk, vv in v.items()}
        else:
            log_lens[k] = len(v)

    pending_metrics = copy.deepcopy(getattr(trainer, '_pending_metrics', {}))
    pending_extra = copy.deepcopy(getattr(trainer, '_pending_extra_logs', {}))
    return {
        'mode': mode,
        'metric_lens': metric_lens,
        'num_tokens': num_tokens,
        'log_lens': log_lens,
        'pending_metrics': pending_metrics,
        'pending_extra': pending_extra,
    }


def _trim_sequence(seq, target_len: int) -> None:
    """Trim list/deque down to ``target_len`` by dropping newest entries."""
    if target_len < 0:
        return
    while len(seq) > target_len:
        if isinstance(seq, deque):
            seq.pop()
        else:
            seq.pop()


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
    for k, lens in snap['log_lens'].items():
        if k not in logs:
            continue
        v = logs[k]
        if isinstance(lens, dict):
            for kk, n in lens.items():
                if kk in v:
                    _trim_sequence(v[kk], n)
            # Drop sub-keys that appeared only during the attempt.
            if isinstance(v, defaultdict) or isinstance(v, dict):
                for kk in list(v.keys()):
                    if kk not in lens:
                        del v[kk]
        else:
            _trim_sequence(v, lens)
    # Drop top-level log keys that appeared only during the attempt.
    for k in list(logs.keys()):
        if k not in snap['log_lens']:
            # Keep structural keys TRL always has; clear their contents only.
            if isinstance(logs[k], defaultdict):
                logs[k].clear()
            elif isinstance(logs[k], deque):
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
    # Fall back to a stable-ish fingerprint of the prompt text.
    prompt = row.get('prompt')
    return repr(prompt)[:240]


def _row_from_dataset(dataset, index: int) -> dict:
    row = dataset[int(index)]
    # HF Dataset returns dict-like; materialize plain dict + deep-copy prompt.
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


def _slice_output_groups(batch: dict, keep_indices, num_generations: int) -> dict:
    """Select GRPO groups from a generate() output dict."""
    import torch

    if not keep_indices:
        raise ValueError('keep_indices must be non-empty')
    idx = torch.as_tensor(keep_indices, device=batch['advantages'].device, dtype=torch.long)
    out: dict[str, Any] = {}
    for key, value in batch.items():
        if key == 'num_items_in_batch':
            continue
        if isinstance(value, torch.Tensor) and value.dim() >= 1 and value.size(0) % num_generations == 0:
            n_groups = value.size(0) // num_generations
            rest = value.shape[1:]
            reshaped = value.view(n_groups, num_generations, *rest)
            selected = reshaped.index_select(0, idx.to(reshaped.device))
            out[key] = selected.reshape(-1, *rest)
        else:
            out[key] = value
    # Recompute token count for the sliced batch when present.
    if 'completion_mask' in out and isinstance(out['completion_mask'], torch.Tensor):
        out['num_items_in_batch'] = out['completion_mask'].sum()
    elif 'num_items_in_batch' in batch:
        out['num_items_in_batch'] = batch['num_items_in_batch']
    return out


def _concat_output_groups(parts: list[dict], num_generations: int) -> dict:
    import torch

    if len(parts) == 1:
        return parts[0]
    keys = parts[0].keys()
    out: dict[str, Any] = {}
    for key in keys:
        vals = [p[key] for p in parts]
        if key == 'num_items_in_batch':
            if all(isinstance(v, torch.Tensor) for v in vals):
                out[key] = sum(vals)
            elif all(isinstance(v, (int, float)) for v in vals):
                out[key] = type(vals[0])(sum(vals))
            else:
                out[key] = vals[0]
            continue
        if all(isinstance(v, torch.Tensor) for v in vals):
            out[key] = torch.cat(vals, dim=0)
        else:
            out[key] = vals[0]
    return out


def _dataset_len(dataset) -> int:
    try:
        return len(dataset)
    except TypeError as exc:
        raise RuntimeError('dynamic sampling requires a sized train_dataset') from exc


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
    # Cursor into train_dataset for fill draws (persists across steps).
    trainer._dapo_fill_cursor = 0
    trainer._dapo_max_resamples = int(max_resamples)

    def _draw_rows(self, n_groups: int, exclude: set[str]) -> tuple[list[dict], int]:
        """Draw ``n_groups`` dataset rows, preferring unseen ``group_key``s.

        Returns (rows, n_reused) where n_reused counts rows whose key was in
        ``exclude`` or previously drawn in this call because the pool was small.
        """
        dataset = getattr(self, 'train_dataset', None)
        if dataset is None:
            raise RuntimeError('dynamic sampling fill requires trainer.train_dataset')
        n = _dataset_len(dataset)
        if n <= 0:
            raise RuntimeError('train_dataset is empty; cannot fill dynamic sampling')

        rows: list[dict] = []
        n_reused = 0
        seen_this_draw: set[str] = set()
        # Two passes: first prefer keys not in exclude; then allow reuse.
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
                if not allow_reuse and key in exclude:
                    continue
                if allow_reuse and key in exclude:
                    n_reused += 1
                seen_this_draw.add(key)
                rows.append(row)
            if len(rows) >= n_groups:
                break
        if len(rows) < n_groups:
            raise RuntimeError(
                f'dynamic sampling could only draw {len(rows)}/{n_groups} fill prompts '
                f'from train_dataset (len={n})'
            )
        return rows, n_reused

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

        kept_parts: list[dict] = []
        tried_keys: set[str] = set()
        for i in range(0, len(input_list), num_generations):
            tried_keys.add(_group_key_of(input_list[i]))

        total_fill_draws = 0
        total_reuse = 0
        generate_calls = 0
        max_calls = max_resamples + 1
        # First generate uses the trainer's original inputs; later calls draw fills.
        next_inputs: list[dict] | None = input_list

        while len(kept_parts) < target_groups and generate_calls < max_calls:
            need = target_groups - len(kept_parts)
            if next_inputs is None:
                rows, n_reused = _draw_rows(self, need, tried_keys)
                total_reuse += n_reused
                total_fill_draws += len(rows)
                for row in rows:
                    tried_keys.add(_group_key_of(row))
                # Build a generate batch with exactly ``need`` groups.
                next_inputs = []
                for row in rows:
                    next_inputs.extend(_expand_group(row, num_generations))

            snap = _snapshot_trl_buffers(self)
            batch = generate(next_inputs)
            generate_calls += 1
            next_inputs = None  # subsequent iters must draw

            advantages = batch.get('advantages')
            if advantages is None:
                _restore_trl_buffers(self, snap)
                raise RuntimeError('TRL batch missing advantages; cannot gate dynamic sampling')
            keep = _group_keep_mask(advantages, num_generations)
            n_keep = int(keep.sum().item())

            if n_keep == 0:
                # Fully rejected attempt — scrub TRL generate metrics/logs.
                _restore_trl_buffers(self, snap)
                continue

            keep_idx = torch.nonzero(keep, as_tuple=False).view(-1).tolist()
            # Only take what we still need.
            take = keep_idx[:need]
            kept_parts.append(_slice_output_groups(batch, take, num_generations))

            if len(kept_parts) < target_groups:
                # Partial contribution: do not leave this attempt's metrics in
                # the step average; scrub and continue filling.
                _restore_trl_buffers(self, snap)
                continue

            # Batch full. If this generate produced exactly the remaining groups
            # and we had no prior parts, metrics already describe the trained
            # batch — keep them. If we assembled across attempts, scrub this
            # attempt too and rely on DS counters (multi-fill); for the common
            # 1-group / single-accept path, kept_parts has one element from this
            # attempt alone and metrics stay.
            if len(kept_parts) == 1 and generate_calls == 1 and n_keep >= target_groups:
                # Happy path: original batch fully informative.
                pass
            elif len(kept_parts) == 1:
                # Single accept after rejects: metrics from this attempt only — keep.
                pass
            else:
                # Multi-chunk assembly: metrics from the last chunk alone would
                # misrepresent the step. Scrub and record DS summary only.
                _restore_trl_buffers(self, snap)

            assembled = _concat_output_groups(kept_parts, num_generations)
            # DS counters once per wrapper call (not per attempt) so log() mean
            # equals the true step value.
            n_dead_in_final = 0  # filled batch is all-informative by construction
            _append_metric(self, 'n_zero_std_groups', n_dead_in_final)
            _append_metric(self, 'n_zero_adv_groups', n_dead_in_final)
            _append_metric(self, 'dynamic_sampling_resamples', generate_calls - 1)
            _append_metric(self, 'dynamic_sampling_fill_draws', total_fill_draws)
            _append_metric(self, 'dynamic_sampling_prompt_reuse', total_reuse)
            return assembled

        # Exhausted.
        _append_metric(self, 'n_zero_std_groups', target_groups - len(kept_parts))
        _append_metric(self, 'n_skipped_groups', target_groups)  # could not form a train batch
        _append_metric(self, 'dynamic_sampling_resamples', generate_calls - 1 if generate_calls else 0)
        _append_metric(self, 'dynamic_sampling_fill_draws', total_fill_draws)
        _append_metric(self, 'dynamic_sampling_prompt_reuse', total_reuse)
        raise RuntimeError(
            f'dynamic sampling exhausted after {generate_calls} generate call(s) '
            f'(max_resamples={max_resamples}); filled {len(kept_parts)}/{target_groups} '
            f'informative groups (fill_draws={total_fill_draws}, prompt_reuse={total_reuse})'
        )

    trainer._generate_and_score_completions = types.MethodType(
        _sample_informative_batch, trainer,
    )
