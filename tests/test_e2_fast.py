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


class LimitTruncationGateTests(unittest.TestCase):
    def test_turn_cap_loop_is_soft(self):
        from jigsawbench.rl.grpo_audit import classify_limit_truncation, episode_turns
        msgs = []
        for _ in range(128):
            msgs.append({'role': 'assistant', 'tool_calls': [{'function': {'name': 'view'}}]})
            msgs.append({'role': 'tool', 'content': 'ok'})
        msgs.append({'role': 'assistant', 'tool_calls': [{'function': {'name': 'view'}}]})
        turns = episode_turns(msgs, 128)
        self.assertTrue(turns['max_turns_hit'])
        self.assertTrue(turns['pending_tool_call_at_end'])
        self.assertFalse(classify_limit_truncation(
            truncated_no_eos=False,
            pending_tool_call_at_end=True,
            max_turns_hit=True,
            hit_completion_cap=False,
        ))

    def test_pending_below_cap_is_hard(self):
        from jigsawbench.rl.grpo_audit import classify_limit_truncation
        self.assertTrue(classify_limit_truncation(
            truncated_no_eos=False,
            pending_tool_call_at_end=True,
            max_turns_hit=False,
            hit_completion_cap=False,
        ))

    def test_mid_gen_and_completion_cap_are_hard(self):
        from jigsawbench.rl.grpo_audit import classify_limit_truncation
        self.assertTrue(classify_limit_truncation(
            truncated_no_eos=True,
            pending_tool_call_at_end=False,
            max_turns_hit=False,
            hit_completion_cap=False,
        ))
        self.assertTrue(classify_limit_truncation(
            truncated_no_eos=False,
            pending_tool_call_at_end=False,
            max_turns_hit=False,
            hit_completion_cap=True,
        ))


class SpeedGateTests(unittest.TestCase):
    def test_throughput_floor_and_batching(self):
        from scripts.e2_fast.grpo_fast import g10_throughput_ok
        self.assertTrue(g10_throughput_ok(tok_s=547.0, batch_ok=True, overhead_reported=True))
        self.assertFalse(g10_throughput_ok(tok_s=399.0, batch_ok=True, overhead_reported=True))
        self.assertFalse(g10_throughput_ok(tok_s=500.0, batch_ok=False, overhead_reported=True))
        self.assertFalse(g10_throughput_ok(tok_s=500.0, batch_ok=True, overhead_reported=False))

    def test_first_generate_per_step_untruncated(self):
        from jigsawbench.rl.phase_timing import PhaseClock
        clock = PhaseClock()
        for step in (0, 1):
            clock.record_concurrency(16, source='VLLMGeneration.generate', tokens=100,
                                     seconds=1.0, global_step=step, training=True)
            for _ in range(5):
                clock.record_concurrency(2, source='VLLMGeneration.generate', tokens=10,
                                         seconds=0.1, global_step=step, training=True)
        # sealed eval mixed in
        clock.record_concurrency(4, source='VLLMGeneration.generate', tokens=10,
                                 seconds=0.1, global_step=99, training=False)
        summary = clock.summary()
        firsts = summary['first_generate_per_step']
        self.assertEqual([f['global_step'] for f in firsts], [0, 1, 99])
        train = [f for f in firsts if f.get('training') is not False]
        self.assertTrue(all(f['n_prompts_in_flight'] >= 8 for f in train if f['global_step'] in (0, 1)))
        self.assertEqual(summary['concurrency']['n_samples'], 13)




class ProbeScoreFromTests(unittest.TestCase):
    """CPU unit tests for the ap-Lvr5 KeyError 248054 probe bug.

    Crash: score_from sat after <|image_pad|> but before <|vision_end|> (248054);
    prompt_logprobs=0 omitted the actual token → KeyError on vision_end.
    """

    @staticmethod
    def _mod():
        import importlib.util
        from pathlib import Path as P
        p = P(__file__).resolve().parents[1] / 'scripts' / 'e2_fast' / 'probe_logprob.py'
        spec = importlib.util.spec_from_file_location('e2_probe_logprob', p)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def test_score_from_skips_vision_end(self):
        mod = self._mod()
        vision_start, vision_end, image_pad = 248053, 248054, 248056

        class Tok:
            unk_token_id = 0
            all_special_tokens = [
                '<|vision_start|>', '<|vision_end|>', '<|vision_pad|>',
                '<|image_pad|>', '<|video_pad|>',
            ]
            _map = {
                '<|vision_start|>': vision_start,
                '<|vision_end|>': vision_end,
                '<|vision_pad|>': 248055,
                '<|image_pad|>': image_pad,
                '<|video_pad|>': 248057,
            }
            def convert_tokens_to_ids(self, t):
                return self._map.get(t, self.unk_token_id)
            def convert_ids_to_tokens(self, i):
                inv = {v: k for k, v in self._map.items()}
                return inv.get(i, '<unk>')

        ids = [1, 2, vision_start, image_pad, image_pad, vision_end, 10, 11, 12]
        score_from = mod.probe_score_from(ids, Tok())
        self.assertEqual(score_from, 6)  # index after vision_end
        self.assertEqual(ids[score_from - 1], vision_end)
        # Old buggy rule (max image_pad + 1) would land ON vision_end → KeyError path
        buggy = max(i for i, t in enumerate(ids) if t == image_pad) + 1
        self.assertEqual(buggy, 5)
        self.assertEqual(ids[buggy], vision_end)

    def test_mean_prompt_logprob_raises_on_missing_token(self):
        mod = self._mod()

        class Hit:
            def __init__(self, lp):
                self.logprob = lp

        token_ids = [1, 2, 3, 4, 5, 248054, 10, 11]
        score_from = 5
        plp = [None]
        for i in range(1, len(token_ids)):
            if i == 5:
                plp.append({999: Hit(-1.0)})  # actual 248054 missing
            else:
                plp.append({token_ids[i]: Hit(-0.5)})
        with self.assertRaises(KeyError) as ctx:
            mod.mean_prompt_token_logprob(plp, token_ids, score_from)
        self.assertIn('248054', str(ctx.exception))

    def test_mean_prompt_logprob_ok_and_length_check(self):
        mod = self._mod()

        class Hit:
            def __init__(self, lp):
                self.logprob = lp

        token_ids = [1, 2, 248054, 10, 11]
        score_from = 3  # after vision_end
        plp = [None, {2: Hit(-1.0)}, {248054: Hit(-2.0)}, {10: Hit(-0.25)}, {11: Hit(-0.75)}]
        mean = mod.mean_prompt_token_logprob(plp, token_ids, score_from)
        self.assertAlmostEqual(mean, (-0.25 + -0.75) / 2)
        with self.assertRaises(RuntimeError):
            mod.mean_prompt_token_logprob(plp[:-1], token_ids, score_from)

    def test_modal_root_entrypoint_resolves_probe(self):
        """ap-XaoZy: Modal mounts entrypoint at /root/grpo_fast.py without sibling helper."""
        from pathlib import Path as P
        repo = P(__file__).resolve().parents[1]
        # Mirror grpo_fast._probe_logprob_candidates (keep in sync)
        def candidates(script_file):
            here = P(script_file).resolve()
            return [
                here.parent / 'probe_logprob.py',
                P('/opt/jigsaw-bench/scripts/e2_fast/probe_logprob.py'),
                P('/root/probe_logprob.py'),
                repo / 'scripts' / 'e2_fast' / 'probe_logprob.py',
            ]
        cands = candidates('/root/grpo_fast.py')
        self.assertEqual(cands[0], P('/root/probe_logprob.py'))
        hits = []
        for p in cands:
            try:
                if p.is_file():
                    hits.append(p)
            except OSError:
                continue
        self.assertTrue(hits, f'no readable candidate in {cands}')
        self.assertTrue(str(hits[0]).endswith('scripts/e2_fast/probe_logprob.py'))

    def test_vllm_expanded_ids_pair_with_plp(self):
        """ap-mljBe: vLLM plp length follows expanded prompt_token_ids, not HF ids (1187 vs 612)."""
        mod = self._mod()

        class Hit:
            def __init__(self, lp):
                self.logprob = lp

        # Simulate HF ids shorter than vLLM expansion; scorer must be called with vLLM ids.
        hf_ids = [1, 2, 248054, 10, 11]  # len 5
        vllm_ids = [1, 2, 248053, 248056, 248056, 248054, 10, 11]  # len 8 expanded
        plp = [None]
        for tid in vllm_ids[1:]:
            plp.append({tid: Hit(-0.1)})
        self.assertNotEqual(len(hf_ids), len(plp))
        with self.assertRaises(RuntimeError) as ctx:
            mod.mean_prompt_token_logprob(plp, hf_ids, score_from=3)
        self.assertIn('length', str(ctx.exception))
        mean = mod.mean_prompt_token_logprob(plp, vllm_ids, score_from=6)
        self.assertAlmostEqual(mean, -0.1)



class RecipeConsensusTests(unittest.TestCase):
    def test_vllm_is_mode_token_truncate_per_consensus(self):
        """Launch18 + CONSENSUS: sequence_mask zeros grads on long tool episodes (ap-UMmY)."""
        cfg = json.loads((ROOT / 'scripts/e2_fast/tasks.json').read_text())
        self.assertEqual(
            cfg['trl']['vllm_importance_sampling_mode'],
            'token_truncate',
            'sequence_mask is TRL default but wiped learning on E2-fast; CONSENSUS requires token_truncate',
        )
        self.assertEqual(cfg['trl'].get('vllm_importance_sampling_clip_max', 3.0), 3.0)




class WarmupAndSyncGateTests(unittest.TestCase):
    def _load_helpers(self):
        """Load pure helpers from grpo_fast without importing modal/trl."""
        import re
        src = (ROOT / 'scripts/e2_fast/grpo_fast.py').read_text()
        ns = {}
        for name in ('_warmup_steps_for_run', '_sync_gate'):
            m = re.search(rf'^def {name}\(.*?(?=^def |\Z)', src, re.M | re.S)
            self.assertIsNotNone(m, name)
            exec(compile(m.group(0), f'{name}.py', 'exec'), ns)
        return ns

    def test_short_run_warmup_zero_so_verify_gets_full_lr(self):
        """ap-bEh9: warmup=1 on 2-step verify left only one LR>0 update; g7 under noise."""
        fn = self._load_helpers()['_warmup_steps_for_run']
        self.assertEqual(fn(2, 10), 0)
        self.assertEqual(fn(4, 10), 0)
        self.assertEqual(fn(9, 10), 0)
        self.assertEqual(fn(10, 10), 10)
        self.assertEqual(fn(30, 10), 10)

    def test_verify_preset_has_at_least_four_steps(self):
        import re, ast
        src = (ROOT / 'scripts/e2_fast/grpo_fast.py').read_text()
        m = re.search(r'^MODE_PRESETS\s*=\s*(\{.*?^\})', src, re.M | re.S)
        self.assertIsNotNone(m)
        presets = ast.literal_eval(m.group(1))
        self.assertGreaterEqual(presets['verify'][0], 4)

    def test_sync_gate_rejects_opposite_sign_and_subthreshold(self):
        """Gate rule stays strict: opposite signs fail; |Δ|<10×noise fails."""
        fn = self._load_helpers()['_sync_gate']
        before = {
            'lora_sha256': 'aaa',
            'vllm_mean_logprob': -3.0,
            'vllm_mean_logprob_repeat': -3.0,
            'hf_mean_logprob': -3.1,
        }
        after_opp = {
            'lora_sha256': 'bbb',
            'vllm_mean_logprob': -2.9,
            'vllm_mean_logprob_repeat': -2.901,
            'hf_mean_logprob': -3.2,
        }
        self.assertFalse(fn(before, after_opp)['pass'])
        after_small = {
            'lora_sha256': 'bbb',
            'vllm_mean_logprob': -2.95,
            'vllm_mean_logprob_repeat': -2.96,
            'hf_mean_logprob': -3.05,
        }
        g = fn(before, after_small)
        self.assertFalse(g['pass'])
        self.assertGreater(g['evidence']['change_threshold'], abs(g['evidence']['delta_vllm']))
        after_ok = {
            'lora_sha256': 'bbb',
            'vllm_mean_logprob': -2.7,
            'vllm_mean_logprob_repeat': -2.701,
            'hf_mean_logprob': -2.8,
        }
        self.assertTrue(fn(before, after_ok)['pass'])



if __name__ == '__main__':
    unittest.main()
