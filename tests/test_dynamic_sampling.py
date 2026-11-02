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
        logs = []

        class T:
            args = SimpleNamespace(beta=beta, loss_type=loss_type, num_generations=num_generations)
            _calls = 0
            _scripts = None  # set per test

            def _generate_and_score_completions(self, inputs):
                self._calls += 1
                adv = self._scripts[self._calls - 1]
                return {'advantages': adv}

            def log(self, metrics):
                logs.append(dict(metrics))

        t = T()
        t.logs = logs
        return t

    def test_requires_dapo_beta0(self):
        t = self._trainer(beta=0.04)
        with self.assertRaises(ValueError):
            install_dynamic_sampling(t)
        t2 = self._trainer(loss_type='grpo')
        with self.assertRaises(ValueError):
            install_dynamic_sampling(t2)

    def test_accepts_informative_batch(self):
        t = self._trainer()
        # One group of 4 with nonzero advantages
        t._scripts = [torch.tensor([1.0, -1.0, 0.5, -0.5])]
        install_dynamic_sampling(t, max_resamples=2)
        out = t._generate_and_score_completions([{}] * 4)
        self.assertEqual(t._calls, 1)
        self.assertEqual(out['advantages'].tolist(), [1.0, -1.0, 0.5, -0.5])
        self.assertEqual(t.logs[-1]['n_zero_std_groups'], 0)

    def test_resamples_then_accepts(self):
        t = self._trainer()
        zero = torch.zeros(4)
        good = torch.tensor([1.0, -1.0, 0.5, -0.5])
        t._scripts = [zero, good]
        install_dynamic_sampling(t, max_resamples=2)
        out = t._generate_and_score_completions([{}] * 4)
        self.assertEqual(t._calls, 2)
        self.assertEqual(out['advantages'].tolist(), good.tolist())
        self.assertTrue(any(x.get('n_skipped_groups') == 1 for x in t.logs))

    def test_fails_closed_when_exhausted(self):
        t = self._trainer()
        t._scripts = [torch.zeros(4), torch.zeros(4), torch.zeros(4)]
        install_dynamic_sampling(t, max_resamples=2)
        with self.assertRaises(RuntimeError) as ctx:
            t._generate_and_score_completions([{}] * 4)
        self.assertIn('exhausted', str(ctx.exception))
        self.assertEqual(t._calls, 3)  # initial + 2 resamples


if __name__ == '__main__':
    unittest.main()
