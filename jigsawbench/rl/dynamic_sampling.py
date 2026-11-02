"""DAPO-style dynamic sampling: refuse all-zero-variance GRPO batches.

TRL 1.17 logs ``frac_reward_zero_std`` but still trains on all-zero-advantage
groups. Native DAPO dynamic sampling is not upstream (PR #3758 closed).

Policy (fail-closed, single-process):
- If **every** GRPO group in the batch has ~0 advantages (zero reward std),
  resample the whole batch up to ``max_resamples``, then raise.
- If **some** groups have signal, accept the batch. TRL already zeros
  advantages for zero-std groups; we record ``n_zero_std_groups`` /
  ``n_skipped_groups`` into ``trainer._metrics`` (do **not** call
  ``trainer.log()`` mid-generate — that averages and clears TRL metrics).

Also fixes report aggregation: a last-row ``frac_reward_zero_std`` can hide
earlier informative steps — summarize as the mean across logged steps.
"""
from __future__ import annotations

from typing import Any


def summarize_reward_history(log_history: list[dict] | None) -> dict[str, Any]:
    """Aggregate per-step reward-std diagnostics for the smoke report."""
    fracs: list[float] = []
    n_zero = 0
    n_skipped = 0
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
    mean_frac = (sum(fracs) / len(fracs)) if fracs else None
    return {
        'frac_reward_zero_std': mean_frac,
        'frac_reward_zero_std_steps': fracs,
        'n_zero_std_groups': n_zero,
        'n_skipped_groups': n_skipped,
        'any_nonzero_group_std': any(f < 1.0 for f in fracs),
    }


def _append_metric(trainer, key: str, value: float | int) -> None:
    """Record into TRL's pending metric buffers without calling ``log()``."""
    metrics = getattr(trainer, '_metrics', None)
    if not isinstance(metrics, dict):
        return
    mode = 'train'
    if hasattr(trainer, 'args') and getattr(trainer.args, 'do_eval', False):
        # GRPO uses train/eval keys; prefer whichever buffer exists and is active.
        pass
    bucket = metrics.get(mode)
    if bucket is None:
        # TRL 1.17: _metrics is dict[str, dict[str, list]]
        metrics[mode] = {}
        bucket = metrics[mode]
    bucket.setdefault(key, []).append(value)


def install_dynamic_sampling(trainer, *, max_resamples: int = 3) -> None:
    """Resample only when the entire batch has zero reward std.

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

    def _sample_informative_batch(self, inputs):
        last_n_zero = 0
        n_groups = None
        for attempt in range(max_resamples + 1):
            batch = generate(inputs)
            advantages = batch.get('advantages')
            if advantages is None:
                raise RuntimeError('TRL batch missing advantages; cannot gate dynamic sampling')
            if advantages.numel() % num_generations != 0:
                raise RuntimeError(
                    f'advantages length {advantages.numel()} not divisible by '
                    f'num_generations={num_generations}'
                )
            adv = advantages.view(-1, num_generations)
            n_groups = int(adv.size(0))
            # Group has signal iff not all advantages are ~0.
            keep = ~torch.isclose(adv, torch.zeros_like(adv)).all(dim=1)
            last_n_zero = int((~keep).sum().item())
            n_keep = int(keep.sum().item())

            if n_keep > 0:
                # Partial or full signal: accept. Zero-std groups already have
                # zero advantages under TRL. Record once for the accepted attempt
                # only (mid-reject appends would be averaged by TRL.log).
                _append_metric(self, 'n_zero_std_groups', last_n_zero)
                _append_metric(self, 'n_zero_adv_groups', last_n_zero)
                _append_metric(self, 'dynamic_sampling_resamples', attempt)
                return batch

            # Entire batch uninformative — do not append yet; retry or fail.
            if attempt == max_resamples:
                break
            # else: resample same prompts (smoke-scale; full DAPO would draw new)

        _append_metric(self, 'n_zero_std_groups', last_n_zero)
        _append_metric(self, 'n_skipped_groups', n_groups or 0)
        _append_metric(self, 'dynamic_sampling_resamples', max_resamples)
        raise RuntimeError(
            f'dynamic sampling exhausted after {max_resamples} resamples; '
            f'last batch had {last_n_zero}/{n_groups} zero-std groups (none informative)'
        )

    trainer._generate_and_score_completions = types.MethodType(
        _sample_informative_batch, trainer,
    )
