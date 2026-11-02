# PROGRAM — harness shapes what a VLM learns

**Owner:** Puzzler (always-on overseer) · **Date:** 2026-11-01 (America/New_York)  
**Repo pin:** `/workspace/jigsaw-bench` @ `f2db63d5` · Modal: USAGE≈$12 / STOP=$196 / cap $200/mo  
**Status:** Planning only. No Modal launches, Harbor, training, commits, or agent messages.  
**Supersedes:** `PLAN.md` v1.1 (bureaucracy discarded).

Claim in one line: holding PuzzleBench task + grader fixed, **training-time affordances** (tool-only MCP vs code+pixels) change what a small VLM learns, measured on a shared no-tool probe — not just what it scores under its training harness.

---

## 1. Research goals (4 questions)

| # | Question | Result that answers it |
| --- | --- | --- |
| **G1** | Does the training harness change what's learned? | At matched in-distribution success, Δ(π_T − π_{X+P}) on held-out **no-tool PuzzleBench VQA** is outside a preregistered equivalence band (or flips sign). |
| **G2** | Does tool-only training improve native visual/spatial reasoning? | π_T beats base and π_{X+P} on the no-tool probe and on held-out task families under tool-only eval. |
| **G3** | Does code training shortcut perception (format lock-in)? | π_{X+P} wins under code eval, collapses when code is removed, and gains little on the no-tool probe after format retargeting (DCAS-style). |
| **G4** | Which task types drive the effect? | Ablate by family (assembly / completion / match / 3D-real / shadow-cavity). Effect concentrates in a named subset, or is uniform. |

Falsify cleanly: null on G1 within equivalence; or Kim-style opposite (code train transfers better). Feasibility stop: if arm T never leaves zero reward after a short cold-start ladder, stop and report — do not claim a skill negative.

---

## 2. Dataset — PuzzleBench as-is

**Eval set (frozen):** 36 graded tasks on main @ `f2db63d5`. Families:

| Family | n | pieces (range) | Notes |
| --- | ---: | --- | --- |
| assembly | 8 | 16–1024 | 2D cut; seed-driven geometry in `benchmark/build.py` |
| completion | 6 | 24–64 | same 2D builder |
| match | 4 | 6 | correspondence cards; seed-stable |
| map | 1 | 14 | `build_map_aerial.py` |
| 3D cavity / shadow / link / restore / vase | 1+1+1+1+1 | 6–16 | `puzzles3d/*.generate(seed=…)` |
| real-* (vase generator on photos) | 11 | 10–16 | same vase pipeline, different specimens |
| motion-burr | 1 | 6 | timed |

**Hold out by family, simply.** Example first-pass split:
- **Train families:** assembly, completion, match, vase/real (subset), cavity
- **Held-out families (untouched until confirmatory):** shadow, link, restore, map, motion + 2 reserved assembly/completion ids
- Never tune on held-out family scores.

**Cheap extra instances (existing code, no new generator):**
- 3D: every `generate(seed=…)` that certifies → one instance. Sweeping seeds is CPU. Practical yield: **tens–low hundreds per family** (vase/cavity/shadow/link/restore/cube all take `--seed`; link has `--explore` / `--sweep`). Real-* already shows 11 certified specimens from one pipeline.
- 2D: `build.py` `stream(seed, label)` regenerates cuts, rotations, distractors from the image pool (~33 images). Same plan × new seeds → **many variants per task id** without new assets.
- First-pass train budget target: **~200–500 episodes** (mix of the 36 + seeded variants). Confirmatory stays on the frozen 36 + held-out families.

**PR #32 puzzle-factory:** 20+ games (`beam-dock` … `survey-courier`) with graders. Use as **extra training environments only** after E0–E3 work; not required to start.

**Oracle → SFT for free:** every task has `solution/answer.json` + `solve.sh`. Current oracle dumps all placements in one `edit_board` then `submit` (no visual loop). Synthesize multi-turn warm-start trajectories on CPU:
1. `view` reference / board  
2. place from answer (chunked by k pieces)  
3. `submit`  
→ ~36 + seeded variants of (image, tool-call) trajectories. Zero GPU.

Graders and MCP tools (`view` / `edit_board` / `status` / `submit`) are already the reward and action space.

---

## 3. Experiments (ranked cheapest → most informative)

GPU-hours assume **1× A100-80GB** unless noted. Base model default: **Qwen2.5-VL-3B-Instruct**. Arms: **T** = tool-only MCP; **X+P** = sandboxed python + pixels-to-code (same NativeAgent loop, switches on). Metric primary: **exact_success / reward** on train env; transfer: **no-tool VQA accuracy** on held-out items built from the same tasks.

| Rank | Exp | Question | Setup | Metric | GPU-h (A100-80) | If yes → next | If no → next |
| ---: | --- | --- | --- | --- | ---: | --- | --- |
| **0** | Zero-shot baselines | Ceiling / floor | Base 3B (+ optional 7B) × arms T and X+P × ~12 easy tasks × 1 seed | exact_success by arm | **2–4** (inference) | Pick train curriculum from tasks with non-zero reward diversity | Drop impossible families; shorten horizon |
| **1** | Oracle-SFT LoRA | Can the model imitate tool use at all? | LoRA on synthesized oracle trajectories; T-format only; ~1–3 epochs | train exact_success; smoke on 8 tasks | **4–8** | Use as GRPO init | Debug MCP wiring / image encoding before any RL |
| **2** | Short GRPO LoRA — arm T | Does tool-only RL learn the puzzles? | Init from E1; GRPO ~200–400 episodes; LoRA; vLLM rollouts | exact_success curve; reward diversity | **12–20** | Run E3 | Cold-start ladder (easier seeds → harder); else stop (feasibility) |
| **3** | Short GRPO LoRA — arm X+P | Same compute, code affordances | Matched steps/episodes to E2 | exact_success; % code-tool calls | **12–20** | Matched-success checkpoint pair → E4 | If X+P ≫ T in-domain only, still run E4 (lock-in test) |
| **4** | Transfer eval | G1 / G3 | Eval both π_T and π_{X+P} under **both** harnesses + format retarget | cross-harness exact_success; retargeted gap | **2–4** | If asymmetric → E5 | If symmetric collapse → publish elicitation-only; skip big spend |
| **5** | No-tool VQA probe | G1 / G2 primary | Static VQA from same tasks (multi-view / next-placement / piece-ID); no MCP | VQA acc; Δ(π_T−π_{X+P}) at matched ID success | **4–8** (build CPU; eval GPU) | Preregistered confirmatory seeds | Null → family ablation before more GPU |
| **6** | Family ablation | G4 | Train on one family at a time (or leave-one-family-out) | probe Δ by family | **8–16** | Focus curriculum on drivers | Uniform → scale model/steps |
| **7** | Scale / length | Robustness | Qwen2.5-VL-7B or Qwen3-VL-4B/8B; longer GRPO; or +PR#32 games | same as E2–E5 | **24–40** | Confirmatory multi-seed | Cap spend; write with 3B results |
| **8** | Confirmatory | Paper claim | Preregister primary comparison; 3 seeds; held-out families untouched | bootstrap CI on Δ | **16–32** | Paper figures | Report null |

**First-pass total (E0–E5): ~36–64 GPU-h on 1× A100-80GB.**  
**Whole first program incl. E6–E8 buffer: ~80–120 GPU-h.**

---

## 4. Software stack

### Survey (verified 2026-11-01)

| Repo | Stars / last push | VLM | Multi-turn tools | LoRA | vLLM | Fit for our MCP env |
| --- | --- | --- | --- | --- | --- | --- |
| [hiyouga/EasyR1](https://github.com/hiyouga/EasyR1) | ~5.2k / 2026-09 | Qwen2.5/3-VL | weak (dataset GRPO) | yes | yes | Great for SFT + VQA; not native multi-turn agent |
| [verl-project/verl](https://github.com/verl-project/verl) | ~24k / 2026-11-01 | yes | tool-calling / agent-loop (v0.4+) | yes | yes | Strong backend; wire env ourselves |
| [mll-lab-nu/VAGEN](https://github.com/mll-lab-nu/VAGEN) | ~0.5k / 2026-10-29 | yes (NeurIPS'25) | **yes** (multi-turn VLM agents) | via verl | yes | **Best conceptual fit**; env/harness boundary |
| [NovaSky-AI/SkyRL](https://github.com/NovaSky-AI/SkyRL) | ~2.5k / 2026-11-01 | limited | excellent agent layer; Harbor recipe | yes | yes | Strong for long-horizon tools; vision secondary |
| [OpenPipe/ART](https://github.com/OpenPipe/ART) | ~10.8k / 2026-10 | mostly text | multi-step agents | yes | yes | Fast agent RL; vision not first-class |
| [alibaba/ROLL](https://github.com/alibaba/ROLL) | ~3.4k / 2026-11 | yes | agent recipes | yes | yes | Viable alt backend |
| VTool-R1 | ICLR'26 | yes | visual tools on verl | — | — | Recipe reference for tool+VLM RL |

Unsloth "vision GRPO" is not a maintained first-class stack (search hits are forks). rLLM last push ~2025-09 — stale.

### Pick

- **Primary: VAGEN (VAGEN-Lite on verl agent-loop)** — multi-turn VLM agent RL with image observations; env interface is the natural place to wrap our MCP session (`view` PNG → observation, `edit_board`/`submit` → action).  
- **Fallback: EasyR1** — for E1 oracle-SFT and E5 VQA GRPO/SFT in one afternoon; if VAGEN env wiring slips, run T/X+P rollouts with our NativeAgent loop offline and train on logged trajectories in EasyR1/verl.

Wire plan: one thin `PuzzleBenchEnv` (reset → task seed; step → MCP tool; reward → grader). Same env behind both arms; arm difference is tool set, not env code.

### Base models (exist as of Nov 2026)

| Model | Role |
| --- | --- |
| [Qwen/Qwen2.5-VL-3B-Instruct](https://huggingface.co/Qwen/Qwen2.5-VL-3B-Instruct) | **Default** — proven in EasyR1 GRPO+LoRA recipes |
| [Qwen/Qwen2.5-VL-7B-Instruct](https://huggingface.co/Qwen/Qwen2.5-VL-7B-Instruct) | Scale-up (E7) |
| [Qwen/Qwen3-VL-4B-Instruct](https://huggingface.co/Qwen/Qwen3-VL-4B-Instruct) / [8B](https://huggingface.co/Qwen/Qwen3-VL-8B-Instruct) | Newer gen (no official 3B/7B); try after 2.5-VL path works |
| [OpenGVLab/InternVL3-2B](https://huggingface.co/OpenGVLab/InternVL3-2B) | Optional second family for robustness |

---

## 5. Hardware and cost

| Resource | Choice |
| --- | --- |
| Train GPU | **1× A100-80GB** on Modal (LoRA GRPO 3B fits; EasyR1 table: GRPO LoRA 3B ≈ 1×24GB) |
| Alt | 1× H100 if queue/speed matters; 1× L40S for cheap SFT/inference |
| CPU lane | swarmory / plain Modal CPU for env wrap, oracle traj synth, analysis, figure code |
| Rates (Modal public, ~Sep 2026) | A100-80 ≈ **$2.50/GPU-h**; H100 ≈ **$3.95/GPU-h**; L40S ≈ **$1.95/GPU-h** ([modal.com/pricing](https://modal.com/pricing)) |

**Total first-program budget (once, planning number): ~$100–250** on A100-80GB for E0–E8 (~80–120 GPU-h incl. retries), with first-pass E0–E5 aiming **~$90–160**.  
Headroom now: STOP $196 − USAGE ~$12 ≈ **$184** this month. First pass fits; confirmatory (E8) may spill into next month's cap. Prefer A100 over H100 to stay under the cap. No per-run dollar lines in status updates — only this program range + GPU-hours.

---

## 6. The loop (Puzzler as overseer)

```
  [swarmory / CPU agents]          [Modal 1×GPU jobs]
   env wrap, traj synth,             E1 SFT, E2/E3 GRPO,
   VQA build, analysis,              eval inference
   figure drafts
              \                     /
               v                   v
            results/RESULTS.tsv  +  traces/{exp_id}/
               \                   /
                v                 v
              Puzzler reads → picks next exp
                    |
          hard design/review only → Astra or Opus
```

**Agents:** 1–2 CPU coding agents (swarmory or direct) + 1 GPU job at a time (parallelize only when two jobs are independent and headroom allows).  
**Astra/Opus:** pulled for design forks and paper claims only — not for routine training babysitting.

**Logged per run (minimum rigor):**
- `exp_id`, git commit, config yaml hash, model id, LoRA rank, arm (T|X+P), seed, n_episodes/steps  
- primary metrics + raw trial table  
- trace dir pointer  
- prereg note: for confirmatory (E8), primary comparison written **before** the run in `results/PREREG.md`

**Rigor kept:** preregister primary Δ before confirmatory; held-out families untouched; ≥3 seeds on the claim run; bootstrap over items×seeds. Everything else stays light.

---

## 7. Week 1

| Day | Build | Run | Read by EOD |
| ---: | --- | --- | --- |
| **1** | `PuzzleBenchEnv` wrapper (MCP session ↔ gym step); oracle traj synthesizer; RESULTS.tsv schema | — | Env smoke: reset/step/reward on 2 tasks |
| **2** | EasyR1 or VAGEN install on Modal; LoRA SFT script; NativeAgent arm switches T vs X+P wired | **E0** zero-shot 3B on ~12 tasks × 2 arms | E0 table: which tasks have signal |
| **3** | VQA probe builder (from task images + answer) | **E1** oracle-SFT LoRA | **Day-3 read:** E0 + E1 smoke — does SFT imitate tool calls? |
| **4** | GRPO config; curriculum = non-zero E0 tasks + easy seeds | Start **E2** (arm T) | Loss/reward curve health |
| **5** | — | Finish E2; start **E3** (X+P) matched | T learning curve vs X+P early |
| **6** | Cross-harness eval harness | **E4** transfer | Cross-harness matrix |
| **7** | Probe eval script | **E5** no-tool VQA on base / π_T / π_{X+P} | **Day-7 read:** first Δ(π_T−π_{X+P}) on probe — decide E6 vs E7 vs stop |

---

## 8. Paper sketch (5–6 figures)

| Fig | Content | From |
| ---: | --- | --- |
| **1** | Setup: same task, two training affordances, shared no-tool probe | diagram (E0 design) |
| **2** | In-domain learning curves T vs X+P (matched compute) | E2, E3 |
| **3** | Cross-harness transfer matrix + format-retarget control | E4 |
| **4** | Primary: no-tool VQA Δ at matched ID success (with CI) | E5, E8 |
| **5** | Family ablation — where the effect lives | E6 |
| **6** | Qualitative: tool traces / failure modes (view→edit vs code scripts) | traces from E2–E4 |

---

## First runs to approve

1. **E0** — zero-shot Qwen2.5-VL-3B, arms T and X+P, ~12 tasks (inference GPU-h only).  
2. **E1** — oracle-SFT LoRA on synthesized trajectories.  
3. **E2** — short GRPO LoRA arm T (only if E1 smoke passes).

After E2+E3+E5 results land, Puzzler proposes the next spend (E6 vs E7 vs confirmatory) from the table — no big-bang commitment.

