# Training-critical review: Opus C1–C3 curriculum fix @ f780b372d

Worktree: `/workspace/jigsaw-bench-c0-calibration` branch `agent/c0-calibration` @ `f780b372d`.
Prior FINDINGS_v3.md exists — verify C1–C3/H1/H2 are actually fixed; do not re-litigate sync (relaunch6 GO).

## Goal
Independent review of the curriculum/reward fix before Phase B GRPO. Rank CRITICAL/HIGH/MEDIUM/LOW. Cite file:line. Suggested fix. Do NOT solve puzzles. No dollar costs. Do not modify repo files.

## Must review
- `jigsawbench/rl/env.py` (`apply_oracle_prefill` — no jitter, deterministic seed)
- `jigsawbench/rl/trl_env.py` (TRAIN ≤64, refuse-eval, baseline delta reward, per-row prefill, seed by task_id)
- `scripts/c0/grpo_smoke.py` (dataset prefill_fraction, nudge only if require_sync, learning_signal note)
- `scripts/c0/tasks.json` train_tasks + curriculum text
- `tests/test_curriculum_split.py`
- Floors evidence: `/workspace/puzzler-state/runs/overnight-1102/floors.json`
- GO_NO_GO item 18, SPLIT.md

## Checklist
1. One board per GRPO group (same seed within group; no keep jitter).
2. Reward = oriented_accuracy − prefill_baseline; do-nothing → 0 / zero std.
3. Prefill refused on eval; per-row prefill preferred over process env alone.
4. Train set piece counts ≤64; disjoint from eval; no completion-*.
5. Floors.json actually proves do-nothing frac=1 and random pstdev>0.
6. Remaining Phase B blockers only (G=8 RoPE, policy signal smoke, harness parity H4, in-loop sync H3).
7. Any new Critical introduced by delta-reward or baseline grade()/unlink?

## Deliverable
Write ONLY to stdout a markdown doc titled FINDINGS_v4 (parent will save). Sections: Verdict (GO/NO-GO for Phase B pilot), Critical, High, Medium, Needed before GO.
