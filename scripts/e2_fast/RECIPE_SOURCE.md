# E2-fast performance recipe source (TRL 1.17.1)

Hand-tuning stopped 2026-11-02 per Vivek. Performance knobs copied from TRL 1.17.1
`GRPOConfig` defaults and official VLM / env / vLLM-colocate / LoRA examples.
Science deviations listed at the bottom only.

Pinned stack: `trl==1.17.1`, vLLM nightly `c215f148` (from c0 image).

## Performance settings (verbatim from TRL)

| Setting | Value | Source |
|---|---|---|
| `vllm_gpu_memory_utilization` | `0.3` | [GRPOConfig default](https://github.com/huggingface/trl/blob/v1.17.1/trl/trainer/grpo_config.py) (`default=0.3`); also [grpo_trainer.md](https://huggingface.co/docs/trl/v1.17.1/en/grpo_trainer) / [vllm_integration.md](https://huggingface.co/docs/trl/v1.17.1/en/vllm_integration) |
| `vllm_max_num_seqs` | derived: `per_device_train_batch_size * vllm_tensor_parallel_size * steps_per_generation` (verify=8, learn=16) | [grpo_trainer.py colocate init](https://github.com/huggingface/trl/blob/v1.17.1/trl/trainer/grpo_trainer.py) — TRL sets this; we do not override |
| `per_device_train_batch_size` | `1` | [grpo_visual_math.py](https://github.com/huggingface/trl/blob/v1.17.1/examples/grpo_visual_math/grpo_visual_math.py) (SmolVLM / VLM LoRA+colocate); env examples keep microbatch 1 when episode length is large |
| `generation_batch_size` | `num_generations * prompts_per_update` (verify `4*2=8`, learn `8*2=16`) | TRL invariant `generation_batch_size = per_device * num_processes * steps_per_generation` ([GRPOConfig](https://github.com/huggingface/trl/blob/v1.17.1/trl/trainer/grpo_config.py)); group size from CONSENSUS science |
| `steps_per_generation` | derived from `generation_batch_size` / microbatch (verify=8, learn=16) | same GRPOConfig post-init |
| `gradient_accumulation_steps` | `= generation_batch_size` (`g*ppu`) | matches TRL one-update-per-generation-batch pattern used in env examples ([grpo_browsergym](https://github.com/huggingface/trl/blob/v1.17.1/examples/grpo_browsergym/grpo_browsergym.py), [grpo_carla](https://github.com/huggingface/trl/blob/v1.17.1/examples/grpo_carla/grpo_carla.py)) |
| env generation concurrency | TRL-managed (`max_prompts_in_flight` ≥ G); no extra override | [openenv.md](https://huggingface.co/docs/trl/v1.17.1/en/openenv) + `environment_factory` path in GRPOTrainer |
| `gradient_checkpointing` | `True` | GRPOConfig default; [reducing_memory_usage.md](https://huggingface.co/docs/trl/v1.17.1/en/reducing_memory_usage) ("enabled by default in all trainers") |
| `gradient_checkpointing_kwargs.use_reentrant` | `False` | GRPOTrainer setdefault for transformers&lt;5.2 recommendation; we set explicitly ([grpo_trainer.py](https://github.com/huggingface/trl/blob/v1.17.1/trl/trainer/grpo_trainer.py)); PEFT+ZeRO-3 forces True — we are not on ZeRO-3 |
| `bf16` | `True` | GRPOConfig default when `fp16` unset; [grpo_visual_math.py](https://github.com/huggingface/trl/blob/v1.17.1/examples/grpo_visual_math/grpo_visual_math.py) `--dtype bfloat16` |
| `padding_free` / packing | **N/A for GRPO** | [reducing_memory_usage.md](https://huggingface.co/docs/trl/v1.17.1/en/reducing_memory_usage) documents `padding_free` for SFT/DPO only; GRPOConfig has no `padding_free` |
| `use_liger_kernel` / liger loss | **off / not used** | removed/deprecated for GRPO in recent TRL; not present as an active GRPOConfig knob in 1.17.1 |
| `vllm_importance_sampling_mode` | `token_truncate` (**science**; not TRL default `sequence_mask`) | See science deviations — Launch18/CONSENSUS |
| `vllm_importance_sampling_clip_max` | `3.0` | [GRPOConfig default](https://github.com/huggingface/trl/blob/v1.17.1/trl/trainer/grpo_config.py) |
| `vllm_importance_sampling_correction` | `True` | GRPOConfig default (required with vLLM) |
| `num_iterations` | `1` | [GRPOConfig default](https://github.com/huggingface/trl/blob/v1.17.1/trl/trainer/grpo_config.py) |
| old logprobs with `num_iterations=1` | **always computed when vLLM IS is on** | [grpo_trainer.py](https://github.com/huggingface/trl/blob/v1.17.1/trl/trainer/grpo_trainer.py) comment: skip only without vLLM; with vLLM always compute `old_per_token_logps` for IS — do not try to skip |
| `vllm_mode` | `colocate` | [vllm_integration.md](https://huggingface.co/docs/trl/v1.17.1/en/vllm_integration); [grpo_visual_math.py](https://github.com/huggingface/trl/blob/v1.17.1/examples/grpo_visual_math/grpo_visual_math.py) |
| `vllm_enable_sleep_mode` | `False` | GRPOConfig default is False; docs offer True as memory lever ([reducing_memory_usage.md#vllm-sleep-mode](https://huggingface.co/docs/trl/v1.17.1/en/reducing_memory_usage#vllm-sleep-mode)). Kept False after measured nosleep A/B (sleep forced per-turn sync). |
| LoRA r / α / dropout | `16` / `32` / `0.05` | [grpo_sudoku LoRA args](https://github.com/huggingface/trl/blob/v1.17.1/examples/grpo_sudoku/grpo_sudoku.py) defaults r=16 α=32; [grpo_qwen3_vl.ipynb](https://github.com/huggingface/trl/blob/v1.17.1/examples/grpo_qwen3_vl/grpo_qwen3_vl.ipynb) α=32; dropout aligned with gold_qwen3_vl `0.05` |

## Science deviations (only these; one-line reasons)

| Setting | Our value | Why deviate from TRL example/default |
|---|---|---|
| Vision LoRA ON (`visual.blocks` + `visual.merger`) | trainable LoRA | CONSENSUS: puzzle reward needs vision adapter, not LM-only LoRA as in `grpo_visual_math` q/v_proj-only |
| Eval-matched limits (`max_completion_length=65536`, `vllm_max_model_length=131072`, `max_tool_calling_iterations=128`) | raised | CONSENSUS / baseline ap-b0gx measured maxima; train must match eval headroom |
| Partial reward (oriented_accuracy − prefill) | on | CONSENSUS puzzle shaping; not a TRL built-in reward |
| DAPO loss (`loss_type=dapo`, β=0, ε=0.2, ε_high=0.28, token IS level) | on | CONSENSUS / TRL DAPO recipe kept as the *science* objective; not a speed knob |
| `vllm_importance_sampling_mode=token_truncate` (not TRL default `sequence_mask`) | `token_truncate` | CONSENSUS AGREED / Launch18: sequence-level mask zeros IS weights on long multi-turn episodes → grad_norm≈0 (ap-UMmY verify-official-trl3 reproduced) |
| short-run `warmup_steps=0` when `steps < recipe warmup` | `0` on verify (4 steps) | ap-bEh9: warmup=1 left one LR>0 update; g7 |Δ| under 10×noise. Learn (30) keeps warmup=10. |

