# Agent harnesses as the GRPO rollout loop: audit (2026-11-01)

Use case: Qwen3.5-9B (VLM, thinking off, Qwen3-Coder XML tool calls) on vLLM. The policy drives the PuzzleBench MCP server (streamable-http; `view` returns a PNG plus JSON text, along with `edit_board`, `status` and `submit`). Arms are T, X, X+P and M. Two requirements: the loop must be identical at train and eval, and only the tool set may change between arms.

Method: I read the code statically. No cloned code was executed. Citations take the form `path:line@sha`.

| repo | sha / version |
|---|---|
| langchain (langchain_v1 1.4.7, langchain-core 1.7.3, langchain-openai 1.7.3) | `7dc5cdd` (src/langchain-ai_langchain) |
| langchain-mcp-adapters 0.3.2 | `52a4535` |
| langgraph (prebuilt 1.1.1) | `e5c961d` (/workspace/langgraph) |
| mini-swe-agent 2.4.6 | `04d809c` |
| OpenHands software-agent-sdk (openhands-sdk 1.59.0) | `9884945` |
| Harbor 0.23.0, litellm 1.105.1 | installed wheels in /workspace/jigsaw-bench/.venv (paths below are relative to `site-packages/`) |
| SkyRL (skycap, harbor integrations) | `4060675` |
| renderers (PrimeIntellect) | `4de618e` |
| Qwen3.5-9B chat template | meas/hf/Qwen3.5-9B/chat_template.jinja (`TPL`) |
| PuzzleBench (jigsaw-bench) | `f2db63d53` (jigsaw-bench-harness-audit-wt) |

Note: /workspace/openhands is the OpenHands web/frontend repo, so it has no agent loop. The loop now lives in software-agent-sdk.

## Scorecard

Scores: Y = works out of the box; P = works only with configuration or code you must write; N = absent, or requires a rewrite.

| criterion | LangChain `create_agent` + mcp-adapters | mini-swe-agent | OpenHands SDK | Harbor terminus-2 | Harbor installed wrappers (langgraph / mini-swe / openhands-sdk) |
|---|---|---|---|---|---|
| MCP image reaches the next model call as an image | **Y**. Image block, then `image_url` in a role=tool message | **N**. Bash stdout only; a regex hack can lift `image_url` tags | **P**. Yes, but only if `vision_is_active()`. Otherwise images are **silently dropped** | **N**. Text/tmux only | langgraph: as LangChain. mini: N. OH: P (same vision gate) |
| MCP client | **Y**. streamable_http; one new session per call by default | **N**. Single hard-coded `bash` tool | **Y**. fastmcp; injects extra schema fields | **N** | Harbor passes `mcp_servers` in; each wrapper wires them its own way (see below) |
| token ids + logprobs | **N**. ChatOpenAI drops vLLM `token_ids` / `prompt_token_ids`; only per-token logprob dicts survive | **P**. The raw litellm response is persisted, including `provider_specific_fields.token_ids` and top-level `prompt_token_ids` | **P**. `TokenEvent` carries prompt+response ids, **no logprobs**. The raw response is only in `log_completions` | **Y**. `rollout_details`: per-turn prompt ids, completion ids, logprobs | OH: ids only, into ATIF metrics. Others: none |
| re-tokenization drift | Re-renders from parsed `tool_calls` each turn. Drift is likely | Re-renders. SkyRL's mini-swe integration retokenizes and uses logprobs=None | Re-renders, but every turn's exact prompt ids are recorded | Exact per-turn prompt ids. SkyRL trains step-wise | n/a |
| multi-turn loss mask | Rebuild | Rebuild (SkyRL has a retokenizing helper) | Rebuild from TokenEvents (prefix-check each turn) | Per-turn rows; SkyRL harbor generator builds them | Rebuild |
| compaction / context control | **Off by default** (`middleware=()`); summarization is opt-in middleware | None. Observation truncated at >10k chars by the default yaml template | `Agent.condenser=None` by default, but the `get_default_agent()` preset turns it on. Tool text is **always** truncated at 50k chars; stuck-detector and nudges are **on by default** | `enable_summarize=True` **on by default**; proactive at 8k free tokens | OH runner: no condenser, stuck detection on |
| Modal | Library; runs in the trainer and calls MCP over HTTP. Harbor `langgraph` agent for in-sandbox eval | swerex-modal env; Harbor wrapper | No Modal workspace; run in-process, or via the Harbor wrapper on a Modal env | Harbor Modal env | Harbor Modal env |
| same loop train + eval | **Y**, if both call the same graph (Harbor langgraph agent at eval) | Y, but the loop is the wrong shape | Y via the Harbor wrapper, but that wrapper adds Terminal/FileEditor/TaskTracker tools | Y (SkyRL already does this) | n/a |
| flip only the tool set | **Y**. `tools=[...]` is the only per-arm difference | **N**. T arm impossible | **P**. Must pass `include_default_tools=[]`, a custom `system_prompt`, and no Terminal tool; the injected schema fields stay | **N**. No tool notion | **N** for the OH wrapper (hard-coded bash+editor). langgraph: Y |

## Evidence

### 1. LangChain v1 `create_agent` + langchain-mcp-adapters (+ langgraph ToolNode)

**Image path is end to end.** It is the only harness here that does this natively.
- MCP `ImageContent` becomes `create_image_block(base64=…, mime_type=…)` at `langchain_mcp_adapters/tools.py:194-195@52a4535`. The tool is built with `response_format="content_and_artifact"` (`tools.py:529-537`). `structuredContent` goes to the artifact, which the model never sees (`tools.py:277-283`).
- ToolNode keeps list content when every block type is in `TOOL_MESSAGE_BLOCK_TYPES`, which includes `"image"` (`libs/core/langchain_core/tools/base.py:75-84@7dc5cdd`). Keep logic: `libs/prebuilt/langgraph/prebuilt/tool_node.py:317-334@e5c961d`.
- ChatOpenAI turns the data block into an OpenAI `image_url` (`libs/partners/openai/langchain_openai/chat_models/base.py:426`) and keeps it on `role:"tool"` (`base.py:540-548`). Its sanitizer only rewrites text blocks (`base.py:305-325`).
- On the vLLM side, the Qwen3.5 template renders image parts in any role (`TPL:3-18`; content is computed for every message at `TPL:82`). Tool content is wrapped in `<tool_response>` inside a user turn (`TPL:131-137`). vLLM accepting `image_url` parts on role=tool messages is **not verified here** (no vllm clone). renderers has a dedicated test for it (`tests/test_multimodal.py:415-445@4de618e`), which suggests it is a supported shape.

**Loop and defaults**
- The loop is `model_.invoke(messages)` (`libs/langchain_v1/langchain/agents/factory.py:1506`).
- `middleware=()` is the default (`factory.py:897`), so nothing compacts unless you add `SummarizationMiddleware` (`middleware/summarization.py:262`).
- `recursion_limit` is 9_999 (`factory.py:1899`).
- `_patch_invalid_tool_calls` inserts error ToolMessages for unparseable calls (`factory.py:692-707`). This is visible, not hidden.
- `create_react_agent` is deprecated in favour of this (`chat_agent_executor.py:275@e5c961d`).

**MCP sessions.** `get_tools()` opens a new MCP session for each tool call (`client.py:173-176`, `tools.py:460-475`). PuzzleBench is `stateless_http=True` with one episode per server process (`jigsawbench/tasks/restore-02/environment/server/jigsawbench/mcp/server.py:88@f2db63d53`), so this is overhead, not a correctness bug.

**Dependency conflict.** The adapters pin `mcp>=1.24,<2.0` (`pyproject.toml:17`). jigsaw-bench's venv has mcp 2.3.0, so the adapters need their own env.

**Tokens**
- `_create_chat_result` keeps only `choices[].logprobs` in `generation_info` (`base.py:2121-2134`). vLLM's per-choice `token_ids` and top-level `prompt_token_ids` are discarded, because `_convert_dict_to_message` only reads the message.
- The next turn re-serializes the parsed calls with `json.dumps(tool_call["args"])` (`base.py:4285-4291`). vLLM then re-renders them through the template's `arguments|items` / `|string` / `|tojson` (`TPL:119-125`) and `content|trim` (`TPL:82`).
- Drift sources:
  - parser-typed values re-stringified (e.g. bool → `True`, float `1.50` → `1.5`, re-spaced JSON lists/dicts)
  - the `\n\n<tool_call>` vs `<tool_call>` choice (`TPL:110-117`)
  - trimmed whitespace
- To get exact ids, put a token-capturing proxy in front of vLLM. skycap token mode renders prompts itself and returns exact ids, logprobs and image placeholder offsets for Qwen-VL (`skycap/README.md:22-84@4060675`). The agent-lightning proxy sets `return_token_ids` (`agentlightning/server/proxy.py:69-81@05c7fe1`).
- A partial alternative: vLLM `return_tokens_as_token_ids` encodes completion ids into the logprob tokens (used in `trl/generation/vllm_client.py:493`). Prompt ids are still lost.

### 2. mini-swe-agent

- **Bash only.** `tools=[BASH_TOOL]` is hard-coded (`src/minisweagent/models/litellm_model.py:69@04d809c`), and any other tool name raises `FormatError` (`models/utils/actions_toolcall.py:11-27,61-62`). The text-based variants parse fenced bash blocks.
- **Multimodal is an opt-in regex.** It lifts `<MSWEA_MULTIMODAL_CONTENT><CONTENT_TYPE>image_url</…>` out of bash stdout into an `image_url` part (`models/utils/openai_multimodal.py:7-31`). It is off by default (`multimodal_regex=""`, `litellm_model.py:45`).
- **Tokens.** `litellm.completion` is called and `response.model_dump()` is stored in `message["extra"]["response"]` (`litellm_model.py:99-105`). With `model_kwargs={"logprobs":True,"extra_body":{"return_token_ids":True}}`, litellm keeps the extra choice keys as `provider_specific_fields` (`litellm/litellm_core_utils/llm_response_utils/convert_dict_to_response.py:702`) and top-level extras as attributes (`:750-752`). So ids are recoverable from the saved trajectory.
- **How SkyRL uses it.** SkyRL's mini-swe example retokenizes the messages with `apply_chat_template` and passes `assistant_logprobs=None`, `rollout_logprobs: None` (`examples/train/mini_swe_agent/mini_swe_generator.py:189-207,283@4060675`). That is off-policy by construction.
- **Context.** No compaction. The default yaml elides observations over 10k chars (`config/default.yaml:119-140`).
- **Modal.** `environments/extra/swerex_modal.py`.

### 3. OpenHands software-agent-sdk

**MCP observations**
- `MCPToolObservation.from_call_tool_result` **prepends** `TextContent("[Tool '<name>' executed.]")`. Images become data-URL `ImageContent` and `structuredContent` is dropped (`openhands-sdk/openhands/sdk/mcp/definition.py:56-83@9884945`).
- Observation becomes a role=tool Message (`event/llm_convertible/observation.py:66-72`). Errors get an `ERROR_MESSAGE_HEADER` prefix (`tool/schema.py:420-425`).

**Vision gate (silent)**
- `_list_serializer` only emits `ImageContent` when `vision_enabled` (`llm/message.py:386-390`). `vision_is_active = not disable_vision and supports_vision` (`llm/llm.py:2836-2837`).
- `supports_vision` falls back to the litellm registry (`llm/utils/model_features.py:351-356,558-562`), and a self-hosted `openai/Qwen3.5-9B` is likely unknown there.
- Required fix: `LLM(capability_overrides={"supports_vision": True})` (`llm.py:475-487`).

**Hidden text and schema changes**
- Every tool schema gets a `summary` field. Non-read-only tools also get `security_risk`. The MCP path injects both (`mcp/tool.py:434-486`) and the agent always requests them (`agent/agent.py:827`, `tool/tool.py:713-735`). Unless the PuzzleBench MCP server sets `readOnlyHint`, `edit_board`/`submit` get `security_risk`.
- `FinishTool` is a default tool (`agent/base.py:161-173`). A text-only reply ends the run (`agent/response_dispatch.py:270-281`). An empty reply triggers a user-role nudge (`response_dispatch.py:376-400`).
- Default system prompt `system_prompt.j2` (`agent/base.py:218`). `AgentContext` injects `current_datetime=now()` by default (`context/agent_context.py:193-196`). That makes prompts non-deterministic between train and eval.
- Tool text is truncated at 50_000 chars, always (`llm/message.py:482-490`, `utils/truncate.py:12`).
- Stuck detection is on by default (`conversation/impl/local_conversation.py:238-239`). Thresholds: 4 repeated action-observation pairs, 3 action-errors, 3 consecutive agent messages (`conversation/types.py:150-157`). It either injects a nudge or sets STUCK (`local_conversation.py:786-809`).
- `max_iteration_per_run=500` (`local_conversation.py:238`).

**Compaction**
- `Agent.condenser=None` by default (`agent/base.py:277-279`).
- The `get_default_agent()` preset installs `default_condenser` (`openhands-tools/openhands/tools/preset/default.py:71-106`). `LLMSummarizingCondenser` has max_size 240 events and keep_first 2 (`context/condenser/llm_summarizing_condenser.py:64-67`).

**Tokens**
- With `litellm_extra_body={"return_token_ids":True}`, a `TokenEvent(prompt_token_ids, response_token_ids)` is emitted per call (`agent/agent.py:1610-1623`, `event/token.py:7-16`, dispatched at `agent/response_dispatch.py:201,257,279,311`).
- **No logprobs field.** To get them, add `"logprobs": true` to `litellm_extra_body` and read the full raw response written by `log_completions` (`llm/llm.py:536-544`, `llm/utils/telemetry.py:401-424`).

**Other notes**
- MCP transport is fastmcp `StreamableHttpTransport` (`mcp/utils.py:14,131-135`).
- Pins `litellm<1.106` because 1.106+ needs mcp>=2 (`openhands-sdk/pyproject.toml:19`).
- RL usage elsewhere: SkyRL's `skyrl-agent` uses a fork of the **legacy V0** OpenHands (`openhands-ai` from NovaSky-AI/SkyRL-OpenHands, `skyrl-agent/pyproject.toml:39,86`). It tokenizes with `apply_chat_template` itself (`skyrl_agent/agents/oh_codeact/codeact_agent.py:100-121`). It is text-only and not the SDK.

### 4. Harbor 0.23 built-ins (comparison)

**Interface**
- `BaseAgent.__init__(logs_dir, model_name, logger, mcp_servers, skills_dir, …)` stores `self.mcp_servers` (`harbor/agents/base.py:135-153`).
- Abstract methods: `name()`, `version()`, `async setup(environment)`, `async run(instruction, environment, context: AgentContext)` (`base.py:322-378`). The docstrings tell the agent to register `self.mcp_servers` itself.

**MCP from task.toml**
- `[[environment.mcp_servers]]` becomes `MCPServerConfig{name, transport, url|command}` (`models/task/config.py:450,617-637`). The trial merges task and agent servers into the agent kwargs (`trial/trial.py:1071-1079`).
- PuzzleBench declares `jigsaw` streamable-http `http://episode:8765/mcp` (`jigsawbench/tasks/restore-02/task.toml:14-17@f2db63d53`).
- How each wrapper uses it:
  - langgraph wrapper forwards it as `configurable["mcp_servers"]` (`agents/installed/langgraph.py:521-532`)
  - OH-sdk wrapper builds `mcp_config` (`agents/installed/openhands_sdk_runner.py:241-271`)
  - mini-swe wrapper only **appends the URL to the instruction text** (`agents/installed/mini_swe_agent.py:736-744`)
  - terminus-2 and computer_1 ignore it

**Token capture**
- `RolloutDetail{prompt_token_ids, completion_token_ids, logprobs, extra}` per turn (`models/agent/rollout_detail.py:4-27`). It goes into `AgentContext.rollout_details` (`models/agent/context.py:42`).
- `LiteLLM(collect_rollout_details=True)` sets `logprobs=True` and `extra_body.return_token_ids=True` (`llms/lite_llm.py:313-321`). It reads `provider_specific_fields["token_ids"]` and `response.prompt_token_ids` (`lite_llm.py:452-479`). Accumulation: `llms/chat.py:44-81,134-151`.
- Only terminus-2 and computer_1 return `rollout_details` (`agents/computer_1/computer_1.py:436-458`). computer_1 is a desktop/screenshot agent; it does not use MCP.

**terminus-2 specifics**
- Text/tmux protocol with no native tools. `litellm.acompletion` is called without `tools` (`lite_llm.py:370`).
- Defaults: `enable_summarize=True`, `proactive_summarization_threshold=8000`, `collect_rollout_details=False` (`agents/terminus_2/terminus_2.py:274-278`). Its own note: "Rollout details will be incomplete if context summarization occurs" (`terminus_2.py:307-308`).
- SkyRL's Harbor generator forces `enable_summarize: false` and `collect_rollout_details: true` (`examples/train_integrations/harbor/harbor_trial_config/default.yaml`). It asserts a single segment and builds per-turn rows with exact prompt ids (`harbor_generator.py:131-171@4060675`).

**OH-sdk wrapper**
- Hard-codes `Terminal`, `FileEditor` and `TaskTracker` tools (`openhands_sdk_runner.py:221-225`), so the T arm cannot be expressed through it.
- Token ids are written to ATIF step metrics, not `rollout_details` (`openhands_sdk_runner.py:121-126,423-431`; `openhands_sdk.py:261-262`). No vision override and no logprobs.

## Blockers

1. **mini-swe-agent cannot express T / X+P.** It has one bash tool (`actions_toolcall.py:11-27,61-62`), and MCP is reachable only by curl from bash. That makes the shell a confound in every arm.
2. **Harbor built-ins cannot run PuzzleBench as specified.** terminus-2 has no MCP, no native tools and no images. The Harbor OH wrapper hard-codes bash/editor. Only Harbor's `langgraph` wrapper passes MCP servers through cleanly, and it captures no tokens.
3. **LangChain/ChatOpenAI loses token ids and prompt ids** (`base.py:2121-2134`). Exact-token RL needs a proxy (skycap token mode / agent-lightning) or a custom `BaseChatModel`. Otherwise retokenization drift is likely at `TPL:82,110-125`.
4. **OpenHands silently drops images** unless `capability_overrides={"supports_vision": True}` is set (`message.py:386-390`). It also mutates tool schemas (`summary` / `security_risk`) and observations (`[Tool 'x' executed.]` prefix), injects nudges and stuck-stops, and stamps the date into the prompt. All of these are on by default and invisible to the policy author. It has no logprobs in `TokenEvent`.
5. **Compaction defaults.** terminus-2 summarizes by default (`terminus_2.py:277-278`), and the OpenHands `get_default_agent` preset condenses (`preset/default.py:103`). Both must be off, or the trainer must handle forked histories (skycap does).
6. **Unverified:** whether vLLM accepts `image_url` parts on role=tool chat messages for Qwen3.5. Test with one request before committing to any harness. If rejected, every harness here needs a shim that moves tool images into a user message.

## Verdicts

**LangChain `create_agent` + langchain-mcp-adapters (best candidate here).**
- MCP images flow natively to the next call as role=tool `image_url` parts, and nothing is injected or compacted by default.
- Per-arm change is just `tools=[...]`. One graph serves train (in-process) and eval (Harbor `langgraph` agent on Modal).
- It discards vLLM `token_ids` / `prompt_token_ids` and keeps only logprobs, and history re-renders from parsed tool calls (drift).
- Fix this by routing through a token-exact proxy (skycap token mode supports Qwen-VL images) and building loss masks from its graph.
- Watch: mcp<2 pin (separate env), one MCP session per call (fine: the server is stateless), and set `enable_thinking=False` via `extra_body`.

**mini-swe-agent (reject for PuzzleBench).**
- Bash is the only tool (hard-coded), so the T arm is impossible and the shell confounds every arm.
- Images only via an opt-in stdout regex hack. No MCP.
- Token ids are recoverable from the saved litellm response, but SkyRL's integration retokenizes with logprobs=None.
- No compaction; truncates observations over 10k chars.
- Fine for SWE tasks, wrong shape for an MCP+vision tool ablation.

**OpenHands software-agent-sdk (usable only with heavy de-defaulting).**
- MCP over streamable-http works. Images reach the model only after forcing `supports_vision`; otherwise they are dropped silently.
- Records exact per-call prompt and response ids (`TokenEvent`) but no logprobs. Use `log_completions` raw responses or subclass.
- Injects `summary` / `security_risk` schema fields, the `[Tool executed]` prefix, FinishTool, stuck-detector nudges/stops, a datetime prompt and 50k-char truncation, all on by default.
- Condenser off in bare `Agent`, on in the `get_default_agent` preset.
- Large harness surface to neutralise and keep identical across train and eval. The Harbor wrapper adds bash/editor, which breaks T.

**Harbor terminus-2 / built-ins (reference for token capture, not a loop for this task).**
- terminus-2 has the cleanest token contract: per-turn exact prompt ids, completion ids and logprobs in `rollout_details`. SkyRL already trains on it.
- But it is a tmux text protocol with no tools, no MCP and no images. It summarizes by default (`enable_summarize=True`).
- Harbor's custom-agent interface is small (`setup`/`run` plus `self.mcp_servers` from task.toml) and is the natural eval wrapper for whichever loop you pick.
- A custom Harbor agent that wraps the chosen loop and fills `context.rollout_details` gives the same loop at train and eval.
