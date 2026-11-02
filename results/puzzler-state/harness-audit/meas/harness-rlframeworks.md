# Agentic RL frameworks vs PuzzleBench harness requirements (audit 2026-11-01)

Target: GRPO-LoRA on Qwen/Qwen3.5-9B (`model_type=qwen3_5`, processor `Qwen3VLProcessor`, thinking OFF, Qwen3-Coder XML tool calls). The agent uses MCP over streamable-http (`view` returns PNG + JSON, `edit_board`, `status`, `submit`). Harbor 0.23 task dirs. Arms T / X / X+P / M differ only in the tool set; the loop must be the same at train and eval.

Method: read-only reading of shallow clones under `meas/src/`. No code was executed. Evidence is cited as `path:line@sha` (paths relative to the repo root). The verl and SkyRL sections are from my own reading. rLLM, ART, Agent Lightning and VAGEN were read by two sub-agents; I spot-checked their key claims (rLLM `transform.py:331,373-390`, ART `tokenize.py:404,633,830,915,990`, ART `handlers/qwen3_5.py:261`, AGL `entrypoint.py:123-148`), and they held. "UNVERIFIED" means no code was found or the point was not checked.

| Repo | HEAD sha | HEAD date | Latest tag |
|---|---|---|---|
| volcengine/verl | 8df5baeed0f5ecdd7f870d83bc3d79194816e2a9 | 2026-10-31 | v0.9.1 (2026-09-20); version file 0.10.0.dev |
| NovaSky-AI/SkyRL | 40606751f3e91072c302cf5ef4507da168f34966 | 2026-10-31 | skyrl-v0.4.0 (2026-10-01) |
| PrimeIntellect-ai/renderers (skycap dependency) | 4de618ef8af99fc90b53118e84f7e56f36549a43 | 2026-10-29 | renderers-v0.2.0 |
| rllm-org/rllm | 4e828c81680e5a85b638ceedeaf09d1e90109ca8 | 2026-10-08 | v0.3.0-pre (2026-04-30) |
| OpenPipe/ART | 87a8d7c9717fdc53a9e323d0fecd8624bcb1d2e3 | 2026-10-26 | v0.5.23 |
| microsoft/agent-lightning | 05c7fe133175653e48c990546a3509e52dc56512 | 2026-10-20 | v1.0.2 (2026-09-29) |
| RAGEN-AI/VAGEN (mll-lab-nu/VAGEN redirects here; same sha) | 41df5e7dc4cd6d75b1d38244208d6931382d7bca | 2026-10-29 | vagen-lite-verl-v0.6.1-final; v26.2.5 |
| Atropos | archived July 2026 per the brief; not cloned, skipped | | |

## Table

| Requirement | verl | SkyRL (harbor_skycap + skycap) | rLLM | ART | Agent Lightning | VAGEN |
|---|---|---|---|---|---|---|
| 1 Tool image becomes image tokens in the next turn | **Yes** (ToolAgentLoop + VL Continuous Token builder) | **Yes** (skycap token mode; renderers Qwen3.5 handles images in tool messages) | **No** (gateway drops `multi_modal_inputs`; only step 0's images kept) | **No** (`pixel_values=None` on every path) | **Partial** (per-turn rows only; the trainer re-processes images) | **Yes** (env obs as user image messages; no tool role) |
| 2 MCP | **No** (MCP tool removed) | **No native**; the agent owns MCP, which is a clean fit | **No** (a stub wrapper keeps only `content[0].text`) | **Partial** (stdio example that stringifies images) | **Partial** (user agent code; stdio example) | **No** (no tool concept) |
| 3 Exact token-level trajectories | **Yes** (sampled ids appended verbatim; context rendered as a delta; pixel values recomputed from the same images) | **Yes** (token-in/token-out via `/inference/v1/generate`; each row carries its path's `pixel_values` and `image_grid_thw`) | **Partial** (exact only in a cumulative mode that loses images and tool parsing) | **Yes, text only** | **Yes, per call** (vLLM `return_token_ids`) | **Yes** (incremental render; adopts the engine's ids if they differ) |
| 4 Loss on assistant tokens only | Yes | Yes | Yes | Yes | Yes | Yes |
| 5 Context-growth / compaction control | **Partial** (hard caps only; strictly append-only) | **Yes** (a compaction is a graph fork; each path is a row) | Partial (caps only) | Partial (caps only) | No | **Yes** (concat / no_concat / compact harnesses) |
| 6 Modal / Harbor sandbox | **No** | **Yes** (Harbor `environment.type=modal\|daytona\|docker`) | **Yes** (Modal, Daytona, Docker; Harbor) | No | Partial (K8s jobs; no Modal) | Partial (HTTP env service; no Modal) |
| 7 Same loop at train and eval | **Partial** (verl validation only; the loop isn't callable over OpenAI/Harbor) | **Yes** (the same Harbor agent runs against any OpenAI URL) | Yes (AgentFlow) | Yes | Yes | Partial (eval re-templates server-side) |
| 8 Flip only the tool set | **Yes** (`extra_info.tool_selection` per sample) | **Yes** (our agent's kwargs per arm) | Partial | Partial (in code) | Yes | Partial (one env per arm) |
| 9 Qwen3.5 GDN VLM + LoRA | **Partial**: Qwen3.5 VL training Yes; LoRA generic PEFT; no Qwen3.5 LoRA recipe | **Yes / Partial**: Qwen3.5-9B multimodal Harbor recipe (full fine-tune); GDN LoRA targets handled; LoRA + skycap has a model-name bug | Partial | **Yes, text only** (Qwen3.5-9B LoRA "validated") | Partial (Qwen3.5 yes; LoRA over HTTP likely samples the base model) | Partial (Qwen3.5-4B recipe; no LoRA example) |
| 10 Harbor | **No** | **Yes** (lock: harbor 0.13.1 git `3de07a0e`; we use 0.23.0) | Yes (`harbor==0.3.0`; agent selected by name only) | No | No | No |

## verl @8df5baee (deep read)

**1. Multimodal tool returns: Yes**
- A `ToolResponse.image` is turned into `{"role":"tool","content":[{"type":"image","image":img},...]}` (`verl/experimental/agent_loop/tool_agent_loop.py:328-345`).
- New images are appended to `agent_data.image_data` (`tool_agent_loop.py:355-365, 401-408`).
- The tool tokens are rendered through the processor with expanded `<|image_pad|>` placeholders (`verl/utils/tokenizer/continuous_token.py:1108-1161, 1191-1237`).
- The next `generate` call sends all images (`tool_agent_loop.py:244-253`). vLLM gets `TokensPrompt(prompt_token_ids, multi_modal_data)` (`verl/workers/rollout/vllm_rollout/vllm_async_server.py:688-701`). Pad runs are collapsed first so vLLM can re-expand them (`verl/workers/rollout/utils.py:93-114`; this matches `Qwen2VLImageProcessorFast`, the Qwen3.5-9B image processor).
- Builder routing for Qwen3.5: `qwen3_5` maps to QWEN35 (`verl/utils/tokenizer/continuous_token_wiring.py:117`), which is upgraded to the QWEN3_VL builder when a processor is present (`:149`). `hf_processor` binds `Qwen3VLProcessor` (`verl/utils/tokenizer/tokenizer.py:217-220`).
- So Agent Lightning's claim that "verl returns None for Qwen3.5" (AGL `agentlightning/verl/entrypoint.py:124-126`) does not hold at verl HEAD. transformers 5.22 maps `qwen3_5` to `Qwen3VLProcessor` (venv `transformers/models/auto/processing_auto.py:81`).
- Test coverage: an image-returning tool on Qwen3.5-2B (`tests/experimental/agent_loop/test_multi_modal.py:67,124-128`).

**2. MCP: No**
- "MCP tool is removed for now" (`verl/tools/tool_registry.py:37`). Already true in v0.9.1.
- The interaction system is also gone (`verl/interactions` is absent).
- We would write a `BaseTool` or a custom `AgentLoop` that hosts an MCP streamable-http client.

**3. Token-in/token-out: Yes**
- "Continuous Token is the only rollout tokenization path" (`verl/experimental/agent_loop/agent_loop.py:273-284`).
- Assistant ids are appended verbatim (`continuous_token.py:197-204`, called from `tool_agent_loop.py:274-284`).
- Tool and user context is rendered as a token suffix diff over a synthetic prefix (`continuous_token.py:243-277`), and the prefix must match (`:258-260`).
- Logprobs come from vLLM (`vllm_async_server.py:757-791`).
- Images reach the trainer as follows: `_compute_multi_modal_inputs` re-runs the HF processor on the same image list with the same `mm_processor_kwargs`. Its `input_ids` are discarded; it keeps only `pixel_values`, `image_grid_thw` and `images_seqlens` (`agent_loop.py:899-945`). mRoPE positions come from `get_rope_index` (`agent_loop.py:947-990`). The training ids are the rollout ids.
- Residual risk: vLLM expands the placeholders itself. If the engine's processor settings differ from verl's `data.mm_processor_kwargs`, the logprobs were computed on a different context. There is no probe for this; skycap has one.

**4. Loss masking: Yes.** Masks are aligned through `align_response_metadata` (`continuous_token.py:365+`; `tool_agent_loop.py:386-399`).

**5. Context control: Partial**
- Available: `prompt_length` / `response_length` caps, max turns, and `max_tool_response_length` (default **256 chars**; `verl/trainer/config/rollout/rollout.yaml:217`).
- A multimodal prompt over `prompt_length` raises instead of truncating (`agent_loop.py:377-386`).
- The builder is strictly append-only (`continuous_token.py:327-341`), so any compaction needs a custom loop that emits a new sample.

**6. Modal / Harbor sandbox: No.** `grep -i harbor` finds nothing. The only sandbox is SandboxFusion for rewards (`verl/utils/reward_score/sandbox_fusion/`).

**7. Same loop at train and eval: Partial**
- Validation uses the same loop and changes only sampling (`agent_loop.py:619-638`).
- The loop talks to `server_manager.generate` (token API) in-process. It can't be pointed at an API baseline or run as a Harbor agent, so evaluating outside verl means a second harness.

**8. Flip the tool set: Yes.** Per-sample `extra_info.tool_selection` filters the tools (`tool_agent_loop.py:156-167`). Per-sample `agent_name` is also supported (`agent_loop.py:641-643`).

**9. Qwen3.5 + LoRA: Partial**
- Qwen3.5 training: FSDP patches for GDN and vision (`verl/models/transformers/qwen3_5.py:195,474-525`; `monkey_patch.py:500-532`), plus Megatron and veomni support. Recipes include `examples/grpo_trainer/run_qwen3_5_2b_openr1_fsdp.sh` (multimodal) and `run_qwen3_5_2b_video_fsdp.sh`.
- LoRA: generic PEFT (`verl/workers/config/model.py:126`, `target_modules="all-linear"`). vLLM adapter path at `vllm_async_server.py:705-713`.
- LoRA recipes cover only Qwen3-8B and Qwen2.5-VL-7B (`examples/tuning/lora/`). Qwen3.5 GDN + vision-tower LoRA is UNVERIFIED.

**10. Harbor: No.**

Blockers (verl):
- (a) No MCP. We must write the tool or loop.
- (b) `BaseTool.create/execute/release` runs **per call** (`tool_agent_loop.py:484-496`). A stateful board session needs a custom `AgentLoop`, or state kept in `agent_data.extra_fields`.
- (c) No Harbor or Modal. Sandbox lifecycle is ours to build.
- (d) The eval loop isn't reusable outside verl. This is a harness-equivalence risk for baselines.
- (e) Defaults to override: `format: hermes` must become `qwen3_coder` (`rollout.yaml:238`; parser at `tool_parser.py:189`), and `max_tool_response_length` must go above 256.
- (f) No compaction.
- (g) `tokenization_sanity_check_mode` and `use_inference_chat_template` remain in `rollout.yaml:225,235` but nothing in `verl/experimental` or `verl/utils/tokenizer` reads them (dead config).

## SkyRL @40606751 (deep read)

There are two Harbor paths. `examples/train_integrations/harbor` takes per-turn ids from Harbor's `rollout_details`. It asserts a single segment, so summarization is banned (`harbor/harbor_generator.py:131-138`), and it is text only. `examples/train_integrations/harbor_skycap` is newer and is the relevant one.

How harbor_skycap works:
- Harbor runs unmodified. Each trial's agent gets a per-trajectory OpenAI URL (`harbor_skycap/harbor_generator.py:288, 337-382`).
- skycap renders the prompt with PrimeIntellect `renderers`, calls SkyRL's vLLM router token-in/token-out, and records a context graph (`skycap/README.md`; `skycap/src/skycap/tokens/backend.py:280-330`).

**1. Multimodal tool returns: Yes**
- OpenAI `image_url` parts in any message are rendered by the model's HF processor (`skycap/src/skycap/tokens/renderer.py:184-191`). Each call sends all prompt images as vLLM `features` (`backend.py:297-312`).
- The Qwen3.5 renderer handles image parts in user and tool messages, including `data:` URIs (renderers `renderers/qwen35.py:14-20, 624-632`; `qwen3_vl.py:102-141`).
- Parity tests against HF, with tool images inside `<tool_response>`: renderers `tests/test_multimodal.py:415-436, 919`.
- Before the first call with images, skycap probes that the engine's placeholder counts match the processor's (`skycap/README.md:55-78`; `tests/test_media.py:299-314`).

**2. MCP: no native support (`grep -i mcp` finds nothing).** The agent is ours. A custom Harbor agent via `agent.import_path` (handled at `harbor_skycap/harbor_generator.py:387-395`; Harbor 0.23 `models/trial/config.py:65`) can speak MCP streamable-http and send `image_url` parts. Harbor itself never sees tokens.

**3. Token-level trajectories: Yes**
- Samples are built from node tokens. `loss_mask` is 1 from `sampled_start` onward, with logprobs carried through (`skycap/src/skycap/samples.py:108-150`).
- `bridge_to_next_turn` extends the previous turn's exact tokens. A failed bridge forks the graph instead of silently re-tokenizing (`renderer.py:1-8`; `unbridged_calls` in `harbor_generator.py:334`).
- Rows carry `pixel_values` and `image_grid_thw` (`harbor_skycap/compose.py:56, 154-156, 192`). The FSDP forward passes them to the HF VLM (`skyrl/backends/skyrl_train/workers/model_wrapper.py:348-362, 403-412`).
- Contrast: the in-tree `SkyRLVLMGymGenerator` is **not** token-exact for context. It re-renders the conversation and slices by offset without checking the prefix (`skyrl/train/generators/skyrl_vlm_generator.py:86, 127-131`). Avoid it.

**4. Loss masking: Yes** (`samples.py:126-127`).

**5. Context control: Yes.** "Summarization is allowed": a rewritten history becomes a new branch, and `train_paths=all|final|custom` picks the rows (`harbor_skycap/README.md:9-46`). `max_model_len` gives a 400 `context_length_exceeded` (`backend.py:280-289`), which trains with reward 0 (`harbor_generator.py:297-299`).

**6. Sandbox: Yes.** `harbor[daytona,modal]` extra (`pyproject.toml:233-235`). Environment types are daytona / docker / e2b / modal / … (`harbor/harbor_trial_config/default.yaml`). A rate limit is required for remote providers. In-sandbox agents reach skycap through a Cloudflare or external-host exposure (`harbor_skycap/README.md:65-90`).

**7. Same loop at train and eval: Yes.** It's the same Harbor agent and the same Trial code. Eval goes through the same generator (`phase` at `harbor_generator.py:188`). Outside training, the agent can point at any OpenAI endpoint, or at skycap in text mode.

**8. Flip the tool set: Yes.** Set it through `harbor_trial_config.agent.kwargs` per arm. The loop is otherwise untouched.

**9. Qwen3.5 + LoRA: Yes / Partial**
- Recipe "Qwen3.5-9B on 4 GPUs (FSDP, 4 vLLM engines)… `skycap.include_images=true`" (`harbor_skycap/swebench_multimodal/run_swebench_multimodal.sh:7, 62, 252`). It is a full fine-tune, not LoRA.
- GDN LoRA: the HF path targets `linear_attn` (`skyrl/backends/skyrl_train/utils/lora_targets.py:17`). Megatron GDN `in_proj` safety is tested (`tests/backends/skyrl_train/gpu/gpu_ci/megatron/test_lora_gdn_targets.py`), as are vLLM `Qwen3_5ForConditionalGeneration` LoRA names (`tests/backends/skyrl_train/workers/test_lora_export_names.py:18-79`).
- Lock: vllm 0.32.0, transformers 5.16.1.

**10. Harbor: Yes, but locked to harbor 0.13.1** (git rev `3de07a0e`, `uv.lock:3408-3410`). We use 0.23.0. The imported symbols still exist in 0.23 (`Trial.create`, `TrialConfig`, `AgentFactory._AGENT_MAP`, `BaseInstalledAgent`). However, in 0.23 `_AGENT_MAP` maps to import-path **strings** (`harbor/agents/factory.py:37-48`). SkyRL's `runs_in_sandbox` does `isinstance(cls, type)` on that value (`harbor_generator.py:389-395`), so it misclassifies named installed agents. An `import_path` agent is unaffected. Full 0.23 compatibility is UNVERIFIED.

Blockers (SkyRL):
- (a) **Thinking OFF is not wired.** `CaptureService` builds `RenderersRenderer(tokenizer, size=..., processor_kwargs=...)` with no `chat_template_kwargs` (`skycap/src/skycap/service.py:84`). Per-request `chat_template_kwargs` are ignored (`dialects/openai_chat.py:72-83`). renderers defaults `enable_thinking=True` for `Qwen/Qwen3.5-9B` (`renderers/qwen35.py:99-106`). This needs a one-line patch.
- (b) **LoRA on FSDP with skycap would sample the base model.** skycap sends `model = self.model or chat.model` (`backend.py:261`), and `self.model` is `ie.served_model_name` (`harbor_skycap/entrypoints/main_harbor_skycap.py:138`). On FSDP+LoRA the policy is the adapter `SKYRL_LORA_ADAPTER_NAME` (`skyrl/backends/skyrl_train/inference_servers/utils.py:139-150, 187-205`). This is inferred, not run. Fix: pass `resolve_policy_model_name(cfg)`, or use Megatron LoRA with `merge_lora=True`.
- (c) Harbor 0.13.1 vs 0.23.0 (see 10).
- (d) FSDP VLM has no sequence packing and no sequence parallelism (`model_wrapper.py:348-355`), so memory is a concern for long multi-image contexts.
- (e) The recipe is Daytona-centric; Modal works only through Harbor's environment and is untested in-repo. How our trainer-side agent reaches the MCP server inside a Modal sandbox is UNVERIFIED.

## rLLM @4e828c81 (sub-agent, spot-checked)

- **1. No.**
  - The verl in-process path collects images only from `role:user` messages with an `images` key (`rllm/engine/rollout/verl_engine.py:107`).
  - `parse_tool` renders text only (`rllm/parser/chat_template_parser.py:508-527`).
  - The gateway path's `trace_record_to_step` sets no `multi_modal_inputs` (`rllm/engine/trace_converter.py:46-58`).
  - A merged segment keeps step 0's `multi_modal` only (`rllm/trainer/verl/transform.py:331`); later steps add tokens but no images (`:373-390`, verified).
- **2. No.** `rllm/tools/mcp_tool.py:24-36` keeps `content[0].text`.
- **3. Partial.** The gateway adds `return_token_ids` (`rllm-model-gateway/.../middleware.py:130-133`). `cumulative_token_mode` (`proxy.py:152-166, 348`) loses images and tool parsing.
- **4. Yes.** `transform.py:383-388`.
- **5. Partial** (caps only).
- **6. Yes.** `rllm/sandbox/backends/modal_backend.py:59,93-112`.
- **7. Yes.** AgentFlow (`rllm/types.py:419-456`).
- **8. Partial.**
- **9. Partial.**
  - The in-process Qwen parser emits Qwen2.5 JSON `<tool_call>` (`rllm/parser/tool_parser.py:213-216`).
  - verl pinned at 0.8.0 (`pyproject.toml:78-84`).
- **10. Yes.** `harbor==0.3.0` (`pyproject.toml:138`). The agent is chosen by name only, with no `import_path` (`rllm/integrations/harbor/trial_helper.py:186-193`).
- **Blockers:** tool images never train; multi-turn images are wrong; wrong tool format; no MCP; we can't plug in a custom Harbor agent.

## ART @87a8d7c9 (sub-agent, spot-checked)

- **1. No.**
  - `pixel_values=None` everywhere (`src/art/preprocessing/tokenize.py:404,633,830,915`, verified), and `del image_processor` (`:990`).
  - The Megatron Qwen3.5 handler is text-only (`src/art/megatron/model_support/handlers/qwen3_5.py:261`, verified).
- **2. Partial.** The stdio example stringifies images (`examples/mcp-rl/mcp_rl/utils.py:10-14`).
- **3. Yes for text.** `src/art/preprocessing/vllm_tokens.py:45-58`; `tokenize.py:704-709`.
- **4. Yes.**
- **5. Partial.**
- **6. No.**
- **7. Yes.**
- **8. Partial.**
- **9. Yes for text.**
  - `Qwen/Qwen3.5-9B` is listed with native vLLM LoRA "validated" (`src/art/megatron/model_support/registry.py:169-180`), with GDN LoRA targets (`:40-51`) and the `qwen3_xml` parser (`handlers/qwen3_5.py:62`).
  - The Unsloth default parser is `hermes` (`src/art/unsloth/service.py:244`).
- **10. No.**
- **Blocker:** no image training at all. Every arm's `view` returns PNGs, so ART is disqualified.

## Agent Lightning @05c7fe13 (sub-agent; Qwen3.5 processor claim checked)

v1.0.2 replaces tracing with a FastAPI proxy gateway. The proxy adds `return_token_ids` and `logprobs` (`agentlightning/server/proxy.py:63-87`); ids are read from vLLM (`server/routes/events.py:125-172`).

- **1. Partial.**
  - Images are extracted from all roles (`agentlightning/verl/agl_rollout_manager.py:144-171`).
  - The trainer re-runs the processor on `["dummy"]` text plus the images, with no `mm_processor_kwargs` (`verl/rollout_adapter.py:285`).
  - Images with `level=trajectory` raise (`:423-433`), so only per-turn rows are possible. Earlier images are re-encoded every turn, which grows roughly quadratically.
- **3. Yes, per call.**
- **4. Yes.**
- **5. No.**
- **6. Partial** (K8s; `controller/k8s_reconciler.py:44-61`).
- **7. Yes.**
- **8. Yes.**
- **9. Partial.**
  - Qwen3.5-9B example, but with a hermes template override (`examples/swe_smith/train_smith_agent.py:18,85-87`).
  - LoRA: verl attaches the adapter only in its internal `generate` (verl `vllm_async_server.py:705-713`). The HTTP `/chat/completions` path most likely samples the base model (inferred).
  - The AutoProcessor fallback comment (`entrypoint.py:124-126`) is stale against verl HEAD (see verl, point 1).
- **10. No.** verl pinned `>=0.7.1,<0.9.0` (`pyproject.toml:121`).

## VAGEN @41df5e7d (sub-agent)

- It is a plugin for verl's agent loop: `GymLoop(AgentLoopBase)` (`vagen/training/agent_loop/base.py:18,26`).
- It needs the fork JamesKrW/verl, submodule `881ed248`, which is not checked out. It imports `cap_token_ids`, which upstream verl lacks (`gym_loop.py:21`).
- **1. Yes, as a user message.** `envs/_common/adapter.py:138-153`; `verl_client.py:112-171`.
- **2. No.** Actions are raw text (`adapter.py:85`).
- **3. Yes.** `rollout/client.py:143-219`. `calculate_log_probs` is not set by default.
- **4. Yes.**
- **5. Yes.** concat / no_concat / compact (`harness/compact/compact.py`).
- **6. Partial.** HTTP env service (`envs/_common/remote/service.py:226-236`).
- **7. Partial.**
- **8. Partial.**
- **9. Partial.** `examples/train/sokoban/train_default_gae_qwen35_4b.sh`; no LoRA example.
- **10. No.**
- **Blockers:** no tool or MCP layer, an unpinned verl fork, no Harbor.

## Others

- **skycap + renderers** (inside SkyRL and PrimeIntellect-ai/renderers) is the most relevant new component. It is an OpenAI-compatible, token-exact, multimodal capture proxy that does not depend on `skyrl` (`skycap/README.md:1-8`, `skycap/pyproject.toml`). It could front a verl or other trainer too.
- AReaL, slime and ROLL were not cloned and are UNVERIFIED. Prime-RL/verifiers and TRL are cloned in `meas/src` by other audits.

## Ranked verdict for PuzzleBench

1. **SkyRL `harbor_skycap`.** It is the only stack that is Harbor-native and runs an unmodified agent that we can share between train and eval. It is token-exact, including images in tool messages, compaction-safe and Modal-capable, and it already has a Qwen3.5-9B multimodal recipe. Required patches: (a) pass `chat_template_kwargs={"enable_thinking": False}` into skycap's renderer; (b) send `resolve_policy_model_name(cfg)` from skycap, or use Megatron `merge_lora=True`; (c) port to Harbor 0.23 and test. Our MCP client lives in our own Harbor agent, which is good for harness parity. Before any run, verify on GPU that placeholder counts match (skycap's probe) and that LoRA rollouts actually hit the adapter.
2. **verl ToolAgentLoop.** This is the best in-process multimodal implementation (Continuous Token plus VL builder, Qwen3.5 VL FSDP and Megatron). But it has no MCP, Harbor or Modal; it creates and releases tools per call; it is append-only with no compaction; and its loop can't be reused for eval outside verl. Choose it only if we accept a custom `AgentLoop` and verl-only eval.
3. **Agent Lightning.** The proxy is token-exact, but image training is per-turn only and re-processes images, and LoRA over HTTP is suspect.
4. **VAGEN.** Good VLM context harnesses, but no tools or MCP, and a verl fork.
5. **rLLM.** Harbor and Modal plumbing, but images are broken in multi-turn and the tool format is wrong.
6. **ART.** No image training. Disqualified.
