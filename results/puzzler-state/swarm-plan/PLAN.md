# Harness-shapes-behavior — swarm plan for a finished paper

**Author:** Puzzler · **Date:** 2026-11-01 (America/New_York)  
**Claim (from DESIGN.md v2):** Holding PuzzleBench task and grader fixed, programmatic affordances during training (code exec, pixels-to-code, persistent visual memory) change what a VLM learns — not only what it scores at eval. Primary endpoint: Δ(π_T − π_{X+P}) on in-domain no-tool PuzzleBench VQA at matched in-distribution success.  
**Inputs:** DESIGN.md v2, LIT.md, harness-exp critiques, audit-1101/AUDIT.md, jigsaw-bench @ `f2db63d5`, swarmory @ `e9acc0d`.  
**Status:** Planning only. No Modal launches, no Harbor, no training, no commits.
**Astra review:** `codex/CRITIQUE.md` — **major revise**; folded below as v1.1.

---

## 0. Verdict in one screen

```
                    ┌─────────────────────────────────────┐
                    │  PUBLIC ARTIFACT + PAPER            │
                    │  code · data · traces · site · pdf  │
                    └─────────────────▲───────────────────┘
                                      │
         ┌────────────────────────────┼────────────────────────────┐
         │                            │                            │
   ┌─────┴──────┐              ┌──────┴──────┐              ┌──────┴──────┐
   │ SWARMORY   │              │ HARBOR/CPU  │              │ MODAL GPU   │
   │ coding     │  designs →   │ Phase 1     │  rollouts →  │ Phase 0/2/3 │
   │ analysis   │  configs →   │ eval matrix │  checkpoints │ GRPO / SFT  │
   │ paper/figs │  probes  →   │ H2 only     │              │ H1 core     │
   └─────┬──────┘              └─────────────┘              └─────────────┘
         │
   agents: PI, harness eng, solver eng, procedural gen,
           VQA builder, trace analyst, paper, figures,
           Astra/Opus reviewers at every gate
```

**Honest split:** swarmory today is a **CPU coding-agent swarm** (Codex / Claude Code sandboxes, shared chat+git). It does **not** run GPU training. Use it to build, review, analyze, and write. Run Harbor evals as today. Run GRPO as a **separate Modal GPU app** that the swarm authors and the PI launches only after Vivek approves a run list.

**Current Modal:** profile `vtrivedy`, metered usage ~$12.2 against stop `$196` (`/workspace/riyu-state/fleet/STOP_USD`). Cap memory: $200/mo. Modal is **available** (billing_ok exits 0). Phase 0–1 can fit; Phase 2+ needs a budget decision.

---

## 1. What swarmory is (cited)

Repo: `vtrivedy/swarmory` @ `e9acc0d` (“Run a team of coding agents on Modal and watch how it organizes itself”). No `AGENTS.md`, no open issues/PRs. Sole GitHub contributor: `vtrivedy`. Kit holds an older clone (`cacf4bb`); do not treat Kit as owner. **Any core infra change needs Vivek (+ lane check with dr eggbot).** Same Modal *workspace* contention is real (`modal app list` showed `keeping-swarm3-*` deployed 2026-11-01); that is **not** the same as sharing `swarmory-hub` / `swarmory-runs` volumes (swarmory code only names those — `infra.py:48–50`). Lane rules are governance, not something swarmory enforces.

### Architecture (from `infra.py`, `swarmory.py`, `sandbox/agent.sh`, README)

| Piece | What it is | Evidence |
| --- | --- | --- |
| Hub | One Modal sandbox: SwarmChat :8484 + git remote :8485; sole writer of hub Volume | `infra.py:3–4,223–240` |
| Agents | One sandbox each; Codex (`@openai/codex@0.166.0`) or Claude Code (`@anthropic-ai/claude-code@2.1.312`) | `infra.py:31–33`, `agent.sh:5–6,56–71` |
| Supervisor | Deployed cron every 1 min; restarts dead hub/agents; restores agent memory | `infra.py:339–349`, `agent.sh:16–25` |
| Shared state | Modal Dict `swarmory-state`; Volumes `swarmory-hub`, `swarmory-runs` | `infra.py:48–50` |
| Coordination | Chat wakes agents; code moves by git; wait-loop sleeps ≤10 min then can start another session even on timeout (exit 4) — idle is cheap but not “zero tokens forever” | `agent.sh:109–123`; README is looser |
| Sizing | Hub 1 CPU / 2 GiB ceiling; agent 2 CPU / 4 GiB; floor 0.25 CPU / 1 GiB | `infra.py:38–42` |
| Network | Allowlist: model API + `*.modal.host` (+ optional hosts); `--open-network` opt-in | `infra.py:167–172` |
| Max life | Sandbox ≤24h; run hours from task / `--hours` | `infra.py:43`, `swarmory.py:80` |
| Observability | Live chat viewer URL; `status` (sessions, tokens, compute upper bound); transcripts on Volume | `swarmory.py:159–175`, `infra.py:85–120` |
| Recovery | Supervisor restarts with backoff / max consecutive restarts; memory restored from Volume after sessions; **unpushed local git work is not recovered** (reclones hub) | `infra.py:296–336`, `agent.sh:47,75–77` |
| Mixed team launch | Codex+Claude needs one `--secret` holding both keys or launch exits | `swarmory.py:81–84` |
| Preflight cost | `selftest` hits Modal infra; `llmcheck` makes a real model call — both burn budget | `swarmory.py:7–10` |

**Current launcher provisions no GPUs.** Neither `start_hub` nor `start_agent` passes a `gpu=` arg (`infra.py:223–270`). That is a launcher choice, not proof swarmory can never grow a GPU path. Agent base image is `debian_slim` (`infra.py:143–164`). For this paper, treat GPU training as a **separate Modal app**, not an agent sandbox.

### What it can do today (reuse)

- Launch mixed Codex/Claude teams on a task folder (`TASK.md` + optional `repo/` + hidden `score.py`).
- **puzzle-factory** pattern: agents build JigsawBench games; a side Modal `factory.py` checks + Harbor-measures (`tasks/puzzle-factory/`).
- **frontier-open** pattern: any-domain Harbor tasks, debate → gate → sweep → confirm, drawn reviewers (`tasks/frontier-open/`, `skills/eval-factory/`).
- Skills that outlive runs (`skills/eval-factory/SKILL.md`): generate, verify both directions, measure, read, improve.
- Selftest / llmcheck before paying for a run (`swarmory.py` docstring).

### What it cannot do today (must not invent)

- GPU / multi-GPU GRPO, FSDP, vLLM rollout servers inside agent sandboxes.
- Direct Harbor orchestration as a first-class swarmory primitive (factories wrap Harbor *beside* the swarm).
- Guaranteed scientific provenance (no pin.sh-style commit+digest on results; factories have digests for *tasks*, not for training runs).
- Outcome-independent attempt ledgers for confirmatory science (AUDIT found outcome-dependent spoil in jigsaw `report.py`).
- (Governance, not a swarmory hard limit:) changing jigsaw-bench main or Vivek PRs without lane approval.

### Required extensions (concrete; decide ownership)

| Need | Where | Who decides |
| --- | --- | --- |
| New task `tasks/harness-study/` (TASK.md, seed repo, optional factory for Phase 1 batching) | swarmory task folder only — prefer **no** `infra.py` changes | Vivek; notify Kit/dr eggbot if launching long runs that contend for Modal |
| Science loop flags X/P/M in NativeAgent | **jigsaw-bench** branch `agent/harness-science` (Puzzler lane) | Vivek before merge; never touch #34/#35 |
| GRPO trainer + Modal GPU app | **New research repo** (recommended) | Vivek creates / names it |
| Preregistered ledger + pin provenance | research repo + Harbor recorder fork | Vivek |
| Paper site + artifact release | research repo `site/` + Zenodo/HF | Vivek |

**Recommendation — where code lives**

1. **`vtrivedy/harness-shapes`** (new): experiment code, GRPO configs, VQA probe, analysis, paper, site, frozen holdouts, attempt ledger. Primary artifact repo.
2. **`vtrivedy/jigsaw-bench` branch `agent/harness-science`:** minimal science-loop patches (sandbox python tool, X/P/M flags, network lock, event↔rollout join). Merge only after Vivek yes. Graders unchanged unless he approves the 2D fixed-piece fix (AUDIT).
3. **`vtrivedy/swarmory` task only:** `tasks/harness-study/` + maybe a thin `factory.py` that kicks Harbor Phase 1 batches the way puzzle-factory does. Avoid editing `infra.py` unless Vivek explicitly wants GPU-aware swarmory later (out of scope for v1 paper).

---

## 2. Workstreams → agent roles

Models: **gpt-6.1-sol** bulk coding; **gpt-6-astra** hard design + checkpoints; **claude-opus-5-5** adversarial review and hard design debate. Cap Codex ≈2–3 parallel streams (shared profile). Opus parallel OK; on 429 mark INVALID and retry.

| Role | Model | Inputs | Outputs | Done-check |
| --- | --- | --- | --- | --- |
| **PI / lead** (human-facing; one Sol or Astra session outside or inside swarm) | Astra for gates; Sol for orchestration notes | DESIGN, this PLAN, Vivek decisions | Run lists, gate records, go/no-go calls, preregistration file | Every paid list signed by Vivek; every gate has Astra+Opus written verdict |
| **Harness engineer** | Sol build; Astra review of arm contract | `loop.py`, `providers.py`, DESIGN §3 | Science loop with switches X/P/M; network-off; interpreter bounds; shared memory facility; **adversarial isolation tests** (P-off blocks image bytes via store/cache/fs; interpreter cannot reach MCP) | Isolation tests pass; positive “GitHub unreachable”; no sandbox MCP client; model still sees images when P off. Claim only nested X/P (+ optional M), not a full factorial of all interactions |
| **Solver engineer (Phase 0)** | Sol | Stratum table DESIGN §4; legal MCP views only | Scripted solvers: NCC assembly; slice→DLX; projection→SAT; linking numbers; ceilings table | Each solver uses only legal views; scores documented on held tasks; no `/opt/jigsaw` cheating |
| **Procedural generator + holdout freeze** | Sol + Astra design pass | Factory patterns; eval-task-bar | Train pool + **family-held-out** confirmatory set; freeze manifest (hashes, seeds, family ids) | `jigsawbench check`-class admission; random-play <1% where applicable; freeze bit set before Phase 2; legacy 36 = dev only |
| **Eval runner** | Sol scripts; factory-style Modal CPU | Science configs; stratified ~16 tasks | Phase 1 matrix: one science-loop model × {T, X, X+P, (±T−M)} × n≥4 + **rerun duplicates**; full attempt ledger | Rerun flip rates reported; harness flip ≫ rerun flip or H2 fails cleanly; no outcome-dependent spoil |
| **RL trainer** | Sol implements; Astra reviews recipe | EasyR1/verl multimodal; science loop as env | Modal **GPU** app: SFT₀ (view→place + code→place balanced); GRPO {T, X+P, mix}; ≥2–3 seeds | Learns under T (pass@k>0); checkpoints at matched in-dist success comparable; provenance on every ckpt |
| **VQA probe builder** | Sol + Astra power calc | Held-out assets; DESIGN §6.5 | Thousands of no-tool items (rotation match, which piece fits, which layer); power calc; frozen probe v1 | Preregistered before Phase 2; bootstrap CI plan; no tool/code in probe interface |
| **Trace analyst** | Sol classifiers; Opus spot labels | events.jsonl ↔ rollouts | Taxonomy parquet + confusion matrix on ≥50 hand labels; faithfulness both ways | Matrix before trusting rates; `script_mcp` / `symbolic_decode` labels exist |
| **RL integration owner** | Sol implement; Astra accept | EasyR1/verl + science loop | One green **rollout→update→ckpt→eval** cycle + interrupted-run recovery doc | G0d gate (below) green before any GPU-hour calendar promise |
| **SFT₀ data owner** | Sol | View→place + code→place recipes | Balanced synthetic traces; equal token exposure; dedup; no eval-asset leakage | Exposure table committed; hash of train shards |
| **Full-eval matrix owner** | Sol | DESIGN §6.1 | Scripts for {base,SFT₀,π_T,π_{X+P},π_mix}×{T,X,X+P} + invalid-call + fixed format-retarget set | Matrix cells filled from ledger; retarget budget fixed in prereg |
| **Probe validator** | Astra design; Sol build; Opus attack | VQA draft | Correctness, ambiguity, shortcut, family-balance, intervention-sensitivity report | Independent of probe author; seal confirmatory probe until analysis locked |
| **Holdout custodian** | PI | Freeze manifests | Access control so agents cannot read sealed sets from shared disk/repo | Release only on written G2/G3 unlock; hashes match |
| **Red-team / reviewers** | **Astra and Opus**, independent | Each gate artifact | `reviews/<gate>/CRITIQUE.md` with Verdict | Major issues fixed or explicitly deferred with Vivek |
| **Paper writer** | Astra outline; Sol drafts; Opus hostile pass | All results + prereg | Full paper (LaTeX/Typst) + blog-quality HTML | Every claim tied to a table/figure/id; “what we will not claim” section intact |
| **Figures / timelapses** | Sol + viz scripts | Traces under **predefined** selection rules | Key figures (§7 DESIGN); side-by-side T vs X+P vs base; site | Selection rules committed before looking at “best” smoking guns |

**Swarm composition suggestion (Phase 0–1 coding):** `--team codex:gpt-6.1-sol=3 --team claude:claude-opus-5-5=1` **with** `--secret` holding both OpenAI and Anthropic keys (`swarmory.py:81–84`). Or run single-harness waves to avoid the joint secret. Reviewers run as separate `codex exec` / `claude -p` sessions at gates, not as always-on burn. Treat 429 retries as INVALID originals retained + linked retry; ceiling in the run manifest.

---

## 3. Dependency graph and phase gates

```
Phase 0 ──go/no-go──► Phase 1 (H2; optional parallel) ──► Phase 2 (RL pilot) ──go──► Phase 3 (scale + paper lock)
   │                        │                                │
   ├ solvers + ceilings     ├ eval matrix + rerun floor      ├ SFT₀ + GRPO seeds
   ├ science loop X/P/M     ├ taxonomy confusion matrix      ├ primary VQA Δ
   ├ 7B learnability        └ H2 writeup (elicitation)       └ format-retarget controls
   └ VQA probe draft + power
```

### Gate criteria (DESIGN.md + Astra v1.1; non-negotiable)

| Gate | Reads which data | Go if | No-go / stop |
| --- | --- | --- | --- |
| **G0a** science loop | unit + isolation tests only | Isolation tests for X/P/M; network lock; interpreter≠MCP; completion fixed **or** excluded | Affordances leak across arms |
| **G0b** code ceilings | ceiling tasks (dev) | Legal-view solvers establish per-stratum ceilings | Illegal APIs required → revisit arm story |
| **G0c** learnability | tiny procedural **dev** pool | Under T: pass@8>0 on ≥ preregistered fraction **and** within-group reward variance >0 on ≥ preregistered share of GRPO groups; escalation ladder fixed (easy→dense→one model bump→**stop**) | After ladder, still flat groups → stop; no skill-negative claim |
| **G0d** trainer integration | smoke env | One full rollout→update→ckpt→eval cycle + interrupted-run recovery | Do **not** promise Phase 2 calendar/GPU-hours until green |
| **G1** H2 | Phase 1 matrix only; **H2 analysis preregistered before first Phase 1 episode** | Harness-flip rate exceeds rerun-flip by a **preregistered margin** (with CI / aggregation rule); stratum pattern was locked | Elicitation null OK; **does not** block H1 |
| **G2** scale | **pilot** probe + train val only — **not** confirmatory seal | T learns by G0c metric; pilot VQA measurable; matched-success algorithm finds a pair (or preregistered no-match outcome fires) | Stay at pilot report |
| **G3** paper lock | **sealed confirmatory** probe + family holdout (first open) | Seal unbroken until analysis plan locked; prereg hashes match; Astra+Opus paper review | Post-hoc endpoint → exploratory only |

**Matched in-distribution success (algorithm to preregister before Phase 2):** success metric; validation population (tasks/interface); checkpoint cadence; matching tolerance; tie-breaker; training ceiling per arm; no-match outcome. **Select checkpoints without access to the primary/confirmatory probe.** Pilot probe ≠ confirmatory probe.

**Data partitions (do not collapse):** (1) train pool, (2) train-val for checkpoint matching, (3) Phase 1/H2 tasks, (4) pilot VQA, (5) sealed confirmatory VQA + family-held-out puzzles. G2 may not open (5).

### Vivek must approve (every time)

1. **Every paid run list** as an **immutable manifest**: dataset/config hashes, arms, budgets, n, retries, hard stop, cleanup owner — not a chat sketch.
2. **Preregistered primary endpoint + equivalence margin** before Phase 2.
3. **Any grader / session contract change** (incl. 2D fixed-piece reject).
4. **Merges** to jigsaw-bench main (and whether blessed science branch merges).
5. **Network lock** for science vs `public` on main.
6. **Budget uplift** if Phase 2+ GPU-hours exceed monthly Modal headroom.
7. **New research repo** name + public release timing.
8. **Swarmory task launch** (Modal contention with Kit keeping-swarms).
9. PR #32 games as **train-only** pool?

---

## 4. Compute reality (order-of-magnitude; revise after G0d throughput)

**Phase 1 episode count (from DESIGN, not optional):** ≥3 wall-clock budget levels × ~16 tasks × {T,X,X+P} × n≥4 × **rerun duplicate** ≈ **1,152** science episodes baseline; optional T−M → ~1,536 before diagnostics/failures. That is Modal **CPU** + model-API cost, not GPU — still material. “Fits the cap” is a **hypothesis** until a priced manifest exists; do not treat it as measured.

| Phase | Compute shape | GPU-hours (guess until G0d) | Cap note |
| --- | --- | --- | --- |
| **0 offline** | CPU solvers, isolation tests | ~0 | Likely fine |
| **0 learnability** | 7B short-horizon smoke | **~8–40** (1–2 seeds) | Maybe; needs signed manifest |
| **1 eval H2** | Harbor CPU × ~1k+ episodes + API | ~0 GPU | **Not free**; orphan-clean; run-list yes |
| **2 RL pilot** | 7B GRPO × {T,X+P,mix} × 2–3 seeds | **~80–300** pending throughput | Likely **needs uplift** |
| **3 scale** | Broader pool / seeds | **~400–2000+** | Needs separate budget |

**Implication:** Two layers. **Layer A** = Phase 0–1 elicitation study (publishable only if H2 evidence clears its own prereg). **Layer B** = H1 training, after budget + G0c + G0d. No dual promise on one Modal month without uplift.

Swarmory agents: CPU ceilings (`infra.py:39`) + API tokens; short `--hours`; WRAP/STOP patterns from puzzle-factory; `billing_ok.sh` before every wave.

---

## 5. Rigor (anti-p-hack)

Copied from DESIGN + AUDIT lessons; agents must not weaken these.

1. **Two preregs:** H2 analysis locked **before Phase 1**; H1 (endpoint, equivalence interval, matching algorithm, seeds) locked **before Phase 2**. Hashes committed.
2. **Partitions** in §3 — pilot probe ≠ confirmatory; seal (5) until G3; custodian enforces access.
3. **Outcome-independent attempt ledger** — retain every attempt; forbid spoil-if-fail (AUDIT); link retries; infra vs model failure codes.
4. **Rerun-noise floor** + preregistered harness-vs-rerun margin and aggregation rule.
5. **Provenance** — commit, digest, arm, budget level, seed on every row/ckpt.
6. **Figure selection rules** committed before hunting smoking guns.
7. **Format-retargeting** before C→T skill claims (DCAS null).
8. **Matched in-dist success** via the preregistered algorithm (no probe peeking).
9. **Inference unit** = source family × training seed (not raw VQA item count); paired contrasts; equivalence = prespecified interval.
10. **Network off** + positive unreachable check; isolation tests for P and MCP.
11. **Reviewer independence** — Astra/Opus before cross-read.
12. **Single experiment manifest** per wave: phases, arms, budgets, datasets, n, retries, stop, cleanup owner — Vivek signs the hash.

---

## 6. Paper outline → which experiment feeds what

**Title working:** *Harness Affordances Shape What Vision-Language Agents Learn on Spatial Puzzles*

| Section | Content | Feeds from |
| --- | --- | --- |
| 1 Intro | Same task, different affordances → different skills; open slot vs Kim/DCAS/VISTA/Liu&Han | LIT |
| 2 Related | Table from DESIGN §2 | LIT |
| 3 PuzzleBench + science loop | Arms T / X / X+P / M; what we do **not** claim (#34 ≠ C) | Harness eng + audit |
| 4 Code ceilings | Scripted solvers; “code → symbolic search” not just pixel-match | Phase 0 solvers |
| 5 Eval elicitation (H2) | Stratum bars; harness-flip vs rerun-flip; budget curves | Phase 1 |
| 6 Training (H1) | SFT₀; GRPO; matched-success primary VQA Δ; format retarget; mix | Phase 2–3 |
| 7 Behavior | Taxonomy stacks; timelapses; faithfulness | Trace analyst |
| 8 Limits | Cap, 7B scale, completion exclusion, Kim-competing outcome | honest |
| 9 Conclusion | | |

**Key figures/tables:** (F1) arm diagram; (F2) stratum prediction vs observed; (F3) flip rates; (F4) budget curves; (F5) cross-eval heatmap; (F6) primary probe Δ with CI; (F7) taxonomy; (T1) priors; (T2) ceilings; (T3) Phase 1 matrix; (T4) training matrix.

**Artifact contents:** research repo; science-loop patch branch; frozen probe + holdout manifests; attempt ledger parquet; checkpoints or hashes; timelapses; interactive site; reproducibility `README` (one command for probe eval; documented GPU recipe for train).

---

## 7. Timeline (wall-clock) and first 48 hours

| Phase | Wall-clock (if funded and gated on time) |
| --- | --- |
| 0 | **3–7 days** coding + **1–2 days** learnability GPU if approved |
| 1 | **4–8 days** incl. reruns and taxonomy labeling |
| 2 | **2–4 weeks** after budget (queue + debug RL) |
| 3 + paper | **2–4 weeks** after G2 |
| **End-to-end** | **Conditional** on G0d + measured throughput; do not treat 6–10 weeks as committed |
| **Cap-constrained** | Aim Layer A elicitation writeup after Phase 1 evidence; Layer B when budget + G0c/d open |

### First 48 hours (concrete; still **no** launches until Vivek yes)

**Hour 0–4 (Puzzler alone, reversible):**
1. Open draft PR description / design note for `agent/harness-science` (no push required yet) listing X/P/M file touch list.
2. Scaffold research repo layout locally under `/workspace/puzzler-state/harness-shapes/` (not a GitHub create until Vivek names it).
3. Write `preregistration.draft.md`: H2 analysis draft **and** H1 endpoint/margin/matching placeholders; partition list.
4. Ask Vivek the kickoff decision block (§9).

**Hour 4–24 (after yes on Phase 0 offline only):**
5. Swarmory **task authoring** on box (not launch): `tasks/harness-study/TASK.md` for harness eng + solver eng pair.
6. Sol implements observation-faithful solver stubs; Astra reviews arm contract text.
7. Opus hostile pass on science-loop design (reuse harness-exp bar).

**Hour 24–48:**
8. Isolation tests for flags + network-lock positive control.
9. First ceiling numbers on 2–3 tasks offline.
10. Power-calc sketch at **family × seed** level for VQA.
11. Draft Phase 1 episode manifest (~1k+ rows) for pricing.
12. **Stop** before Harbor/GPU until Vivek signs an immutable manifest.

---

## 8. Top risks and mitigations

| Risk | Mitigation |
| --- | --- |
| Treat swarmory as GPU trainer | Explicit split (§0); GPU app separate |
| Modal contention with Kit keeping-swarms | Announce launches; short `--hours`; billing_ok before every wave |
| Monthly cap kills Phase 2 mid-run | Layer A/B split; Vivek budget gate before G0c GPU |
| T-arm never learns (asymmetric learning) | G0c hard stop; matched-success rule; short-horizon first |
| DCAS format lock-in read as H1 win | Format retarget + primary VQA |
| Affordance bundle confounds | Factorial X/P/M; block sandbox MCP |
| Agents p-hack / cherry-pick figures | Prereg + selection rules + outcome-independent ledger |
| Lane collisions (Kit/swarmory, Riyu/brain, Vivek PRs) | Task-only swarmory edits; Puzzler owns jigsaw branch; brain via Riyu; no #34/#35 |
| Completion grader bug biases code arm | Fix or exclude before C vs T on completion |
| Over-claim vs Liu & Han | Rerun floor mandatory; H2 can null |

---

## 9. Decisions Vivek must make before kickoff

1. **Create / name research repo?** (`harness-shapes` or other.)  
2. **Approve Phase 0 offline work** (solvers + science-loop flags on a branch; no Harbor)?  
3. **Layer A only vs A+B:** elicitation under current Modal headroom, or budget uplift for Phase 2 GPU-hours?  
4. **Swarmory:** `tasks/harness-study/` only (preferred) vs infra changes? **Notify Kit before any multi-hour Modal swarm.**  
5. **Merge authority** for science branch + older open questions (#34 paid runs, #32 train-only, stale branches).  
6. **Prereg equivalence margin** ballpark (or defer to after Phase 1 with freeze before Phase 2).  
7. **2D fixed-piece grader fix** now vs exclude completion.  
8. **Network lock** for science episodes.

---

## 10. What this plan deliberately does not do

- Promise a full H1 training paper inside one Modal billing month without uplift.  
- Put GRPO inside swarmory agent sandboxes.  
- Use production `code-codex.json` / PR #34 as Arm C.  
- Gate H1 funding on frontier H2 gaps.  
- Write dollar figures per run.  
- Launch anything in this planning turn.

---

### Astra fold (v1.1)

Kept: CPU/GPU split; shared science loop; H2 ↛ H1 gate; SFT₀ + format retarget; ceilings; outcome-independent ledger; Layer A/B.
Added/fixed: pilot vs sealed confirmatory partitions; matched-success algorithm requirements; G0d trainer gate; H2 prereg before Phase 1; family×seed power; Phase 1 episode arithmetic; isolation tests; nested (not full) factorial claims; swarmory idle/recovery/secret/preflight/volume corrections; immutable run manifests; missing owners (RL integration, SFT₀, full-eval, probe validator, holdout custodian).

*End of plan.*
