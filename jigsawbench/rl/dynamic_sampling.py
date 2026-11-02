"""DAPO-style dynamic sampling: refuse zero-variance GRPO groups.

TRL 1.17 logs ``frac_reward_zero_std`` but still trains on all-zero-advantage
groups. Native DAPO dynamic sampling is not upstream (PR #3758 closed). This
module resamples the whole rollout batch until every GRPO group has nonzero
reward std, or fails closed after ``max_resamples``.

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


def install_dynamic_sampling(trainer, *, max_resamples: int = 3) -> None:
    """Resample whole batches that contain any zero-std GRPO group.

    Requires ``loss_type='dapo'`` and ``beta==0`` (pure DAPO, no KL reference).
    Detection uses returned ``advantages``: within a group of size G, all-zero
    advantages iff reward std was zero (TRL zeros those groups).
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

    generate = trainer._generate_and_score_completions
    log_attempt = trainer.log
    num_generations = int(trainer.args.num_generations)

    def _sample_informative_batch(self, inputs):
        last_n_zero = 0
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
            # Group has signal iff not all advantages are ~0.
            keep = ~torch.isclose(adv, torch.zeros_like(adv)).all(dim=1)
            last_n_zero = int((~keep).sum().item())
            if bool(keep.all().item()):
                log_attempt({
                    'n_zero_std_groups': 0,
                    'n_skipped_groups': 0,
                    'dynamic_sampling_resamples': attempt,
                })
                return batch
            if attempt == max_resamples:
                break
            log_attempt({
                'n_zero_std_groups': last_n_zero,
                'n_skipped_groups': int(keep.numel()),  # whole batch discarded
                'dynamic_sampling_resamples': attempt + 1,
            })
        raise RuntimeError(
            f'dynamic sampling exhausted after {max_resamples} resamples; '
            f'last batch had {last_n_zero} zero-std groups'
        )

    trainer._generate_and_score_completions = types.MethodType(
        _sample_informative_batch, trainer,
    )
