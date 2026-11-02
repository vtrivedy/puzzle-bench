# E2-fast recipe — Qwen3.5-4B + TRL GRPO (reuse 9B stack)

## Model (LOCKED by Vivek 2026-11-02)
`Qwen/Qwen3.5-4B` — same family as 9B certify path (hybrid GDN). **Do not** switch to Qwen3-VL.

## Stack to reuse (proven on agent/c0-calibration)
- Modal image pattern from `scripts/c0/grpo_smoke.py`:
  - CUDA 13.0.2 devel, transformers≥5.2, trl≥0.27
  - vLLM pin `c215f148` wheel (exact URL in grpo_smoke.py `VLLM_PIN`)
  - GDN kernels AFTER vLLM via `scripts/c0/install_gdn_kernels.py` (FLA 0.6.0 + causal-conv1d)
- Env: `jigsawbench/rl/trl_env.py` (`PuzzleToolTRLEnv`, oriented_accuracy − prefill)
- LoRA: `jigsawbench/rl/lora_targets.py` — LM + vision blocks + merger (vision NOT frozen)
- RoPE safety: `jigsawbench/rl/rope_safe.py` (Qwen3.5 multimodal batch)
- Merge/sync: `jigsawbench/rl/merge_sync.py` when proving vLLM weight sync

## Official TRL surfaces (use natively; do not hand-roll)
- `GRPOTrainer` + `environment_factory` multimodal tool returns
  - refs: `examples/grpo_browsergym/grpo_browsergym.py`, `examples/grpo_carla/carla_vlm.py`, `docs/source/openenv.md`
- vLLM colocate + sleep: `docs/source/vllm_integration.md`, `reducing_memory_usage.md#vllm-sleep-mode`
  - Prefer colocate + `vllm_enable_sleep_mode=True` on 1×H200 first
  - Server mode on 2nd GPU only if measured gen still dominates
- DAPO: `loss_type="dapo"`, β=0, ε=0.2, ε_high=0.28 (native GRPOConfig)
- Token IS: `importance_sampling_level="token"` + vLLM `token_truncate` clip_max 3.0

## Hyperparameters
| Knob | Value | Source |
|---|---|---|
| LR | **1e-5** | CONSENSUS / TRL "LoRA Without Regret" LoRA default for this stack (not the VL notebook 2e-5) |
| LoRA r/α | 16/32 | CONSENSUS (vision+LM equal LR) |
| G × prompts/update | 8 × 2 | CONSENSUS |
| Adam β2 / wd / warmup / clip | 0.99 / 0.1 / 10 / 1.0 | CONSENSUS |
| disable_dropout | True | CONSENSUS native |
| max_completion | 24576 | measured mean ~7–11k + headroom |
| vllm_max_model_length | 65536 | headroom (full 131k later if fits) |
| max_turns | 48 | frontier tools p95~17 × headroom |
| thinking | ON (enable_thinking True) | CONSENSUS / Qwen3.5 card |

## Speed target
≪100 s/update measured on Modal H200. Concurrent episodes; tools async (to_thread already in trl_env). Enable sleep mode for real (not just a flag that never fires).
