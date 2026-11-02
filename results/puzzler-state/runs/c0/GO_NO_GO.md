# C0 go / no-go (updated Nov 2, 2026 ~12:30 AM America/New_York)

Branch `agent/c0-calibration` · draft PR #36. **No real training run.**

## Checklist

| # | Item | Status | Evidence |
| ---: | --- | --- | --- |
| 1 | Limits (turns/tokens/context) | **GO (eval config)** | `max_turns=128` (2× C0-v2 binding 64; frontier tools max 24). `vllm_max_model_len=131072` candidate; `trl.max_completion_length=49152` (C0 peak completion ~36k). Qwen `max_position_embeddings=262144`. Gate asserts turns≥128, vllm≥65536, trl completion≥32768. VRAM probe remeasure with vision LoRA — pending Modal relaunch. |
| 2 | Sampling (Qwen3.5 official) | **GO (eval)** | Card sampling for eval. Train path: `trl.sampling_train` T=1 / top_p=1 / no presence (H4). |
| 3 | Thinking ON decision | **GO (train OFF)** | `train_enable_thinking=false` in `scripts/c0/tasks.json` (one-line flip). Smoke: hard C0 → reward=0 / frac_reward_zero_std=1; ON would burn tokens without fixing zero-std until curriculum softens. Eval stays ON. |
| 4 | Template / tool parser | **GO (partial)** | `qwen3_coder`; H3 fixed (dict args + `_openai_messages`). Prefix-preservation test still TODO. |
| 5 | Images ≤768² keep-all | **GO** | gate images; max_model_len raised for keep-all@128. |
| 6 | Tools-only isolation | **GO** | gate_isolation |
| 7 | Grader + RL partial | **GO** | `reward.json` = `{reward,exact,oriented_accuracy}`; RL=`oriented_accuracy`; gate `harbor_reward_json_dual` + `wrapper_dual_metrics` true on all 5 C0 tasks. |
| 8 | Harbor primary = exact | **GO (dual)** | Primary stays exact; partial reported alongside (Vivek request). |
| 9 | Loop vs Harbor agent | **PARTIAL** | Thin OpenAI loop ≠ TRL tool loop (H10). TRL path now uses `environment_factory=PuzzleToolTRLEnv`. |
| 10 | Token accounting | **PARTIAL** | peak prompt logged; frontier total tokens absent. |
| 11 | gpt-6.1-sol / astra traces | **NO-GO for that evidence** | Absent; used opus/gemini/luna. |
| 12 | H100 VRAM @ chosen max_model_len + vision LoRA | **GO** | Modal `ap-sOgmZMGzsyBd121fQnRZir` report: vLLM 65k/98k/131k all ready ~64GB; train LoRA vision+LM seq 8k ~50GB OK, 16k ~77GB OK, 32k/49k OOM. Recommend vllm=131072, train_max_completion=16384. LoRA counts 9B: vision 110 / lm 248 / total 358. |
| 13 | Modal wall under thinking+turns | **GO (prior size)** | Prior 16-ep @64 turns 0.39 H100-h; 128 may need soft wall bump. |
| 14 | Unit tests + `jigsawbench check` | **GO (unit)** | `tests.test_lora_targets_vision` 7/7 OK; gate asserts vision_trainable. Full check pending this commit. |
| 15 | Stale workspace leak (C2) | **GO (fixed)** | `PuzzleToolEnv.open` clears workspace; prior Modal mean 0.3438 **invalid** — do not use. |
| 16 | Opus training review | **GO (v2)** | `FINDINGS_v2.md` (Opus). Criticals C1–C3 addressed in `1af120e57`: lora_B synthetic nudge, fail-closed `evaluate_sync_gate` (safetensors+logprob), cross-dim cosine ignored. Unit tests `tests/test_sync_gate.py` 4/4. |
| 17 | GRPO smoke (TRL env_factory + vision LoRA + merge sync) | **GO** | relaunch6 `ap-pC0ha3VQBxCYZOwNI3Hm6F` pin `1af120e57`: `report.ok=true`; gate safetensors_ok + image_logprob_ok (delta=-0.0263); forced_vision_nudge synthetic lora_B (98 modules); LoRA 98/186/284; IS mean~0.35–0.69; tools/call_frequency=3. Evidence: `runs/c0/grpo_smoke/from_vol6/{report,sync_proof}.json`. |
| 18 | Training launch | **PROVISIONAL — launch10 signal; need RoPE-safe complete + vision E1** | Launch9 G=2 prefill `ap-k3EO0LBomr6pbeXEZ6OjUH`: 4/4 steps `reward=0`, `frac_reward_zero_std=1`, `any_nonzero_group_std=false` under correct curriculum. Floors already prove env can yield variance (random pstdev≈0.044). PLAN-v3: E1 oracle SFT before GRPO. G=8/G=4 RoPE crashes; G=2 completes. Evidence: `overnight-1102/launch9/report.json`. E1c `ap-09i6Ga5SIhDIQ4HyYzsRqr` ok=true adapter `/out/c0/e1_sft/adapter`. Launch10 post-E1 GRPO running. |
| 19 | Vision tower trainable (default) | **GO (config)** | Vivek override 2026-11-01: **do NOT freeze vision**. Default LoRA on `visual.blocks.*.attn.{qkv,proj}` + `mlp.linear_fc{1,2}` + `merger.linear_fc{1,2}` + LM (GDN+MLP). Frozen = **E6 ablation only**. Separate `vision_lr=5e-6` vs `lm_lr=1e-5`. Probe set in `jigsawbench/data/vision_probe_set/` (12 PNGs). |
| 20 | STANDARD_PRACTICE pins | **GO (config)** | `loss_type=dapo`; `mask_truncated_completions`; vLLM IS ON + log ratios + `frac_reward_zero_std`; G=8; exact vLLM nightly `c215f148…` / `vllm-0.33.0rc1.dev466+gc215f1483`; merge-LoRA full-weight sync (not vLLM-LoRA hot-load for vision). |

## Training verdict: **NO-GO** (Phase A: sync+floors GO; cold GRPO zero-std → E1 SFT before Phase B)

VRAM **GO**. Thinking train **OFF**. GRPO smoke sync **GO** (`ap-pC0ha3VQBxCYZOwNI3Hm6F`). Remaining Phase B blocker: learning signal on disjoint train curriculum (oracle-prefill + G=8 smoke).

## Vision trainable (binding)

- **Default:** LoRA on vision ViT blocks (attn+MLP) + merger/projector + LM (incl. GDN leaves).
- **Module names** (from transformers Qwen3.5 visual):  
  `visual.blocks.{i}.attn.qkv|proj`, `visual.blocks.{i}.mlp.linear_fc1|linear_fc2`, `visual.merger.linear_fc1|linear_fc2`; LM under `language_model.layers.*`.
- **Alt arm (report memory/step, not default):** full-FT vision+merger + LoRA on LM (`vision_mode=full_ft`).
- **Ablation (E6):** `vision_mode=frozen` / `vision_tower_frozen=true`.
- **Sync proof required:** after a smoke step, HF vision embedding cosine vs base < 0.9999 **and** merged weights loaded into vLLM show vision embed change and/or image logprob delta; trainer/vLLM IS log-ratio metrics logged.
- **Instrumentation:** per-step weight-delta norms (vision blocks / merger / LM); held-out probe embeddings saved each checkpoint for cosine/CKA drift + later linear probes (piece id / position / rotation).

## Dual-score (item 1 of Vivek brief)

- `jigsawbench/benchmark/grader.py` + synced 2D task graders: write `reward.json` with `reward`/`exact`/`oriented_accuracy`; `reward.txt`=exact.
- `grader3d.py` + 3D copies: same with `face_accuracy`/`occupancy_iou` when present.
- `harness_gate`: asserts Harbor artifact dual + wrapper dual; **all_ok=true** on 5 C0 tasks.
- RL reward remains partial via `rl_reward_from_grade`.

## Limits justification

| Limit | Value | Why |
| --- | ---: | --- |
| max_turns | 128 | C0-v2 hit 64 once; frontier ≤24 tools; 2× binding + weak-model margin |
| vllm max_model_len | 131072 (candidate) | keep-all@128 ~114k from heavy24 21514@24; under 262144 |
| trl max_completion_length | 49152 | C0 peak completion ~36k + headroom; 131072 logits alone ~65GB bf16 (vocab 248320) — not 1×H100 |

If train VRAM cannot hold long-tail: **truncate-and-mask** completions beyond train max (keep `mask_truncated_completions`), keep vLLM context for rollouts, log truncation rate; alternatives: sequence parallel / 2nd GPU for vLLM / smaller G.

## Opus review summary

See `runs/c0/opus_review/{FINDINGS,VERIFIED}.md`. Fixed: C2, H2, H3, H5, H6, dual-score, length split, peak_vram smi. Open for Vivek: thinking train mode, curriculum instances, train sampling, C0 re-run, topology. Vision freeze recommendation **superseded** by Vivek override — train vision by default.

## Modal apps this cycle

| Purpose | App id |
| --- | --- |
| VRAM probe (vision LoRA) **GO** | `ap-sOgmZMGzsyBd121fQnRZir` (done; pin `1d5009d19`) |
| GRPO smoke 2B relaunch6 (lora_B nudge) **GO** | `ap-pC0ha3VQBxCYZOwNI3Hm6F` (done; pin `1af120e57`; ok=true) |
| GRPO smoke 2B launch5 (bad nudge; ok=False correctly) | `ap-zT8oETNPT65IVa6DwvEfaZ` — logprob_delta=0; Opus Critical confirmed |
| Prior C0-v2 (contaminated) | `ap-uuwEtagsNUgpk0Oa3B7qyZ` — do not trust mean_reward |

## Expected LoRA target counts (from HF config; Modal confirms on real weights)

| Model | vision depth | vision_lora modules | LM layers (full/linear) | est. lm_lora modules |
| --- | ---: | ---: | --- | ---: |
| Qwen3.5-2B | 24 | **98** (=24×4 + merger×2) | 24 (6 full / 18 linear) | ~186 (6×4 + 18×5 + 24×3) |
| Qwen3.5-9B | 27 | **110** (=27×4 + merger×2) | 32 (8 full / 24 linear) | ~248 (8×4 + 24×5 + 32×3) |

PEFT targets: exact module names via `jigsawbench.rl.lora_targets.select_lora_targets` (regex-anchored under `visual.*` / `language_model.*`).


## Overnight 1102 status (~12:52 AM ET)

| Item | Status | Evidence |
|------|--------|----------|
| Vision tower trainable (SFT multimodal) | **GO** | e1f `ap-dvK73IDgmYd45idCA5eWQZ` vision_B 98/98 nz; n_img_fwd=20 |
| Sync proof PEFT→vLLM | **GO** (prior) | `ap-pC0ha3VQBxCYZOwNI3Hm6F` |
| Exact-token environment_factory | **GO** (prior) | PuzzleToolTRLEnv |
| Dual Harbor score | **GO** (prior) | exact + oriented_accuracy |
| VRAM/limits | **GO** (prior) | `ap-sOgmZMGzsyBd121fQnRZir`; e1f peak≈56GB |
| DAPO/G=8/IS logging | provisional | G=8/4 RoPE crash; G=2 + RoPE-safe patch in flight (launch11) |
| Pinned vLLM | **GO** (prior) | c215f148… |
| Opus review of training-critical diffs | pending / partial | |
| Item 18 learning signal | provisional | launch10 step2 frac_zero_std=0; launch11 testing post-E1 |


## Overnight-1102 FINDINGS_v5 incorporation

Landed `FINDINGS_v5.md`; verified in `opus_review/VERIFIED_v5.md`. Commit `ce183698d` (+ `33f75e903` episodes).

| Item | Status |
|---|---|
| C1 image-token label mask | **FIXED** E1g3 `ap-1byg79IGHZE3rfumUsYmCf` ok=True |
| H1 GRPO-matching SFT format | **FIXED** (dry-run OK locally) |
| H2 positive-Δ Phase-B gate | **CODED**; launch13 confirmed destroy-vs-noop |
| M2/M3 fail-closed adapter | **FIXED** |
| M4 retake baselines post-adapter | **FIXED** |
| M6 content.sha256 rehash | **FIXED** (`jigsawbench check` pass) |
| Curriculum rebalance (match on TRAIN) | **DONE** — see `overnight-1102/SPLIT.md` |
| C0 mean 0.3438 | **INVALID** — do not cite |
| 9B held-out baseline | **DONE** `ap-Ry6bZoJKftdVi7KZUwPhg1` exact=0/10 oriented≈0.124 |
| Pilot T-arm GRPO | Launch14 FAIL (clip); **Launch15 in flight** `ap-EmR0iqosz9XFbyGbrDyA55` |

**H1 research note:** E1 oracle-prefill SFT is a design choice that injects behavior before tools-only GRPO. Keep identical across future arms; skill = held-out eval only.

### Live apps (02:04 ET)
- E1g3 DONE ok=True (`ap-1byg79IGHZE3rfumUsYmCf`).
- 9B EVAL baseline DONE oriented≈0.124 exact=0 (`ap-Ry6bZoJKftdVi7KZUwPhg1`).
- Launch14 Phase-B FAIL clipped_ratio=0.75 (`ap-JWZdMqFmG9evoMR9PmrsoB`).
- Launch15 RUNNING raised limits (`ap-EmR0iqosz9XFbyGbrDyA55`).
- 9B TRAIN baseline RUNNING (`ap-Nl4c2ruOrQRoSc4motR8Y2`).
- HEAD `58543fb17`. Training Phase B still **NO-GO** until positive-Δ.

