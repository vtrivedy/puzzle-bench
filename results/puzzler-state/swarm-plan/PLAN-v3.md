# PLAN-v3 — Harness shapes what a VLM learns

**Date checked:** 2026-11-01 (America/New_York)  
**Repo pin:** `/workspace/jigsaw-bench` @ `f2db63d5` · Harbor **0.23.0** (pyproject `harbor[modal]==0.23.0`, modal==1.6.1)  
**Prior:** `DESIGN.md` / `LIT.md` (harness-shapes-behavior) · audit `audit-1101/AUDIT.md`  
**Status:** C0 complete (0/16 exact on easy T-arm). Planning otherwise. No research-brain writes.  
**Supersedes:** `PROGRAM.md` (rejected: old models, guessed GPU-h, weak hyp↔exp map).  
**B-redo:** replaces stale Qwen3-VL-8B pick with current Qwen3.5-class native VL (Gated DeltaNet hybrid). Checked 2026-11-01.

---

## A. Hypothesis and measurement map

### Primary hypothesis (falsifiable)

**H1.** Holding PuzzleBench task, tools surface (MCP), and grader fixed, post-training the same base VLM under **tool-only (T)** vs **code+pixels (X+P)** changes what transfers to a **common-interface no-tool probe** (PuzzleBench-derived VQA / next-placement / multi-view items with MCP and code stripped).

Compare checkpoints at **matched in-distribution exact_success** (primary) and secondarily at matched model-token budget. After a short **format-retarget** fine-tune so neither side is locked out of the eval interface (DCAS control):

- **Supports H1:** at matched ID success, `acc(π_T) − acc(π_{X+P})` on the sealed probe exceeds a preregistered equivalence margin (bootstrap over items × seeds), with π_T > π_{X+P}.
- **Refutes H1 (null):** |Δ| inside the margin.
- **Refutes H1 (opposite / Kim):** π_{X+P} beats π_T on the probe after retargeting (“more informative harness transfers better”).
- **Ambiguous / stop:** arm T never leaves zero within-group reward diversity after a bounded cold-start ladder — report feasibility failure, do **not** claim a skill negative.
- **Not evidence for H1:** raw score collapse of π_{X+P} when code is removed without retargeting (DCAS format lock-in alone predicts that).

### Secondary hypotheses (≤3)

**H2 (elicitation).** Same fixed model under factorial arms shows stratum-structured score gaps that exceed the **rerun flip rate** (Liu & Han). Does not gate H1.

**H3 (mechanism = vision).** Freezing the vision tower during T-training kills most of the probe gain vs training it; representation probes of piece pose / adjacency move under T, not under X+P.

**H4 (which switch).** Ablating **X** (exec) vs **P** (pixels-to-code) vs **M** (persistent memory) shows the probe gap is driven by a named switch (predicted: **P** and symbolic decode via **X** on shadow/cavity; **M** secondary per VISTA).

### Measurement map

| Hyp | Exact measurement | Experiment(s) | Supports | Refutes | Ambiguous |
| --- | --- | --- | --- | --- | --- |
| **H1** | Δ probe accuracy `π_T − π_{X+P}` at matched ID `exact_success`; sealed holdout families; 3 seeds; after format-retarget | E1 (SFT init) → **E2/E3** (GRPO T vs X+P) → **E4** (cross-harness + retarget) → **E5** (probe) → E8 (confirm) | Δ > margin, π_T better | null or opposite | T never learns |
| **H2** | Per-stratum `exact_success` by arm; harness flip ≫ T-vs-T and X+P-vs-X+P rerun flip | **E0** factorial eval | structured gaps > rerun flip | gaps ≤ rerun noise | token/wall-clock curves cross (report both) |
| **H3** | Probe Δ when vision tower **frozen (ablation)** vs **trainable (default LoRA on ViT blocks+merger)**; linear probe accuracy on pose/adjacency from vision activations | **E6** (frozen-vision ablation vs default) after E5 signals H1 | freeze kills T probe gain | freeze ≈ default train | both arms move reps equally |
| **H4** | Probe / ID scores for T, X, X+P, T−M | **E0** (+ optional E7 ablate train) | one switch dominates | all switches ≈ | interactions (report factorial) |

**Deleted (no row):** week timelines, swarmory ceremony, Codex-vs-MCP as causal contrast, “pixel-matching” as the sole headline (symbolic decode via X is the broader mechanism — DESIGN v2).

---

## B. Model choice (Nov 2026)

**Correction:** Qwen3-VL (Oct 2025 dedicated VL line) is **not** current. Qwen’s open models are now **natively vision-language** (“Causal Language Model with Vision Encoder”) on the **Qwen3.5 architecture** (Gated DeltaNet hybrid attention + MTP). Sources checked 2026-11-01:

- https://github.com/QwenLM/Qwen3.5
- https://huggingface.co/Qwen/Qwen3.5-9B
- https://huggingface.co/Qwen/Qwen3.5-4B
- https://huggingface.co/Qwen/Qwen3.6-27B
- https://huggingface.co/Qwen/Qwen3.8-27B
- https://huggingface.co/Qwen/Qwen3.8-Flash-Next
- https://huggingface.co/collections/google/gemma-4
- https://huggingface.co/OpenGVLab/InternVL3_5-4B-HF
- https://huggingface.co/allenai/Molmo2-8B
- https://huggingface.co/moonshotai/Kimi-VL-A3B-Instruct
- https://huggingface.co/zai-org/GLM-4.5V
- https://huggingface.co/openbmb/MiniCPM-V-4_5
- https://huggingface.co/docs/trl/en/grpo_trainer

### Current Qwen sizes (all native VL)

| Line | Date | Sizes | Notes |
| --- | --- | --- | --- |
| **Qwen3.5** | Feb 2026 | **0.8B, 2B, 4B, 9B, 27B**, 35B-A3B, 122B-A10B, 397B-A17B | Dense ladder through 27B; GDN hybrid; early-fusion VL |
| **Qwen3.6** | Apr 2026 | **27B, 35B-A3B** only | Same `qwen3_5_moe` arch family; **no small 3.6** |
| **Qwen3.8** | Aug 2026 | **27B dense**; **Flash-Next** = **125B + 51B n-gram + 4B MTP, ~6B activated** | Flash-Next = QSA + Gated Residual + n-gram embedding (preview of Qwen4). **No small 3.8** |

Vision encoder tokenization (Qwen3.5 preprocessor; same as prior VL formula): `patch_size=16`, `spatial_merge_size=2` → **32 px/token**. At our 768×768 views: **(768/32)² = 576 image tokens/view**. Confirmed on card tables (320→100, 512→256, 768→576, 1024→1024).

### Survey table (cheap LoRA RL lens)

| Model | Size / active | License | Tool / agentic | Spatial / embodied (card) | Stack fit for us |
| --- | --- | --- | --- | --- | --- |
| **Qwen3.5-9B** | 9B dense | Apache-2.0 | Native tool calling (BFCL-V4 **66.1**, TAU2 **79.1**); TIR-Bench **45.6/31.9** | ERQA **55.5**, EmbSpatial **83.0**, RefSpatial **58.5**, BabyVision **28.6/25.8**, OSWorld-Verified **41.8**, ScreenSpot-Pro **65.2** | TRL agent list names Qwen3.5; Axolotl `9b-lora-vision.yaml`; vLLM Qwen3.5 recipe |
| Qwen3.5-4B | 4B dense | Apache-2.0 | Solid agent (TAU2 **79.9**) | ERQA **54.0**, EmbSpatial **81.3**, BabyVision **16.0/19.1**, OSWorld **35.6** | Same stack; cheaper scale-down |
| Qwen3.5-2B / 0.8B | 2B / 0.8B | Apache-2.0 | Weaker | Enough for smoke | Debug / cold-start ladder |
| Qwen3.5-27B | 27B dense | Apache-2.0 | Stronger | Higher absolute VL | Expensive for first causal pass |
| Qwen3.6-35B-A3B | ~35B / **~3B act** | Apache-2.0 | TRL agent list includes it | Newer coding/agent gen; MoE | Scale-up option; LoRA needs expert targets |
| Qwen3.6-27B | 27B | Apache-2.0 | — | Mid | No small sibling |
| Qwen3.8-27B | 27B | Apache-2.0 | Strong MM agent (ClawEval-MM, AndroidWorld **81.9**) | ERQA **65.5** | Too big as primary; stack younger |
| Qwen3.8-Flash-Next | 125B+51B n-gram / **~6B act** | Apache-2.0 | Frontier agentic MM | ERQA **72.3**, ClawEval-MM Pass@3 **64.4** | Wrong size/arch novelty for cheap LoRA RL |
| Gemma 4 | E2B–31B | Apache-2.0 | TRL tools list | Strong general MM | Fine alt; less PuzzleBench-like spatial suite |
| InternVL3.5 | 1B–38B + MoE | Near-Apache | GUI/embodied claims | Strong MMBench-class | No InternVL4 found; InternVL-U 4B is gen+edit, not our agent loop |
| Molmo2 | 4B/8B/O-7B | Ai2 | Grounding | Pointing SOTA-ish | **No Molmo3** found; weak tool-RL ecosystem |
| MiniCPM-V | 4.5 / **4.7** (~8B) | Apache-ish | Lighter agent | OCR/video strong | Possible; thinner RL surface than Qwen3.5 |
| Kimi-VL-A3B | ~16B / ~3B act | Moonshot | Agent claims | Efficient | Thinner TRL+Harbor path |
| GLM-4.5V | ~106B / ~12B act | Z.AI | Strong MM | Too big | **No open GLM-5V** found (hosted only) |

### Picks

**Primary: `Qwen/Qwen3.5-9B`.**  
Reasons: current native-VL generation (not Qwen3-VL); Apache-2.0; best published spatial + visual-agent numbers in the cheap dense band (ERQA 55.5, EmbSpatial 83.0, BabyVision 28.6, OSWorld 41.8); native tool calling; named in TRL GRPO **agent/tools** supported models (`Qwen/Qwen3.5-2B` example); Axolotl ships `9b-lora-vision.yaml`; BF16 weights ~18 GB → 1×H100 with LoRA + vLLM colocate headroom; thinking can be disabled via `chat_template_kwargs.enable_thinking=False` (required for train — see §D).

**Scale point: `Qwen/Qwen3.5-4B`.**  
Same family, same hybrid arch, same VL tokenizer; ~0.75× episode wall → cheaper parallel arms / ablations. Bounds “only works at 9B.” Optional later scale-**up**: `Qwen3.6-35B-A3B` (~3B active) if 9B saturates and we want MoE capacity without 27B dense cost.

**Debug: `Qwen/Qwen3.5-2B` (fallback `0.8B`).**  
C0 plumbing, E1 format smoke, cold-start ladder if T reward is zero. **No small Qwen3.6 or 3.8 exists** — debug stays on 3.5.

**Rejected:** Qwen3-VL-\* (superseded); Qwen2.5-VL; Flash-Next / 27B+ as primary (cost + arch novelty); GLM-4.5V / Kimi as day-one (stack risk).

**Zero-shot on PuzzleBench:** no public numbers. Frontier MCP baselines (`baselines.json`, 2026-10-31): easy match/completion often solved; shadow/cavity/large assembly near floor. E0 measures 9B zero-shot — do not invent a number.

### Hybrid Gated DeltaNet — stack support (checked 2026-11-01)

| Layer | Status | Cite / detail |
| --- | --- | --- |
| **Transformers** | Supported | `Qwen3_5ForConditionalGeneration` / MoE variant (Axolotl docs) |
| **vLLM multimodal** | **Works on current/nightly** | Card requires `uv pip install vllm --extra-index-url https://wheels.vllm.ai/nightly`; recipe at docs.vllm.ai for Qwen3.5. Tool-call parser `qwen3_coder`. GDN multimodal path present; **pin a known-good nightly/release in C0** |
| **vLLM ↔ TRL weight sync** | Caveat | Community: text-only Qwen3.5 GRPO + vLLM sync reported working on recent TRL (≥~0.27 band). **vLLM LoRA with packed QKVZ (`in_proj_qkv`/`in_proj_z`) is fragile** — prefer **merge LoRA → full-weight sync** for rollouts, or colocate without `vllm_enable_lora` |
| **TRL GRPO agent + tools** | **Listed** | Docs “Supported Models” under Agent Training include **Qwen3.5** and **Qwen3.6**. Multimodal tool responses (`type:image`) documented. Harbor env integration table present |
| **TRL classic VLM GRPO notebook** | **Lag** | “Training Vision Language Models” tested list still Gemma3 / Qwen2.5-VL / SmolVLM — **not** Qwen3.5. Path for us is **agent Env + tool images**, not the static VLM dataset script |
| **PEFT LoRA targets** | **Must include DeltaNet** | Axolotl: add `linear_attn.in_proj_qkv`, `linear_attn.in_proj_z`, `linear_attn.out_proj` alongside `q/k/v/o_proj`. Omitting GDN layers under-adapts the hybrid stack |
| **Axolotl** | Ready for SFT warm-start | `examples/qwen3.5/9b-lora-vision.yaml`; FLA (`flash-linear-attention`) needed if `sample_packing: true` (vision configs use packing false) |
| **HF cookbook / prime-rl** | Partial | No first-party “Qwen3.5-VLM GRPO Harbor” cookbook found. Prime-rl: multimodal RL + GRPO yes; Verifiers HarborTaskset targets Harbor **0.24** and rejects multi-`steps` tasks — our pin is **0.23**; bash-centric, not MCP image tools. **Not day-one primary** |
| **Thinking mode** | **Train with OFF** | Default thinking can 10–30× decode tokens → destroys episode budgets. Pass `enable_thinking=False` in train + eval unless a named thinking ablation |

**Verdict:** Hybrid does **not** block the stack. Primary path stays **TRL GRPO + custom HarborEnv**. Extra work vs pure-Transformer VL: (1) DeltaNet LoRA targets, (2) avoid fragile vLLM-LoRA QKVZ packing, (3) pin vLLM build in C0, (4) thinking off. If C0 shows vLLM multimodal GDN broken on pinned build → fall back to transformers continuous batching for gen (slower) or Gemma 4 E4B as architecture-risk hedge — only after C0 evidence.

---

## C. Stack and Harbor fit

### Contenders (checked 2026-11-01)

| Stack | Multimodal multi-turn + tool images | LoRA / PEFT | vLLM rollouts | Async / scale | Sandboxed code tool | Modal | Maturity for *our* tasks |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **HF TRL GRPO + Harbor env** | Yes: tool/env may return `[{type:image},{type:text}]`; injected next turn ([TRL GRPO](https://huggingface.co/docs/trl/en/grpo_trainer)) | PEFT; **add DeltaNet targets** | `use_vllm` colocate/server; **merge-LoRA sync** for GDN | Harbor `environment_type` includes **`modal`** | Custom tool on HarborEnv | Native | **Best fit.** Custom Env = MCP surface; verifier → `env.reward` |
| **Prime verifiers + prime-rl** | Multimodal RL supported; Harbor via `HarborTaskset` | Via prime-rl | Own stack | Prime + Modal VM | Possible | Documented | HarborTaskset → Harbor **0.24**; rejects `steps`; cookbook bash-centric. Our pin **0.23.0**. Fallback after bump |
| Axolotl | SFT/vision LoRA yes | First-class Qwen3.5 vision configs | N/A (SFT) | DIY | N/A | DIY | **E1 warm-start only**, not GRPO loop |
| verl / VAGEN / SkyRL / ART | VAGEN: multi-turn VLM agent RL | Varies | Varies | Good at scale | DIY | DIY | More glue; weaker Harbor-native path |

### How Harbor tasks plug in

PuzzleBench tasks are Harbor dirs (`task.toml`, `environment/` MCP episode server, `tests/` verifier). Installed Harbor **0.23.0**. No `steps` key in sampled `task.toml` (single-step Harbor task = one agent episode; multi-turn inside the agent).

```
jigsawbench/tasks/<id>/          # Harbor task tree (unchanged graders)
        │
        ▼
PuzzleBenchEnv(HarborEnv)        # custom agent= harness
  tools: view, edit_board, status, submit
  (+ python when arm has X; pixel paths when P; notes when M)
  view/status → [{"type":"image", "image": PIL}, {"type":"text",...}]
  reset(task_dir) → instruction; end → Harbor verifier → env.reward
        │
        ▼
GRPOTrainer(
  model=Qwen3.5-9B,
  processing_class=AutoProcessor,
  environment_factory=PuzzleBenchEnv,
  peft_config=LoRA(+DeltaNet targets),
  args=GRPOConfig(use_vllm=True, max_tool_calling_iterations=24,
                  chat_template_kwargs={enable_thinking: False}, ...)
)
        │
        ▼
Eval: same Env + same task dirs (and/or `harbor run` with checkpoint policy)
```

**Arm switches** live only in the Env (presence of `python`, whether view PNGs land in the interpreter FS, persistent memory). One trainer loop; no Codex-vs-MCP confound.

**Fit verdict:** Primary = **TRL GRPO + custom HarborEnv on our task tree**. Axolotl = E1 SFT helper. Prime = fallback for scale/eval after Harbor 0.24 bump — not multimodal tool path day-one.

---

## D. Experiments (only those on the map)

### Shared protocol

| Knob | Value | Source |
| --- | --- | --- |
| Base | **Qwen3.5-9B** (E0 also 2B smoke; optional 4B scale) | §B |
| Thinking | **`enable_thinking=False`** train+eval | Card default is on; would 10–30× decode |
| Arms | **T** (MCP+M), **X** (exec, no pixel FS), **X+P** (exec+pixels+M), **T−M** (eval ablate) | DESIGN v2 |
| Train curriculum | Easy stratum first: match-*, completion-{a01,t03,n04}, assembly-{t06,n02}, vase-02 | baselines.json |
| Max tool iterations (train) | **24** | Below mid medians (69 tools); TRL `max_tool_calling_iterations` |
| Image tokens | Force views ≤768px / `max_pixels` → **576** img tokens/view (patch16×merge2) | preprocessor + `render3d.py` default 768 |
| Keep images in context | 8 | `_IMAGE_HISTORY_KEEP_IMAGES` in `providers.py` |
| LoRA | r=16–64, α=r; targets **LM** (`q/k/v/o_proj` + GDN `in_proj_qkv/z/a/b,out_proj` + MLP) **+ vision** (`visual.blocks.*.attn.{qkv,proj}`, `mlp.linear_fc{1,2}`, `merger.linear_fc{1,2}`); `lm_lr` **1e-5**, `vision_lr` **5e-6** (lower). Frozen vision = E6 ablation only. Alt: full-FT vision+merger + LoRA LM | Vivek override 2026-11-01; Axolotl Qwen3.5 + TRL |
| GRPO | `num_generations` **G=8**, prompts/step **P=4** → 32 eps/step; `beta=0.0` unless drift | TRL defaults |
| vLLM sync | **Merge** adapter (incl. vision) into full weights before sync — vLLM LoRA hot-load often misses vision modules; prove vision-embed + image-logprob change post-merge | §B stack + Vivek override |
| Seeds | Train 1 seed until E5; confirm **3 seeds** in E8 | H1 |
| Holdout | Seal by **family**: shadow, link, restore, map, motion + 2 reserved assembly/completion ids | — |
| Data volume | **2D:** 30 masters → seed-regenerated cuts (CPU). **3D:** certified variants = tens; prefer frozen ids + 2D volume for RL | Measured attempt |

### Token → wall-clock arithmetic (inputs shown)

Measured from `jigsawbench/data/baselines.json` (108 trials, 2026-10-31):

| Stratum | Median tool_calls | Median image_views |
| --- | ---: | ---: |
| Easy (9 tasks × 3 models) | **8** | **6** |
| Mid | 69 | 39 |
| All | 43.5 | 24.5 |

Per training episode (**planned**, thinking **off**; not yet measured on Qwen3.5 — C0 replaces these):

| Quantity | Formula | Value |
| --- | --- | ---: |
| Img tokens / 768 view | `(768/32)²` | **576** |
| Turns / ep `n` | between easy median and cap | **12** |
| Avg images in window | ≤ keep-8 | **~4** |
| Prefill / turn | `4×576 + 1200` text | **3504** |
| Prefill / ep | `3504×12` | **≈42 048** tokens processed |
| Decode / ep | `12×250` (tool-call turns, thinking off) | **≈3000** tokens |
| Decode if thinking on | rough 10–30× | **do not train this way** |

Episode wall-clock **C0-measured** on 1×H100 BF16 vLLM (thinking off, easy T-arm, 16 eps): **mean 38.48 s** (range 15.6–53.2). Decode **~4.9k tok/ep** @ **~118 tok/s** over episode wall. TRL **keeps all images** (peak 5–22/ep, not keep-8). MCP fraction **not instrumented**. Peak VRAM report **0.0** (instrumentation bug — vLLM subprocess). Prior estimate was 40–85 s / 70–100 tok/s.

GRPO step (refit from C0 mean 38.5 s; still ignores G=8 longer rollouts + train backward): 32 episodes, concurrency **C=4** → gen **≈5.1 min/step** × 1.3 → **≈6.7 min/step**.  
**200 steps / arm (9B):** **18–35 GPU-h** (point ~22; upper raised for image-context growth under TRL keep-all + GRPO). Was 23–49 pre-C0.  
**200 steps / arm (4B scale):** **14–28 GPU-h** (scaled).  
**Signal warning:** C0 exact_success **0/16** ⇒ **GRPO has no reward signal on this easy tier as-is** (need E1/SFT/cold-start ladder before E2).

No honest public H100 multimodal episode/s for Qwen3.5-9B found; decode band informed by prior Qwen3-VL-8B BF16 vLLM cites on RTX PRO 6000 (~92 tok/s single-image) and GDN throughput claims — **C0 is mandatory**.

Modal GPU list + $/s ([modal.com/pricing](https://modal.com/pricing), 2026-11-01):

| GPU | $/s | $/h |
| --- | ---: | ---: |
| B300 | 0.001972 | 7.10 |
| B200 | 0.001736 | 6.25 |
| H200 SXM | 0.001261 | 4.54 |
| **H100 SXM5** | 0.001097 | **3.95** |
| RTX PRO 6000 | 0.000842 | 3.03 |
| A100 80GB | 0.000694 | **2.50** |
| A100 40GB | 0.000583 | 2.10 |
| L40S | 0.000542 | 1.95 |
| A10 | 0.000306 | 1.10 |
| L4 | 0.000222 | 0.80 |
| T4 | 0.000164 | 0.59 |

Starter plan: GPU concurrency **10**.  
**Default train GPU: 1×H100** (9B BF16 + vLLM + LoRA headroom). Eval-only: A100-80 or L40S. Harbor pin: **0.23.0**; Modal SDK pin in repo: **1.6.1**.

### Experiment table

| ID | Maps to | Model / arms | Data | SFT warm-start | RL settings | Steps / seeds | Eval | GPU | Wall-clock (est.) | GPU-h (est.) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | ---: |
| **C0** | pins throughput | **9B** · T | 16 easy episodes | — | thinking off, vLLM pin | 1 | timing only | 1×H100 | **~15 min success (~49 min all apps)** | **~0.25 work / ~0.82 all apps; 0/16 exact** |
| **E0** | H2, H4 | 9B (+2B smoke) · T, X, X+P, T−M | 12–16 curriculum × **4 trials** + **1 rerun** | — | — | — | exact_success, taxonomy, flip rate | 1×H100 or A100 | ~8–16 h serial; **~3–5 h** @ 4-way | **8–16** |
| **E1** | enables H1 | 9B · T-format | Oracle→multi-turn trajectories on curriculum + seed variants; CPU build | LoRA SFT 1–3 ep (Axolotl vision OK) | — | 1 | ID smoke 8 tasks | 1×H100 | 2–6 h | **4–8** |
| **E2** | H1 | 9B · **T** | Curriculum episodes | Init E1 | GRPO LoRA on LM+GDN **+ vision blocks/merger**, G=8, P=4, max_iters=24, thinking off, vision_lr&lt;lm_lr | **200** / 1 seed | ID curve + vision drift probes | 1×H100 | 18–35 h (C0-refit; +vision LoRA VRAM TBD) | **18–35** |
| **E3** | H1 | 9B · **X+P** | Matched to E2 | Init E1 (same) | Matched compute to E2 | 200 / 1 | ID curve; % python / pixel reads | 1×H100 (**∥ E2**) | 18–35 h (C0-refit) | **18–35** |
| **E4** | H1 / DCAS | π_T, π_{X+P} | Same tasks | Short retarget SFT each way (~1–2 GPU-h) | — | — | Cross-harness exact_success | 1×A100/H100 | 3–6 h | **4–8** |
| **E5** | **H1 primary** | both π + base | Sealed probe (CPU from holdout) | — | — | — | Probe acc; Δ at matched ID | 1×A100 | 2–4 h | **4–8** |
| **E6** | H3 | 9B · T | Same as E2 half-scale | E1 | GRPO **frozen-vision ablation** vs default vision-LoRA (not “unfreeze”) | 100 steps | Probe + embedding drift/CKA | 1×H100 | 12–25 h | **12–25** |
| **E7** | H4 | 9B · X vs X+P train | Matched short | E1 | 100 steps each | 100×2 | Probe + ID | 2×H100 ∥ | 12–25 h | **24–50** |
| **E8** | H1 confirm | 9B (opt. 4B) | Holdout families | best recipe | 3 seeds × (T, X+P) | 3 | Preregistered Δ CI | 2–3×H100 | depends | **40–90** |

**First causal pass (C0+E0+E1+E2+E3+E4+E5):**  
GPU-h ≈ `0.8 + 12 + 6 + (18..35)×2 + 6 + 6` ≈ **61–101 GPU-h** on H100 (C0-refit; **blocked on signal:** 0/16 exact).  
At $3.95/h: rough **$300–$510** if all H100; mix A100 for E0/E4/E5 to pull down.  
**Parallelism:** E2∥E3 on 2×H100 → ~1.5–2.5 days train wall, not weeks. Starter concurrency 10.

**What breaks the estimate:** C0 shows episode ≠ 40–85 s; thinking left on; sandbox slower than model; G/P raised; image cap >576 tokens; vLLM GDN fallback to slow transformers CB.

### Calibration run first (C0)

**C0 done** (Modal `ap-YmOL82EZXQp0Ou9ywxOzCQ`, vLLM 0.32.0, notes in `runs/c0/NOTES.md`):

1. Measured: **38.48 s/ep**, **~118 tok/s**, images kept-all (peak 5–22), MCP fraction not instrumented, VRAM counter broken (0.0).  
2. LoRA merge smoke **OK** (CPU, 34 s; prior run had vision frozen — **superseded**: default is vision LoRA on blocks+merger; frozen = E6 only).  
3. E2/E3 GPU-h refit to **18–35** (was 23–49).  
4. **0/16 exact_success ⇒ GRPO has no signal on this tier as-is** — do not launch E2/E3 for learning until E1/SFT/cold-start addresses zero reward.

Completion-* were excluded from the timed 16 (AUDIT).

---

## E. Validity risks (design-specific)

| Risk | Handling |
| --- | --- |
| **T gets zero reward** | Easy curriculum; E1 oracle SFT before GRPO; cold-start ladder (**2B → 9B**); stop rule in H1 |
| **Format lock-in ≠ skill** | E4 retarget SFT both ways before claiming H1; never cite raw C→T collapse |
| **Token / wall-clock confound (Liu & Han)** | Budget curves ≥3 wall-clock caps; report tokens; rerun flip floor in E0; interpreter CPU-sec metered on X* |
| **Held-out leakage** | Family seal list written before E0; probe scripts don’t read seal scores into train |
| **Arm switches confounded** | Shared agent loop; only X/P/M flip; no Codex CLI in science path |
| **Grader / fixed-piece bug (AUDIT)** | 2D fixed-piece reject (already correct in 3D) before train |
| **Code sandbox cheats grader** | No network; no grader FS; no `JIGSAW_MCP_URL` in interpreter; isolation test before E3 |
| **Probe not “visual skill”** | Items require pose/adjacency/correspondence from images alone |
| **Harbor 0.23 vs Prime 0.24** | Stay on TRL+0.23 for train; don’t block on Prime |
| **Partial reward ≈ random (AUDIT)** | Prefer exact_success for ID matching |
| **Thinking-on decode blowup** | Hard-require `enable_thinking=False` in train configs; spot-check trace lengths in C0 |
| **GDN LoRA / vLLM sync failure** | Merge-then-sync; C0 gate; transformers CB fallback; Gemma 4 hedge only after evidence |
| **Stale “Qwen3-VL cookbook” copy-paste** | Do not use Qwen3-VL-only notebooks as-is; follow Qwen3.5 card + Axolotl DeltaNet targets |

---

## Cite log (checked 2026-11-01, America/New_York)

- Qwen3.5 GitHub: https://github.com/QwenLM/Qwen3.5  
- Qwen3.5-9B card (VL benches, architecture, thinking, vLLM/SGLang): https://huggingface.co/Qwen/Qwen3.5-9B  
- Qwen3.5-4B: https://huggingface.co/Qwen/Qwen3.5-4B  
- Qwen3.6-27B: https://huggingface.co/Qwen/Qwen3.6-27B  
- Qwen3.8-27B: https://huggingface.co/Qwen/Qwen3.8-27B  
- Qwen3.8-Flash-Next (125B+51B n-gram / 6B act): https://huggingface.co/Qwen/Qwen3.8-Flash-Next  
- Axolotl Qwen3.5 (DeltaNet LoRA targets, `9b-lora-vision.yaml`): https://docs.axolotl.ai/docs/models/qwen3.5.html  
- TRL GRPO (agent models list Qwen3.5/3.6; Harbor env; multimodal tools): https://huggingface.co/docs/trl/en/grpo_trainer  
- TRL Harbor: https://huggingface.co/docs/trl/harbor  
- Prime HarborTaskset (0.24, no multi-step): https://docs.primeintellect.ai/verifiers/v1/harbor  
- Modal pricing (incl. B300): https://modal.com/pricing  
- Gemma 4: https://huggingface.co/collections/google/gemma-4  
- InternVL3.5: https://huggingface.co/OpenGVLab/InternVL3_5-4B-HF  
- MiniCPM-V-4.5: https://huggingface.co/openbmb/MiniCPM-V-4_5  
- Molmo2-8B: https://huggingface.co/allenai/Molmo2-8B  
- Local: baselines.json tool/view medians; `render3d.py` 768; `providers.py` image keep 8; Harbor 0.23.0 + modal 1.6.1 in `jigsaw-bench/pyproject.toml`


<!-- c0-frontier-budget-2026-11-01 -->
## C0 budget revision (2026-11-01, agent/c0-calibration)

Frontier Harbor baselines (opus/gemini/luna on C0-5): tool_calls p95=17 max=24; easy-9 p95≈25.4. gpt-6.1-sol / gpt-6-astra have **no** PuzzleBench Harbor traces in-repo.

Chosen limits (≳2× frontier max with 9B headroom):
- `max_turns=64` (was 24/32)
- `max_tokens_per_turn=32768` (was 2048 bug)
- `max_completion_tokens_episode=65536`
- `vllm_max_model_length=65536` (was 40960; keep-all/cap768 overflows ~48 turns at 40k — raise context, do not silent-trim images)
- RL reward = `oriented_accuracy`; Harbor binary unchanged (ask Vivek before flipping Harbor score)
- Thinking ON (Qwen3.5 default) with official sampling
- Training: **NO-GO** until Modal rerun + checklist sign-off (`runs/c0/GO_NO_GO.md`)



<!-- vision-trainable-default-2026-11-01 -->
## VISION TRAINABLE DEFAULT (2026-11-01, Vivek override)

**Do NOT freeze the vision encoder by default.** Training must update ViT blocks (attn+MLP) and the vision–language merger/projector so visual tasks can move vision representations.

- Default: LoRA on `visual.blocks.*.attn.{qkv,proj}`, `visual.blocks.*.mlp.linear_fc{1,2}`, `visual.merger.linear_fc{1,2}` + LM (incl. GDN).
- Separate lower `vision_lr` (5e-6) vs `lm_lr` (1e-5).
- Alt report arm: full fine-tune vision+merger + LoRA on LM (memory/step via smoke `--vision-mode full_ft`).
- Frozen vision = **optional E6 ablation**, not the default recipe.
- Sync: merge LoRA into full weights for vLLM (hot-load often skips vision); prove vision-embedding change + trainer/vLLM logprob parity.
- Instrumentation: per-layer weight-delta norms; held-out probe set `jigsawbench/data/vision_probe_set/` embeddings each checkpoint (cosine/CKA; later linear probes).
