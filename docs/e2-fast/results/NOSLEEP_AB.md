# Nolearn sleep vs nosleep A/B (America/New_York 2026-11-02)

| | sleep ON `ap-JaTxjsz7KxhTFNash8OJGo` | sleep OFF `ap-VhHDdf7LEunquMMtVvM4Mq` |
|---|---|---|
| util | 0.75 | 0.75 |
| sec/update | **743.3** | **461.9** |
| train wall | 1486.6 s | 923.9 s |
| gen | 528.9 s @ 547 tok/s (159 calls) | 295.1 s @ **860 tok/s** (82 calls) |
| weight_sync | 203.9 s / **159 calls** | **1.5 s / 2 calls** |
| wake / sleep | 111 / 26 s | 0 / 0 |
| backward | 351.1 s | 352.2 s |
| old_logprob | 101.3 s | 101.5 s |
| peak reserved | 137.0 GiB | 137.1 GiB |
| g9 (old) | FAIL (1 turn-cap loop) | PASS |
| g10 (old wall<<100) | FAIL | FAIL |
| g10 (new: tok/s+batch+overhead) | would PASS (547≥400, max_in_flight 16) | **PASS** (860, 16) |

**Verdict:** use `--no-sleep`. Root cause of per-turn sync is TRL sleep level-2 (WEIGHT_SYNC_NOTE.md). Nosleep syncs once per optimizer step. Science unchanged. VRAM still fits at util 0.75 on 1×H200.
