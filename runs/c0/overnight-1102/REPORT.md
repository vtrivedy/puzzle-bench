# Overnight-1102 report — Qwen3.5-9B tools-only pilot

**Finalized:** Mon Nov 2, 2026 ~06:30 America/New_York  
**Branch / PR:** `agent/c0-calibration` → [PR #36](https://github.com/vtrivedy/jigsaw-bench/pull/36)  
**Code pin for Phase-B runs:** `0e431f49b` (E1 SFT + Launch18 GRPO + sync_recheck scripts)  
**Sealed EVAL apps:** base [`ap-OtPuYBiSsgutAWnL2CsGzv`](https://modal.com/apps/vtrivedy/main/ap-OtPuYBiSsgutAWnL2CsGzv) · E1 [`ap-NmwwNIiWsAQDEQDlBYjPj6`](https://modal.com/apps/vtrivedy/main/ap-NmwwNIiWsAQDEQDlBYjPj6) · GRPO [`ap-B2ImFamQekvvVTp5yStreP`](https://modal.com/apps/vtrivedy/main/ap-B2ImFamQekvvVTp5yStreP)  
**Train apps:** E1 SFT `ap-D0UB7V34qiKOV4pkNCOY2e` / `ap-zhKSGLntGSKZAMayjkKb3Y` · Launch18 GRPO `ap-sZdWOlHDn2Du3ecoyOQuRI` · sync recheck `ap-vOONLwThPDs6ct9XHZDVaZ`  
**Artifacts:** `/workspace/puzzler-state/runs/overnight-1102/` (this machine); mirrored summary + plots under `runs/c0/overnight-1102/` in the PR after push

---

## Headline (America/New_York)

Sealed EVAL = 5 tasks × 4 repeats = **20 episodes** per arm. Tasks: `assembly-l099`, `assembly-l404`, `assembly-n01`, `assembly-t06`, `match-signs-contour`. These are `eval_tasks` in `scripts/c0/tasks.json`; **`train_tasks` are disjoint** (`match-greenhouse-contour`, `match-market-flat`, `match-shells-flat`, `assembly-n02`, `assembly-w04`). Launch18 `smoke_task_ids_effective` was greenhouse-only. Metric: **oriented_accuracy** (fraction of pieces correct including rotation). Exact = all pieces correct.

| Arm | Adapter | Exact (n=20) | Mean oriented | 95% bootstrap CI |
|---|---|---:|---:|---|
| Base (thinking ON) | none | **0 / 20** | **0.102** | **[0.021, 0.212]** |
| E1-only (oracle SFT) | `…/adapter-20261102T075505` | **0 / 20** | **0.048** | **[0.002, 0.127]** |
| E1 + GRPO Launch18 (12 steps) | `…/adapter_trained` (from Launch18 merge) | **0 / 20** | **0.155** | **[0.046, 0.287]** |

**Pairwise** (paired by episode index,  not shared RNG seed; from `analysis/sealed_comparison.json`):

| Contrast | Δ oriented | 95% CI | CI excludes 0? |
|---|---:|---|---|
| GRPO − base | **+0.053** | **[−0.012, +0.140]** | **no** |
| GRPO − E1 | **+0.107** | **[+0.011, +0.225]** | **yes** |
| E1 − base | **−0.054** | **[−0.152, +0.016]** | **no** |

**Read this as:** overnight did **not** produce a confirmed sealed-eval lift of GRPO over base. Exact solves remain **0/20 on every arm**. The GRPO − E1 gap that excludes 0 is fragile: **E1 SFT scored below base** (Δ −0.054, CI includes 0), so GRPO−E1 may partly be **recovery from SFT damage**, and **~78–79% of both GRPO−base and GRPO−E1 deltas come from the 4 signs episodes** (excluding `match-signs-contour`: GRPO−base Δ = **+0.014** CI **[−0.031, +0.072]** — also includes 0; see `analysis/signs_ablation.json`). No excluding-signs ablation was computed for GRPO−E1. **Do not treat this as a positive main result.**

**Stats caveat:** iid episode bootstrap ignores 5-task clustering (CIs likely too narrow); three pairwise contrasts + ablations with no multiplicity correction; bootstrap CIs differ slightly across `sealed_comparison.json` vs `signs_ablation.json`; exact **0/20** has Clopper–Pearson 95% upper bound ≈ **0.17**, not a proven zero rate. Pairing is by episode **index** without a shared RNG seed (little variance reduction).

**INVALID prior figure (do not cite):** C0 calibration mean oriented **0.3438** — leftover prior-episode board state contaminated grading. Fixed before overnight; that number is void.

**Launch18 train `report.json` has `ok: false`.** In-run merge→vLLM sync hit a VRAM utilization floor; a later fresh-container recheck of training’s **`merged/`** dir passed (`sync_proof.ok: true`, app `ap-vOONLwThPDs6ct9XHZDVaZ`). Sealed GRPO eval loaded **`adapter_trained/`** and merged it locally inside `modal_run.py` before vLLM (so vision LoRA is included in that eval merge). The JSONs do **not** hash-link `adapter_trained` ↔ rechecked `merged/`, and the recheck does **not** prove in-step sync during the 12 updates. This is **fail-open + manual override**, not fail-closed. See Sync section.

---

## What ran (and what did not)

### Done
1. **Sealed EVAL baseline** Qwen3.5-9B thinking ON — `baseline9b_r4/` · `ap-OtPuYBiSsgutAWnL2CsGzv`.
2. **E1 oracle SFT** (correct tool-call trajectories), vision LoRA unfrozen — adapter `adapter-20261102T075505`.
3. **Launch18 GRPO** from that E1 adapter: 12 steps, G=4, prefill_prob=0.5, thinking OFF in train, vision LoRA on (`vision_lr=5e-6`, `lm_lr=1e-5`), train budgets **24 turns / 8192 tok/turn / 16384 context** — `launch18/` · `ap-sZdWOlHDn2Du3ecoyOQuRI`.
4. **Post-hoc sync recheck** (fresh container) — `ap-vOONLwThPDs6ct9XHZDVaZ` · `launch18/sync_recheck.json` / `sync_proof.json` → `ok: true`.
5. **Sealed EVAL of E1-only and E1+GRPO**, same 20-episode design — `ap-NmwwNIiWsAQDEQDlBYjPj6`, `ap-B2ImFamQekvvVTp5yStreP`.
6. Plots + comparison JSON under `analysis/` and `plots/`.

### Not done / blocked
- No cold (no-E1) 9B GRPO that cleared learning-signal under shared-prefill (earlier 2B launch9: all-zero group std).
- No G=8 GRPO (earlier RoPE multimodal crash; G=4 is what landed).
- No new GPU runs after report finalization (hard rule).

---

## A — Config verification (corrected vs draft)

### (i) Sealed EVAL limits ≠ Launch18 train limits

Readiness chose **128 turns / 32k tokens per turn / 131072 context** for eval. Launch18 **train** used a smaller budget. Early draft Setup text mixed them; **sealed evals were not under-capped at 24 turns or 16k context**.

| Setting | Sealed EVAL (all 3 arms) | Launch18 GRPO **train** |
|---|---|---|
| `max_tool_calling_iterations` | **128** | **24** |
| `max_tokens_per_turn` | **32768** | **8192** |
| `vllm_max_model_length` / train `max_model_len` | **131072** | **16384** |
| `max_completion_tokens_episode` | 65536 | (train path) |
| Thinking | **ON** | **OFF** |
| Sampling | Qwen3.5 official (`temperature=1.0`, `top_p=0.95`, `top_k=20`, `presence_penalty=1.5`, `repetition_penalty=1.0`) | GRPO sampling |

**Evidence:** `pin` blocks in sealed `C0_REPORT*.json` files; Launch18 `report.json` fields `max_turns` / `max_completion` / `max_model_len`.

**Stop-reason breakdown (sealed EVAL):**

| Arm | submitted | max_turns | truncated |
|---|---:|---:|---:|
| Base | **20 / 20** | 0 | 0 (`truncated_turns_total=0`) |
| E1 | **19 / 20** | **1** | 0 |
| GRPO | **19 / 20** | **1** | 0 |

The 128-turn eval budget was almost never binding. Assemblies were **not** systematically cut off by `max_turns` on these 60 episodes. Per-turn token truncation on sealed eval was **zero**.

**Separate train-time issue:** Launch18 `completions/clipped_ratio` is often **0.25–1.0** in the step log — many **train** rollouts hit the 8192 completion cap. That affects training dynamics, not the sealed head-to-head limits.

**Train vs eval distribution mismatch (real, for interpreting curves):** trained at 24 / 16k / think OFF; evaluated at 128 / 131k / think ON. Intentional (TRL agent examples often train think-off / eval think-on) but train reward ≠ sealed eval distribution.

### (ii) Three arms: identical eval harness + tasks; not seed-locked

| Check | Result |
|---|---|
| Same sealed task list × 4 repeats | **yes** — episode task keys match across arms |
| Same eval code path | **yes** — `scripts/c0/modal_run.py` / agent loop; commits `7e1c07130` (base eval) → `0e431f49b` (E1/GRPO eval) only add `e1_sft_smoke.py` + `sync_recheck.py`, no eval-loop behavior change |
| Same sampling / thinking / limits | **yes** — pins match on the fields above |
| Differ only by adapter | **yes** — `adapter_dir` null / E1 adapter / Launch18 `adapter_trained` |
| Seed fields in episodes | **absent** — bootstrap CIs are paired by episode **index**, not a shared RNG seed |

### (iii) Harbor dual-score — what the GO row means

**Implemented in-tree and gate-tested:**

- Grader writes `reward.json` with **both** `exact` (0/1) and `oriented_accuracy` (fraction correct including rotation).
- Harness gate `harbor_reward_json_dual` asserts that shape and that Harbor’s **primary** reported reward remains **binary exact** while oriented is present alongside.
- Launch18’s RL reward is **`oriented_accuracy − prefill_baseline`** (shared-prefill delta, `curriculum_prefill_fraction=0.5`) — **not** raw oriented accuracy. Sealed eval reports raw oriented from scratch. Different scale and distribution.

**Not claimed:** overnight did **not** re-run a full Harbor frontier agent job that consumes the new dual `reward.json` end-to-end. GO = **grader + gate contract**, not “a Harbor Claude/Codex run tonight logged both scores.”

### (iv) Vision LoRA LR × 12 steps — probe cosine ≈ 1.0 is weak evidence

Launch18 (`lrs`, `lora_selection`):

- **vision LoRA LR = `5e-6`** · **LM LoRA LR = `1e-5`**
- **steps = 12**, G=4 · vision LoRA targets = 110, LM = 248
- `vision_delta_max ≈ 0.00247` · fixed-image probe **cosine vs base ≈ 1.00000024**
- safetensors: **110 / 333** visual keys changed after merge (nonzero LoRA B)

**Interpretation:** this is an **underpowered GRPO update schedule**, not evidence that tools-only RL cannot move the encoder. Cosine ≈ 1.00000024 is float noise around 1, not a precision claim. Do **not** read cosine≈1 as “vision does not learn on these tasks.” Separately, safetensors/logprob deltas are **merged-vs-base** and therefore **include E1 SFT’s vision LoRA**, so they are not a GRPO-only encoder effect. Need longer run and/or higher `vision_lr`, plus GRPO-vs-E1 checkpoint diffs, before that scientific claim is live.

---

## Per-task oriented means (sealed EVAL)

| Task | Base | E1 | GRPO |
|---|---:|---:|---:|
| `match-signs-contour` | 0.375 | 0.167 | **0.583** |
| `assembly-t06` | 0.094 | 0.062 | 0.156 |
| `assembly-l099` | 0.016 | 0.000 | 0.012 |
| `assembly-l404` | 0.012 | 0.012 | 0.016 |
| `assembly-n01` | 0.016 | 0.000 | 0.008 |

Almost all absolute mass sits on **signs**. Three of four assemblies stay near floor; **`assembly-t06` is low but nonzero** (base 0.094 / E1 0.062 / GRPO 0.156; n=4 per cell).

---

## Training dynamics (Launch18)

- Reward curve: `plots/launch18_reward_curve.png` · per-step series in `learning_signal.reward_steps`:  
  `[0.083, 0.0, 0.042, 0.083, 0.0, 0.083, 0.208, 0.0, 0.0, 0.042, 0.125, 0.042]`
- **`frac_reward_zero_std` steps:** `[0, 1, 0, 0, 1, 0, 0, 1, 1, 0, 0, 0]` → **4 / 12 steps** had zero within-group std (no GRPO advantage that step).
- Top-level `frac_reward_zero_std: 0.0` in `report.json` **contradicts** that series — **logging bug**; trust the per-step list.
- Phase-B gate (“any step with reward > 0”) **passed** — that only means nonzero reward was observed, not that policy improved.
- **IS / sampler diagnostics (concerning):** final attached metrics show `importance_sampling_ratio/mean=0.50`, **`min=2.67e-28`**, `sampling_logp_difference/mean≈0.071`. Step-log means elsewhere in this report are from `train.log_history_tail` (not a separate attachment). Together with failed in-run sync, rollouts may not have been on-policy.
- High train `completions/clipped_ratio` (final step **0.50**; several steps 0.25–1.0 in the step log) — rewards often on truncated trajectories.
- max_turns sealed episodes (1× E1, 1× GRPO, both `assembly-n01`) scored **reward 0.0**.

### Sync

| Check | Result |
|---|---|
| In-run Launch18 sync | **Failed** — VRAM utilization floor (`Free memory … less than desired GPU memory utilization 0.45`); `report.ok=false` |
| Fresh-container recheck of training `merged/` | **Passed gate** — 110/333 visual keys ≠ base; `image_logprob_delta ≈ 2e-4`; `ok: true`; **`supporting_same_dim_embed_changed: false`** |
| Noise floor for logprob delta | **Not measured** — delta is small vs base ≈ −0.0024 |
| Vision delta attribution | **Ambiguous** — merged-vs-**base** includes **E1 SFT** vision LoRA, not GRPO-only |
| Eval artifact vs rechecked | Eval merged **`adapter_trained/`** locally; recheck validated **`merged/`** — no sha link in pins |
| Fail-closed? | **No** — sealed GRPO eval proceeded after manual recheck override |
| Final-step IS (attached metrics) | **mean 0.50, min 2.67e-28**, `clipped_ratio 0.50` — off-policy risk; per-step ranges cited elsewhere come from the step log |

---

## Plots

| Plot | Path |
|---|---|
| Sealed arm comparison | `/workspace/puzzler-state/runs/overnight-1102/plots/sealed_eval_comparison.png` |
| Per-task bars | `/workspace/puzzler-state/runs/overnight-1102/plots/sealed_eval_per_task.png` |
| Launch18 reward curve | `/workspace/puzzler-state/runs/overnight-1102/plots/launch18_reward_curve.png` |
| Vision layer deltas | `/workspace/puzzler-state/runs/overnight-1102/plots/launch18_vision_deltas.png` |
| Probe cosine | `/workspace/puzzler-state/runs/overnight-1102/plots/launch18_probe_cosine.png` |

---

## Go / no-go (post-correction)

| Item | Status | Notes |
|---|---|---|
| Eval limits (128 / 32k / 131k) on sealed runs | **GO** | Verified in pins; not a 24-turn eval confound |
| Same-config three-arm eval | **CONDITIONAL** | Pin fields match (limits/sampling/thinking); base pin was recovered from a file labelled stale (`C0_REPORT.json` overwritten in grpo vol); commit SHA not inside pins; index-paired not seed-locked |
| Harbor dual-score grader + gate | **GO** | Primary still binary; oriented present; not a full Harbor agent re-run tonight |
| Exact-token / `environment_factory` train path | **NOT VERIFIED HERE** | Carried from readiness docs; not re-proven against Launch18 logs in this report |
| Vision trainable + measured | **GO (instrumentation)** / **NO-CLAIM (science)** | 12×5e-6 underpowered for “encoder changed” |
| merge→vLLM sync | **CONDITIONAL** | Post-hoc final-merge pass; in-run fail-open; IS ratios unexplained |
| `frac_reward_zero_std` scalar | **NO-GO as logged** | Trust per-step; 4/12 zero-std |
| Sealed lift GRPO > base | **NO-GO** | Δ CI includes 0; signs-dominated; exact 0/20 |
| Start a long 9B train | **NO-GO overnight** | Need your sign-off + fail-closed sync + longer vision schedule |

---

## Opus review

Fresh review via `claude -p --model claude-opus-5-5` on this REPORT + `review-input/` JSONs (`analysis/opus_review_out2.md`). Verdict: **READY AFTER EDITS** (applied below).

### Findings (verified against logs)

| # | Finding | Verified? | What changed in REPORT |
|---|---|---|---|
| O1 | Sealed GRPO eval path ≠ rechecked `merged/` | **Yes** — eval pin `adapter_trained/`; recheck `merged/`. Eval **does** merge adapter locally in `modal_run.py` before vLLM (vision LoRA included in that merge). | Clarified adapter vs merged; noted missing sha link; noted local merge-for-eval |
| O2 | Same-config GO overstated (stale base pin, no commit in pins) | **Yes** — base recovered from overwritten `C0_REPORT.json` | Downgraded to **CONDITIONAL** |
| O3 | Train reward is delta-over-prefill, not raw oriented | **Yes** — `curriculum_reward: oriented_accuracy - prefill_baseline` | Fixed Harbor/reward bullet |
| O4 | IS min ~1e-28 omitted; clip/IS ranges need provenance | **Yes** — final metrics min `2.67e-28` | Added IS min + clipped_ratio; cited step log |
| O5 | Vision deltas are merged-vs-base (includes E1) | **Yes** | Stated in vision + sync sections |
| O6 | `supporting_same_dim_embed_changed: false` omitted | **Yes** | Added to sync table |
| O7 | “E1 unusually low” editorializes; GRPO−E1 may be recovery | **Yes** as interpretation | Reworded; added ~78% signs share |
| O8 | iid bootstrap ignores task clustering; multiplicity; exact 0/20 upper bound | **Yes** as methodology critique | Added stats caveat under headline |
| O9 | “held-out” not shown | **Partially wrong** — `tasks.json` `eval_tasks` ⊥ `train_tasks` | Kept disjoint claim; cited `tasks.json` + Launch18 smoke ids |
| O10 | Exact-token path GO not evidenced here | **Yes** | Marked **NOT VERIFIED HERE** |
| O11 | Assemblies “near floor” overstates t06 | **Yes** | Softened for t06 |
| O12 | Fail-open sync / Phase-B ≠ learning | **Yes** (already in draft) | Kept; strengthened IS/off-policy note |
| O13 | Learning-signal floor control never run | **Yes** — note in `learning_signal` requires do-nothing floor | Left as must-fix (no new GPU) |
| O14 | Pairing without shared seed | **Yes** | Already noted; reinforced in stats caveat |

### Must-fix before next train (from Opus; accepted)

1. Fail-closed in-run sync + per-step trainer/sampler weight hash.
2. Diagnose IS mean≈0.5 / min≈1e-28; require IS≈1 on smoke before longer train.
3. Eval the exact verified artifact (or sha-link adapter↔merged); keep merge-before-vLLM.
4. Write commit SHA, adapter hash, RNG seed, contamination-fix version into every eval pin.
5. Run do-nothing / shared-prefill floor control; fix `frac_reward_zero_std` logging.
6. Add GRPO-from-base arm; GRPO-vs-E1 vision diffs; more power off-signs; task-clustered bootstrap + Holm.
7. Cut train clipping or align train/eval think+limits.
8. Investigate E1 regression (signs 0.375→0.167); keep sealed/train disjointness explicit in pins.

---

## Decisions waiting on you

1. Accept **CONDITIONAL** sync (post-hoc final-merge pass) vs require fail-closed in-run + IS≈1 before any longer train.
2. Next recipe: more steps / higher `vision_lr` / keep E1 warm-start mandatory for every comparison arm.
3. Harbor **primary** score: stay binary with oriented alongside (current), or switch primary to oriented.
4. Thinking ON vs OFF at train time for the next pilot.
