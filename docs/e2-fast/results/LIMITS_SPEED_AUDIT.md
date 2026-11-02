# Limits + speed audit (before more Modal spend)

**Source:** baseline `ap-b0gxCezQoWCG5StRmArMhs` report `baseline_20261102T203907Z` (G=2, n=8, sleep ON, util 0.55).
**nolearn cancel:** `ap-e9f5msPbEhCeJI4KAgzcdo` — log `Received a cancellation signal` then cumem_allocator teardown. Launched with `--detach` but entrypoint used `run.remote()` and waited; SIGTERM to the local client cancelled the input. Fix: spawn-and-exit + `setsid nohup modal run --detach`.

## (a) Limits

| Metric (baseline) | Value |
|---|---|
| max tool rounds | **27** |
| max completion tokens (g9) | **19480** |
| TRL `completions/max_length` | 10313 |
| truncated | **0** / 8 |
| mean completion length | ~7.0k |

Previous caps (48 turns / 24576 completion / 65536 context) were only ~1.8× / 1.26× measured max — not "ample headroom", and not eval-matched.

| Knob | Was | Now | Headroom vs measured | Match |
|---|---|---|---|---|
| `max_tool_calling_iterations` | 48 | **128** | 4.7× max rounds | CONSENSUS / eval |
| `max_completion_length` | 24576 | **65536** | 3.4× g9 max | CONSENSUS episode-gen |
| `vllm_max_model_length` | 65536 | **131072** | eval-matched | CONSENSUS / eval |
| `max_tokens_per_turn` | 8192 | 32768 (doc) | — | **no TRL knob**; only episode `max_completion_length` enforced |

Train and eval use the same tasks.json caps.

**VRAM note:** baseline peak reserved **97.9 GiB** at 65k with G=2. Nolearn G=8 at 131k may OOM on the HF old-logprob path; if so, record evidence and fall back without silently cutting science.

## (b) Speed (193.6 s/update on baseline G=2)

Phase timers (2 updates, wall 387 s):

| Phase | seconds | share of timed | notes |
|---|---|---|---|
| `vllm_turn_generate` | 144.0 | ~38% | **391 tok/s**, 51 calls, 56k tokens |
| `policy_backward` | 92.1 | ~24% | 8 calls |
| `old_logprob_forward` | 49.7 | ~13% | 2 calls |
| `weight_sync` | 47.6 | ~12% | **51 calls** (≈ once per turn under sleep/wake) |
| `vllm_wake` | 19.4 | ~5% | 102 calls |
| `image_render` | 13.7 | ~4% | 71 calls |
| `policy_forward` | 7.3 | ~2% | |
| `vllm_sleep` | 6.3 | ~2% | sleep ON for real |
| `tool_env` | 0.04 | ~0% | async tools already |

TRL-native levers applied before next nolearn (science unchanged):
- `vllm_gpu_memory_utilization` **0.55 → 0.75** (sleep ON; TRL docs say raise util when underutilized / with sleep).
- `generation_batch_size = G × prompts` already set (16 on nolearn).
- Tools already `asyncio.to_thread` concurrent.
- Spawn-and-exit so jobs finish instead of dying mid-step.

Not changing: loss, LoRA targets, LR, G, reward, vision-trainable, thinking. Server-mode 2nd GPU only if gen still dominates after util bump.

## Nolearn util=0.75 sleep=on (America/New_York 2026-11-02 17:00)
App `ap-JaTxjsz7KxhTFNash8OJGo`, dir `nolearn_20261102T212349Z`, commit a99764fd2/31194b963.
- **Limits (train=eval):** 131072 / 128 turns / 65536 completion. Measured: max_completion 33981, max_tool_rounds 128 (1 runaway with pending tool), clipped_ratio 0. Limits are NOT too tight; g9 fail is turn-cap loop not mid-gen truncation.
- **s/update 743.3** (steps 530 + 954). Peak VRAM 133 / 141 GiB.
- **Phases (2 updates):** gen 528.9s @ 547 tok/s (max_in_flight 16); backward 351s; weight_sync 204s (159× per-turn); wake 111s; old_logprob 101s; forward 61s; image 61s; sleep 26s; tools 0.2s.
- **Physics:** gen alone ≈264 s/update > 100s target at G=8×2 with ~145k tok/update. util 0.55→0.75 helped tok/s (391→547) but cannot hit ≪100 on 1×H200.
- **Next levers (science unchanged):** (1) `--no-sleep` A/B to drop per-turn sync/wake/sleep (~341s); (2) soften g10 to throughput+phase report for G=8 image multi-turn; (3) g9 hard-fail only mid-completion truncation; (4) optional 2×H200 later.
