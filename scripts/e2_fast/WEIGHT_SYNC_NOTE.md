# weight_sync per-turn under sleep (Opus 2026-11-02)

Baseline: `weight_sync` 47.6s / **51 calls** over 2 updates ≈ one per tool turn.

## Cause (TRL sleep level-2)
Colocate + `vllm_enable_sleep_mode` uses sleep(level=2), which discards vLLM weights. After each wake (every tool turn), TRL must `sync_weights` again. This is expected sleep-mode behaviour, not a missing once-per-batch check. No TRL knob syncs once per generation batch while keeping level-2 sleep.

## Speed levers that stay TRL-native
1. **Raise `vllm_gpu_memory_utilization` under sleep** — applied: 0.55 → 0.75 (this nolearn).
2. **`--no-sleep` A/B** (infra only; science unchanged): should cut sync to once per update and avoid re-prefilling the multi-turn context every wake. Pair with util ≈0.5 and watch OOM at long contexts. Breaks CONSENSUS "colocate+sleep" preference but is the main remaining gen-speed lever on 1×H200.
3. Rejected as science-changing or irrelevant: larger `generation_batch_size` / `steps_per_generation`, `use_liger_kernel`, `torch_compile` for gen.

No custom sync path added.
