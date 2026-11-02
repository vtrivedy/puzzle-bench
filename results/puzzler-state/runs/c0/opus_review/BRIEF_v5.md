# Opus review v5 — overnight training-critical diffs (post-FINDINGS_v4)

Repo: /workspace/jigsaw-bench-c0-calibration
Branch: agent/c0-calibration
Prior review: FINDINGS_v4.md (commit 1548194b4 era). Review ONLY newer training-critical commits:

1. c0828b46c — RoPE-safe sequential trimmed logps for Qwen3.5 GRPO (scripts/c0/grpo_smoke.py)
2. 1ad34a7ec — E1 multimodal SFT so vision LoRA updates (scripts/c0/e1_sft_smoke.py)
3. 1c038b096 — E1 fix leftover trainer refs; early vol.commit
4. Related: 23b360cc8 adapter_dir warm-start; fa2794f20 torchvision; 89f3d8dd5 Arrow-safe; 8bb4f8cab JSON-sanitize

## Mandate
You facilitate training correctness (NOT run the bench). Find bugs that would:
- silently zero vision gradients / leave lora_B at 0
- break PEFT→vLLM sync
- corrupt GRPO advantages / logprobs / DAPO loss
- mismatch Harbor dual score (exact + oriented_accuracy)
- allow train/eval split leakage
- cause wrong reward delta under shared-seed prefill

## Deliverable
Write FINDINGS_v5.md under /workspace/puzzler-state/runs/c0/opus_review/ with:
- Critical / Medium / Low findings (or "none" with evidence)
- Explicit GO/NO-GO on: RoPE-safe patch correctness; multimodal E1 path; adapter warm-start wiring
- Cite file:line for each claim
Do not modify training code unless you find a clear one-line bugfix; prefer findings over drive-by refactors.
