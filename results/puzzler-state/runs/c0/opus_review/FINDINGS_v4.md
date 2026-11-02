# FINDINGS_v4: Opus C1–C3 curriculum fix review @ `f780b372d`

**Scope:** I read the code statically: `jigsawbench/rl/env.py`, `jigsawbench/rl/trl_env.py`, `scripts/c0/grpo_smoke.py`, `scripts/c0/tasks.json`, `tests/test_curriculum_split.py`, `jigsawbench/mcp/session.py` and `jigsawbench/benchmark/grader.py`. I did not reopen the sync question (relaunch6 is GO).

**What I could not check (permission prompts blocked these):**
- `/workspace/puzzler-state/runs/overnight-1102/floors.json`
- FINDINGS_v3, GO_NO_GO item 18 and SPLIT.md (none of them are in the worktree)
- Running the unit tests
- Inspecting TRL (it isn't installed locally)

So checklist item 5 is **not verified**, and every claim about the tests passing comes from the commit message, not from a run.

## Verdict

**Conditional GO for the Phase B pilot.** The fix introduces no new Critical. The three items it targets look fixed in code: one board per group, delta reward, and refuse-eval. Two High items should be dealt with before spending a pilot:
- H1: confirm the reward TRL actually optimizes is `get_reward()`, i.e. the delta.
- H2: the curriculum creates a pull toward submitting without editing, and nothing is set up to detect it.

Plus the remaining Phase B blockers you listed.

### Checklist status

| # | Item | Status |
|---|---|---|
| 1 | One board per group | **Fixed.** Jitter removed (`env.py:405-409`). Seed is `sum(ord(c)) % 2**31` of `tid` (`trl_env.py:142-147`, `:314`), which is stable across processes, unlike `hash()`. TRL's group = G copies of one row, so every rollout in a group gets the same seed. |
| 2 | Reward = acc − baseline; do-nothing → 0 / zero std | **Fixed in code** (`trl_env.py:188-189`). Note: a per-group constant shift does not change GRPO/DAPO advantages or `frac_reward_zero_std`. The shared board does the real work; the delta only makes the logged reward readable. |
| 3 | Prefill refused on eval; per-row prefill | **Fixed.** `trl_env.py:136-141` raises; eval rows explicitly carry `prefill_fraction: 0.0` (`:310`). If TRL doesn't forward the row kwargs, the env var plus the `tid` seed gives the same board, so the fallback holds. |
| 4 | Train ≤64 pieces, disjoint, no `completion-*` | **Fixed.** Counts per `catalog.json`: n02=16, n01/l099/l404/w04=64. `source_group` does not overlap with any eval task. **However**, the `tasks.json:204` claim "≤64 matching t06 scale" is false: `assembly-t06` has **16** pieces (see M3). |
| 5 | floors.json proves the floors | **Unverified** (no read access). The unit tests cover only the submit-immediately floor; see M5. |
| 7 | New Critical from the baseline `grade()`/unlink | **None.** `save_final_state` (`session.py:286-290`) only writes `answer.json` and leaves `finished` unchanged. The unlink restores the state before grading. An end-of-episode grade without a submit re-checkpoints the same board. |

## Critical

None.

## High

**H1: The trainer's reward source isn't visible in the smoke script.** `grpo_smoke.py:305-314` builds `GRPOTrainer(... environment_factory=PuzzleToolTRLEnv)` without passing any `reward_funcs`. I couldn't inspect TRL to confirm it reads `env.get_reward()`. If it reads something else (an env attribute, or a default reward function), the delta and the baseline are bypassed silently.
- **Fix:** pass `reward_funcs=[lambda environments, **kw: [e.get_reward() for e in environments]]` explicitly.
- **Fix:** log per-rollout `prefill_baseline`, `reward_delta` and `oriented_accuracy_raw` into the report.
- **Check:** in the first pilot step, logged `reward` must equal the mean of `reward_delta`.

**H2: The curriculum pulls the policy toward submitting without editing.** The prefilled pieces are all oracle-correct, so touching them can only lower the reward. A gain needs a correct pose for one of the 32 unplaced pieces on a 64-piece board, which will be rare for a weak model. Groups with any spread therefore tend to give the editing rollouts negative advantage and the early submitters positive advantage. Signs of this would be `frac_reward_zero_std` rising toward 1 and the tool-call count falling. Two things make it worse:
- The prefill edit is pushed onto the undo history (`session.py:~275`, `_history.append`). The instructions tell the model "You can also undo an edit", so one `undo` wipes all 32 correct pieces (Δ = −0.5).
- The prompt never says the board is pre-populated (`trl_env.py:301-305`; `instruction.md` says "Use every piece once").

**Fixes:**
- Clear `session._history` after the prefill.
- Either mark the prefilled cells as fixed, or add one sentence: "Some pieces are already placed correctly."
- Track per step the fraction of rollouts that submit with zero edits, and the mean edits per rollout. Add it as a pilot kill criterion.

## Medium

- **M1: Baseline failure is fail-open** (`trl_env.py:159-161`). An exception is swallowed, leaving `prefill_baseline=0`, so the reward silently becomes raw accuracy. Gradients are unaffected (constant shift), but the do-nothing → 0 diagnostic is corrupted and the train-signal logs can't be trusted. **Fix:** re-raise, in line with the repo's fail-closed rule.
- **M2: Only 5 fixed boards for the whole run.** The seed ignores the repeat index (`trl_env.py:144-146`, `:314`), so every epoch shows the same 5 half-boards, which invites memorization. Folding the repeat index into the per-row seed keeps the board identical within a group, because a group is G copies of one row. The comment "do NOT fold group_key" is overly conservative for the per-row path. Keep the `tid`-only seed only as the env-var fallback.
- **M3: Train/eval difficulty and family mismatch.** Train has 4×64-piece and 1×16-piece tabbed assemblies. Eval has 4× `match-*` tasks (9 pieces each) plus t06 (16 pieces). A 64-piece task leaves 32 pieces against a 128-turn budget plus tray paging, so expect positive deltas to be very rare (feeds H2), and a pilot eval gain would mostly measure transfer. **Fix:** at least correct the `tasks.json:204` note. Preferably weight the 9–16-piece tasks, or add 16-piece assemblies.
- **M4: Process-global env var in the smoke** (`grpo_smoke.py:232`). It is set and never cleared. Today this is fail-closed (an eval reset raises), but any in-process checkpoint eval that doesn't pass `prefill_fraction=0` will crash mid-run. **Fix:** drop the env-var write now that per-row fields exist, or restore it in a `finally`.
- **M5: The floor tests are narrow** (`tests/test_curriculum_split.py`):
  - The do-nothing test covers only submit-immediately, not truncation without a submit (the checkpoint-after-unlink path).
  - The "random" test only moves pieces off correct cells (negative deltas only). Its moves are best-effort and may be rejected silently.
  - No test shows the positive direction: placing one correct unplaced piece should give Δ = +1/n.
  - **Fix:** add the truncation and +1/n cases; keep it to two small tests.

## Low

- `trl_env.py:188`: `g.get('reward') or self.oriented_accuracy` is harmless for 2D (an invalid submission gives 0 for both), but the baseline uses `oriented_accuracy` while the final reward uses `reward`. Use the same field for both.
- `Dataset.from_list` takes its columns from the first row only. In a mixed train+eval dataset whose first row is an eval row, `prefill_seed` is dropped. The seed fallback means the board is unchanged, but don't rely on that.
- `get_reward` is a public method. Confirm TRL doesn't expose it as a tool: calling it mid-episode would finalize the episode.
- The `submit` text returns `oriented_accuracy` to the model. That's fine post-episode; just note it in the parity check (H4).
- `run_oracle` sends placements in chunks of 16 while `apply_oracle_prefill` sends 32 in one call. That's within the session limit (`1..piece_count`), so it's fine.

## Needed before GO

1. **H1:** pass `reward_funcs` explicitly; first pilot step shows logged reward = mean(`reward_delta`) and baselines equal to 0.5.
2. **floors.json:** someone with access confirms it has do-nothing `frac_reward_zero_std == 1` (with reward mean 0) and random `pstdev > 0` on the TRAIN tasks under shared prefill. Attach it to the PR.
3. **H2 mitigations:** clear the undo history after the prefill, plus prompt the model or lock the prefilled cells. Add a kill criterion on the zero-edit-submit fraction.
4. **M1:** make the baseline failure fail closed.
5. **Remaining blockers you listed (unchanged):**
   - G=8 RoPE / VRAM run.
   - Policy-signal smoke (`any_nonzero_group_std` counts only once item 2 is shown).
   - H4 harness parity.
   - H3 in-loop sync.
6. **Run the unit tests and `jigsawbench check`** and record the results; this review could not.
