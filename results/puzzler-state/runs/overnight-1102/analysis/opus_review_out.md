I read all 12 inputs (launch17 was present). Below are the five sections you asked for. Nothing in the repo was changed.

---

## 1) Overclaims

| # | Quote (REPORT.md) | Why it isn't supported | Safer sentence |
|---|---|---|---|
| O1 | L119 "`frac_reward_zero_std=0.0` (all 12 steps had nonzero group std)" | In `launch18/reward_curve.json`, `reward_std` is `0.0` at epochs 0.1667, 0.4167, 0.6667 and 0.75. That is 4 of 12 steps, a fraction of 0.333. On those steps all G=4 rollouts got the same reward, so GRPO had zero advantage and no gradient. The `frac_reward_zero_std` metric looks broken, which also makes Launch17's `0.0` untrustworthy. | "4/12 steps had zero within-group reward std (no GRPO gradient); only ~8 steps updated the policy. The logged `frac_reward_zero_std=0.0` contradicts the per-step log and is under investigation." |
| O2 | L36 / L54 "Fail-closed vLLM sync gate ON for reportable runs" · "vLLM sync fail-closed GO" | In Launch18 the gate *failed* (`report_slim.ok=false`), yet the run was still evaluated and reported. A later recheck then overrode the failure. That is fail-open with a manual override, not fail-closed. | "The 9B in-run sync gate failed (VRAM floor). The run was reported anyway, based on a post-hoc fresh-container recheck of the final merged weights. The gate did not behave fail-closed in Launch18." |
| O3 | L139 "This is a **VRAM-utilization floor**, not evidence that weights failed to merge." / L141 "treat **sync_recheck** as authoritative for 9B" | The recheck only shows that the *final* `merged/` dir loads in vLLM and differs from base. It says nothing about whether rollout weights were synced *during* the 12 training steps. The in-run file has `trl_is_ratio_mean=0.500` and `trl_sampling_logp_difference_mean=0.071` (`sync_proof_after_recheck.json`). An importance ratio averaging ~0.5 instead of ~1 is a red flag for a sampler/trainer mismatch. | "The fresh-container recheck shows the final merged 9B weights load in vLLM and shift image logprobs slightly. It does not verify sync during training, and the in-run IS ratio (mean 0.50) is unexplained." |
| O4 | L55 "safetensors + image-logprob Δ **prove** merge" | `image_logprob_delta=0.000201` on a base value of about −0.0024 (`sync_recheck.json`). No base-vs-base noise floor was measured, so this delta could be bf16 or vLLM nondeterminism. The safetensors diff (110/333 visual keys changed) does show a weight change. | "The safetensors diff shows visual weights changed (110/333 keys). The image-logprob shift (2e-4) is consistent with a merge, but its noise floor has not been measured." |
| O5 | L58 "Reportable learning signal (2B) **GO** — Launch17 Phase-B PASS" | The Phase-B rule is "at least one step with reward max>0 or mean reward>0" (`phase_b_gate.rule`). Any policy that ever places one extra correct piece passes it. That is non-zero reward, not a learning signal. | "Launch17 shows non-zero reward is reachable (max 0.125). No upward trend and no improvement over the pre-GRPO policy have been shown." |
| O6 | L26–28 "GRPO vs E1-only CI **excludes 0**" (also Decision 3) | (a) This is the only contrast of the four that excludes 0, and the lower bound is +0.011 with no multiplicity correction. (b) The bootstrap treats 20 task×repeat cells as independent when there are only 5 tasks; resampling tasks would widen the CI. (c) Signs drives most of it: (0.583−0.167)×4/20 = 0.083 of the 0.107. My hand calculation of the ex-signs GRPO−E1 Δ from per-task means is ≈+0.029, and the report never shows it. (d) E1 scores below base, so GRPO>E1 may just be GRPO undoing SFT damage. | "GRPO−E1 = +0.107 [+0.011, +0.225] (row-level bootstrap; not clustered by task, not multiplicity-corrected). Most of it comes from the signs task, and E1 itself underperforms base, so this is consistent with GRPO recovering from E1 rather than gaining skill." |
| O7 | L110 "Launch17 — **2B tools-only GRPO**" / L113 "(no embedding drift)" | Setup (L65–66) says pilots load the E1 adapter, "same recipe for 2B and 9B", so Launch17 is E1-warm-started too. A cosine of ≈1.0 on one probe means no drift *on that probe*, not none at all. | "Launch17 — 2B E1-warm-started GRPO (tools-only harness). The vision probe shows no measurable embedding change (cosine≈1.0)." |
| O8 | L38 "E1 9B vision `lora_B` 110/110 nonzero" | No input file has this. The only "110" is `sync_recheck.json → n_visual_keys_changed=110` out of `n_visual_keys_compared=333`, measured on the E1+GRPO merged model. That cannot separate E1's contribution from GRPO's. | "The merged E1+GRPO model differs from base on 110/333 visual keys. The split between E1 and GRPO is not measured." |
| O9 | L37 / L53 "Exact generated-token training path … **GO**" (evidence: unit tests + check) | The only evidence is unit tests. On a real 9B run the in-run IS ratio is 0.50 and the logp difference is 0.071, which is the kind of number an exact token path should keep near 1 and 0. | "Exact-token path: unit-tested; on-run IS ratio (0.50) is unexplained, so this is pending." |
| O10 | L39 "Harbor dual-score wiring as designed" | Not demonstrated, and contradicted by the unresolved signs grader discrepancy (C1 below). | "Dual scores are logged; grader consistency on the signs episode is unresolved (see C1)." |

## 2) Missing caveats

- **C1: unresolved grader inconsistency on signs.** In `behavior_examples.json`, the *logged* `edit_board` call in `grpo_signs_r0.83` (not just the post-hoc dump) places P001(0,0), P003(0,1), P005(1,0), P006(1,1), P004(2,0), P002(2,1), all at rotation 0. That matches the `answer.grid` exactly, yet the logged reward is 0.833 (5/6) with exact=false. Per your rule, the logged 0.833 / exact=false stands. But the report frames this as "don't read the dump", when it should say an unexplained mismatch exists. Possible explanations:
  - A grader false negative.
  - The dump and the trace come from different episodes.
  - The submit was not processed: that trace has 1+21+1+1 = **24 tool calls = max_turns**, and the GRPO arm has 1 `max_turns` stop (`sealed_comparison.json → grpo.stop_reasons`).

  Under AGENTS.md this has to be resolved before the grader is "GO".
- **C2: 58% of training completions were clipped.** `behavior_trace.json → early.clipped = late.clipped = 0.583`. Most training rewards come from truncated episodes, so the length limits are binding.
- **C3: no reward trend.** Early 0.042 → late 0.069 over 3-step windows, with zeros at steps 8–9 and per-step noise (std ~0.08–0.17) larger than the change. Twelve steps (≈8 effective, see O1) is not a finished skill run.
- **C4: pseudo-replication.** Effective n is 5 tasks, not 20. Repeats within a task are correlated, and pairing by repeat index is arbitrary unless the seeds were matched. All paired CIs are likely too narrow.
- **C5: the sealed set has been looked at repeatedly.** Base has been run ×2 and ×4, and three arms have been evaluated. Decision 5 and Next-exp 1 ("signs-excluded primary") would pick the primary metric *after* seeing sealed results. A primary metric chosen that way is not pre-registered. Freeze it before any E2 look, or refresh the sealed set.
- **C6: train/eval task-family overlap.** EVAL has 1 match task (signs) and 4 assemblies. TRAIN has 3 match tasks and 2 assemblies. The only task that moved is the one family heavily trained on, so the gain is closer to in-family transfer than held-out generalization.
- **C7: thinking OFF in training, ON in eval, and prefill 0.5 in training vs none in eval.** This distribution shift isn't listed in Caveats.
- **C8: provenance.** `launch18/sync_proof.json` was overwritten with the recheck payload (SYNC_PROVENANCE `note`), which breaks the never-rewrite rule. `sync_recheck.json` points at `/out/grpo_smoke/Qwen_Qwen3.5-9B/merged` and records no adapter sha, so nothing ties it to `adapter_trained_sha 9300bb09…`. The sealed-eval JSONs given to me also carry no adapter sha.
- **C9: behavior evidence is two top-reward episodes with no base or E1 traces.** Nothing about "harness shapes behavior" can be attributed to GRPO from these.
- **C10:** The 1 `max_turns` stop in each of GRPO and E1 (0 in base) isn't mentioned. Tool failure rate was 5–7% during training.
- **C11:** The C0 0.3438 invalidation should cite the fix commit and the bug's evidence. Its INVALID label is correct and stays.

## 3) Numbers that don't match the cited JSON

| Report | JSON | Issue |
|---|---|---|
| L119 `frac_reward_zero_std=0.0` "(all 12 steps had nonzero group std)" | `launch18/reward_curve.json[].reward_std`: 4 zeros | Direct contradiction (0 vs 0.333) |
| L107 GRPO−base [−0.011, +0.139] vs L24 [−0.012, +0.140] | `signs_ablation.json → grpo.paired_all.ci95` = [−0.0109, 0.1388]; `sealed_comparison.json → paired.grpo_vs_base.oriented_delta.ci95` = [−0.0117, 0.1398] | Same contrast, two CIs. The bootstrap seems to be unseeded, so it won't reproduce exactly in a fresh process. |
| L108 E1−base [−0.150, +0.014] vs L25 [−0.152, +0.016] | `signs_ablation.json → e1.paired_all.ci95` vs `sealed_comparison.json → paired.e1_vs_base…ci95` | Same issue |
| L38 "lora_B 110/110 nonzero" | `sync_recheck.json → merged_vision_safetensors_delta.n_visual_keys_changed=110 / n_visual_keys_compared=333` | Different quantity and a different model (merged GRPO, not E1) |
| L91 EVAL ×2 CI [−0.036, 0.283] | no JSON supplied | A percentile bootstrap of non-negative scores can't go below 0, so this is a different CI method (or a bug). Unverifiable. |
| L93 TRAIN 0.377 [0.197, 0.556], n "—"; L40 "24GB"; budget table | no JSON supplied | Unverifiable from these inputs |
| L141 "`sync_proof_after_recheck.json` = original FAIL" | SYNC_PROVENANCE confirms | Correct, but the filename says the opposite of what the file holds. Rename it. |

Spot-checks that do match: headline arm means and CIs, GRPO−E1 CI, per-task table, ex-signs Δs, Launch18 rewards, early/late stats, vision_delta_max, cosine, recheck delta, VRAM numbers, baseline app ID.

## 4) GO/NO-GO rows that are too generous

| Row | Current | Should be | Reason |
|---|---|---|---|
| vLLM sync fail-closed | GO | **NO-GO at 9B** (GO at 2B only) | In-run gate failed, run was reported anyway, IS ratio 0.50 (O2, O3) |
| Memory @ chosen lens | GO | **NO-GO at 9B** | The in-run vLLM couldn't start (33.16 GiB free < 35.63 GiB needed) |
| Limits / sampling | GO | **CONDITIONAL** | 58% of completions clipped (C2) |
| Grader dual scores | GO | **HOLD** | Signs 6/6 placement vs logged 0.833 is unresolved (C1) |
| Exact token IDs train path | GO | **CONDITIONAL** | Unit tests only; on-run IS ratio unexplained (O9) |
| Vision LoRA updates + reach vLLM | GO | **GO (weights change) / UNPROVEN (reaches rollouts)** | Final merge yes; in-training sync unverified; logprob Δ has no noise floor (O4) |
| Reportable learning signal (2B) | GO | **Rename: "non-zero reward reachable"** | The Phase-B rule is trivially weak (O5) |
| Reportable 9B pilot | GO (pilot only) | **Pipeline smoke only — not reportable** | Fails its own gate; 4/12 zero-gradient steps; reward computed on clipped episodes |
| Sealed split | GO | **GO with caveat** | Repeated looks plus post-hoc metric choice (C5); family overlap (C6) |

## 5) Verdict

By 9AM the honest claims are these. The C0 0.3438 number is INVALID. A valid 9B sealed baseline is 0.102 [0.021, 0.212] oriented, 0/20 exact (row-level bootstrap). The end-to-end pipeline runs at 9B: oracle-prefill E1 SFT with gradient checkpointing, a 12-step E1-warm-started GRPO pilot (not cold tools-only), a vision LoRA whose final merged weights differ from base and load in a fresh vLLM, and sealed evals of three arms. On the sealed set:

- No arm solved any instance exactly.
- GRPO−base is +0.053 with a CI that includes 0, so it is not a significant win.
- Almost all of that gap is the single signs task, where the logged GRPO score includes an episode whose placements match the answer key but scored 0.833 / exact=false. That grader discrepancy is open, and the logged reward stands.
- E1 alone is worse than base.
- GRPO−E1 excludes 0 only under a non-clustered, uncorrected bootstrap. It is best read as recovery from E1, not skill gain.
- Probe cosine ≈1.0 means no evidence that the vision encoder learned anything.

The pilot cannot be called a finished skill run or a learning-signal result. Four of 12 steps had no GRPO gradient (the logged `frac_reward_zero_std=0.0` contradicts the per-step log), 58% of completions were clipped, the in-run 9B sync gate failed with an unexplained IS ratio of 0.50, and reward shows no trend. Before signing off on E2, fix:

1. The `frac_reward_zero_std` metric.
2. The signs grader discrepancy.
3. In-run 9B sync and the IS ratio.
4. Seeded, task-clustered CIs.
5. A primary metric frozen before the next sealed look.

Also record the 9B memory headroom and clipping limits as NO-GO / conditional for now.
