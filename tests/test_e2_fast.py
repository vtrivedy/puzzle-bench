"""E2-fast gate guards: grader parity, runtime split seal, async tools, loss-mask audit."""
from __future__ import annotations

import asyncio
import inspect
import json
import unittest
from pathlib import Path

from jigsawbench.rl.env import oracle_placements
from jigsawbench.rl.grpo_audit import AuditedPuzzleEnv, mask_audit, standalone_grade
from jigsawbench.rl.trl_env import (
    EVAL_TASK_IDS, TASKS_ROOT, TRAIN_TASK_IDS, PuzzleToolTRLEnv,
)

ROOT = Path(__file__).resolve().parents[1]
TASK = 'match-greenhouse-contour'


def _close(env):
    if env._env is not None:
        env._env.close()


class GraderParityTests(unittest.TestCase):
    def _episode(self, placements):
        env = AuditedPuzzleEnv()
        env.reset(task_id=TASK, prompt=[{'role': 'user', 'content': 'x'}])
        if placements:
            asyncio.run(env.edit_board(placements_json=json.dumps(placements)))
        asyncio.run(env.submit())
        reward = env.get_reward()
        return env, reward

    def test_partial_board_matches_fresh_process_grader(self):
        oracle = oracle_placements(TASKS_ROOT / TASK)
        wrong = dict(oracle[2], row=oracle[3]['row'], col=oracle[3]['col'])  # misplaced piece
        env, reward = self._episode(oracle[:2] + [wrong])
        try:
            rec = env._audit
            self.assertNotIn('standalone_error', rec)
            self.assertAlmostEqual(env.oriented_accuracy, 2 / 6, places=9)
            self.assertFalse(env.exact_completion)
            self.assertLessEqual(rec['parity_abs_diff'], 1e-6)
            self.assertLessEqual(rec['parity_reward_abs_diff'], 1e-6)
            self.assertTrue(rec['parity_exact_match'])
            self.assertAlmostEqual(reward, env.oriented_accuracy, places=9)  # no prefill
        finally:
            _close(env)

    def test_oracle_board_is_exact_in_both_graders(self):
        env, reward = self._episode(oracle_placements(TASKS_ROOT / TASK))
        try:
            sg = standalone_grade(TASK, env._env.answer_path())
            self.assertEqual(reward, 1.0)
            self.assertTrue(env.exact_completion)
            self.assertEqual(float(sg['oriented_accuracy']), 1.0)
            self.assertEqual(float(sg['exact']), 1.0)
        finally:
            _close(env)


class SplitSealTests(unittest.TestCase):
    def test_tasks_json_matches_env_split(self):
        cfg = json.loads((ROOT / 'scripts/e2_fast/tasks.json').read_text())
        self.assertEqual(cfg['model'], 'Qwen/Qwen3.5-4B')
        self.assertTrue(set(cfg['train_tasks']).isdisjoint(cfg['eval_tasks']))
        self.assertLessEqual(set(cfg['train_tasks']), set(TRAIN_TASK_IDS))
        self.assertEqual(set(cfg['eval_tasks']), set(EVAL_TASK_IDS))


class AsyncToolTests(unittest.TestCase):
    def test_tools_are_coroutines_with_docstrings(self):
        for name in ('status', 'view', 'edit_board', 'submit'):
            fn = getattr(PuzzleToolTRLEnv, name)
            self.assertTrue(inspect.iscoroutinefunction(fn), name)
            self.assertIn('Returns:', fn.__doc__ or '', name)

    def test_concurrent_calls_in_one_turn_run_in_order(self):
        """TRL gathers a turn's tool calls; status must see the edit issued before it."""
        env = PuzzleToolTRLEnv()
        env.reset(task_id=TASK, prompt=[{'role': 'user', 'content': 'x'}])
        piece = oracle_placements(TASKS_ROOT / TASK)[0]

        async def turn():
            return await asyncio.gather(
                env.edit_board(placements_json=json.dumps([piece])), env.status(), env.view(target='board'))
        try:
            _, status, view = asyncio.run(turn())
            self.assertIn(piece['id'], status)
            self.assertEqual(env.tool_names, ['edit_board', 'status', 'view'])
            self.assertTrue(any(b.get('type') == 'image' for b in view))
            self.assertEqual(env.n_images_returned, 1)
        finally:
            _close(env)


class MaskAuditTests(unittest.TestCase):
    SPECIAL = {'tool_response': 7, 'tool_call': 6, 'image_pad': 9, 'vision_start': 8, 'im_end': 2}

    def test_env_tokens_outside_loss_pass(self):
        ids = [1, 6, 1, 2, 7, 8, 9, 9, 2, 1, 2]
        tool = [1, 1, 1, 1, 0, 0, 0, 0, 0, 1, 1]
        a = mask_audit(ids, [1] * len(ids), tool, self.SPECIAL)
        self.assertTrue(a['ok'], a)
        self.assertEqual(a['tool_call_tokens_in_loss'], 1)
        self.assertEqual(a['image_pad_in_env'], 2)

    def test_image_token_in_loss_fails(self):
        ids = [1, 7, 2, 9, 1]
        tool = [1, 0, 0, 1, 1]
        a = mask_audit(ids, [1] * len(ids), tool, self.SPECIAL)
        self.assertFalse(a['ok'])
        self.assertEqual(a['forbidden_in_loss']['image_pad'], 1)


if __name__ == '__main__':
    unittest.main()
