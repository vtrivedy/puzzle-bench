# FINDINGS_v5: post-v4 training-critical diffs

**Reviewed:** `23b360cc8`, `fa2794f20`, `89f3d8dd5`, `8bb4f8cab`, `1ad34a7ec`, `c0828b46c`, `1c038b096`, plus **`949f95917`**, which landed during the review and supersedes `c0828b46c`.

**Method:**
- Static read of the code.
- Checked TRL **1.17.1** source (`grpo_trainer.py`) and transformers **5.22.1** source (`modeling_qwen3_5.py`) from the local uv cache. Modal installs `trl>=0.27` / `transformers>=5.2` unpinned, so line numbers there may drift.
- Cross-checked against run artifacts in `runs/overnight-1102/` (launch10/11 logs, e1f report, adapter audit).

**Concurrent edits:** at the end of the review the worktree had **uncommitted** edits to `scripts/c0/grpo_smoke.py` plus a new `jigsawbench/rl/rope_safe.py` (a launch12 fix by another session). I reviewed committed HEAD `949f95917`. The WIP gets one line below.

File:line citations are at HEAD `949f95917` unless a commit is named.

## GO / NO-GO

| Item | Verdict |
|---|---|
| RoPE-safe logps patch | **`c0828b46c`: NO-GO** (it caused the launch11 crash).<br>**`949f95917`: conditional GO.** The full-width per-row forward is the right approach. It still needs (a) the empty-vision fix that is in the uncommitted WIP (launch12) and (b) one equivalence check (M1). |
| Multimodal E1 SFT path | **Mechanics GO, content NO-GO.** Vision gradients now flow (98/98 vision `lora_B` nonzero). But most of that gradient comes from a degenerate objective (C1), on a prompt/format that GRPO never shows (H1). As a warm-start it is not evidence of a useful vision update. |
| Adapter warm-start wiring | **Conditional GO.** Keys and shapes match when both sides use `vision_mode='lora'`, r=8, α=16. Loading is fail-open and has no provenance (M2, M3). |

## Critical

**C1: E1 SFT trains on every token, including the image placeholder tokens. Most of the "vision update" is a degenerate objective.**

- **Where:** `e1_sft_smoke.py:421-426`. `labels = input_ids.clone()`, and only pad is masked. The Qwen3.5 forward does not mask image tokens itself.
- **What gets trained:** about 700+ `<|image_pad|>` positions per row are trained to predict the next `<|image_pad|>` from the visual embedding at that position. On top of that, the loss covers the system prompt, the full instruction, and the "Tool result: …" turns.
- **Why this is the vision gradient:** the vision LoRA mostly gets its gradient from "make visual features predict the placeholder token id". The assistant tool calls conditioned on the image contribute far less.
- **Evidence:** e1f `train_loss` = 4.96 and does not fall (4.55 → 5.11 → 4.92 over 5 steps). e1c, the text-only run, had 1.31. See `e1_sft/report.json`.
- **Why the audit doesn't catch it:** the vision audit (`:466-480`, threshold `norm > 1e-8`) is satisfied by any nonzero gradient under Adam. It proves gradient flow, not useful learning.
- **Fix:**
  - **Minimum (one line):** `labels[batch['mm_token_type_ids'] != 0] = -100`, or `labels[labels == image_token_id] = -100`.
  - **Proper:** assistant-only labels (mask everything outside assistant turns).
  - **Gate:** replace the `>1e-8` gate with probe-embedding drift on the board probes. It already exists: `vision_probe.encode_probe_embeddings`.

## High

**H1: The E1 trajectories don't match what GRPO presents or parses, so neither the vision warm-start nor the format warm-start transfers.**

1. **Image placement.** SFT puts the board image in the first user turn (`e1_sft_smoke.py:139-143`). The GRPO prompt is text-only (`trl_env.py:324`); images reach the model only through `view` tool results, and SFT never calls `view`.
2. **Tool-call syntax.** SFT renders tool calls as plain text: `call edit_board {"placements": [...]}` (`:335-341`), with tool results as user turns (`:342-343`), and no `tools=` schema. Qwen3.5 natively emits `<tool_call><function=…><parameter=…>` (see `adapter/chat_template.jinja:53,112-127`).
3. **Argument name and type.** SFT uses `placements` (a list). The TRL env method is `edit_board(placements_json: str)` (`trl_env.py:254`).

Launch10 still parsed tool calls (`tools/failure_frequency=0`) only because 5 LM steps barely moved the LM: lora_B norms are ≤0.0064 (`adapter_weight_audit.json`). A longer E1 would teach a format TRL cannot parse.

**Fix:** build the SFT rows with `processor.apply_chat_template(msgs, tools=<PuzzleToolTRLEnv tool schemas>)` using native `tool_calls` and the `placements_json` string argument. Use the GRPO user prompt verbatim. Deliver the board image as a `view` tool result, the same way TRL injects tool images.

**H2: The launch10 "learning signal" is a destroy-vs-noop contrast, not a sign of progress.**
- Step 2 had reward mean −0.03125 and std 0.04419 with G=2 on `assembly-n02` (16 pieces). That means one rollout scored Δ=−1/16 (it moved a prefilled piece off) and the other scored 0 (`launch10/summary.json`).
- This is exactly the v4 H2 pull toward submitting without editing. `frac_reward_zero_std=0` here is not evidence that SFT unlocked positive deltas.
- **Gate Phase B on a step with at least one positive Δ** (`rewards/...max > 0`), not on `frac_zero_std < 1`.

## Medium

**M1: RoPE patch. The root cause is now pinned down; `949f95917` is correct in principle but has not been verified.**

*Why launch10 crashed* (`modeling_qwen3_5.py:1414-1452`):
- `get_rope_index` uses **one `grid_iters` iterator for the whole batch** and only consumes a grid for image groups that are attended.
- `mask_truncated_completions=True` (`grpo_smoke.py:301`) zeroes `completion_mask` for truncated rollouts, which TRL then copies into `attention_mask`. A rollout that hits the turn cap after a `view` call is one of these (TRL `grpo_trainer.py:2604-2608, 2618`).
- That row's image grid is therefore skipped, the next row takes the wrong grid, and you get `3189 vs 2805`.

*Why launch11 crashed:* `c0828b46c` set `length = max(mask.sum(), prompt_len+1)` (`c0828b46c:grpo_smoke.py:368-371`). On a fully masked truncated row, that slices the image tokens out while `pixel_values` is still passed, giving `tokens: 0, features: 720`.
- The `949f95917` commit message blames prompt left-padding. In this smoke every batch is one group of identical prompts (`per_device_train_batch_size=group`, one task, `:256,296`), so there is no left padding.
- The fix still works, because a full-width row keeps the tokens.

*What `949f95917` does:* each row's forward is now independent (its own `grid_iters`). Masked image tokens no longer consume a grid, and `get_placeholder_mask` counts all tokens in `input_ids`, which matches the features. Shapes for `sampling_mask` are full width again, which fixes a latent width mismatch in `c0828b46c`.

*Still open:*
- (a) A zero-image row in a batch that has images gets empty `pixel_values`/`image_grid_thw`. That is launch12, and the uncommitted `rope_safe.py` addresses it; commit it with a unit test.
- (b) Before trusting logps, add one check on a batch where both paths run (no truncation): per-row logps must equal TRL's batched logps to within bf16 tolerance.
- (c) Log how many rows the image-drop guard fires on. TRL's own guard (`grpo_trainer.py:2719-2740`) already drops images batch-wide before this patch. Any drop silently zeroes vision gradients for that row and makes the logps inconsistent with what vLLM sampled.
- Also log `completions/clipped_ratio` on every step, since truncated rows are what trigger this.

**M2: The warm-start load is fail-open** (`grpo_smoke.py:225`). The return value of `set_peft_model_state_dict` (`unexpected_keys`) is ignored. Two ways this goes wrong silently:
- `adapter_dir` combined with `vision_mode='frozen'` or `'full_ft'` drops all 196 vision LoRA tensors.
- Any change to the module-name prefix drops everything, and `adapter_loaded=True` is still reported.

**Fix:** assert that `load_result.unexpected_keys` is empty, and record the post-load norms of vision and LM `lora_B` in the report. They must match the E1 audit.

**M3: The adapter has no provenance.** Every E1 run writes to the same `/out/c0/e1_sft/adapter`:
- It saves even when `ok=False` (`e1_sft_smoke.py:484-489` runs after the failed audit sets `ok=False`).
- The vision audit swallows its own exceptions and then reports `ok=True` (`:481-482`).
- GRPO loads whatever is at that path. Launch10 loaded the e1c adapter (vision B=0) and launch11+ load e1f from the same path, so only timestamps tell them apart.

**Fix:**
- Use a per-run adapter dir.
- Write the `adapter_model.safetensors` sha256 into both reports.
- GRPO refuses an adapter whose `report.json` is not `ok: true`.

**M4: The sync-proof and drift baselines are taken before the adapter is loaded.** `base_vis_fp` and `probe_embeddings_base` are captured at `:208`, then the adapter loads at `:225`.
- `hf_vision_changed` / `vllm_vision_changed_vs_base` and `drift_report` therefore credit the E1 change to GRPO.
- `vllm_vs_hf_post_cosine` is still a valid sync check. Per-step `cb.deltas` are GRPO-only, which is fine.
- **Fix:** re-take both baselines after loading when `adapter_dir` is set.

**M5: E1 memorizes the GRPO training boards.**
- SFT puts the exact oracle placements for the same 5 TRAIN boards into the assistant turns.
- GRPO then trains on those same boards.
- Train reward can therefore reflect recall rather than skill.
- Split leakage is **not** present: `TRAIN_TASK_IDS` only (`e1_sft_smoke.py:251`), and eval is disjoint (`trl_env.py:32-47`).
- Treat eval on `EVAL_TASK_IDS` as the only skill signal. If E1 is kept, consider SFT on train boards that GRPO does not use.

**M6: `jigsawbench check` fails at HEAD.** Output: `task files differ from content.sha256.json`.
- `693e56905` edited all 36 `tasks/*/tests/grader.py` (adding the dual `reward.json`) without `--rehash`.
- The semantics look right: `reward`/`exact` stays binary and `oriented_accuracy` sits alongside.
- But AGENTS.md requires a passing check before every push, and every push since 22:51 has violated it. Rehash in a dedicated commit.

## Low

- **E1 rows are identical across repeats** (`e1_sft_smoke.py:107-112`): `repeats=4` gives 4 identical copies of each row. The prefill is the first half in oracle order (`:112`), whereas GRPO prefills a seeded random subset.
- **Truncation to `max_seq_length`** (`:390-392`) silently drops the tail, including the `submit` turn. Assert instead.
- **Accumulation counter:** with `epochs>1` it carries across epochs after the remainder flush (`:444-448`), so the first step of the next epoch uses a partial accumulation. The flushed step is also not logged.
- **`build_oracle_rows` skips missing task dirs silently** (`:104-105`). Assert `n_rows == len(TRAIN_TASK_IDS) * repeats`.
- **Importance-sampling ratio** (`sequence_mask` mode): its mean is 0.65–1.6 even in cold runs (launch8/9/10 logs), and `sampling_logp_difference` is about 0.01. This is not new. LoRA dropout 0.05 active in the train-mode logps forward is a likely contributor; it is worth one A/B with `lora_dropout=0`.
- **Unchanged by these commits:** Harbor dual score, shared-seed prefill and delta reward, and the refuse-eval guard.

## Checks run

- `uv run --no-sync jigsawbench check` @ `949f95917`: **FAIL** (M6).
- Unit tests: run, log at `opus_review/unittest_v5.log`. The worktree was dirty from the concurrent WIP while they ran (see the result appended below).

## Addendum: state at the end of the review

The branch kept moving while I wrote this. `d1bc06e80` committed the launch12 empty-vision fix, which closes item (a) of M1. Items (b) and (c) are still open.

The uncommitted WIP rewrites the E1 format (tool schemas, `placements_json`, `view`→image), which targets H1, and rehashes `content.sha256.json`, which targets M6. It also **changes the split** in `trl_env.py`:
- **Train:** the 3 `match-*` tasks plus `n02` and `w04`.
- **Eval:** `match-signs-contour`, `t06`, `n01`, `l099`, `l404`.

**NEW CRITICAL (if this split is committed): the existing E1 adapters leak eval answers.**
- e1c and e1f were trained on oracle placements for `n01`, `l099` and `l404`. Under the new split those are **EVAL** tasks.
- Any GRPO warm-started from `/out/c0/e1_sft/adapter` (launch10/11/12, and anything later using that path) is contaminated on 3 of the 5 eval tasks.

**Required before any eval number counts:**
- Retrain E1 under the new split.
- Pin the adapter by sha256 (M3).
- Add a guard: the adapter report's `task_ids` must be disjoint from `EVAL_TASK_IDS`.

**Process point:** changing the held-out set after seeing cold-run results is a pre-registration change. Log it under Decisions in the PR, with the reason and the commit, and treat all earlier eval-side numbers as incomparable with later ones.

**Unit tests:** the run against the dirty worktree was killed with exit 137 after about 30 minutes, before printing a summary (`opus_review/unittest_v5.log`, last test reached: `test_providers`). One `E` appeared in an earlier, also-truncated run. **No pass/fail result is claimed.** Rerun on a clean commit.
