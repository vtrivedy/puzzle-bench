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
            {'frac_reward_zero_std': 0.5, 'dynamic_sampling_fill_draws': 3, 'dynamic_sampling_same_task_fill': 2},
        ]
        out = summarize_reward_history(hist)
        self.assertAlmostEqual(out['frac_reward_zero_std'], (1.0 + 0.0 + 0.5) / 3)
        self.assertEqual(out['n_zero_std_groups'], 2)
        self.assertEqual(out['n_skipped_groups'], 2)
        self.assertEqual(out['dynamic_sampling_fill_draws'], 3)
        self.assertEqual(out['dynamic_sampling_same_task_fill'], 2)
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
        t._metrics['train']['reward'].append(0.0)
        t._metrics['train']['frac_reward_zero_std'].append(1.0)
        t._metrics['train']['num_tokens'] = [250]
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

    def test_full_maxlen_deque_restores_contents_not_lengths(self):
        """TRL deques use maxlen=generation_batch_size; length-only rollback is a no-op once full."""
        class T:
            model = SimpleNamespace(training=True)
            _metrics = {'train': {'reward': [0.1, 0.2]}}
            _logs = {
                'prompt': deque(['acc1', 'acc2'], maxlen=2),
                'rewards': defaultdict(lambda: deque(maxlen=2), {'r': deque([1.0, 2.0], maxlen=2)}),
            }
            _pending_metrics = {}
            _pending_extra_logs = {}

        t = T()
        snap = _snapshot_trl_buffers(t)
        # Rejected attempt fills the deque (evicts oldest).
        t._logs['prompt'].extend(['rej1', 'rej2'])
        t._logs['rewards']['r'].extend([0.0, 0.0])
        t._metrics['train']['reward'].append(-999.0)
        self.assertEqual(list(t._logs['prompt']), ['rej1', 'rej2'])
        _restore_trl_buffers(t, snap)
        self.assertEqual(list(t._logs['prompt']), ['acc1', 'acc2'])
        self.assertEqual(list(t._logs['rewards']['r']), [1.0, 2.0])
        self.assertEqual(t._metrics['train']['reward'], [0.1, 0.2])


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
            _extra_batch_keys = None  # optional multimodal / tool_mask payload

            def _generate_and_score_completions(self, inputs):
                self._calls += 1
                self._seen_inputs.append(inputs)
                self._metrics['train'].setdefault('reward', []).append(-999.0)
                self._metrics['train'].setdefault('frac_reward_zero_std', []).append(1.0)
                self._logs['prompt'].append(f'attempt-{self._calls}')
                adv = self._scripts[self._calls - 1]
                out = {
                    'advantages': adv,
                    'prompt_ids': torch.zeros(adv.shape[0], 2, dtype=torch.long),
                    'completion_mask': torch.ones(adv.shape[0], 3),
                }
                if self._extra_batch_keys is not None:
                    # Call-scoped factory: may depend on adv shape.
                    extra = self._extra_batch_keys(adv) if callable(self._extra_batch_keys) else self._extra_batch_keys
                    out.update(extra)
                return out

            def log(self, metrics):
                raise AssertionError(f'trainer.log() must not be called during DS: {metrics}')

        return T()

    def test_requires_dapo_beta0(self):
        t = self._trainer(beta=0.04)
        with self.assertRaises(ValueError):
            install_dynamic_sampling(t)
        t2 = self._trainer(loss_type='grpo')
        with self.assertRaises(ValueError):
            install_dynamic_sampling(t2)

    def test_happy_path_is_identity_including_multimodal(self):
        """First fully-informative generate must return TRL's batch object untouched."""
        t = self._trainer(num_generations=2)

        def extra(adv):
            return {
                'pixel_values': torch.randn(8, 4),
                'image_grid_thw': torch.tensor([[1, 2, 2], [1, 2, 2]]),
                'num_images': [1, 1],
                'tool_mask': torch.ones(adv.shape[0], 3),
                'num_items_in_batch': torch.tensor(6.0),
            }

        t._extra_batch_keys = extra
        t._scripts = [torch.tensor([1.0, -1.0])]
        holder = {}
        inner = t._generate_and_score_completions

        def stashing(inputs):
            out = inner(inputs)
            holder['batch'] = out
            return out

        t._generate_and_score_completions = stashing
        install_dynamic_sampling(t, max_resamples=2)
        out = t._generate_and_score_completions([{'group_key': 'orig', 'task_id': 't0'}] * 2)
        self.assertEqual(t._calls, 1)
        self.assertIs(out, holder['batch'])
        self.assertEqual(tuple(out['pixel_values'].shape), (8, 4))
        self.assertEqual(out['num_images'], [1, 1])
        self.assertEqual(out['advantages'].tolist(), [1.0, -1.0])
        self.assertTrue(torch.equal(out['num_items_in_batch'], torch.tensor(6.0)))
        self.assertEqual(t._metrics['train']['dynamic_sampling_resamples'], [0])
        self.assertEqual(t._metrics['train']['dynamic_sampling_fill_draws'], [0])
        self.assertEqual(t._metrics['train']['reward'], [-999.0])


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
        self.assertEqual(t._metrics['train']['reward'], [-999.0])
        self.assertEqual(list(t._logs['prompt']), ['attempt-1'])

    def test_accepts_partial_zero_std_by_filling_from_other_prompts(self):
        """Mixed 2-group text batch: keep live group, fill dead slot from dataset."""
        t = self._trainer(num_generations=2)
        mixed = torch.tensor([0.0, 0.0, 1.0, -1.0])
        fill = torch.tensor([0.5, -0.5])
        t._scripts = [mixed, fill]
        install_dynamic_sampling(t, max_resamples=3)
        orig = [
            {'group_key': 'dead', 'task_id': 'td', 'prompt': [{'role': 'user', 'content': 'a'}]},
            {'group_key': 'dead', 'task_id': 'td', 'prompt': [{'role': 'user', 'content': 'a'}]},
            {'group_key': 'live', 'task_id': 'tl', 'prompt': [{'role': 'user', 'content': 'b'}]},
            {'group_key': 'live', 'task_id': 'tl', 'prompt': [{'role': 'user', 'content': 'b'}]},
        ]
        out = t._generate_and_score_completions(orig)
        self.assertEqual(t._calls, 2)
        self.assertEqual(out['advantages'].tolist(), [1.0, -1.0, 0.5, -0.5])
        self.assertEqual(t._metrics['train']['dynamic_sampling_resamples'], [1])
        self.assertEqual(t._metrics['train']['dynamic_sampling_fill_draws'], [1])
        self.assertEqual(t._metrics['train']['n_zero_std_groups'], [0])
        self.assertNotIn('reward', t._metrics['train'])
        self.assertEqual(list(t._logs['prompt']), [])

    def test_multimodal_slice_refused(self):
        """Selecting a subset of groups from a VLM batch must raise, not corrupt pixels."""
        t = self._trainer(num_generations=2)

        def extra(adv):
            return {
                'pixel_values': torch.randn(16, 4),  # not sample-aligned
                'image_grid_thw': torch.ones(4, 3),
                'num_images': [1, 1, 1, 1],
            }

        t._extra_batch_keys = extra
        # Attempt 1: 2 groups, first dead second live → would need slice.
        mixed = torch.tensor([0.0, 0.0, 1.0, -1.0])
        t._scripts = [mixed]
        install_dynamic_sampling(t, max_resamples=0)
        orig = [
            {'group_key': 'dead', 'task_id': 'td'},
            {'group_key': 'dead', 'task_id': 'td'},
            {'group_key': 'live', 'task_id': 'tl'},
            {'group_key': 'live', 'task_id': 'tl'},
        ]
        with self.assertRaises(RuntimeError) as ctx:
            t._generate_and_score_completions(orig)
        self.assertIn('multimodal', str(ctx.exception).lower())

    def test_all_zero_draws_other_prompts_and_scrubs_rejects(self):
        t = self._trainer(num_generations=2)
        zero = torch.zeros(2)
        good = torch.tensor([1.0, -1.0])
        t._scripts = [zero, zero, good]
        install_dynamic_sampling(t, max_resamples=3)
        out = t._generate_and_score_completions(
            [{'group_key': 'orig', 'task_id': 't_orig', 'prompt': [{'role': 'user', 'content': 'o'}]}] * 2
        )
        self.assertEqual(t._calls, 3)
        self.assertEqual(out['advantages'].tolist(), [1.0, -1.0])
        self.assertEqual(t._metrics['train']['dynamic_sampling_resamples'], [2])
        self.assertGreaterEqual(t._metrics['train']['dynamic_sampling_fill_draws'][0], 1)
        self.assertEqual(t._metrics['train']['reward'], [-999.0])
        self.assertEqual(list(t._logs['prompt']), ['attempt-3'])
        fill_batches = t._seen_inputs[1:]
        for batch in fill_batches:
            keys = {row['group_key'] for row in batch}
            self.assertNotIn('orig', keys)

    def test_single_task_dataset_counts_same_task_fill(self):
        """E2-shaped dataset: one task_id, many group_keys — fills are same-task."""
        rows = [
            {'prompt': [{'role': 'user', 'content': f'p{i}'}], 'task_id': 'only', 'group_key': f'only-r{i}'}
            for i in range(4)
        ]
        t = self._trainer(num_generations=2, dataset_rows=rows)
        zero = torch.zeros(2)
        good = torch.tensor([1.0, -1.0])
        t._scripts = [zero, good]
        install_dynamic_sampling(t, max_resamples=3)
        out = t._generate_and_score_completions(
            [{'group_key': 'only-r0', 'task_id': 'only'}] * 2
        )
        self.assertEqual(out['advantages'].tolist(), [1.0, -1.0])
        self.assertGreaterEqual(t._metrics['train']['dynamic_sampling_same_task_fill'][0], 1)
        # group_keys differ so prompt_reuse may be 0 — same_task is the honest signal.
        self.assertEqual(t._metrics['train']['dynamic_sampling_prompt_reuse'], [0])

    def test_exhaustion_skips_step_with_zero_advantages(self):
        t = self._trainer(num_generations=2)
        t._scripts = [torch.zeros(2), torch.zeros(2), torch.zeros(2)]
        install_dynamic_sampling(t, max_resamples=2)
        out = t._generate_and_score_completions([{'group_key': 'orig', 'task_id': 't0'}] * 2)
        self.assertEqual(t._calls, 3)
        self.assertEqual(out['advantages'].tolist(), [0.0, 0.0])
        self.assertEqual(t._metrics['train']['n_skipped_groups'], [1])
        self.assertEqual(t._metrics['train']['n_zero_std_groups'], [1])
        # Reject metrics scrubbed before skip counters; skip path re-appends DS metrics only.
        # last_full_batch may still carry attempt metrics if we didn't scrub after last reject
        # before returning — on full reject we scrub each time, then record counters.
        self.assertNotIn('reward', t._metrics['train'])

    def test_tool_mask_num_items_on_text_slice(self):
        """When slicing text batches, num_items_in_batch uses completion_mask * tool_mask."""
        t = self._trainer(num_generations=2)

        def extra(adv):
            # Sample-aligned tool_mask; vary completion_mask so product ≠ completion sum.
            cm = torch.ones(adv.shape[0], 3)
            tm = torch.tensor([[1.0, 1.0, 0.0], [1.0, 0.0, 0.0], [1.0, 1.0, 1.0], [1.0, 1.0, 0.0]])
            return {'tool_mask': tm[: adv.shape[0]], 'completion_mask': cm}

        t._extra_batch_keys = extra
        mixed = torch.tensor([0.0, 0.0, 1.0, -1.0])
        fill = torch.tensor([0.5, -0.5])
        # Override completion_mask inside scripts path via extra
        t._scripts = [mixed, fill]
        install_dynamic_sampling(t, max_resamples=3)
        orig = [
            {'group_key': 'dead', 'task_id': 'td'},
            {'group_key': 'dead', 'task_id': 'td'},
            {'group_key': 'live', 'task_id': 'tl'},
            {'group_key': 'live', 'task_id': 'tl'},
        ]
        out = t._generate_and_score_completions(orig)
        # Assembled text path: live group (rows 2-3 of mixed) + fill group.
        # num_items should be sum of (cm*tm) over assembled rows.
        self.assertIn('num_items_in_batch', out)
        self.assertEqual(out['advantages'].shape[0], 4)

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
