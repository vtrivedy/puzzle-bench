"""Unit tests for DAPO dynamic sampling + reward-history aggregation."""
from __future__ import annotations

import unittest
from types import SimpleNamespace

import torch

from jigsawbench.rl.dynamic_sampling import (
    install_dynamic_sampling,
    summarize_reward_history,
)


class SummarizeRewardHistoryTests(unittest.TestCase):
    def test_mean_not_last_row(self):
        hist = [
            {'frac_reward_zero_std': 1.0, 'n_zero_std_groups': 2, 'n_skipped_groups': 2},
            {'frac_reward_zero_std': 0.0, 'n_zero_std_groups': 0, 'n_skipped_groups': 0},
            {'frac_reward_zero_std': 0.5},
        ]
        out = summarize_reward_history(hist)
        self.assertAlmostEqual(out['frac_reward_zero_std'], (1.0 + 0.0 + 0.5) / 3)
        self.assertEqual(out['n_zero_std_groups'], 2)
        self.assertEqual(out['n_skipped_groups'], 2)
        self.assertTrue(out['any_nonzero_group_std'])

    def test_empty(self):
        out = summarize_reward_history([])
        self.assertIsNone(out['frac_reward_zero_std'])
        self.assertFalse(out['any_nonzero_group_std'])


class InstallDynamicSamplingTests(unittest.TestCase):
    def _trainer(self, *, beta=0.0, loss_type='dapo', num_generations=4):
        class T:
            args = SimpleNamespace(beta=beta, loss_type=loss_type, num_generations=num_generations)
            _calls = 0
            _scripts = None
            _metrics = {'train': {}}

            def _generate_and_score_completions(self, inputs):
                self._calls += 1
                adv = self._scripts[self._calls - 1]
                return {'advantages': adv}

            def log(self, metrics):  # must NOT be used mid-generate
                raise AssertionError(f'trainer.log() must not be called during DS: {metrics}')

        return T()

    def test_requires_dapo_beta0(self):
        t = self._trainer(beta=0.04)
        with self.assertRaises(ValueError):
            install_dynamic_sampling(t)
        t2 = self._trainer(loss_type='grpo')
        with self.assertRaises(ValueError):
            install_dynamic_sampling(t2)

    def test_accepts_informative_batch(self):
        t = self._trainer()
        t._scripts = [torch.tensor([1.0, -1.0, 0.5, -0.5])]
        install_dynamic_sampling(t, max_resamples=2)
        out = t._generate_and_score_completions([{}] * 4)
        self.assertEqual(t._calls, 1)
        self.assertEqual(out['advantages'].tolist(), [1.0, -1.0, 0.5, -0.5])
        self.assertEqual(t._metrics['train']['n_zero_std_groups'], [0])
        self.assertEqual(t._metrics['train']['dynamic_sampling_resamples'], [0])

    def test_accepts_partial_zero_std_without_resample(self):
        """Mixed batch: one dead group, one live — accept, do not exhaust."""
        t = self._trainer(num_generations=2)
        # 2 groups × G=2: group0 all-zero, group1 informative
        mixed = torch.tensor([0.0, 0.0, 1.0, -1.0])
        t._scripts = [mixed]
        install_dynamic_sampling(t, max_resamples=2)
        out = t._generate_and_score_completions([{}] * 4)
        self.assertEqual(t._calls, 1)
        self.assertEqual(out['advantages'].tolist(), mixed.tolist())
        self.assertEqual(t._metrics['train']['n_zero_std_groups'], [1])
        self.assertEqual(t._metrics['train']['n_zero_adv_groups'], [1])

    def test_resamples_when_all_zero_then_accepts(self):
        t = self._trainer()
        zero = torch.zeros(4)
        good = torch.tensor([1.0, -1.0, 0.5, -0.5])
        t._scripts = [zero, good]
        install_dynamic_sampling(t, max_resamples=2)
        out = t._generate_and_score_completions([{}] * 4)
        self.assertEqual(t._calls, 2)
        self.assertEqual(out['advantages'].tolist(), good.tolist())
        # Only the accepted attempt is recorded (rejects no longer append).
        self.assertEqual(t._metrics['train']['dynamic_sampling_resamples'], [1])
        self.assertEqual(t._metrics['train']['n_zero_std_groups'], [0])

    def test_fails_closed_when_exhausted(self):
        t = self._trainer()
        t._scripts = [torch.zeros(4), torch.zeros(4), torch.zeros(4)]
        install_dynamic_sampling(t, max_resamples=2)
        with self.assertRaises(RuntimeError) as ctx:
            t._generate_and_score_completions([{}] * 4)
        self.assertIn('exhausted', str(ctx.exception))
        self.assertEqual(t._calls, 3)


if __name__ == '__main__':
    unittest.main()
