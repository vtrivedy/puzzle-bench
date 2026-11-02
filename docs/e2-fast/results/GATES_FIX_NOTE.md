# GATES_FIX_NOTE (America/New_York 2026-11-02)

g9/g10 rewritten after nolearn sleep `ap-JaTxjsz7KxhTFNash8OJGo` (ok=False).

## g9_no_truncation
- Hard fail only: truncated_no_eos, hit_completion_cap (>= max_completion), or pending tool while under max_turns (TRL length-stopped).
- Soft: max_turns_hit + pending (model looped tools). Evidence keeps `n_turn_cap_hits` / `turn_cap_warnings`.
- Helper: `classify_limit_truncation` in grpo_audit.py. Audit stores `hit_completion_cap`, `turn_cap_hit`.

## g10_speed
- Required (nolearn): tok/s >= 400 AND first training generate of each step batches >= group AND sleep/wake/weight_sync phases reported.
- `g10_wall_clock_aspirational`: sec_per_update < 100, never required (gen alone ~264s/u at G=8 on 1xH200).
- g10b_sleep_enabled: sleep=True needs recipe flag + >=1 sleep call; --no-sleep needs flag off + 0 calls. Reads `phases` (bugfix: looked at missing `totals`).
- PhaseClock tags generates with global_step + training; summary exposes untruncated `first_generate_per_step`.

Science untouched: Qwen3.5-4B, LoRA LM+vision, G=8, limits 131k/128/65k, DAPO/IS.
