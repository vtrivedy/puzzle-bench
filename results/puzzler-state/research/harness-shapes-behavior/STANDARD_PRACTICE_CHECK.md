# Standard-practice check: our agentic VLM GRPO stack vs HF / Prime / Unsloth / peers

**Date:** 2026-11-01 (America/New_York)  
**Question (Vivek):** Are we sure our approach is sound and normal vs HuggingFace training, Prime Intellect finetuning, Unsloth, and similar projects?  
**Scope:** read-only on `vtrivedy/jigsaw-bench` (`/workspace/jigsaw-bench-c0-calibration`). No commits/pushes. Claims checked against live docs + our code/audit, not memory. Unverified items are flagged.

**Our setup (confirmed in code):**
- Model: Qwen3.5-9B native VLM; LoRA on language + GDN linear-attn (`q/k/v/o`, MLP, `in_proj_qkv/z`, `out_proj`); vision frozen (`env.py` header; `grpo_smoke.py` LoRA targets).
- Trainer intent: TRL GRPO (~1.17) + vLLM 0.32 nightly server, `qwen3_coder` parser (`grpo_smoke.py`, `tasks.json`).
- Env: thin in-process `PuzzleToolEnv` (4 tools); images capped ≤768²; grader via `grade_file` / `key.json` (not stock HarborEnv).
- C0 eval path today: OpenAI chat `agent_loop.py` (message re-render + `return_token_ids` when available) — **not** yet wired into `GRPOTrainer.environment_factory`.
- Config intent (`scripts/c0/tasks.json`): `max_completion_length=49152`, `vllm_max_model_length=131072`, `mask_truncated_completions=true`, `num_generations=4`, `beta=0.0`, `chat_template_kwargs.enable_thinking=true`, train sampling T=1 / top_p=1.
- Reward: RL = `oriented_accuracy` partial; Harbor exact reported alongside (`rl_reward_from_grade`).
- Prior audit: `/workspace/puzzler-state/harness-audit/AUDIT.md` (Opus, 2026-11-01).

---

## Verdict in one line

**Direction is sound and matches the Nov 2026 mainstream (TRL env factory + VLM tool images + LoRA + frozen vision + vLLM IS correction).** The biggest risk is not “custom env” — that is normal — it is **training on a chat-server re-render loop instead of TRL’s token-in/token-out `environment_factory` loop**, plus **thinking ON for train** and a few unset GRPO knobs (`loss_type`, IS logging, group size).

```
                    standard path                          our C0 today
  ┌──────────────────────────────┐              ┌──────────────────────────┐
  │ TRL GRPOTrainer              │              │ agent_loop.py (OpenAI)   │
  │  environment_factory=        │   ← should   │  re-renders messages     │
  │    PuzzleToolEnv methods     │   wire to →  │  (+ optional token_ids)  │
  │  exact ids + tool_mask       │              │  good for probes;        │
  │  images → next turn + train  │              │  not for GRPO loss       │
  └──────────────────────────────┘              └──────────────────────────┘
```

---

## Comparison table

| Choice | Ours | Standard practice (Nov 2026) w/ links | Verdict | Recommended change |
| --- | --- | --- | --- | --- |
| **(a) Outer harness** | Thin `PuzzleToolEnv` + custom OpenAI `agent_loop` for C0; PLAN/AUDIT aim for TRL `environment_factory`, not LangChain/mini-swe/OpenHands | **TRL:** `environment_factory` is the documented agent path (multi-turn stateful tools; multimodal tool returns `[{type:image},{type:text}]`). Docs: [OpenEnv](https://huggingface.co/docs/trl/en/openenv), [GRPOTrainer Agent Training](https://huggingface.co/docs/trl/en/grpo_trainer). BrowserGym VLM example uses `environment_factory` + Qwen3.5 + vLLM server/colocate (cited in HF search / TRL examples tree). `rollout_func` only when an external server owns generation. **Prime:** `verifiers` `MultiTurnEnv`/`ToolEnv`/`StatefulToolEnv` → `prime-rl` ([Environment Model](https://docs.primeintellect.ai/hosted-training/environment-model), [verifiers v1](https://www.primeintellect.ai/blog/verifiers-v1)). **Unsloth:** mostly single-turn vision GRPO notebooks, not full tool-env loops ([VLM RL](https://unsloth.ai/docs/get-started/reinforcement-learning-rl-guide/vision-reinforcement-learning-vlm-rl)). **Peers:** OpenRLHF multi-turn VLM agent (`--train.agent_func_path`, Apr 2026); ART client-owned rollouts + TRL/Unsloth backend; SkyRL-Agent / verl-agent for long-horizon. AUDIT disqualified LangChain/mini-swe/ART/rLLM for image+exact-token gaps. | **Custom thin env = standard / acceptable.** **C0 chat loop as train loop = unusual-risky.** Stock TRL `HarborEnv` is **wrong for us** (grades in-agent; AUDIT). | **Do not switch to LangChain / mini-swe / OpenHands / ART.** Wire train+checkpoint-eval through **TRL `environment_factory=PuzzleToolEnv`** (methods = tools, `get_reward` → partial). Keep `agent_loop` as a probe only. Revisit SkyRL `harbor_skycap` only under AUDIT switch rule. Prime-rl only if leaving Modal. |
| **(a2) Stock Harbor for train** | Harbor for frontier evals only; training grades via `grade_file` | TRL documents Harbor as an `environment_factory` integration ([Harbor docs](https://huggingface.co/docs/trl/en/harbor)); AUDIT shows stock HarborEnv cannot see our separate-verifier `answer.json` | **Acceptable / required for our verifier layout** | Keep separate grader path; gate parity vs Harbor verifier (already). |
| **(b) Thinking across turns** | Eval: ON (Qwen card). `tasks.json` has `enable_thinking: true`. PLAN-v3: train OFF. Empty-think / `reasoning_content` handling patched in loop. | TRL OpenEnv examples set `chat_template_kwargs={"enable_thinking": False}` for agent loops ([OpenEnv](https://huggingface.co/docs/trl/en/openenv) Wordle/Echo). Thinking ON lengthens completions 10–30× (our PLAN). Qwen3.5 template: thinking OFF → empty `<think></think>` suffix (AUDIT §3.5). Must pass `enable_thinking` top-level into HF template; nested kwargs ignored (our probe + AUDIT). | **Train ON = unusual-risky for tool RL.** Eval ON = acceptable for chance-to-succeed. | **Train with thinking OFF** (match TRL agent examples + PLAN). Keep eval thinking ON as a separate config. If you want thinking train later, make it a named ablation with raised `max_completion_length` and length metrics. |
| **(c) Token-in / token-out vs re-tokenize** | C0 `agent_loop` keeps OpenAI messages and re-renders each turn; tries `return_token_ids` / falls back to re-encode content. AUDIT §3.5 measured drift (`True`/`true`, JSON spacing, think blocks). | TRL tool loop: prompt ids + sampled completion ids + template-diff suffix; masks tool tokens (`tool_mask`). Default **vLLM importance sampling ON**, `vllm_importance_sampling_mode="sequence_mask"` ([GRPO trainer – Training-Inference Mismatch](https://huggingface.co/docs/trl/en/grpo_trainer)). Prime-rl: bridged prefix, fail-loud on mismatch; VLM bf16 mandatory so ratios stay valid ([prime-rl Advanced](https://docs.primeintellect.ai/prime-rl/advanced)). Harbor black-box path: capture proxy returns engine token ids (no re-tokenize) ([OpenEnv Harbor section](https://huggingface.co/docs/trl/en/openenv)). | **Re-render train path = unusual-risky.** IS correction = **standard (must enable).** | Train only via TRL loop (or equivalent exact-id capture). Set `use_vllm=True`, keep `vllm_importance_sampling_correction=True`, **log** `sampling/sampling_logp_difference/*` and IS ratios. Cap pixels in env (already) so trainer/vLLM see identical PIL. |
| **(c2) LoRA → vLLM sync** | Intent: merge LoRA then full-weight sync (PLAN; smoke not yet proven on live vLLM GDN pack). | TRL 1.17 PEFT path merges then syncs (AUDIT `vllm_generation.py`). AsyncGRPO recently added adapter-only `/load_lora_adapter` (TRL releases / HF Jobs blog). Prime LoRA: filesystem broadcast of adapter; vLLM registers adapter ([prime-rl Advanced](https://docs.primeintellect.ai/prime-rl/advanced)). Unsloth: vision LoRA incompatible with vLLM fast_inference → freeze vision ([Unsloth VLM RL](https://unsloth.ai/docs/get-started/reinforcement-learning-rl-guide/vision-reinforcement-learning-vlm-rl)). | **Merge-then-sync = standard for sync GRPO+PEFT.** Hot-load = acceptable newer variant. | Finish GRPO smoke that **syncs into live vLLM** and checks logprob fingerprint (Opus H9). Prefer merge sync until GDN packed `in_proj_qkvz` LoRA hot-load is proven. |
| **(d) Loss type & group size** | `tasks.json`: `num_generations=4`, `beta=0.0`; **no `loss_type` set** (would take TRL default). PLAN wanted G=8. | TRL default `loss_type` is now **`"dapo"`** (token-level / active-token norm); also `dr_grpo`, `sapo`, GSPO via `importance_sampling_level="sequence"` ([GRPOConfig](https://github.com/huggingface/trl/blob/main/trl/trainer/grpo_config.py), [docs](https://huggingface.co/docs/trl/en/grpo_trainer)). `beta=0` is TRL default / common (DAPO, Open-Reasoner-Zero). Group size 4–8 common (TRL Wordle `num_generations=4`; Unsloth notebooks often 8; Prime alphabet_sort multi-turn LoRA). `mask_truncated_completions=True` recommended by DAPO; **TRL default is still False** — we correctly set True. | **beta=0, mask_truncated = standard.** **G=4 acceptable; G=8 more typical for agentic.** Unset `loss_type` relies on TRL default — pin it. | Set `loss_type="dapo"` (or `"dr_grpo"` if you want fixed denom). Prefer **G=8** when VRAM allows (PLAN). Log `frac_reward_zero_std`. Note open TRL issue that DAPO denominator may still count truncated tokens ([#6369](https://github.com/huggingface/trl/issues/6369)) — monitor. |
| **(e) Partial-credit reward** | RL reward = `oriented_accuracy` (fraction oriented-correct); exact logged; Harbor primary exact | TRL OpenEnv Wordle tip: **binary often cleaner than shaped partial** ([OpenEnv](https://huggingface.co/docs/trl/en/openenv)). Math/coding RL routinely uses continuous/verify scores. VAGEN: trajectory reward + optional turn-level ([VAGEN configs](https://vagen.readthedocs.io/en/vagen-legacy/configs/algo-config/), [paper](https://arxiv.org/abs/2510.16907)). With **0/16 exact**, binary GRPO has **no within-group signal**. | **Acceptable / necessary variant** given sparsity. Not “everyone uses partial,” but not weird. | Keep partial as train reward **and** log exact. Watch decoy/extras (Opus M2) and zero-std groups (assembly-t06). Optional: small format/tool-efficiency aux rewards only on solved eps (Harbor harness pattern). |
| **(f) LoRA vs full FT; rank; vision** | LoRA r=8 smoke / PLAN GDN targets; vision frozen; 1×H100 | Unsloth: LoRA, `finetune_vision_layers=False` with vLLM ([docs](https://unsloth.ai/docs/get-started/reinforcement-learning-rl-guide/vision-reinforcement-learning-vlm-rl)); ranks 8–128, α≈2r. Prime: LoRA r=16–32 examples; VLM vision frozen by default; LoRA+trainable vision incompatible ([Advanced](https://docs.primeintellect.ai/prime-rl/advanced)). TRL VLM example: PEFT `q_proj,v_proj` + vLLM colocate ([GRPO VLM](https://huggingface.co/docs/trl/en/grpo_trainer)). Full FT appears in multi-GPU recipes (e.g. SkyRL). | **LoRA + frozen vision on 1×H100 = standard.** r=8 low-end. | Use **r=16 or 32, α=2r** for real runs. Explicitly document vision frozen; only unfreeze in a named E6 arm (full FT or vision targets — not LoRA+vLLM). |
| **(g) Long context / many images** | Keep-all images; ≤768² server-side; raise `max_model_len` (64k→131k candidate); episode turn cap 128 | TRL keeps all tool images; overlong tool result → silent rollback (AUDIT). Cap pixels in env so both engines match (AUDIT + Prime “higher mismatch_kl with multi-image”). Unsloth: large `max_seq_length`, vLLM standby env for memory ([VLM RL](https://unsloth.ai/docs/get-started/reinforcement-learning-rl-guide/vision-reinforcement-learning-vlm-rl)). Compaction/trimming becomes train/eval confound if only one side does it (NativeAgent). | **Keep-all + pixel cap + larger context = standard TRL practice.** Compaction in train = advanced / framework-specific. | Keep pixel cap. Measure H100 VRAM at chosen `max_model_len`. If OOM: truncate-and-`mask_truncated_completions`, lower G, Unsloth-style standby/sleep, or 2nd GPU for vLLM server — **do not silently drop images mid-train without logging**. |
| **(h1) Sampling train vs eval** | Eval: Qwen card sampling. Train intent: T=1, no nucleus (`tasks.json`) | Agentic RL often samples train at higher entropy (T≈1). Card sampling for eval is fine. | **Acceptable** | Keep split. Don’t train at T=0. |
| **(h2) Stop conditions** | Loop stops on submit / max turns / episode token budget | TRL tool loop: stop when no tool calls or `max_tool_calling_iterations` / `max_completion_length`; **no built-in submit**. Environments raise to end (Wordle). | **Submit-stop = needed custom** (acceptable via env) | Implement stop-on-submit inside env/`get_reward` path used by TRL (subclass or tool that ends episode). |
| **(h3) Pins / reproducibility** | Nightly vLLM index; versions logged post-hoc (AUDIT) | Production stacks pin wheel + TRL + transformers | **Risky if unpinned** | Pin exact vLLM nightly wheel, `trl==1.17.x`, transformers. |
| **(h4) Prefix-preserving tool template** | Partially addressed (H3 dict args); prefix test TODO (GO_NO_GO) | TRL auto-swaps patched training templates for known families when tools enabled ([GRPO tools](https://huggingface.co/docs/trl/en/grpo_trainer)) | **Must verify** | Run TRL’s prefix-preservation check for Qwen3.5 + our tools before train. |

---

## Framework fit (should we switch?)

| Framework | Fit for our T-arm (tools + images + Modal + exact tokens + LoRA) | Switch? |
| --- | --- | --- |
| **TRL `environment_factory` + our PuzzleToolEnv** | Best match. Official multimodal tool images. Same loop train/eval. Merge-LoRA sync. | **Yes — this is the target, not a switch away from “custom.”** |
| TRL stock HarborEnv | Broken reward for our verifier layout (AUDIT). | **No.** |
| Prime-rl + verifiers | Strong exactness + Qwen3.5 VLM LoRA docs; **no Modal** (runtime deleted); Harbor pin/layout mismatch (AUDIT). | **No for now.** Revisit if infra moves to Prime sandboxes. |
| Unsloth | Great VRAM tricks + Qwen3.5 vision GRPO notebooks; **not** a multi-turn image-tool agent harness; Qwen3.5 GRPO often needs `fast_inference=False`. | **Optional memory backend later**, not the agent loop. |
| SkyRL harbor_skycap | Strongest “adopt X” for Harbor-identity + token graph; LoRA/Harbor-pin/thinking blockers (AUDIT). | **Only under switch rule.** |
| OpenRLHF 0.10 VLM multi-turn | Real peer; different stack; Ray-heavy. | Not needed if TRL env works. |
| ART / rLLM | Lose tool images in train path (AUDIT). | **No.** |
| VAGEN | Multi-turn VLM RL + masking; no tool concept like ours. | Ideas only (obs masking, turn rewards). |
| LangChain create_agent / mini-swe | Re-tokenize / bash-only / no exact ids (AUDIT + prior Opus). | **No.** |

---

## Top deviations ranked by risk

1. **HIGH — Train/eval token loop is still the OpenAI re-render `agent_loop`, not TRL’s exact-id `environment_factory` loop.**  
   Effect: logprob mismatch, wrong masks, silent train≠eval. Sources: AUDIT §3.5; [TRL OpenEnv / rollout_func guidance](https://huggingface.co/docs/trl/en/openenv).

2. **HIGH — Thinking ON in `tasks.json` for the TRL config while PLAN and TRL agent examples say OFF for train.**  
   Effect: decode blowup, weak tool density, possible template/reasoning_content mismatch across turns.

3. **HIGH — Live vLLM weight sync after LoRA merge on GDN packed names not proven** (Opus H9; smoke still pending).  
   Effect: rollouts from stale/base weights → off-policy garbage.

4. **MEDIUM — `loss_type` unset; G=4 vs planned G=8; IS metrics not yet in the training script.**  
   Effect: length bias / weak group signal / invisible train-infer drift.

5. **MEDIUM — Partial reward without measured random floor / decoy penalty** (Opus M2).  
   Effect: model learns “submit something” / place somewhere.

6. **MEDIUM — Unpinned vLLM nightly.**  
   Effect: non-reproducible C0 vs E2.

7. **LOW — LoRA rank 8 in smoke; missing MTP/suffix target hygiene.**

---

## Concrete recommendations (ordered)

1. **Wire `PuzzleToolEnv` into `GRPOTrainer(environment_factory=...)`** with public methods `view` / `edit_board` / `status` / `submit`, multimodal image returns, and `get_reward()` → `oriented_accuracy`. Use this for train **and** checkpoint eval. Keep Harbor for frontier only.
2. **Train `enable_thinking=False`**; eval may stay ON. Pass thinking flag the way TRL expects (`chat_template_kwargs` in `GRPOConfig` — TRL unpacks it).
3. **Pin** `loss_type="dapo"`, `mask_truncated_completions=True` (already), `vllm_importance_sampling_correction=True`, log IS + `frac_reward_zero_std`, prefer `num_generations=8`.
4. **Prove merge→vLLM sync** on Qwen3.5-2B then 9B (logprob before/after non-zero update ≈ on-policy).
5. **Keep partial RL reward**; report exact alongside; fix/measure decoy floor before claiming H1.
6. **Do not adopt** LangChain / mini-swe / ART / rLLM for the training loop. **Do not** use stock HarborEnv for reward.
7. Optional later: Unsloth standby / sleep for 128k memory; SkyRL only if NativeAgent-as-trained-artifact becomes a goal.

---

## What every serious project does that we must not skip

- Exact sampled token ids + env/tool token masking into the loss (TRL/`tool_mask`, VAGEN loss masks, prime bridged prefix).
- Importance-sampling (or equivalent) for vLLM↔trainer mismatch — **on by default in modern TRL**.
- Same observation policy train vs eval (image retention, clock freeze, pixel cap) — we mostly have this.
- Non-degenerate reward within GRPO groups (partial or curriculum) when exact rate is ~0.
- Vision frozen under LoRA+vLLM.
- Version pins and a smoke that proves weight sync + nonzero reward variance + no NaNs.

---

## Could not fully verify (flagged)

- Exact path of TRL `examples/.../browsergym.py` on current `main` (search snippet showed content + Qwen3.5-2B; raw URL 404 — example may have moved under `examples/grpo_*`; multimodal `environment_factory` behavior is still documented in [GRPOTrainer – Multimodal Tool Responses](https://huggingface.co/docs/trl/en/grpo_trainer) and [OpenEnv](https://huggingface.co/docs/trl/en/openenv)).
- Whether TRL 1.17.0’s default `loss_type` string is already `"dapo"` in the **pinned** wheel vs docs `main` — set it explicitly either way.
- End-to-end Prime Intellect VLM+LoRA+multi-image tool env on Modal: docs support VLM+LoRA; Modal runtime removal claimed in AUDIT (`682e8dfb`) — treat as no-Modal unless re-checked upstream today.
- Unsloth multi-turn **tool** VLM RL: notebooks are vision math GRPO/GSPO, not MCP/tool-image agents.
- DAPO denominator vs `mask_truncated_completions` bug [#6369](https://github.com/huggingface/trl/issues/6369) status on our TRL pin.

---

## Sources (primary)

- HF TRL GRPO: https://huggingface.co/docs/trl/en/grpo_trainer  
- HF TRL OpenEnv: https://huggingface.co/docs/trl/en/openenv  
- HF TRL Harbor: https://huggingface.co/docs/trl/en/harbor  
- TRL GRPOConfig (loss_type, IS, mask_truncated): https://github.com/huggingface/trl/blob/main/trl/trainer/grpo_config.py  
- Prime Environment Model: https://docs.primeintellect.ai/hosted-training/environment-model  
- Prime-rl Advanced (VLM + LoRA): https://docs.primeintellect.ai/prime-rl/advanced  
- Prime verifiers v1: https://www.primeintellect.ai/blog/verifiers-v1  
- Unsloth VLM RL / GSPO: https://unsloth.ai/docs/get-started/reinforcement-learning-rl-guide/vision-reinforcement-learning-vlm-rl  
- Unsloth Qwen3.5 fine-tune: https://www.unsloth.ai/docs/models/qwen3.5/fine-tune  
- OpenRLHF agent / VLM multi-turn: https://openrlhf.readthedocs.io/en/latest/agent_training.html · https://github.com/openrlhf/openrlhf  
- ART: https://github.com/OpenPipe/ART/ · https://openpipe.ai/blog/art-trainer-a-new-rl-trainer-for-agents  
- SkyRL-Agent: https://arxiv.org/html/2511.16108  
- VAGEN: https://arxiv.org/abs/2510.16907 · https://vagen-ai.github.io/  
- Internal: `AUDIT.md`, `PLAN-v3.md`, `GO_NO_GO.md`, `opus_review/FINDINGS.md`, `jigsawbench/rl/{env,agent_loop}.py`, `scripts/c0/{tasks.json,grpo_smoke.py}`
