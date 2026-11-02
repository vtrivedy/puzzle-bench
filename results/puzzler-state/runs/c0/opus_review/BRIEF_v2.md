# Training-critical diff review (vision LoRA default) — overnight 1102

Worktree: `/workspace/jigsaw-bench-c0-calibration` branch `agent/c0-calibration` @ `71b3de090`.
Prior FINDINGS.md / VERIFIED.md exist — do NOT re-litigate fixed C2/H2/H3. Review NEW code.

## Binding override (Vivek)
Do NOT freeze vision. Default LoRA on ViT blocks+merger+LM; lower vision_lr; prove merge→vLLM vision sync; weight-delta + probe embeddings. Frozen = E6 ablation only.

## Goal
Independent review of training-critical diffs. Rank CRITICAL/HIGH/MEDIUM/LOW. Cite file:line. Suggested fix per finding. Do NOT solve puzzles. No dollar costs.

## Must review these paths
- `jigsawbench/rl/lora_targets.py`
- `jigsawbench/rl/trl_env.py`
- `jigsawbench/rl/vision_probe.py` (incl. `unwrap_vision_tensor`)
- `jigsawbench/rl/merge_sync.py`
- `jigsawbench/rl/env.py` (`rl_reward_from_grade`)
- `scripts/c0/grpo_smoke.py`
- `scripts/c0/vram_probe.py`
- `scripts/c0/tasks.json` / harness_gate vision asserts
- PLAN-v3 `/workspace/puzzler-state/swarm-plan/PLAN-v3.md` training section
- GO_NO_GO `/workspace/puzzler-state/runs/c0/GO_NO_GO.md`

## Checklist
1. LoRA target regex covers Qwen3.5 visual.blocks attn+mlp + merger + LM GDN/MLP; frozen/full_ft modes correct.
2. Dual LR groups (vision_lr 5e-6 / lm_lr 1e-5) actually reach the optimizer.
3. TRL `environment_factory=PuzzleToolTRLEnv` exact-token path; tool/env tokens masked; image tokens accounted.
4. Reward = oriented_accuracy partial; never binary exact into GRPO advantage.
5. `loss_type=dapo`, G configurable, IS on, mask_truncated_completions, frac_reward_zero_std logged.
6. merge_and_unload → full-weight vLLM reload (not LoRA hot-load); sync proof metrics honest (cosine < 0.9999 after step; false GO impossible).
7. `unwrap_vision_tensor` covers BaseModelOutputWithPooling / tuple / tensor; probe encode + fingerprint consistent.
8. Thinking: one-line config; train/eval parity for chat_template_kwargs; reasoning_content kept (H2).
9. vLLM pin exact wheel URL (not bare index).
10. Smoke fails closed if vision delta is zero or sync proof missing.

## Deliverable
Overwrite `/workspace/puzzler-state/runs/c0/opus_review/FINDINGS_v2.md` with:
- Executive summary (train-ready blockers only)
- Findings table
- Per-finding detail with file:line
- Open questions for Vivek (thinking ON/OFF already delegated to smoke evidence + one-line config)
