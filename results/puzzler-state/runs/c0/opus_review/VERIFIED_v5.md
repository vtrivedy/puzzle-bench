# VERIFIED_v5 — FINDINGS_v5 incorporation (overnight-1102)

| ID | Verdict | Action |
|---|---|---|
| C1 | **Real** | E1 now masks `mm_token_type_ids != 0` / `<|image_pad|>`, plus prefix before first assistant span. Supervised-token floor (<8) fails the run. |
| H1 | **Real** | E1 trajectories rebuilt: text-only user prompt (GRPO wording), `view`→image as tool result, native `tool_calls`, `placements_json` string arg, `tools=` passed to `apply_chat_template`. No more `call edit_board` plain-text flattening. |
| H2 | **Real** | Launch10/13 destroy-vs-noop confirmed. Phase-B gate now requires `positive_delta_seen` (reward max > 0). Train split rebalanced so match (6pcs) can yield Δ=+1/6. |
| M1 | **Conditional GO** | `949f95917` + `d1bc06e80` (rope_safe omit empty vision) — launch13 completed 4/4. Equivalence check vs batched logps still open (not blocking smoke). |
| M2 | **Real** | Adapter load now raises on `unexpected_keys` and on vision `lora_B` all-zero under `vision_mode=lora`. |
| M3 | **Real** | E1 writes `adapter-<timestamp>/` + sha256; saves `adapter/` latest-ok only when `ok=true`. GRPO refuses provenance `ok!=true` and sha mismatch. |
| M4 | **Real** | Vision probe baselines re-taken after adapter load. |
| M5 | **Accepted** | Documented in SPLIT.md; held-out eval is the skill signal. |
| M6 | **Fixed** | `jigsawbench check --rehash` rewritten `content.sha256.json` (log: `runs/overnight-1102/jigsawbench_rehash.log`). |

WIP note in FINDINGS_v5 (rope_safe.py) is now committed as `d1bc06e80`.
