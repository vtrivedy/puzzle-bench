# E2 GRPO architecture: ours vs products (America/New_York 2026-11-02)

Sources for **our** numbers: nosleep nolearn `ap-VhHDdf7LEunquMMtVvM4Mq`, `results/NOSLEEP_AB.md`, `results/nolearn_20261102T220325Z_nosleep/report.json` (`phase_timing`, `train.sec_per_update=461.93`). Per-update phases = report totals ÷ 2 updates.

## Our loop (what the diagram panel A shows)

| Piece | Choice |
|---|---|
| Model | Qwen3.5-4B VLM |
| Trainable | LoRA r16/α32 on LM **and** vision blocks + merger (~39M params) |
| Algo | TRL 1.17.1 GRPOTrainer, DAPO, β=0, environment_factory multi-turn jigsaw tool env, partial-score reward |
| Placement | **Colocated** vLLM + trainer on **1×H200**, sleep **off** |
| Sync | TRL LoRA → vLLM once per optimizer step (2 calls / 2 updates = 0.77 s/update) |
| Host | Modal, detached |
| Measured | **461.9 s/update** — gen 147.6 s @ 860 tok/s (max 16 in flight) + image_render 28.1 s + old_logprob 50.7 s + policy fwd 31.5 s + policy bwd 176.1 s + sync 0.8 s |

## Comparison table

| System | Placement | Sync vs async | Multi-turn / tools | VLM | Trains vision encoder? | LoRA | Weight sync | Min GPU footprint |
|---|---|---|---|---|---|---|---|---|
| **Ours (TRL colocate)** | Colocated vLLM+train, 1 GPU | Sync on-policy | Yes (`environment_factory`) | Yes | **Yes** (vision blocks + merger LoRA) | Yes | TRL adapter inject into colocated vLLM | **1×H200** |
| **Baseten Loops** ([docs](https://docs.baseten.co/loops/overview), [blog](https://www.baseten.co/blog/introducing-the-baseten-loops-sdk/)) | Disaggregated trainer + sampler | Sync **or** async bounded off-policy | Long-context agentic RL (131K+); online env RL listed as roadmap | Dense/MoE text families in EA (Qwen3.5/3.6, Kimi, …); VLM not the marketed path | Not documented as vision-trainable | **LoRA-only** product | Publish adapter → sampler reload; non-blocking publish in async | Managed multi-GPU session (trainer+sampler scale independently) |
| **prime-rl** ([overview](https://docs.primeintellect.ai/prime-rl/overview), [advanced](https://docs.primeintellect.ai/prime-rl/advanced), [INTELLECT-3](https://arxiv.org/html/2512.16144)) | **Disaggregated** inference GPUs ⊥ trainer GPUs | Async off-policy (`max_off_policy_steps`); continuous batching | Yes — orchestrator + verifiers envs (tools, browsers, sandboxes) | Yes (Qwen3.5 VLM registry) | Default **frozen**. `freeze_vision_encoder=false` is full-FT only; **incompatible with LoRA** | Yes (filesystem broadcast fallback) | NCCL in-memory (full), filesystem for LoRA | Docs: debug on 1 GPU; typical prod **1 infer + 1+ train** |
| **verl** ([repo](https://github.com/verl-project/verl), [v0.7 blog](https://verl.readthedocs.io/en/latest/blog/v0.7.html), [v1 async](https://verl.readthedocs.io/en/latest/advance/v1_async_trainer.html)) | Hybrid / colocated / **standalone** (disagg) rollout modes | Sync; `colocate_async`; `separate_async` | Server-mode agent loop, multi-turn + tools | Yes (Qwen2.5-VL, Kimi-VL, …) | Supported in multimodal recipes (config-dependent; not LoRA-vision by default) | Yes (multi-GPU LoRA RL) | Checkpoint engine / collective sync across modes | Flexible; async disagg needs ≥2 GPU roles |
| **OpenRLHF** ([async](https://openrlhf.readthedocs.io/en/latest/async_training.html), [agent](https://openrlhf.readthedocs.io/en/latest/agent_training.html)) | Hybrid Engine colocate **or** Ray: vLLM on own GPU group | Sync default; `--train.async_enable` (+ partial rollout) | Yes (`agent_func_path`, VLM multiturn example) | Yes | **`--actor.freeze_visual_encoder`** typical; train LM | LoRA in actor code; **Ray+vLLM PPO path does not support LoRA** | NCCL / sleep-wake hybrid | Small hybrid possible; async wants separate vLLM engines |
| **SkyRL** ([overview](https://docs.skyrl.ai/docs/getting-started/overview), [async](https://docs.skyrl.ai/docs/tutorials/one_step_off_async), [placement](https://docs.skyrl.ai/docs/tutorials/placement)) | `colocate_all` **or** split placement | Sync; one-step off-policy async requires `colocate_all=false` | Generator + Environment abstraction | Text-first examples; multimodal via custom generator | Not a first-class vision-LoRA path | Via trainer backends | CUDA IPC when colocated; save_weights_for_sampler when split | Colocate ≥1; async needs separate infer+train GPUs |
| **Modal Spindle** ([design](https://github.com/modal-projects/spindle/blob/main/docs/design.md), [SWE-Gym](https://modal.com/docs/examples/swe_gym.md), [deploy cfg](https://github.com/modal-projects/spindle/blob/main/docs/deployment-configs.md)) | **Disaggregated** Miles/Megatron trainer ⊥ SGLang sampling pool | Fully async GRPO recipes (rollout workers + trainer loop) | Yes (20-turn SWE-Gym, sandboxes) | Text Qwen3.5 recipes; **not** Qwen-VL vision LoRA | **No** — documented `target_modules` are LM projections only | Yes (multi-tenant LoRA + FFT) | Stitch bulletin volume (full adapter publish / FFT deltas) | Trainer node (e.g. 4×) + autoscaled infer replicas |
| **Modal Dojo** ([Qwen3-VL-8B recipe](https://dojo.modal.dev/reference/qwen3_vl_8b_recipe), [recipe guide](https://dojo.modal.dev/guides/recipe)) | `colocate=True` shares GPUs; also non-colocated | `train_async` flag on recipes | Agent / computer-use tutorials | Yes (Qwen3-VL-8B recipe) | **Frozen vision** in the VL recipe path previously audited | Via slime/Megatron recipes | Recipe/slime weight sync | Multi-GPU recipe defaults |
| **Tinker** ([announce](https://thinkingmachines.ai/news/announcing-tinker/), [docs](https://tinker-docs.thinkingmachines.ai/tinker/), [VLM issue](https://github.com/thinking-machines-lab/tinker-cookbook/issues/344)) | Managed disagg worker pools; you own the loop | Your loop; sampling client from published weights; clock-cycle pipelining | You implement env/tools locally | Yes (image chunks / Qwen-VL) | **Frozen** — LoRA targets LLM layers; vision not trainable via API ([issue #344](https://github.com/thinking-machines-lab/tinker-cookbook/issues/344)) | **LoRA-only** service | save weights → SamplingClient | Shared multi-tenant pools (no raw GPU min for you) |

## Verdict

**No — a colocated single-GPU synchronous loop is not optimal for wall-clock on a multi-turn VLM agent GRPO run.** It *is* a reasonable certify/smoke shape on a hard 1×H200 / ~$40 cap: one process, TRL-native sync proof, vision LoRA included. The measured bottlenecks are structural, not “wrong knobs”: (1) generation and training **serialize** on the same H200 (gen side 176 s + train side 258 s never overlap); (2) multi-turn tool rollouts are **turn-batched** with mean ~7.7 prompts in flight against a max of 16, so vLLM sits at 860 tok/s instead of a full dedicated-decode duty cycle; (3) the HF `old_logprob` recompute (51 s) is mandatory with vLLM importance sampling in TRL 1.17.1 and adds a third serial forward. Products that already solved this (prime-rl, Spindle, Baseten Loops, verl `separate_async`, OpenRLHF/SkyRL async) all move to **disaggregated inference ⊥ training** and **bounded async / one-step off-policy** so rollouts continue while the trainer steps. Almost none of them give us our science constraint for free: **LoRA on the vision encoder + merger**. prime-rl freezes vision under LoRA; Spindle/Tinker/Dojo VL paths are LM-LoRA or frozen vision; OpenRLHF’s Ray+vLLM PPO path doesn’t do LoRA. So the honest fork is: keep TRL-colocate to finish a trustworthy 4B vision-LoRA learning proof cheaply, then either (a) stay on TRL but split vLLM to a second Modal GPU with async, or (b) port the jigsaw env into prime-rl/verl and accept full-FT vision or an upstream LoRA-vision gap until filled.

## Top recommendation + speedup bound

**Recommendation:** after the 30-update certify learning run on 1×H200, move to **1 inference H200 + 1 train H200, async one-step off-policy** (prime-rl shape or TRL server-mode vLLM if it lands cleanly), keeping vision LoRA.

**Overlap bound from measured phases only** (nosleep `ap-VhHDdf7`):

- gen_side = vllm_turn_generate + image_render + tool_env = 147.55 + 28.06 + 0.26 = **175.86 s**
- train_side = old_logprob + policy_forward + policy_backward + optimizer = 50.73 + 31.48 + 176.12 + 0.06 = **258.40 s**
- sync = **0.77 s**
- Ideal overlapped update ≈ max(175.86, 258.40) + 0.77 = **259.2 s**
- vs measured wall **461.9 s** → **≤1.78× wall-clock** if gen throughput stays exactly as measured.

That bound does **not** credit faster gen from giving vLLM a whole GPU (likely real, unmeasured) and does **not** cut `$/update` by 1.78× (two H200s). It is the serialization tax only.

## Diagram

`arch/arch.png` — panel A current loop with measured times; panel B disaggregated async alternative with the overlap bound.
