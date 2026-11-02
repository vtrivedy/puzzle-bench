# C0 Phase B review: 9B base eval + pilot GRPO with prefill curriculum

**Verdict:**
- **Pilot GRPO with the prefill curriculum: NO-GO tonight.**
- **Base eval: conditional GO.** It doesn't use prefill (`scripts/c0/modal_run.py` runs `agent_loop` with thinking on, on the sealed eval tasks). Caveat H4 below applies.

I was denied read access to the three evidence files (`from_vol6/report.json`, `sync_proof.json`, `SPLIT.md`). So I could not check the relaunch6 numbers myself, and nothing below relies on them. Everything comes from the code at `3650a14b3`. I did not modify any repo files.

---

## Critical

**C1. The learning-signal metric is true by construction, so it says nothing about the policy.**
`jigsawbench/rl/env.py:410-411` adds a random ±1 to the number of oracle pieces placed, separately for each reset. `jigsawbench/rl/trl_env.py:136` gives every rollout in a group a different seed. When the policy doesn't submit, `env.py:347-351` grades whatever is on the board.
- A policy that does nothing still scores about the prefill fraction, and its score varies across the group. For `assembly-n02` (16 pieces) it gets 7, 8 or 9 out of 16: 0.4375, 0.5 or 0.5625.
- With G=8 and jitter weights {-1, 0, 0, +1}, the chance that all 8 rollouts draw the same keep is about 0.4%. So `frac_reward_zero_std < 1` will almost always hold.
- `scripts/c0/grpo_smoke.py:635-640` reports `any_nonzero_group_std` and `any_nonzero_reward` as learning signal. Both are now guaranteed whatever the model does, so they cannot be used to justify GO.
- No do-nothing floor was run under prefill, so nothing currently separates policy signal from environment noise.

**C2. Prefill breaks GRPO's assumption that a group starts from the same state, and reward scaling amplifies the noise.**
TRL repeats one dataset row G times and treats the group mean as a shared baseline. Here each rollout starts from a different hidden board (different subset and different count), and the prompt is the same for all of them.
- A state-dependent offset doesn't bias the policy gradient in expectation, because E_a[∇log π(a|s)] = 0 for each s. But it adds variance that has nothing to do with the policy.
- Std-normalised advantages make this much worse. With the default per-group scaling (nothing in `tasks.json` or `GRPOConfig` at `grpo_smoke.py:269-292` sets `scale_rewards`):

  | Train task | Pieces | Do-nothing reward step from ±1 piece | Std-normalised advantage |
  |---|---|---|---|
  | `assembly-t01` | 1024 | ~0.001 | ≈ ±1 |
  | `assembly-u02` | 256 | ~0.004 | ≈ ±1 |

  In both cases a full-size gradient step follows pure prefill noise. On `n02`, one jitter step (0.0625) equals one correct placement by the policy, so noise and the effect we want to learn are the same size.
- Fix: share one board per group (seed by prompt or group index, vary only across groups, drop the jitter). Then measure reward as the change from the prefilled board, or score only the pieces that weren't prefilled.

**C3. With this reward, doing nothing is a local optimum.**
A free score of about 0.5 just for showing up (`env.py:347-351` plus prefill), together with edits that can knock correct prefilled pieces out of place, rewards passive behaviour: submit straight away or never act. Nothing measures or penalises this. The episode reward, the change from the prefilled board, and the number of edits made aren't logged per rollout either. `prefill_meta` is set at `trl_env.py:137` but never ends up in metrics or completions.

## High

**H1. The train set is not an easy stratum.** I counted pieces from `solution/answer.json`:
- `assembly-n02`: 16
- `assembly-n01`: 64
- `assembly-u02`: 256
- `assembly-t01`: 1024
- eval `assembly-t06`: 16

The task list in `trl_env.py:40-45` and `tasks.json:196-201` calls these "PLAN-v3 easy". For 3 of the 4, a 9B model with `max_turns=128` and a 16k completion budget can't plausibly do this. Prefilling 512 pieces on `t01` also makes the `status` output very large. There is also a shift between train and eval: eval is matching tasks plus a 16-piece assembly, while train is mostly large assemblies.

**H2. Nothing stops prefill reaching evals.** Prefill is switched on through the process-wide `os.environ['JIGSAW_CURRICULUM_PREFILL']` (`grpo_smoke.py:231`, read at `trl_env.py:127`). `reset()` never checks that `tid` is in `TRAIN_TASK_IDS`, and `assert_train_eval_disjoint` (`trl_env.py:275`) is never called. The `trl_env.py` docstring requires checkpoint evals to go through `PuzzleToolTRLEnv`, so any eval in the same process would be silently prefilled. `--tasks` (`grpo_smoke.py:226`) also accepts eval task IDs with prefill on. The claim "Eval never prefills" (`tasks.json:203`) is documentation only, and no test covers it.

**H3. The sync gate proves an offline path, not the one training uses.** `evaluate_sync_gate` (`merge_sync.py:218-254`) and its wiring (`grpo_smoke.py:423-602`) show that merge → save → a fresh vLLM picks up vision changes. Training uses TRL's in-loop colocate weight sync, which this never tests.
- In relaunch6 rewards had zero std, so the vision LoRA never got a real update during training. The only change was the synthetic nudge added after `train()` (`grpo_smoke.py:356-392`).
- So in-loop vision sync with a nonzero update has never been exercised. Importance-sampling correction would partly hide stale vision weights.
- Phase B needs per-step `sampling_logp_difference`, IS ratio and vision-delta logging, plus a mid-run check. Also, with `--require-sync=False` (`grpo_smoke.py:406-421`, `614-617`), `ok` passes without any sync evidence, and `621` waives `hf_vision_changed` whenever prefill is on.

**H4. Base eval and training use different harnesses and thinking settings.**
- Base eval: `modal_run.py:239` runs `agent_loop.run_episode` with `enable_thinking=true` (`tasks.json:31`), the model-card sampling settings and a reasoning parser.
- Training: TRL env with `enable_thinking=false` (`tasks.json:61`, `178`) and temperature 1.0 / top_p 1.0.

A before/after comparison will mix up three things: the harness, thinking mode and the training itself. The `trl_env.py` docstring says evals must go through the TRL path, and base eval doesn't.

**H5. Prefill seeds can't be reproduced.** At `trl_env.py:136`, `hash((tid, self.n_tool_calls, id(self), os.getpid()))` depends on Python's per-process string-hash randomisation, on `id()`, and on the process ID. `n_tool_calls` is always 0 at that point. No run can be replayed, and the AGENTS.md requirement that the grader repeat exactly in a fresh process can't be met.

## Medium

**M1. `grpo_smoke.py:236`, `make_c0_dataset(task_ids[:1], ...)`:** `--tasks a,b,c` quietly trains on `a` only, so the report's `smoke_task_ids` overstates what ran.

**M2. Image-logprob check in the gate:**
- `merge_sync.py:246` uses a `>1e-4` threshold on the mean logprob of 8 greedy tokens (`grpo_smoke.py:548`), with no base-vs-base control run. Restarting vLLM or saving a different config or processor at `merge_lora_to_dir` (`merge_sync.py:29`) could move it without any change to vision weights.
- Separately, `hf_vision_changed` is computed but never feeds `ok`. Fine, but the "reasons" list at line 237 is misleading.

**M3. Shared-prefix cosine (`merge_sync.py:68-77`):** when dims differ it truncates and still returns a number. It's only "supporting" evidence now (`same_dim` is forced to False at `grpo_smoke.py:573`), but the helper is still a trap for other callers.

**M4. The synthetic vision nudge (`grpo_smoke.py:356`) also runs when `require_sync_proof=False`.** That sets `hf_vision_changed=True` from noise in a learning-signal smoke and pollutes `report.json`.

**M5. Tests don't guard the important behaviour.**
- `tests/test_curriculum_split.py:34-46` reimplements the keep formula instead of calling `apply_oracle_prefill`.
- Nothing tests that prefill is refused on eval tasks.
- Nothing tests that a do-nothing policy under prefill has zero group std (which would catch C1 and C2).

**Low:** `env.py:426` has a blank line before the `run_partial_oracle` docstring, so it's no longer a docstring.

---

## Needed before GRPO is GO
1. One prefill board per GRPO group (seed by prompt or group, no per-rollout jitter). Reward = change from the prefill board, or score only the pieces that weren't prefilled.
2. Run a do-nothing floor and a random-policy floor at G=8 and confirm `frac_reward_zero_std == 1` for both. Only after that can a lower value from the real policy count as learning signal.
3. Make `reset()` refuse to prefill unless `tid ∈ TRAIN_TASK_IDS`. Pass prefill explicitly per dataset row instead of through the process-wide environment variable. Seed it deterministically and log `prefill_meta` with each rollout.
4. Rebuild the train set by piece count (around 16 to 64, matching `t06`), or justify the 256- and 1024-piece tasks with base-eval numbers.
5. Log per-step IS and logprob-difference metrics plus vision deltas in the 9B pilot, as the in-loop sync check.
6. Run base and post-training evals through the same harness with the same thinking setting.
