I've read the bundle and confirmed it matches REPORT.md; here is the review.

## Overclaims

| Quote from REPORT.md | Why the JSONs don't support it | Safer replacement |
|---|---|---|
| "Sealed GRPO eval used that adapter after the recheck." | `sync_recheck.json` checked `merged_dir: /out/grpo_smoke/…/merged`. The GRPO eval pin loaded `adapter_dir: …/adapter_trained`, which is a different artifact. No recheck timestamp exists, so "after" is not shown. Whether vLLM applies the **vision** LoRA when serving an unmerged adapter is also not shown. | "The recheck validated `merged/`. Sealed GRPO eval loaded `adapter_trained/`. The JSONs don't show that the two match, that the vision LoRA was active at eval, or the order of the two runs." |
| "Same eval code path — **yes** … no eval-loop behavior change" | None of the pins has a commit field. The base pin is keyed `base_from_grpo_stale_C0_REPORT_mean0.102`, so it was read from a file labelled stale. | "Pins match on sampling, limits and thinking. Code identity across `7e1c07130`→`0e431f49b` is asserted from a diff, not recorded in the pins. The base pin came from a file labelled stale." |
| "Differ only by adapter — **yes**" | Not shown. Eval code commits differ (per the report), start times differ by about 2 hours, there is no seed, and the base pin source is "stale". | "Recorded config fields differ only by `adapter_dir`. Other differences (commit, time, RNG) are not controlled." |
| "E1 + GRPO Launch18 (12 steps) … `adapter_trained` (from Launch18 merge)" | The path is a generic `/out/grpo_smoke/…`. No hash or app ID in the pin ties it to `ap-sZdWOlHDn2Du3ecoyOQuRI`. | "Adapter at `/out/grpo_smoke/…/adapter_trained`, assumed to be Launch18 output. Not hash-verified." |
| "Fresh-container recheck of **final** `merged/` — **Passed**" (and "sync_proof.ok: true") | The gate passed on a logprob delta of 2.0e-4 with no measured noise floor. `supporting_same_dim_embed_changed: false` is left out of the report. The 110 changed visual keys are measured against **base**, so they include E1 SFT's vision LoRA and can't be credited to GRPO. | "The recheck shows merged weights differ from base and load in vLLM. It does not separate GRPO from E1 changes, and the 2e-4 logprob delta has no noise floor. Treat the result as 'loads', not 'sync verified'." |
| "Our Modal / TRL loop uses **oriented_accuracy as the RL reward**." | `launch18_slim.phase_b_gate.rule` says "positive Δ over prefill", and the note says "shared-prefill **delta** reward". So the train reward is a delta over the prefill, not raw oriented accuracy. | "The train reward is the oriented-accuracy delta over a shared prefill. It is on a different scale from the sealed-eval oriented accuracy." |
| "Fixed before overnight; that number is void." | No JSON records that the fix is in the base eval's code or that board state was reset. | "The fix is reported but its presence in the base eval run is not shown in the pins." |
| "`importance_sampling_ratio/mean` often ~0.25–0.75 … `clipped_ratio` often 0.25–1.0" | The review inputs hold only the final step (`IS mean 0.50`, `clipped_ratio 0.5`). The ranges come from a step log that isn't in the inputs. The report also leaves out **`IS min = 2.67e-28`**. | "Final step: IS mean 0.50, **IS min 2.7e-28**, clipped_ratio 0.50. Per-step ranges are from the step log, which isn't attached." |
| "The GRPO − E1 gap that excludes 0 is fragile: E1 mean is **unusually** low" | Nothing in the JSONs defines "usual" for E1. The E1 drop is the measured result (−0.054). Calling it unusual reads it as an outlier, but SFT may simply have hurt the model. | "E1 SFT scored below base (Δ −0.054, CI includes 0). GRPO−E1 may only reflect recovery from SFT damage." |
| "Exact-token / `environment_factory` train path — **GO** (Per readiness)" | No evidence in the review inputs. | "Not verified in this report. Carried over from readiness." |
| "Same-config three-arm eval — **GO**" | Depends on the unverified code identity, the stale base pin, and vision-LoRA serving (see above). | "**CONDITIONAL**: config fields match. Code, adapter provenance and vision-LoRA serving are not verified." |
| "Assemblies stay near floor on every arm." | `assembly-t06` is 0.094 / 0.062 / 0.156, which is not floor. | "Three of four assemblies are near floor. `t06` is low but nonzero (n=4 per cell)." |
| "Sealed EVAL = 5 **held-out** tasks" | Nothing shows these tasks were excluded from the E1 SFT data or the Launch18 train set. | "Five sealed tasks. Disjointness from the E1/GRPO training tasks is not shown." |

## Missing confounds

- **Eval artifact differs from the rechecked one.** The eval loaded `adapter_trained`; the recheck validated `merged/`. If vLLM ignores the vision-tower LoRA in adapter mode, the eval measured an LM-only policy.
- **Vision change can't be attributed.** E1 SFT also trained a vision LoRA. The 110/333 changed keys, the L2 0.0088 and the logprob delta are all merged-vs-base, so how much came from GRPO is not shown.
- **Off-policy training.** Final-step IS mean is 0.50 and min is 2.7e-28. Together with the failed in-run sync, the samples were likely drawn from stale or different weights than the ones being trained. The 12 updates may not be on-policy GRPO at all. The report calls this "concerning" but still allows CONDITIONAL.
- **Clipping.** Half the final-step completions were cut at 8192 tokens, so the reward is computed on truncated trajectories.
- **Train and eval are different setups.** Train used 24 turns, 8k tokens per turn, 16k context, thinking OFF, and a delta-over-prefill reward. Eval used 128 turns, 32k, 131k, thinking ON, and raw oriented accuracy from scratch. The train reward curve says nothing about eval behaviour.
- **No GRPO-from-base arm.** GRPO−base mixes E1 and GRPO effects. The clean contrast for the 12 RL steps is GRPO−E1, the one the report calls fragile.
- **E1 regression is a result, not an anomaly.** Oracle SFT lowered the mean, most clearly on signs (0.375 → 0.167). Possible causes (thinking mode during SFT, format shift) are not examined.
- **Signs dominates every contrast.** About 79% of GRPO−base (0.208×4/20 = 0.042 of 0.053) and about 78% of GRPO−E1 (0.417×4/20 = 0.083 of 0.107) come from 4 signs episodes per arm. No excluding-signs ablation was run for GRPO−E1.
- **Pairing without seeding.** Pairing by episode index without a shared seed adds no variance reduction. The paired CIs are effectively unpaired comparisons presented as paired.
- **Unexamined max_turns episodes.** One E1 and one GRPO episode hit max_turns, and their rewards aren't reported.
- **Stale base pin.** The base pin is labelled stale, and there is no proof the contamination fix was in the base eval's code.
- **Fail-open sync with a manual override** let eval proceed after `report.ok=false`.
- **Learning-signal control missing.** The JSON note says nonzero group std counts as policy signal only if a do-nothing floor shows `frac_reward_zero_std==1`. That control was never run.
- **Suspicious logging.** `n_groups: 2`, yet the per-step `frac_reward_zero_std` is only ever 0.0 or 1.0, never 0.5. Together with the top-level bug, the learning-signal logging is unreliable beyond the one field the report flags.

## Statistical errors

- **Clustering ignored.** The 20 episodes are 5 tasks × 4 repeats, and the per-task means vary widely (0.008 to 0.583). An iid bootstrap over episodes treats them as 20 independent units. The effective sample size is closer to the number of tasks, so every CI is too narrow, the GRPO−E1 one included.
- **Multiple comparisons.** Three pairwise contrasts plus two signs ablations, with no correction. The GRPO−E1 lower bound is +0.011. Whether a Bonferroni or Holm-adjusted interval still excludes 0 is not shown, and it is unlikely given how close the bound is.
- **Unstable bootstrap.** The same contrasts give different CIs in two files: GRPO−base is [−0.0117, 0.1398] in `sealed_comparison` and [−0.0109, 0.1388] in `signs_ablation`. With a margin of 0.011 on GRPO−E1, resampling noise matters, and no seed or resample count is recorded.
- **Percentile bootstrap at n=20** on bounded, zero-heavy, skewed data undercovers.
- **Exact CI [0, 0]** is a degenerate bootstrap output. For 0/20 the 95% upper bound is about 0.17 (Clopper–Pearson). Any "0/20 on every arm" claim should carry that bound, not imply a rate of zero.
- **Excluding-signs ablation leaves n=16 in 4 clusters.** The +0.014 [−0.031, +0.072] result is uninformative, not evidence of no effect. The signs-only cell is n=4 per arm, and its "+0.21" can't support anything either.
- **The headline mixes inference and noise.** Marking GRPO−E1 "CI excludes 0? yes" in bold invites a significance reading that the design can't support.
- **Phase-B gate.** The report correctly says the gate only shows nonzero reward. But "passed" next to "4/12 zero-std" still suggests learning. The reward series shows no trend (first 6 steps average about 0.049, last 6 about 0.069, 12 noisy points), there's no floor control, and IS ratios are about 0.5. There is no evidence that the policy improved during training.
- **Cosine ≈ 1.00000024** is above 1, which means float rounding. Also, "12 × 5e-6 is expected to be underpowered" is an a-priori argument, not a measurement.

## Verdict

**READY AFTER EDITS.** The negative headline ("no confirmed lift; do not treat as positive") is honest and should stay. The edits below are still needed before 8am:

1. Replace "Sealed GRPO eval used that adapter after the recheck" with the merged-vs-adapter distinction, and state that vision-LoRA serving in vLLM adapter mode is unverified.
2. Downgrade "Same-config three-arm eval" from GO to CONDITIONAL. Name the stale base pin key and the missing commit fields in the pins.
3. Add `IS min = 2.67e-28` and `supporting_same_dim_embed_changed: false`. Mark the IS and clip ranges as coming from the step log, which isn't attached.
4. Fix the reward description: the train reward is a delta over the shared prefill, not raw oriented accuracy.
5. Replace "E1 mean is unusually low" with "E1 SFT regressed vs base. GRPO−E1 may only be recovery." Add the ~78% signs share of GRPO−E1.
6. Add a stats caveat: the iid bootstrap ignores the 5-task clustering, there is no multiple-comparison correction, bootstrap CIs differ between files, and exact 0/20 has a 95% upper bound of about 0.17.
7. Drop "held-out" or back it up. Change "Exact-token path GO" to "not verified here". Soften "assemblies near floor" for `t06`.
8. State that the vision deltas are merged-vs-base and include E1's changes.

## Must-fix before next train

1. **Fail-closed in-run sync.** Abort if the merge→vLLM sync fails, and record a per-step weight hash on both trainer and sampler.
2. **Find the cause of IS ≈ 0.5 (min about 1e-28)** and require IS mean ≈ 1 on a smoke run before any longer train.
3. **Evaluate the exact artifact that was verified.** Either eval `merged/` or prove adapter-mode vLLM applies the vision LoRA. Hash-link the adapter to its training app ID in the eval pin.
4. **Write commit SHA, adapter hash, RNG seed and contamination-fix version into every eval pin.** Re-run the base eval if its pin can't be confirmed as non-stale.
5. **Run the do-nothing / shared-prefill floor control** so `frac_reward_zero_std` can be read as a learning signal. Fix the top-level `frac_reward_zero_std` logging bug and the 0/1-only per-step values.
6. **Add arms and power.** Add a GRPO-from-base arm (or E1 with an identical eval) plus a vision-delta measurement of GRPO against the E1 checkpoint. Increase repeats and tasks so non-signs assemblies carry the power. Use a task-clustered bootstrap with a fixed seed and Holm correction.
7. **Reduce train-time clipping** (raise the 8192 per-turn cap or the context) or match train and eval think/limit settings, so the train reward is relevant to eval.
8. **Investigate the E1 SFT regression** (especially signs 0.375 → 0.167) and confirm the sealed tasks are disjoint from the SFT and GRPO training data.
