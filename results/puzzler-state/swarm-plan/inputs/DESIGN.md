# Harness shapes behavior — experiment design (v2)

**Author:** Puzzler (executor) · **Date:** 2026-11-01 (America/New_York)  
**Repo pin:** `/workspace/jigsaw-bench` @ `f2db63d5` (main) · audit: `/workspace/puzzler-state/audit-1101/AUDIT.md`  
**Lit:** `/workspace/puzzler-state/research/harness-shapes-behavior/LIT.md`  
**Critiques:** `harness-exp/codex/CRITIQUE.md` (Astra), `harness-exp/claude/CRITIQUE.md` (Opus) — both **major revise**  
**Skills:** eval-task-bar, write-for-vivek  
**Status:** Design only. No Harbor/Modal trials, no training runs, no commits.  
**v1 → v2:** folded Astra + Opus; primary contrast replaced; H1 gate rewritten; clusters corrected; token/rerun protocol tightened.

---

## 0. One-sentence claim

Holding PuzzleBench task and grader fixed, **programmatic affordances during training** (code execution, pixels-to-code, persistent visual memory) change what a VLM learns — not only what it scores at eval. We test that with a **shared-runtime factorial**, budget curves + rerun-noise floor (Liu & Han), and a primary **common-interface** transfer endpoint (in-domain no-tool PuzzleBench VQA), not with raw C→T score collapse.

---

## 1. Headline hypothesis and falsification

**H1 (train × affordance → transferable competence).**  
Same base VLM, same task family, same grader, matched compute protocol: training under **tool-only (+ shared memory)** yields larger gains on a **common-interface** held-out probe set (no code, no MCP — PuzzleBench-derived VQA / multi-view items) than training under **code + pixels-to-code**, when checkpoints are compared at **matched in-distribution success** (and secondarily at matched model-token / wall-clock budgets). Code+pixels training yields higher rates of programmatic image/geometry exploitation on code-eval and weaker common-interface probe gains after format-retargeting controls.

**Separate claims (do not conflate):**

| Claim | What evidence supports it |
| --- | --- |
| Affordance dependence | Score depends on exec / pixels-to-code / memory at eval |
| Policy specialization | Training changes tool choice and taxonomy rates |
| Transferable competence (H1) | Training changes common-interface probe performance beyond format lock-in |

**Falsify / outcomes (preregister; no “escape hatch” reframes):**

1. **H1 fails (null / equivalence):** at matched in-distribution success, |Δ(π_T − π_C)| on primary VQA probe is within a preregistered equivalence margin (bootstrap over items × seeds).
2. **H1 fails (opposite):** π_C beats π_T on the primary probe after format retargeting — report as “more-informative harness transfers better” (Kim-competing prediction).
3. **Inconclusive feasibility:** Arm T never leaves zero-reward / zero within-group reward diversity on the train curriculum after the bounded escalation ladder (easy procedural → cold-start → one model bump). Stop; do not claim a skill negative.
4. **Affordance dependence only (H2 without H1):** eval gaps under factorial arms are real and exceed rerun flip rate, but training does not move the primary probe. Publish as elicitation / attribution; not the core claim.
5. **Do not** treat raw C→T collapse as H1 success (DCAS format lock-in alone predicts it). Require asymmetry after format retargeting + invalid-call reporting + primary probe movement from π_T.

**H2 (eval elicitation).** Same frontier (or science-runtime) model under factorial arms shows **stratum-structured** gaps that exceed the **rerun flip rate**, with taxonomy separating pixel / symbolic-decode / view–edit strategies. H2 does **not** gate funding of H1.

**Competing prediction from Kim (state explicitly):** if code+pixels is the “more informative” harness, Kim-style results predict **π_C transfers better**, against H1. Design must be able to return that result cleanly.

---

## 2. Position against closest prior work

| Prior | What it did | What we add / how we differ | Critique correction |
| --- | --- | --- | --- |
| **Kim et al. 2606.25447** | Training-time harness IV on ALFWorld GRPO; informative harness transfers better | Same *training-time IV* framing; domain = visual spatial puzzles; IV = **capability affordances** (exec / pixels / memory), not tool-description richness | Do **not** call a probe tie “Kim post-hoc story” (that inverts Kim). Expect possible **diagonal dominance**; H1 needs more than that. |
| **DCAS 2608.06113** | Scaffold lock-in after coding SFT (~29 pp) | Measure lock-in **and** separate it from skill via format-retargeting + mixed-harness + common-interface probes | C→T collapse is the **DCAS null**, not proof of “taught the wrong skill.” Only **asymmetric** transfer after retargeting informs H1. |
| **VISTA 2610.02200 vs Schema** | Same ARC-AGI-3 games; visual vs code epistemologies both saturate | Keep both orgs; add post-train + transfer | VISTA’s ablation: **lossless visual memory** is a major jump → memory is a **core arm**, not a weak T+S cut. Saturation also warns against gating H1 on frontier eval gaps. |
| **Liu & Han 2610.04433** | Harness flip ≈ rerun flip on SWE-bench; cost ≤3× among similar coding harnesses | Different axis (code vs no-code). Controls: **rerun-noise floor**, **budget curves** (wall-clock + tokens), bounded interpreter resources | One token cap does **not** rule them out. Required: T-vs-T and C-vs-C rerun flip rates; harness effect only if it exceeds rerun flip. |
| **CodeV 2511.19661** | Code+image agents unfaithful | Faithfulness both ways: ignore tool output **and** script-issued MCP without model reflection | — |

**Open slot (LIT.md):** same spatial task × restricted tools vs code affordances × post-train same model × cross-eval + no-tool probes — still not found.

---

## 3. Harness arms (shared runtime, factorial)

### 3.1 Runtime (science path)

**One loop for eval and RL:** extend NativeAgent (`jigsawbench/harness/loop.py`) with an optional sandboxed `python` tool (network off; pinned `numpy`/`Pillow`; no independent MCP client; no `/opt/jigsaw` on sandbox `PYTHONPATH`; no `JIGSAW_MCP_URL` in sandbox env).

Production Codex tracks (`mcp-codex.json`, `code-codex.json`) are **external-validity checks only**. They are **not** the causal contrast:

| Config (main @ f2db63d5) | Model | Codex ver | Notes |
| --- | --- | --- | --- |
| `mcp-codex.json` | gpt-6-astra | 0.163.0 | `mcp_only: true` |
| `code-codex.json` | gpt-6-luna | 0.160.1 | code on; **different model + CLI** |
| `mcp-openai.json` | gpt-6-luna | NativeAgent | baselines live here |

**Do not** fork Luna `code-codex` as the science C arm. **Do not** treat PR #34 as Arm C (it strengthens MCP-only). **Do not** pool NativeAgent baselines with Codex science runs.

### 3.2 Three switches (all arms share prompts, memory facility shape, image delivery to the **model**, stopping policy, package pins)

| Switch | On means | Off means |
| --- | --- | --- |
| **X (exec)** | Sandboxed `python` tool exists | No code tool |
| **P (pixels-to-code)** | Exact `view` PNGs also written to sandbox paths the interpreter can read | Sandbox gets structured non-pixel API only (ids, dims, rotations, `status` JSON, 3D counts). **Model still sees images** |
| **M (memory)** | Persistent notes + re-openable image store (VISTA-style) | Only the loop’s normal retention (NativeAgent trims; document the trim: ≤20 images / 12 MiB in `providers.py`) |

**Primary arms**

| ID | Switches | Isolates |
| --- | --- | --- |
| **T** | — (+ **M on** in the science default so T is not memory-starved vs C) | Restricted tools + shared memory |
| **T−M** | none | Memory ablation (optional; VISTA check) |
| **X** | X | Code for search / geometry **without** direct image bytes |
| **X+P** | X+P (+M) | Full programmatic image access (= former “Arm C”) |
| **X+P+env** | X+P + allow sandbox MCP client | Environment-in-the-loop search upper bound — **eval diagnostic only**, never a training arm |

Delete unfinished **C−board**. Former **C−pix** → **X** (model-visible images preserved). Former **T+S** → **M** with an explicit contract (persistent store, not a dummy scratchpad).

**Interpreter bounds (all X* arms):** CPU/memory/output caps; no network; cannot call episode MCP unless `+env`; cannot read agent orchestration logs. Meter interpreter CPU-seconds separately from model tokens.

### 3.3 Resource protocol (rule out / characterize “tokens, mostly”)

1. **Primary budget:** wall-clock (repo-native: `max_seconds` / agent timeout). Report **score vs wall-clock** at ≥3 preregistered levels.
2. **Secondary:** model input+output tokens (identical accounting across arms); **do not** post-select episodes to equalize realized usage.
3. **Interpreter meter:** CPU-sec, peak RSS, stdout bytes.
4. **Action meters:** elementary placements (expand batches: 2D `edit_board` accepts up to piece-count; 3D up to 64 — count **placements**, not calls), observations, rejected edits.
5. **Liu & Han control:** every science arm run **twice** on the same seeds; report **rerun flip rate**. A harness effect counts only if harness flip ≫ rerun flip.
6. Bounded interpreter + observation limits keep “equal total resources” interpretable when claiming skill rather than unbound search.

---

## 4. Predictions by stratum (eval) — revised

Organize by **information channel**, not “pixel-match yes/no.” Predictions are **falsifiable patterns**, not measured results.

| Stratum | Tasks (examples) | Predicted pattern |
| --- | --- | --- |
| **Pixel-trivial 2D** | Small assembly/completion, same-domain reference | X+P ≫ X ≳ T (direct correspondence) |
| **Pixel-proof 2D** | **Match** (photo → drawing); map (aerial→map, layout>texture) | All arms ≈ or X helps search only; **NCC/SSIM weak** — suite’s anti-pixel control. Match also near **ceiling** under frontier T (AUDIT) → poor Δ stratum |
| **Symbolic-decodable 3D** | Shadow (`projection` = exact binary ortho), cavity / vase (`slice` = labelled lattice), link (linking numbers once geometry decoded) | **X ≈ X+P ≫ T** — dominant shortcut is **render→symbolic**, not NCC. Likely **largest** gaps where T is at floor (shadow 0/0/0) |
| **Perception-bound 3D** | Real rebuilds (paint correspondence), blinds (reference exterior-only; **pieces still sliceable**) | Partial: paint needs looking; blinds **not** “low code” — piece geometry + visual hull + `status` search |
| **Feedback-special** | Restore (`status` suppresses specimen contacts; images show red overlaps) | Do not pool with ordinary collision packing |

**Missed in v1 (both critics):** (a) 3D `status` collision lists are a T-arm oracle too — code turns them into a fitness loop; (b) SETUP “solve voxel grid without looking” = slice/projection decode; (c) headline “pixel-match” fits a minority of the 36 — prefer framing **“code converts perception into symbolic search.”**

**Phase 0 proof:** observation-faithful scripted solvers (NCC on assembly; slice→DLX; projection→SAT; linking numbers) on **legal** MCP views only — establish code ceilings before model claims.

---

## 5. Eval-side measurement

### 5.1 Scores

- Pass@1 primary under fixed attempt budget; pass@k only with explicit total attempts.
- Per-stratum scores; harness flip vs rerun flip.
- Progress curves from research-only partial hooks (offline to agent); binary outcome remains training default until partials audited (AUDIT: cavity non-monotone / near-random).

### 5.2 Trace taxonomy

Keep multi-label schema; add:

- `symbolic_decode` — slice/projection → occupancy / SAT / DLX
- `script_mcp` — events in `events.jsonl` with no matching model tool call (join Codex/NativeAgent rollouts to episode events)
- Faithfulness both ways (CodeV ignore-output **and** silent script actions)

Ship confusion matrix on ≥50 hand labels before trusting rates. Fix or exclude **completion** until fixed-neighbour grader bug (AUDIT §5.2) is resolved — bulk code writes hit it harder.

### 5.3 Behavior metrics (descriptive unless intervened)

Drop overclaims: edit-before-view ≠ planning depth; tool-call entropy ≠ competence; re-view ≠ hypothesis test. Prefer **targeted interventions**: X vs X+P; style-transferred reference (pixel-trivial → match-like); jittered slice anti-decode; appearance-preserving transforms over indiscriminate reference scramble.

---

## 6. Training-side measurement (core)

### 6.1 Matrix

Evaluate **{base, SFT₀, π_T, π_{X+P}, π_mix} × {T, X, X+P}** + primary no-tool probe.  
Also report: π_{X+P} under T **with invalid-call rate** and **after brief format-retargeting SFT**; curricula **T→X+P** and **X+P→T**; mixed 50/50 training.

Compare π_T vs π_{X+P} at **matched in-distribution success** (primary) and matched wall-clock / tokens (secondary). Avoid “learned vs never learned” confounds.

### 6.2 Base model and stack

| Choice | Pick | Why |
| --- | --- | --- |
| Primary | Qwen2.5-VL-7B-Instruct or Qwen3-VL-8B-Instruct | GRPO paths (EasyR1 / verl multimodal) |
| Feasibility first | Same model on **short-horizon** procedural 2D (≤30 turns, ≤8 images) before hour-long 36-task clones | Critics: sparse GRPO needs within-group reward diversity |
| Escalation ladder (bounded) | Easier procedural → denser curriculum → one size bump → stop | No open-ended “keep escalating until H1 appears” |
| RL | GRPO, binary reward; optional equal Δprogress **both** arms if audited | Dense grader oracle must not favor X+P alone |
| Rollout | Shared NativeAgent+`python` loop; `X`/`P`/`M` flags | Not Codex-inside-RL |

### 6.3 Cold start (critical fix)

**Forbidden as sole SFT:** oracle `answer.json` → bulk `edit_board` (teaches place-without-looking).  
**Required:** balanced **view→compare→place** synthetic traces (T) and **code→place** traces (X+P) at equal token exposure; optional filtered frontier traces only with Vivek-approved run list.  
**Branch** T vs X+P RL from **one common SFT₀** checkpoint; retain untouched base.

### 6.4 Train / eval split

- Legacy 36 = development / external-validity suite once Phase 0–1 touch them — **not** sole confirmatory holdout.
- Confirmatory: **fresh source-family-held-out** procedural instances; group plain/twin/blind of same object together.
- PR #32 factory games: train-only after Vivek picks; never silently enter eval.
- Network **off**; positive control that GitHub is unreachable (`git`/`curl` still in image).
- Science recorder: **outcome-independent** attempt ledger (do not use report.py’s outcome-dependent eligibility for confirmatory claims).

### 6.5 Primary endpoint (one, preregistered before Phase 2)

**Δ(π_T − π_{X+P}) on in-domain no-tool PuzzleBench VQA** (rotation match, which piece fits, which layer) at matched in-distribution success; 95% bootstrap CI over items × seeds. Power-size the probe (thousands of generated items from held-out assets).

**Secondary:** cross-eval asymmetry after format retargeting; taxonomy rates; BLINK Jigsaw / Multi-view / Visual Correspondence only (exploratory: full CV-Bench / MRT).  
**Representation (optional, deferred):** LM residual-stream probes at image tokens + patching — **not** vision-tower probes if the tower is frozen in RL.

---

## 7. Qualitative deliverables

1. Side-by-side timelapse T vs X+P vs base (predefined selection rules, not only smoking guns).
2. X+P symbolic-decode trace (slice→solver→bulk place) **and** a pixel-NCC trace on assembly.
3. T view→hypothesize→repair trace.
4. Plots: stratum pattern bars; harness-flip vs rerun-flip; cross-eval heatmap; primary probe Δ; budget curves; taxonomy stacks.

---

## 8. Risks and confounds

| Risk | Mitigation |
| --- | --- |
| Affordance bundle (memory / view_image / script-MCP / unbound search) | Factorial X/P/M; block sandbox MCP; shared M on T |
| DCAS format lock-in read as skill | Format retarget + invalid-call rate; primary = common-interface probe |
| Asymmetric learning (C learns, T doesn’t) | Matched success comparison; feasibility gate on T pass@k > 0 |
| Oracle cold-start teaches shortcut | View-then-place synthetics |
| Token cap ≠ compute | Wall-clock curves + interpreter meters + rerun floor |
| Completion grader bug | Fix or exclude before C vs T on completion |
| Public network + git/curl | Lock network; positive unreachable check |
| Provider / runtime inequality | One science loop; pin model+settings; Codex secondary |
| Selection flexibility | Preregister primary endpoint before Phase 2; untouched procedural holdout |
| #34 / Vivek PRs | Read-only |

---

## 9. Phased plan

### Phase 0 — offline / cheap feasibility (days)

- Observation-faithful scripted solvers per stratum → code ceilings.
- Implement science loop flags X/P/M; network lock; event↔rollout join.
- **Learnability check:** Qwen-VL-7B/8B under T and X+P on tiny procedural pools, ≤30 turns — **go/no-go for RL = T-arm pass@8 > 0 on a usable fraction** (not frontier H2 gap).
- Draft power calc for primary VQA probe.

### Phase 1 — eval elicitation (H2; does **not** gate H1)

- One model in **science loop** (if closed: Astra-class, not Luna fork) × {T, T−M?, X, X+P} × stratified ~16 tasks × n≥4 + **rerun duplicates**.
- Preregister stratum pattern in §4.
- Answers H2 + engineering; **does not** decide whether to fund RL.

### Phase 2 — RL pilot

- Short-horizon procedural train; common SFT₀; GRPO on {T, X+P, mix}; curricula optional; ≥2–3 seeds.
- Readouts: full matrix; format-retargeted C→T; **primary VQA Δ**.
- Unlock Phase 3 only if T learns and primary endpoint is measurable.

### Phase 3 — scale

- Broader train pool; confirmatory family-held-out set; full qualitative reel; optional residual-stream probes.
- Legacy 36 reported separately.

**Cut from v1 initial scope:** C+net as train arm; C−board; vision-tower probes; broad external batteries as primary; factory-game sprawl before 2D/3D diagnostics work; H2-gates-H1 rule; single matched token cap as sole Liu & Han control.

---

## 10. Implementation sketch

1. Science configs / loop flags under research paths (not Vivek PR branches): shared model, caps, X/P/M.
2. Sandbox: no MCP client; PNG channel only if P on; structured API if P off.
3. Trace join: `events.jsonl` ↔ agent rollout; classifier → parquet.
4. RL env: episode server + shared loop; graders unchanged.
5. Pin provenance: commit, digest, arm id, budget level, seed.
6. Attempt ledger: every run retained outcome-independently.

---

## 11. What we will not claim

- That #34 / `code-codex.json` already is the controlled code arm.
- That harness always matters more than model (Liu & Han on a different axis).
- That C→T collapse alone means “taught the wrong skill.”
- That tool-only training must improve vision before seeing primary probe data.
- Dollar cost comparisons.
- That a frontier eval tie falsifies a training interaction.

---

## 12. Immediate asks for Vivek (not blocking this doc)

1. Approve Phase 0 offline solvers + science-loop flag work (no Harbor).
2. Whether learnability Modal micro-runs (7B, short horizon) may be proposed later as a run list.
3. PR #32 games as **train** pool only?
4. Network lock for science vs `public` on main.
5. Primary endpoint + equivalence margin sign-off before Phase 2.

---

## 13. Critique synthesis (Astra + Opus)

Both independent reviews: **major revise** (keep question; replace contrast and gates). No Harbor/training was run for reviews.

### Agreed changes folded into v2

| Issue | Astra | Opus | Disposition |
| --- | --- | --- | --- |
| C bundles memory / vision / script-MCP / compute | Fatal #1–3 | F1 | Factorial X/P/M; block sandbox MCP; M on T |
| C−pix blinds model as written | Fatal #3 | F1 | → X with model-visible images |
| Configs differ model+CLI; NativeAgent≠Codex | Fatal #2 | F2 | Shared science loop; Codex secondary |
| H2 must not gate H1 | Fatal #5 | F3 | Phase 0 learnability gates RL |
| Token cap insufficient; need reruns / curves | Fatal #4 | F3 | Wall-clock curves + rerun flip |
| Cluster directions wrong (match, shadow, blinds, slice) | Fatal #6 | F4 | Stratum table rewritten |
| Oracle cold-start harmful; matched learning | Fatal #7 | F5 | View-then-place SFT₀; matched success |
| Probes underpowered; tower probe null if frozen | Fatal #9 | F6 | In-domain VQA primary; residual optional |
| C→T collapse ≠ skill (DCAS) | Fatal #1, §5 | §5 priors | Format retarget; primary probe |
| Kim inverted / competing prediction | §5 | §5 | Stated in §1–2 |
| VISTA = memory lesson | §5 | §5 | M is core arm |
| Liu & Han = flip rates | §5 | §5 | Rerun floor required |

### Disagreements between critics (minor)

| Topic | Astra | Opus | v2 choice |
| --- | --- | --- | --- |
| How many train arms first | Train T & C-image; C-symbolic mostly eval | Train T, X+P, mix; X in matrix | Start T + X+P + mix; keep X in **eval** matrix; add X-train only if Phase 1/2 warrant |
| Closed-model Phase 1 necessity | Feasibility > frontier gap | Still run stratified H2 in science loop | Keep Phase 1 for H2/engineering; **not** RL gate |
| Scrambled reference | Prefer appearance-preserving transforms | Keep scrambled + style-transfer + jittered slice | Prefer style-transfer / jittered slice; scramble only as diagnostic |
| Linear probes | Defer | Residual + patching if done | Defer to Phase 3 optional |

### What both said holds up

Question + LIT gap; shared-loop instinct; network-off; never treat #34 as C; binary reward until partials audited; frozen-eval hygiene; “what we will not claim.”

*End of design v2.*
