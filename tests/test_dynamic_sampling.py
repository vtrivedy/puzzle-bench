"""Unit tests for DAPO dynamic sampling + reward-history aggregation."""
from __future__ import annotations

import unittest
from collections import defaultdict, deque
from types import SimpleNamespace

import torch

from jigsawbench.rl.dynamic_sampling import (
    install_dynamic_sampling,
    summarize_reward_history,
    _snapshot_trl_buffers,
    _restore_trl_buffers,
)


class SummarizeRewardHistoryTests(unittest.TestCase):
    def test_mean_not_last_row(self):
        hist = [
            {'frac_reward_zero_std': 1.0, 'n_zero_std_groups': 2, 'n_skipped_groups': 2},
            {'frac_reward_zero_std': 0.0, 'n_zero_std_groups': 0, 'n_skipped_groups': 0},
            {'frac_reward_zero_std': 0.5, 'dynamic_sampling_fill_draws': 3},
        ]
        out = summarize_reward_history(hist)
        self.assertAlmostEqual(out['frac_reward_zero_std'], (1.0 + 0.0 + 0.5) / 3)
        self.assertEqual(out['n_zero_std_groups'], 2)
        self.assertEqual(out['n_skipped_groups'], 2)
        self.assertEqual(out['dynamic_sampling_fill_draws'], 3)
        self.assertTrue(out['any_nonzero_group_std'])

    def test_empty(self):
        out = summarize_reward_history([])
        self.assertIsNone(out['frac_reward_zero_std'])
        self.assertFalse(out['any_nonzero_group_std'])


class BufferRollbackTests(unittest.TestCase):
    def test_rejected_attempt_metrics_and_logs_roll_back(self):
        class T:
            model = SimpleNamespace(training=True)
            _metrics = {
                'train': {
                    'reward': [0.1],
                    'frac_reward_zero_std': [0.0],
                    'num_tokens': [100],
                }
            }
            _logs = {
                'prompt': deque([1], maxlen=8),
                'completion': deque([1], maxlen=8),
                'advantages': deque([0.5], maxlen=8),
                'rewards': defaultdict(lambda: deque(maxlen=8), {'r': deque([1.0], maxlen=8)}),
                'extra': defaultdict(lambda: deque(maxlen=8)),
                'images': deque(maxlen=8),
            }
            _pending_metrics = {}
            _pending_extra_logs = {}

        t = T()
        snap = _snapshot_trl_buffers(t)
        # Simulate TRL generate appending on a rejected attempt.
        t._metrics['train']['reward'].append(0.0)
        t._metrics['train']['frac_reward_zero_std'].append(1.0)
        t._metrics['train']['num_tokens'] = [250]  # TRL replaces this key
        t._metrics['train'].setdefault('completions/mean_length', []).append(12.0)
        t._logs['prompt'].extend(['p2', 'p3'])
        t._logs['rewards']['r'].extend([0.0, 0.0])
        t._pending_metrics['x'] = [1.0]
        _restore_trl_buffers(t, snap)
        self.assertEqual(t._metrics['train']['reward'], [0.1])
        self.assertEqual(t._metrics['train']['frac_reward_zero_std'], [0.0])
        self.assertEqual(t._metrics['train']['num_tokens'], [100])
        self.assertNotIn('completions/mean_length', t._metrics['train'])
        self.assertEqual(list(t._logs['prompt']), [1])
        self.assertEqual(list(t._logs['rewards']['r']), [1.0])
        self.assertEqual(t._pending_metrics, {})


class InstallDynamicSamplingTests(unittest.TestCase):
    def _trainer(self, *, beta=0.0, loss_type='dapo', num_generations=4, dataset_rows=None):
        rows = dataset_rows or [
            {'prompt': [{'role': 'user', 'content': f'p{i}'}], 'task_id': f't{i}', 'group_key': f'g{i}'}
            for i in range(8)
        ]

        class FakeDataset:
            def __init__(self, rows):
                self._rows = rows

            def __len__(self):
                return len(self._rows)

            def __getitem__(self, idx):
                return self._rows[idx]

        class T:
            args = SimpleNamespace(beta=beta, loss_type=loss_type, num_generations=num_generations)
            model = SimpleNamespace(training=True)
            accelerator = SimpleNamespace(num_processes=1)
            train_dataset = FakeDataset(rows)
            _calls = 0
            _scripts = None
            _metrics = {'train': {}}
            _logs = {
                'prompt': deque(maxlen=64),
                'completion': deque(maxlen=64),
                'advantages': deque(maxlen=64),
                'rewards': defaultdict(lambda: deque(maxlen=64)),
                'extra': defaultdict(lambda: deque(maxlen=64)),
                'images': deque(maxlen=64),
            }
            _pending_metrics = {}
            _pending_extra_logs = {}
            _seen_inputs = []

            def _generate_and_score_completions(self, inputs):
                self._calls += 1
                self._seen_inputs.append(inputs)
                # Pollute like TRL would on every generate.
                self._metrics['train'].setdefault('reward', []).append(-999.0)
                self._metrics['train'].setdefault('frac_reward_zero_std', []).append(1.0)
                self._logs['prompt'].append(f'attempt-{self._calls}')
                adv = self._scripts[self._calls - 1]
                return {
                    'advantages': adv,
                    'prompt_ids': torch.zeros(adv.shape[0], 2, dtype=torch.long),
                    'completion_mask': torch.ones(adv.shape[0], 3),
                }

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
        out = t._generate_and_score_completions([{'group_key': 'orig'}] * 4)
        self.assertEqual(t._calls, 1)
        self.assertEqual(out['advantages'].tolist(), [1.0, -1.0, 0.5, -0.5])
        self.assertEqual(t._metrics['train']['n_zero_std_groups'], [0])
        self.assertEqual(t._metrics['train']['dynamic_sampling_resamples'], [0])
        self.assertEqual(t._metrics['train']['dynamic_sampling_fill_draws'], [0])
        # Accepted attempt's TRL metrics remain (one append from fake generate).
        self.assertEqual(t._metrics['train']['reward'], [-999.0])
        self.assertEqual(list(t._logs['prompt']), ['attempt-1'])

    def test_accepts_partial_zero_std_by_filling_from_other_prompts(self):
        """Mixed 2-group batch: keep live group, fill dead slot from dataset."""
        t = self._trainer(num_generations=2)
        # Attempt 1: group0 dead, group1 live. Attempt 2: one live fill group.
        mixed = torch.tensor([0.0, 0.0, 1.0, -1.0])
        fill = torch.tensor([0.5, -0.5])
        t._scripts = [mixed, fill]
        install_dynamic_sampling(t, max_resamples=3)
        orig = [
            {'group_key': 'dead', 'prompt': [{'role': 'user', 'content': 'a'}]},
            {'group_key': 'dead', 'prompt': [{'role': 'user', 'content': 'a'}]},
            {'group_key': 'live', 'prompt': [{'role': 'user', 'content': 'b'}]},
            {'group_key': 'live', 'prompt': [{'role': 'user', 'content': 'b'}]},
        ]
        out = t._generate_and_score_completions(orig)
        self.assertEqual(t._calls, 2)
        self.assertEqual(out['advantages'].tolist(), [1.0, -1.0, 0.5, -0.5])
        self.assertEqual(t._metrics['train']['dynamic_sampling_resamples'], [1])
        self.assertEqual(t._metrics['train']['dynamic_sampling_fill_draws'], [1])
        self.assertEqual(t._metrics['train']['n_zero_std_groups'], [0])
        # Multi-chunk assembly scrubs TRL attempt metrics; only DS counters remain.
        self.assertNotIn('reward', t._metrics['train'])
        self.assertEqual(list(t._logs['prompt']), [])

    def test_all_zero_draws_other_prompts_and_scrubs_rejects(self):
        t = self._trainer(num_generations=2)
        zero = torch.zeros(2)
        good = torch.tensor([1.0, -1.0])
        t._scripts = [zero, zero, good]  # orig (1 group) + one reject fill + accept
        # orig inputs are 1 group of G=2
        install_dynamic_sampling(t, max_resamples=3)
        out = t._generate_and_score_completions(
            [{'group_key': 'orig', 'prompt': [{'role': 'user', 'content': 'o'}]}] * 2
        )
        self.assertEqual(t._calls, 3)
        self.assertEqual(out['advantages'].tolist(), [1.0, -1.0])
        self.assertEqual(t._metrics['train']['dynamic_sampling_resamples'], [2])
        self.assertGreaterEqual(t._metrics['train']['dynamic_sampling_fill_draws'][0], 1)
        # Rejects scrubbed; accepted attempt keeps its fake reward append only.
        self.assertEqual(t._metrics['train']['reward'], [-999.0])
        self.assertEqual(list(t._logs['prompt']), ['attempt-3'])
        # Fill inputs must not reuse the original group_key while alternatives exist.
        fill_batches = t._seen_inputs[1:]
        for batch in fill_batches:
            keys = {row['group_key'] for row in batch}
            self.assertNotIn('orig', keys)

    def test_fails_closed_when_exhausted(self):
        t = self._trainer(num_generations=2)
        t._scripts = [torch.zeros(2), torch.zeros(2), torch.zeros(2)]
        install_dynamic_sampling(t, max_resamples=2)
        with self.assertRaises(RuntimeError) as ctx:
            t._generate_and_score_completions([{'group_key': 'orig'}] * 2)
        self.assertIn('exhausted', str(ctx.exception))
        self.assertEqual(t._calls, 3)
        # All attempts rejected → metrics scrubbed; only exhaustion counters appended.
        self.assertNotIn('reward', t._metrics['train'])
        self.assertEqual(t._metrics['train']['n_skipped_groups'], [1])

    def test_eval_passthrough_no_resample(self):
        t = self._trainer(num_generations=2)
        t.model.training = False
        t._scripts = [torch.zeros(2)]
        install_dynamic_sampling(t, max_resamples=2)
        out = t._generate_and_score_completions([{'group_key': 'e'}] * 2)
        self.assertEqual(t._calls, 1)
        self.assertEqual(out['advantages'].tolist(), [0.0, 0.0])
        self.assertNotIn('dynamic_sampling_resamples', t._metrics['train'])


if __name__ == '__main__':
    unittest.main()
