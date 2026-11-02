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
  - Colocate; sleep kept False after nosleep A/B (see RECIPE_SOURCE.md)
  - Server mode on 2nd GPU only if measured gen still dominates
- DAPO: `loss_type="dapo"`, β=0, ε=0.2, ε_high=0.28 (native GRPOConfig)
- Token IS level: `importance_sampling_level="token"` (science/DAPO). vLLM IS mode: `token_truncate` clip_max 3.0 (CONSENSUS/Launch18; not TRL default `sequence_mask` — see RECIPE_SOURCE.md)

## Hyperparameters
| Knob | Value | Source |
|---|---|---|
| LR | **1e-5** | CONSENSUS / TRL "LoRA Without Regret" LoRA default for this stack (not the VL notebook 2e-5) |
| LoRA r/α | 16/32 | CONSENSUS (vision+LM equal LR) |
| G × prompts/update | 8 × 2 | CONSENSUS |
| Adam β2 / wd / warmup / clip | 0.99 / 0.1 / 10 / 1.0 | CONSENSUS |
| disable_dropout | True | CONSENSUS native |
| max_completion | **65536** | baseline max 19480 (g9) / TRL max 10313 → 3.4×; CONSENSUS episode-gen |
| vllm_max_model_length | **131072** | CONSENSUS / eval-matched; train=eval |
| max_turns | **128** | baseline max tool rounds 27 → 4.7×; CONSENSUS / eval-matched |
| vllm_gpu_memory_utilization | **0.3** | TRL 1.17.1 GRPOConfig default (hand-tune reverted; RECIPE_SOURCE.md) |
| max_tokens_per_turn | 32768 (doc only) | **no TRL knob**; only max_completion_length is enforced |
| thinking | ON (enable_thinking True) | CONSENSUS / Qwen3.5 card |

## Speed target
Speed target tracked in gates (g10 needs written justification). Concurrent episodes; tools async (to_thread already in trl_env). Perf knobs = TRL 1.17.1 defaults — see RECIPE_SOURCE.md.
