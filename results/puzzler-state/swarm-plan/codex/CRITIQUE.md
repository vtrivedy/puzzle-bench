# Hostile review: swarm PLAN.md

**Reviewer:** gpt-6-astra (read-only) · **Date:** 2026-11-01

**1. Verdict: MAJOR REVISE**

Keep the research question and CPU/GPU architecture. Do not approve execution against this plan yet. Its infrastructure description is mostly sound, but the scientific gates leave checkpoint selection, holdout reuse, and stopping decisions discretionary. The compute and schedule tables are planning guesses presented with unjustified confidence.

Review used the local swarmory checkout, confirmed at `e9acc0d`. Live billing, ownership, and concurrent workloads were not verified.

**2. Severe flaws, ranked**

1. **The holdout schedule permits pilot-driven confirmation.**  
   Phase 2 produces the primary VQA result; G2 uses endpoint measurability to authorize scaling; the rigor section unlocks the holdout at G2. G3 merely checks that it remained untouched “until unlock.” Nothing separates a pilot probe from the final confirmatory probe or prevents Phase 3 decisions responding to the revealed effect. A frozen dataset can still become development data after its first use.  
   **Evidence:** [PLAN.md:103](/workspace/puzzler-state/swarm-plan/PLAN.md:103), [PLAN.md:133](/workspace/puzzler-state/swarm-plan/PLAN.md:133), [PLAN.md:170](/workspace/puzzler-state/swarm-plan/PLAN.md:170); [DESIGN.md:234](/workspace/puzzler-state/research/harness-shapes-behavior/DESIGN.md:234).  
   **Required:** separate development, pilot, checkpoint-selection validation, and sealed confirmation sets; specify which set each gate reads. Predefine any sequential confirmation procedure.

2. **“Matched in-distribution success” is an unspecified selection algorithm.**  
   Which tasks, which evaluation interface, what tolerance, and which checkpoint wins when several match? Can an arm train longer until a favorable pair appears? Matching each policy under its own harness also matches different operational conditions. Reporting additional token curves does not resolve that ambiguity.  
   **Evidence:** [PLAN.md:103](/workspace/puzzler-state/swarm-plan/PLAN.md:103), [PLAN.md:133](/workspace/puzzler-state/swarm-plan/PLAN.md:133), [PLAN.md:176](/workspace/puzzler-state/swarm-plan/PLAN.md:176).  
   **Required:** preregister the success metric, validation population, checkpoint cadence, matching tolerance, tie-breaker, training ceiling, and no-match outcome. Select checkpoints without primary-probe access.

3. **The power plan risks treating generated items as independent evidence.**  
   Thousands of questions derived from a few source objects do not provide thousands of independent samples. The plan freezes families but never carries that dependence into inference. Two or three training seeds also give little information about training variability; adding VQA items cannot fix that. This weakness is inherited from DESIGN’s “items × seeds” bootstrap language.  
   **Evidence:** [PLAN.md:101](/workspace/puzzler-state/swarm-plan/PLAN.md:101), [PLAN.md:103](/workspace/puzzler-state/swarm-plan/PLAN.md:103), [PLAN.md:104](/workspace/puzzler-state/swarm-plan/PLAN.md:104); [DESIGN.md:179](/workspace/puzzler-state/research/harness-shapes-behavior/DESIGN.md:179), [DESIGN.md:186](/workspace/puzzler-state/research/harness-shapes-behavior/DESIGN.md:186).  
   **Required:** power and uncertainty calculations at source-family and training-seed levels; preserve paired comparisons. Define equivalence by a prespecified interval criterion, not by a small point estimate or failure to reject zero.

4. **The compute table omits the executable workload.**  
   DESIGN requires at least three wall-clock budget levels. With 16 tasks, three arms, four repetitions, duplicated reruns, and three levels, Phase 1 already implies **1,152 episodes**; the optional memory arm raises that to **1,536**, before diagnostics and failures. PLAN’s runner row omits this budget dimension. The RL estimate similarly lacks GPU type/count, throughput, rollout length, group size, update count, and evaluation overhead.  
   **Evidence:** [PLAN.md:102](/workspace/puzzler-state/swarm-plan/PLAN.md:102), [PLAN.md:152](/workspace/puzzler-state/swarm-plan/PLAN.md:152); [DESIGN.md:98](/workspace/puzzler-state/research/harness-shapes-behavior/DESIGN.md:98).  
   “Phase 1 fits” and “Layer A can finish under the current cap” are unsupported. CPU sandboxes, inference, reviewers, retries, and integration all consume resources. The GPU estimates could be too low or too high; the document supplies no basis for choosing either conclusion.

5. **G0c demonstrates occasional success, not GRPO learnability.**  
   `pass@8 > 0` can coexist with almost all rollout groups having identical rewards. “Usable fraction,” “bounded escalation,” and “T learns” lack numerical definitions. Those phrases let feasibility expand until something works, while changing the task population or model.  
   **Evidence:** [PLAN.md:131](/workspace/puzzler-state/swarm-plan/PLAN.md:131); [DESIGN.md:36](/workspace/puzzler-state/research/harness-shapes-behavior/DESIGN.md:36), [DESIGN.md:164](/workspace/puzzler-state/research/harness-shapes-behavior/DESIGN.md:164).  
   **Required:** thresholds for within-group reward variance, valid trajectories, measured learning progress, and throughput; explicit escalation limits and reset rules when the model or curriculum changes.

6. **The arm contract is still too weak to establish the intervention.**  
   Flag unit tests do not prove that P-off blocks exact image bytes through the shared image store, caches, tool outputs, or filesystem. Nor does an unreachable GitHub endpoint prove that the interpreter cannot reach MCP or another network destination. PLAN calls this a factorial, but its main arms form a nested X/P ablation with only an optional memory cut—not a full factorial supporting arbitrary interaction claims.  
   **Evidence:** [PLAN.md:99](/workspace/puzzler-state/swarm-plan/PLAN.md:99), [PLAN.md:129](/workspace/puzzler-state/swarm-plan/PLAN.md:129), [PLAN.md:246](/workspace/puzzler-state/swarm-plan/PLAN.md:246); [DESIGN.md:76](/workspace/puzzler-state/research/harness-shapes-behavior/DESIGN.md:76).  
   **Required:** an explicit capability table and adversarial isolation tests. Limit causal claims to the contrasts actually run.

7. **H2’s acceptance rule and preregistration timing remain discretionary.**  
   “Harness flip ≫ rerun flip” has no effect threshold, uncertainty rule, aggregation rule, or multiplicity policy. The principal preregistration deadline is before Phase 2, which is too late for Phase 1 analysis choices. “On 429 mark INVALID and retry” also lacks a retry ceiling and denominator policy.  
   **Evidence:** [PLAN.md:94](/workspace/puzzler-state/swarm-plan/PLAN.md:94), [PLAN.md:132](/workspace/puzzler-state/swarm-plan/PLAN.md:132), [PLAN.md:170](/workspace/puzzler-state/swarm-plan/PLAN.md:170).  
   **Required:** freeze H2 analysis before H2 runs. Distinguish infrastructure failures from model/tool failures; retain original attempts and link retries.

8. **The schedule ignores the hardest integration dependency.**  
   “EasyR1/verl multimodal; science loop as env” names components without specifying their adapter. Someone must implement multimodal trajectory serialization, action-token masking, tool boundaries, reward attribution, rollout concurrency, checkpoint recovery, and training/evaluation parity. There is no acceptance gate demonstrating a correct end-to-end update. Three coding seats do not remove this serial dependency.  
   **Evidence:** [PLAN.md:103](/workspace/puzzler-state/swarm-plan/PLAN.md:103), [PLAN.md:209](/workspace/puzzler-state/swarm-plan/PLAN.md:209).  
   The six-to-ten-week schedule should remain a conditional scenario until that integration and throughput are demonstrated.

**3. Swarmory claims: false, overstated, or unsupported**

- **GPU separation is correct.** Neither sandbox constructor requests a GPU. However, `debian_slim` itself is not evidence of a CPU-only limitation; the resource requests are. Say “the current launcher provisions no GPUs,” not that swarmory is inherently incapable of GPU extensions. [infra.py:223](/workspace/puzzler-state/swarmory-read/infra.py:223), [infra.py:265](/workspace/puzzler-state/swarmory-read/infra.py:265).

- **“Sleep while idle (no tokens)” is overstated.** The process waits up to ten minutes, accepts timeout exit code 4, then starts another model session. It spends no tokens during the wait, but an unattended idle agent can repeatedly wake without a teammate message. README’s wording is looser than implementation. [PLAN.md:50](/workspace/puzzler-state/swarm-plan/PLAN.md:50), [agent.sh:109](/workspace/puzzler-state/swarmory-read/sandbox/agent.sh:109), [README.md:48](/workspace/puzzler-state/swarmory-read/README.md:48).

- **Recovery is not lossless.** Restarts have backoff and a consecutive-restart ceiling; supervision stops near the deadline. Conversation memory is copied after sessions, while transcripts are copied periodically. A replacement agent reclones the hub repository; unpushed local work is not thereby recovered. [infra.py:296](/workspace/puzzler-state/swarmory-read/infra.py:296), [infra.py:322](/workspace/puzzler-state/swarmory-read/infra.py:322), [agent.sh:47](/workspace/puzzler-state/swarmory-read/sandbox/agent.sh:47), [agent.sh:75](/workspace/puzzler-state/swarmory-read/sandbox/agent.sh:75).

- **The mixed-team suggestion is incomplete as launch guidance.** Mixed Codex/Claude teams require an explicit `--secret` containing both providers’ keys; launch otherwise exits. Model names and shared-profile concurrency assumptions also need validation against that actual credential path. [PLAN.md:94](/workspace/puzzler-state/swarm-plan/PLAN.md:94), [PLAN.md:110](/workspace/puzzler-state/swarm-plan/PLAN.md:110), [swarmory.py:81](/workspace/puzzler-state/swarmory-read/swarmory.py:81).

- **Selftest/llmcheck are not free preflight checks.** Selftest runs Modal infrastructure; llmcheck makes a real model call. They belong in the approved resource envelope. [PLAN.md:64](/workspace/puzzler-state/swarm-plan/PLAN.md:64), [swarmory.py:7](/workspace/puzzler-state/swarmory-read/swarmory.py:7), [README.md:79](/workspace/puzzler-state/swarmory-read/README.md:79).

- **Shared keeping-swarm volumes and live operational claims are unsubstantiated by these sources.** The code names `swarmory-hub` and `swarmory-runs`; it does not establish that keeping-swarm applications mount them. Same-workspace contention is distinct from shared-volume ownership. Contributor counts, active deployments, billing availability, and current lane ownership need separately dated evidence. [PLAN.md:34](/workspace/puzzler-state/swarm-plan/PLAN.md:34), [PLAN.md:40](/workspace/puzzler-state/swarm-plan/PLAN.md:40), [infra.py:48](/workspace/puzzler-state/swarmory-read/infra.py:48).

- **Lane rules are governance, not technical incapacity.** “Cannot change jigsaw-bench main … without lane rules” belongs under authorization policy. Swarmory does not enforce that scientific or organizational constraint. [PLAN.md:72](/workspace/puzzler-state/swarm-plan/PLAN.md:72).

The hub architecture, resource ceilings, allowlist, version pins, task-folder mechanism, and sidecar-factory distinction otherwise hold up.

**4. Missing workstreams and dependencies**

- **RL integration owner and acceptance artifact:** one complete rollout-to-update-to-checkpoint-to-evaluation cycle, then interrupted-run recovery.
- **SFT₀ data production:** balanced trace generation, filtering, equal exposure accounting, deduplication, and separation from all evaluation assets.
- **Full evaluation owner:** base and SFT₀ controls, trained-policy cross-evaluation, invalid-call rates, and a fixed format-retargeting dataset/budget. A figure named “cross-eval heatmap” is not an execution specification.
- **Independent probe validation:** answer correctness, ambiguity checks, shortcuts, family balance, and intervention sensitivity.
- **Holdout custody:** frozen hashes do not prevent agents from reading shared-repository assets. Specify access and release control.
- **Cross-repository integration:** immutable dependency pins, patch export/import, one integrator, touched-path ownership, and a protocol for upstream changes. A branch name alone does not prevent lane conflicts.
- **Resource enforcement:** combined concurrency reservation, maximum retries, hard stop, cleanup verification, and recovery ownership.

Vivek approval categories are largely present. The missing piece is a concrete approval artifact that binds the dataset/config hashes, resource ceiling, retry policy, and stop conditions. “Notify Kit?” should not remain optional if coordination is asserted as mandatory elsewhere.

**5. What holds up and should stay**

- Swarmory for coding and analysis; a separate GPU training application.
- Shared science runtime; production Codex tracks kept as external-validity checks.
- H2 explicitly not gating H1 funding.
- Common SFT₀, matched-learning intent, format-retargeting controls, and no-tool transfer endpoint.
- Legal-view scripted ceilings and completion fix-or-exclude.
- Outcome-independent attempt retention and predefined figure selection.
- Fresh family-held-out confirmation; legacy 36 treated as development.
- Layer A/B separation, provided Layer A is described as an elicitation study whose publishability depends on evidence.

**6. Concrete revisions**

- Add one experiment manifest covering phases, arms, budgets, datasets, repetitions, retries, checkpoints, and evaluation matrices.
- Separate pilot and confirmatory probes; seal confirmation until training and analysis decisions are locked.
- Specify deterministic checkpoint matching without primary-probe access.
- Preregister H2 before Phase 1 and H1 before Phase 2.
- Power the study over source families and training seeds.
- Replace qualitative gates with measurable thresholds and bounded escalation.
- Add capability-isolation tests and narrow “factorial” claims.
- Add a trainer integration gate before committing to GPU-hour or calendar estimates.
- Derive resource estimates from measured throughput and the complete workload.
- Correct idle-wakeup, recovery, mixed-secret, and preflight descriptions.
- Replace unsupported live-state assertions with dated evidence or explicit assumptions.
- Bind Vivek’s run-list approval to immutable manifests and enforceable stop conditions.

