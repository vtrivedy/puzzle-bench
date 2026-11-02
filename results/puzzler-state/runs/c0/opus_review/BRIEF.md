# Training-setup deep review (NOT bench solving)

You are reviewing the TRAINING stack for PuzzleBench / jigsaw-bench RL on Qwen3.5 (2B debug + 9B). Worktree: `/workspace/jigsaw-bench-c0-calibration` branch `agent/c0-calibration`.

## Goal
Produce findings on the TRAINING setup end-to-end. Do NOT solve puzzles. Do NOT propose dollar costs. Cite file:line. Rank: CRITICAL / HIGH / MEDIUM / LOW. For each: claim, evidence path, suggested fix.

## Scope (must cover)
1. TRL GRPO config (planned + any code in `jigsawbench/rl/`, `scripts/c0/`, PLAN-v3 at `/workspace/puzzler-state/swarm-plan/PLAN-v3.md`, GO_NO_GO at `/workspace/puzzler-state/runs/c0/GO_NO_GO.md`, tasks.json).
2. Reward wiring: Harbor `reward.json` now has `reward`/`exact` (binary) + `oriented_accuracy`; RL reward must stay partial via `rl_reward_from_grade` in `jigsawbench/rl/env.py`. Confirm no path feeds binary into GRPO advantage.
3. Advantage / group settings (`num_generations`, prompts/step, std within group).
4. Loss masking of tool/env tokens vs model tokens; image token accounting in training forward pass.
5. `mask_truncated_completions`.
6. LoRA targets including `linear_attn` (in_proj_qkv/z/out_proj, in_proj_a/b, MLP); vision frozen.
7. vLLM weight sync after LoRA merge (not fragile vLLM-LoRA QKVZ packing).
8. Thinking tokens: thinking is ON now for eval/chance. Are thinking tokens trained? Stripped from history between turns per Qwen3.5 template? Consistent between rollout and training logprob recompute?
9. Chat-template parity between vLLM rollout and TRL logprob recompute.
10. KL / ref model settings (`beta`).
11. Seeds and logging.

## Deliverable
Write `/workspace/puzzler-state/runs/c0/opus_review/FINDINGS.md` with:
- Executive summary (train-ready or not, top blockers)
- Findings table
- Per-finding detail with file:line evidence
- Open questions for Vivek
