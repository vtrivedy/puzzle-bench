# Harness + token-accounting audit for Qwen3.5-9B GRPO on PuzzleBench

**Date:** 2026-11-01 (America/New_York) · **Auditor:** Claude Opus 5.5 (`claude-opus-5-5`), Claude Code 2.1.312
**Repo:** `/workspace/jigsaw-bench-harness-audit-wt` @ `f2db63d53af955d46c3a9e67983b3130bce7ee42` (detached, untouched; `git status` clean before and after every run)
**Scope:** read-only. CPU-only measurement with the real `Qwen/Qwen3.5-9B` processor/tokenizer (hub sha `c202236235762e1c871ad0ccb60c8ee5ba337b9a`, configs only, no weights). No GPU, Modal, Harbor runs, paid models, commits or messages.
**Raw outputs:** `/workspace/puzzler-state/harness-audit/meas/` (scripts + logs listed in §6).

---

## 1. Executive recommendation

1. **Harness:** keep a thin custom loop on TRL GRPO (`trl==1.17.0`). Its tool loop keeps exact sampled token ids, carries tool images into the next turn and the trainer forward, and masks tool tokens correctly (`grpo_trainer.py:2106-2120,2201-2208,2226-2234`).
2. **The only credible "adopt X" is SkyRL `harbor_skycap`,** and it is not ready for us. Its Harbor pin is a git rev labelled "0.13.1", it likely samples the base model under FSDP+LoRA, thinking is on by default, and it needs a Modal tunnel. Switch only under §2.2's rule.
3. **Don't use TRL's stock `HarborEnv`.** It grades inside the agent container, where `/episode/workspace/answer.json` doesn't exist, so every reward is 0 (`trl/experimental/harbor/_env.py:163-183`).
4. **Image tokens:** a 768² view measures exactly **576**, but only overviews are 768. Under the processor's default 16.7 MP cap:
   - trays cost 468–2,112;
   - zoom/native views cost 1,024–9,216;
   - 3D comparisons cost 1,200–2,400;
   - anything under 256² is upscaled to 64.
5. **PLAN-v3's ~42k prefill + ~3k decode is roughly right only at n=12.** There I measure 60k–119k summed prefill (no prefix cache), a 7.3k–20k final sequence and ~0.5–0.8k decode. At the configured 24-turn cap it is 170k–490k and up to 45k tokens per sample.
6. **PLAN's inputs are also wrong.**
   - The tool schemas are 1,688 (2D) / 2,746 (3D) tokens.
   - Every call adds a ~143-token wall-clock receipt.
   - TRL keeps every image. "Keep 8" is only NativeAgent's post-trim target after a >20-image trigger.
7. **Blocker 1:** TRL's default `max_completion_length=512` counts tool and image tokens. Every episode would end silently after its first view with reward 0.
8. **Blocker 2:** train and eval must share the token loop. Re-rendering history changes tokens: `true`→`True`, JSON spacing, and `<think>` blocks lost after "Run clock" messages. NativeAgent, vLLM chat-completions and C0's current loop all re-render, and NativeAgent has no vLLM provider at all.
9. **Other C0 blockers:**
   - cap pixels server-side;
   - stop on `submit`;
   - freeze the wall-clock receipts, which differ by arm;
   - run C0 at training temperature through the training loop;
   - fix C0's token estimator and its parity probe, which renders with thinking on and with unexpanded image pads.

---

## 2. Harness comparison

Scores: **Y** = works as shipped. **P** = works with our own code or config. **N** = missing, or needs a rewrite. Evidence for prime/verifiers is in `meas/harness-prime.md`, and for LangChain/mini-swe/OpenHands/Harbor in `meas/harness-agentloops.md` (written by sub-agents from code at the cited SHAs). I spot-checked the load-bearing claims myself (Harbor `trial.py:1071-1079` MCP pass-through; verifiers commit `682e8dfb` deleting `verifiers/v1/runtimes/modal.py`, −443 lines). Everything about TRL below is my own reading.

| Harness (version/sha) | Tool image → next turn | MCP | Exact tokens (ids+logprobs, no re-tokenization) | Multi-turn loss mask | Context/compaction control | Modal | Same loop train/eval | Flip only tools |
|---|---|---|---|---|---|---|---|---|
| **TRL GRPO `environment_factory` tool loop** (trl 1.17.0; clone `a03b8fe`) | **Y**. Tool returns `[{type:image,image:PIL}]`; images go to vLLM `multi_modal_data` and the trainer forward (`grpo_trainer.py:2097-2103,2150-2208,2629-2634`) | **P**. No MCP client; env methods must call MCP | **Y**. prompt ids + sampled ids + template-diff suffix (`:1964-2019,2106-2120`); vLLM `processed_logprobs` (`vllm_generation.py:370`) | **Y**. `tool_mask` (`:2226-2234,2613`) | **P (known, not controllable)**. Every image is kept. An overlong tool result is silently rolled back and the episode ends (`:2122-2148`). No hook for dropping images | **P**. Via a Harbor env, but provisioning is sequential (`docs/source/harbor.md` Limitations) | **Y** if eval also calls `trainer.evaluate`/the same loop | **P**. Schemas come from method docstrings (`grpo_trainer.py:738-749`), not MCP JSON schemas |
| TRL `HarborEnv` / `HarborSpec` | (inherits) | **N** | (inherits) | (inherits) | (inherits) | **P** | — | — |
| ↳ **blocks our tasks:** verifier runs in the agent container; no separate verifier or collect step (`_env.py:163-183`); `_exec` truncates output at 8,000 chars (`:78-84`) | | | | | | | | |
| TRL `rollout_func` | **N**. Sets `images=None`, so tool images never reach the forward pass (`grpo_trainer.py:2293-2312`) | own | own | `env_mask` | own | own | own | own |
| **prime-rl + verifiers** (verifiers `eaab317`, prime-rl `a566e5d`) | **Y** (code path; not run) | **Y**. Native streamable-http | **Y** in training (renderer + bridged prefix; fails loudly on mismatch) | **Y** | **P**. Compaction trigger counts base64 length as tokens, so it fires on any `view`; must be off | **N**. Modal runtime deleted in `682e8dfb` (2026-10-19); Prime sandboxes or local Docker only | **P**. Eval uses vLLM chat-completions while training uses the renderer (`orchestrator.py:220-221`); fix with `--client.type train` | **P**. The built-in code harness also changes the system prompt and enables compaction |
| ↳ also: Harbor pinned to `==0.24.0` (we pin 0.23.0, `pyproject.toml:20`); separate verifier needs a pullable `tests/` image, so our tasks are rejected at load; MCP calls retried up to 6× (could apply `edit_board`/`submit` twice) | | | | | | | | |
| LangChain v1 `create_agent` + mcp-adapters (`7dc5cdd`/`52a4535`) | **Y** | **Y** | **N**. ChatOpenAI drops vLLM `token_ids`; re-renders parsed calls | N (rebuild) | **Y**. No middleware by default | P (in-trainer lib, or Harbor `langgraph` agent) | **Y** | **Y** |
| mini-swe-agent (`04d809c`) | N | N | P (ids recoverable from raw response) | N | none | P | Y | **N** (bash only) |
| OpenHands SDK 1.59 (`9884945`) | **P**. Images silently dropped unless `supports_vision` is overridden | Y | P (ids, no logprobs) | N | P. Hidden defaults: 50k truncation, stuck-detector nudges, datetime in prompt | P | P | P (injects `summary`/`security_risk` schema fields) |
| Harbor 0.23 agents | Custom `BaseAgent` gets `self.mcp_servers` (`harbor/agents/base.py:135-153`, `trial/trial.py:1071-1079`). Only terminus-2/computer_1 emit `rollout_details` (text/screenshot only). No built-in is MCP+image+tokens | | | | | Y | — | — |
| **SkyRL `harbor_skycap` + skycap** (`4060675`) | **Y**. renderers Qwen3.5 renders `image_url` in tool messages; rows carry `pixel_values`/`image_grid_thw` (`harbor_skycap/compose.py:56,154-156`) | **P**. The agent owns MCP; NativeAgent already speaks it in-sandbox | **Y**. Token-in/out `/skyrl/v1/generate`; `bridge_to_next_turn` keeps sampled tokens; match-hash graph forks on any history edit (`skycap/src/skycap/tokens/renderer.py:1-8`, `graph.py:205-229`); placeholder probe | **Y** (`skycap/src/skycap/samples.py:108-150`) | **Y**. Trimming/compaction becomes a branch; `train_paths=all\|final\|custom` | **Y**. Real Harbor Trial; `environment.type=modal`. In-sandbox agents need a Cloudflare or `external_host` exposure (README) | **Y**. Same Harbor agent; eval through skycap | **Y**. Agent kwargs per arm |
| ↳ blockers: Harbor git `3de07a0e` "0.13.1" (`uv.lock:3408-3410`) vs our 0.23 schema-1.4 tasks (UNVERIFIED); renderer built without `chat_template_kwargs`, so thinking defaults **on** (`skycap/src/skycap/service.py:84`); FSDP+LoRA sends `served_model_name` (`backend.py:261`), so rollouts likely come from the **base** model (inferred); FSDP VLM has no sequence packing; recipe is Qwen3.5-9B full-FT on 4 GPUs | | | | | | | | |
| verl `ToolAgentLoop` (`8df5bae`) | **Y**. Qwen3.5 → VL continuous-token builder; test with an image tool | **N**. MCP tool removed (`verl/tools/tool_registry.py:37`) | **Y**. Continuous-token only path | Y | **N**. Append-only; caps only | **N** | P (verl-internal only) | Y |
| rLLM / ART / Agent Lightning / VAGEN | rLLM **N** (only step-0 images, `transform.py:331`); ART **N** (`pixel_values=None`); AGL P (per-turn rows); VAGEN Y (as user msgs, no tools) | N/P | P/Y | Y | — | rLLM Y (Harbor 0.3.0) | — | — |
| Atropos | Archived 2026-07-04 (`/workspace/atropos` HEAD `296a0bc`, "Add archived notice") | | | | | | | |

### 2.1 Other agentic RL frameworks

Full table with `path:line@sha` is in `meas/harness-rlframeworks.md`. Sub-agent ranking: SkyRL `harbor_skycap` > verl > Agent Lightning > VAGEN > rLLM > ART. I independently read SkyRL's skycap README, renderer, graph, service and lock.

- **SkyRL `harbor_skycap`** is the most complete *pre-built* fit. It is the only framework that both runs an unmodified Harbor Trial (so separate verifier, `verifier.collect` and Modal all work) and captures exact tokens and images for an arbitrary OpenAI-speaking agent. History surgery (NativeAgent's image trim, compaction) becomes graph branches instead of silent re-tokenization. That is strictly better context control than TRL.
  - Its blockers are concrete:
    - The Harbor pin is far behind ours, and our schema-1.4 features may be missing.
    - Thinking-on is hard-coded through renderers defaults.
    - LoRA likely samples the base model, an on-policy correctness bug.
    - Agents inside a Modal sandbox reach skycap only via a tunnel (Cloudflare quick tunnel: ≤200 calls in flight, ~125 s reply timeout).
    - Its recipe is full-FT on 4 GPUs.
- **verl** has the cleanest in-process multimodal token path, but no MCP, Harbor or Modal, a per-call tool lifecycle (bad for a stateful board), a 256-char default tool-response cap, and a loop that can't be reused for eval outside verl.
- **rLLM, ART** lose tool images in training: disqualified for every arm, since `view` returns PNGs.
- **Agent Lightning** (per-turn rows only, quadratic image re-encode) and **VAGEN** (no tool concept, unpinned verl fork) are not worth the switch.

### 2.2 Recommendation

**Use a thin custom loop: TRL `GRPOTrainer` (pin `trl==1.17.0`) with a small `PuzzleBenchEnv` that talks to the real `Episode`/MCP server.** No harness adoption.

**Why TRL over the agent harnesses and prime.**
- **Exactness.** TRL's loop already does token-in/token-out with images. The agent harnesses (LangChain, OpenHands, mini-swe) all re-render; §3.5 measures the resulting drift.
- **Infrastructure.** TRL runs single-node colocate on our 1×H100 plan with native merge-and-sync LoRA (`vllm_generation.py:446-480`). prime-rl gets exactness too, but has no Modal (`682e8dfb`), rejects our verifier layout, and tokenizes differently at eval.
- **Arm control.** The only per-arm difference is the set of env tool methods. Nothing hidden gets injected (no compaction, nudges, datetime or schema fields) unless we add it.

**Why TRL over SkyRL `harbor_skycap`, the strongest adopt-X candidate.** skycap wins on two requirements:
- **Context control:** a history edit becomes a branch, so it stays trainable.
- **Loop identity:** the Harbor agent itself is the train loop, so E0 and E2/E3 could share NativeAgent.

But adopting it means taking on four unverified-to-broken items, any one of which corrupts results silently:
1. Harbor `0.13.1` vs our 0.23 tasks.
2. LoRA rollouts likely from the base model.
3. Thinking on by default.
4. A Modal→trainer tunnel on every call.

It also adds a new trainer and multi-GPU recipe. TRL's gaps, by contrast, are small, visible, and fixable in our own code:
- no stop-on-submit;
- silent overlong rollback;
- docstring-built schemas;
- keep-all images.

The first two take about 30 lines in a `GRPOTrainer` subclass overriding `_tool_call_loop`. That is a private API, which is why TRL is pinned.

**Switch rule.** Move to skycap only if we decide image trimming or compaction must be part of the trained behaviour, or that the NativeAgent loop itself must be the trained artifact. Even then, only after a CPU/GPU smoke test shows all four:
- (a) Harbor 0.23 trials run unchanged;
- (b) rollouts are sampled from the LoRA policy (logprob ratio ≈ 1 at step 0 after a non-zero update);
- (c) the `enable_thinking=False` patch is in;
- (d) a Modal sandbox reaches skycap.

**Regardless of trainer: implement X, P and M as extra MCP servers** in each task's `[[environment.mcp_servers]]` (or as an Env-side MCP list):
- python exec;
- PNG export into the interpreter FS;
- notes.

Every loop then just lists MCP tools: NativeAgent for E0, the TRL Env for training and eval, skycap if adopted. Each arm's tool code exists exactly once. This is the main defence against "the harness is the confound" across E0 vs E2/E3.

**Where the Env runs.** The T arm needs no sandbox: run the repo's `Episode` + MCP server (`jigsawbench.mcp.server serve`) on the trainer's CPU and grade with the same `grader.py` on the collected `answer.json`. C0's gate already asserts wrapper reward == Harbor-path reward for oracle and null (`scripts/c0/harness_gate.py:157-186`). X and X+P add a code tool that runs in a Modal sandbox. With the clock frozen (§4 B1), the extra latency doesn't leak into observations. This avoids DinD compose and tunnels for every arm.

**How NativeAgent differs from this path** (and why it must not be the eval loop for trained checkpoints):

| Aspect | NativeAgent (`harness/loop.py`, `providers.py`) | TRL token loop (recommended) |
|---|---|---|
| Where it runs | Inside the agent container; calls a hosted API with a key (`harness/harbor.py:36-56`) | Trainer process; local vLLM |
| Model protocol | OpenAI Responses / Anthropic Messages / Gemini only (`providers.py:559`); **no vLLM or chat-completions provider** | Token ids via vLLM `LLM.generate` |
| History | Provider-native messages, re-rendered by the server every turn | Exact concatenated token ids |
| Old images | Hysteresis: once >20 images or >12 MiB, trims to ≤8 and ≤4 MiB, replacing them with a text placeholder (`providers.py:13-17,195-245`) | Never dropped |
| Compaction | OpenAI server-side `compaction` at 100k (`providers.py:276-277`) | None |
| Per-turn injected text | `"Run clock: {...}"` user message before **every** request, 128 tokens (`providers.py:105`, `:266-267`) | None, unless the env adds it |
| Thinking | Provider reasoning effort (OpenAI effort, Anthropic adaptive, Gemini level) | `enable_thinking=False` |
| Parallel tool calls | Disabled for OpenAI/Anthropic, allowed for Google (`providers.py:275,368,471-478`) | Allowed; all calls in a turn run |
| End of episode | `submit` (session finished), no tool calls, wall clock, output-limit (`loop.py:97-189`) | No tool calls, `max_tool_calling_iterations`, or silent overlong; **not** `submit` |
| Output-limit handling | Drops the cut turn and appends a note (`providers.py:108-121`) | Truncates to `max_completion_length` |

**Keep a thin custom env, or adopt X?** Keeping the thin env is **better** for C0, E2 and E3. Build it on TRL's token loop, not on NativeAgent. NativeAgent can't drive a local vLLM, and its re-rendered, clock-injected history would be a different harness from training.
- **prime-rl/verifiers** would buy a slightly stronger tokenization story: bridged prefix with fail-loud checks, and the trainer re-verifies image patch counts. It would cost Modal and Harbor 0.23, plus an eval tokenization mismatch we'd have to patch. Revisit only if we move to Prime sandboxes.
- **SkyRL skycap** is the one to revisit under the switch rule above.

---

## 3. Token accounting (measured)

**Setup.** CPU venv `meas/../venv`: transformers 5.22.1, torch 2.15.0+cpu, torchvision 0.29.2, trl 1.17.0, pillow 13.0.0. Processor: `Qwen3VLProcessor` + `Qwen2VLImageProcessorFast`, `patch_size=16`, `merge_size=2`, `temporal_patch_size=2`, `size={longest_edge: 16777216, shortest_edge: 65536}` (`meas/hf/Qwen3.5-9B/preprocessor_config.json`). Views were rendered by the repo's own `Episode`+`Session`/`Session3D` with the repo's pinned Pillow 12.3.0/numpy 2.3.5 interpreter, so text parts are exactly what MCP returns.

### 3.1 Image tokens per view (`meas/count_tokens.py` → `count_tokens.log`, `tokens.json`)

The rule is `tokens = (H'/32)·(W'/32)`, where H', W' are `smart_resize`d to multiples of 32 with `65,536 ≤ H'W' ≤ max_pixels`.

Synthetic squares (default processor):

| side | tokens | side | tokens |
|---|---:|---|---:|
| 128 / 160 / 192 / 256 | **64** (min_pixels upscales) | 1024 | 1,024 |
| 320 | 100 | 1536 | 2,304 |
| 384 | 144 | 2048 | 4,096 |
| 512 | 256 | 3072 | 9,216 |
| 768 | **576** (chat cross-check: 576 `<\|image_pad\|>` of 591 ids) | 4096 | 16,384 |

Real views (default / `max_pixels=768²`). Text tokens are the receipt plus clock that come with the image.

| Task | View | px | img tok (default) | img tok (cap 768²) | text tok |
|---|---|---|---:|---:|---:|
| match-market-flat | board/reference overview | 768² | 576 | 576 | 221–241 |
| | tray page 0 (6 cards) | 816×576 | 468 | 468 | 314 |
| | one piece | 256² | 64 | 64 | 219 |
| | board cells 2×2 zoom 2 | 1024² | 1,024 | 576 | 243 |
| | reference `overview:false` | 1536² | 2,304 | 576 | 222 |
| completion-a01 | board overview | 576² | 324 | 324 | 255 |
| | tray page 0 (40 pcs) | 1456×1344 | **1,932** | 552 | 752 |
| | one piece | 192² | 64 (upscaled) | 64 | 219 |
| assembly-t06 | board overview | 384² | 144 | 144 | 239 |
| | tray page 0 (16 pcs) | 704×768 | 528 | 528 | 464 |
| | reference `overview:false` | error: exceeds 8 MiB | — | — | — |
| assembly-n02 | reference `overview:false` | 1818² | 3,249 | 576 | 222 |
| assembly-l099 | tray page 0 (64 pcs) | 1408×1536 | **2,112** | 550 | 1,188 |
| assembly-t01 | board `overview:false` | 3072² | **9,216** | 576 | 245 |
| | `status` (1,024 pcs, text only) | — | — | — | **7,342** |
| vase-02 / real-pail-14 | board/reference default | 768² | 576 | 576 | 163 |
| | tray (all) | 1280×1408 | 1,760 | 550 | 604–629 |
| | comparison board+ref | 1536×800 | 1,200 | 561 | 180 |
| shadow-01 | comparison board+ref | 3072×800 | 2,400 | 564 | 179 |

So "≤768 px → 576 tokens per view" is true only for 2D whole-board/reference overviews and 3D single board/reference renders. 2D views are bounded only by 4096 px/side, 16.7 MP and 8 MiB (`session.py:21-23,326-330`). 3D views go to 1536×800 / 3072×800 for comparisons and 1280×1408 for trays (`session3d.py:548,559,570-594`). Nothing caps them at 768.

### 3.2 Text overheads (same logs)

- **First prompt** (system + instruction + tool schemas, thinking-off gen prompt): 2,009–2,030 tokens (2D) and 3,297–3,343 (3D). Tool schemas alone are **1,688 (2D) / 2,746 (3D)**; the instruction is 286–562.
- **Clock receipt.** Every MCP result ends with `{"episode":{…,"clock":{current_time_utc, deadline_utc, deadline_epoch, elapsed_sec, remaining_sec}}}` (`episode.py:196-201`). That averages **143.5 tokens per call**: 3,443 of 4,965 env-text tokens in a 24-call episode, or 69% (`meas/receipt_tokens.log`).
- **NativeAgent "Run clock".** Its extra per-request message adds **128** more tokens per turn.
- **Assistant tool calls** (thinking off, minimal one-line preface): about 30–45 tokens for `view`/`status`/`submit`. `edit_board` costs about **22 tokens per placement** (assembly-l099, 32 placements: 710–712 tokens of JSON).

### 3.3 Old images: kept, dropped, or compacted?

- **TRL 1.17 (the training path): kept, all of them.** `tool_images[idx]` only grows (`grpo_trainer.py:2097-2103`). Each turn, every image so far is re-processed and sent to vLLM (`:2150-2166`), and the trainer forward gets all of them (`:2629-2634`). The only cutoff: when appending a tool result would push `len(seq)-len(prompt) > max_completion_length`, or `len(seq) ≥ max_model_len`, that result is deleted and the sample silently leaves the loop (`:2122-2148`). Nothing records a stop reason.
- **NativeAgent (the baseline/eval path): hysteresis**, not "keep 8". Trimming starts only when there are more than 20 images or more than 12 MiB (`providers.py:219`). It then removes the oldest already-sent images until there are ≤8 and ≤4 MiB, replacing each with `"Earlier image removed from history. Use view to inspect it again."` (`:226-241`). In my 24-turn scripted episodes it **never fires** for cap-24 (12–13 images) and fires only for heavy24 (23 images). OpenAI also gets server-side compaction at 100k tokens (`:276-277`), which drops everything before the last compaction item (`:291-294`).
- **Claude-style compaction blocks:** not used. The Anthropic adapter has no compaction (`providers.py:361-368`).
- **vLLM:** no dropping; it serves whatever prompt it gets. **prime-rl/verifiers:** no image dropping; compaction is text-summary only and its trigger is broken for images (sub-agent, `harness-prime.md` blocker 4).

### 3.4 Context limit and truncation

- **Model.** Qwen3.5-9B `max_position_embeddings=262,144`. Layers: 24 GatedDeltaNet + 8 full-attention (`layer_types`, `full_attention_interval=4`). Model length is not the binding limit.
- **What actually binds** is TRL's `max_completion_length`. Its default is 512 (`grpo_config.py:70,496`), it spans *all* turns, and it counts tool and image tokens. Next come vLLM's `max_model_len` (TRL's `vllm_max_model_length`) and trainer memory.
- **Measured final sequence lengths** (one training sample per episode; `meas/episode_tokens.log`, exact TRL concatenation, asserted equal to the replay):

| Scripted episode | turns | images | final len, default px | final len, cap 768² | Σ per-turn prefill, no prefix cache (default) | decode |
|---|---:|---:|---:|---:|---:|---:|
| frugal (easy) | 7–8 | 4–5 | 6.2k–10.9k | 5.7k–9.3k | 31k–56k | 0.26k–1.7k |
| median (≈ baselines easy median 8 calls / 6 views) | 8–9 | 5–6 | 7.2k–11.9k | 6.7k–10.3k | 42k–68k | 0.39k–1.8k |
| first 12 turns of cap24 (PLAN's n=12) | 12 | 7 | 7.3k–11.7k | — | **60k–93k** | 0.52k |
| first 12 turns of heavy24 | 12 | 12 | 14.5k–20.1k | — | **100k–119k** | 0.72–0.76k |
| cap24 (24 calls; edit/view loop) | 24 | 12–13 | 11.3k–18.3k | 11.3k–16.7k | 170k–272k | ~1.0k |
| heavy24 (23 mixed inspection views) | 24 | 23 | 26.5k–**45.3k** | 17.9k–21.5k | 349k–493k | ~1.4k |

- **Recommendation:** set `max_completion_length ≈ 32,768` (covers heavy24 at the 768² cap with margin), `vllm_max_model_length ≈ 40,960`, `mask_truncated_completions=True`, and log the overlong-rollback count.

### 3.5 Chat template with thinking off, and rollout-vs-trainer token identity (`meas/drift_test.py` → `drift_test.log`)

- **The template TRL ends up using.** The hub template is byte-identical to TRL's `qwen3_5_think.jinja`. TRL's own check `is_chat_template_prefix_preserving` returns **True** for it, so TRL **keeps the hub template** and does not swap in `qwen3_5_think_training.jinja` (`grpo_trainer.py:821-826`).
- **Generation prompt.** With `enable_thinking=False` it ends `<|im_start|>assistant\n<think>\n\n</think>\n\n`. In TRL that empty think block is part of the env suffix (mask 0) for every turn. That matches how the hub template re-renders past assistant turns *after the last real user message*.
- **Within TRL, no re-tokenization of sampled tokens.** prompt + completion ids + suffix (`grpo_trainer.py:2106-2120`). The suffix is the template diff on a dummy conversation, aligned at EOS (`:1964-2019`). So rollout ids equal trainer ids by construction.
- **Drift appears as soon as anything re-renders parsed messages** (vLLM chat server, LangChain, OpenHands, NativeAgent+OpenAI-compatible). Measured, comparing tokens to what the model emitted:

| Model-emitted | Re-rendered by hub template | Equal? |
|---|---|---|
| `<parameter=grid>\ntrue` | `True` (Jinja `\|string` of a Python bool) | **no** |
| `[0,0,2,2]` | `[0, 0, 2, 2]` (`tojson` spacing) | **no** |
| `[{"id":"P001","row":0,…}]` | `[{"id": "P001", "row": 0, …}]` | **no** |
| `undo` `true` | `True` | **no** |
| `{target: board}`, `page 0`, `zoom 2.0`, `submit {}`, text+call | identical | yes |

- **Measured on a 2-turn episode:** TRL concatenation (3,006 ids) vs. full re-render (3,009 ids) first diverge at id 2,191.
- **Run clock effect.** With NativeAgent-style "Run clock" user messages between turns, the template's `last_query_index` moves to the clock message. Every earlier assistant turn is then rendered **without** `<think>\n\n</think>\n\n` (1 of 2 kept), so divergence starts at the *first* assistant turn (id 1,712).
- **Content-list joining.** vLLM's chat server also joins text-only tool content lists with `"\n"` (`vllm/renderers/chat_utils/chat_message.py:661-688` @ `b8c04dd`). The hub template concatenates list items with no separator. That is another train/eval difference if eval goes through `/v1/chat/completions`.
- **Tool-call parser.** Training uses TRL's `qwen3_5_template` regex parser (`chat_template_utils.py:369-397`); vLLM eval would use `--tool-call-parser qwen3_coder` (`vllm/tool_parsers/__init__.py:206`). These are different parsers, so they may disagree about whether a malformed call is a call, which ends the episode differently.

### 3.6 Loss masking (TRL agent path)

- **Tool and env tokens get mask 0.** That covers the tool-response wrapper, the image pads, `<|im_start|>assistant\n<think>\n\n</think>\n\n` and the receipts: `tool_mask += [0]*tool_length + [1]*post_tool_length` (`grpo_trainer.py:2226-2234`). Logprobs get `0.0` placeholders at those positions (`:2235-2236`).
- **Final loss mask** = `completion_mask * tool_mask` (`:2613`, `:3148`). The first prompt is outside the completion.
- **Correct as implemented.** The sampled `<|im_end|>` is trained (mask 1).
- **Caveat 1, overlong episodes.** With `mask_truncated_completions=False` (default, `grpo_config.py:268,838`), an episode cut by `max_completion_length` is still trained.
- **Caveat 2, post-submit turns.** Turns generated after `submit` are trained. TRL doesn't stop at submit, and Session answers later calls with an error (`session.py:211-212`).

### 3.7 Logprob alignment, vLLM vs trainer (risks to measure in C0)

- **Sampling logprobs.** Colocate vLLM is built with `logprobs_mode="processed_logprobs"` (after temperature), `max_num_batched_tokens=4096`, and **no `mm_processor_kwargs`** (`vllm_generation.py:356-374`). The default importance-sampling correction is on (`vllm_importance_sampling_mode="sequence_mask"`, clip 3.0; `grpo_config.py:322-347`).
- **Pixel budget must match on both sides.** If the trainer processor is given `max_pixels=768²` but vLLM isn't, their placeholder counts differ. Server mode explicitly fails on placeholder-run mismatch (`vllm_generation.py:541-558`); colocate passes `prompt_token_ids`+`multi_modal_data` straight to vLLM. **Cap pixels in the env/MCP response, not in processor kwargs**, so both sides see identical PIL images under default processor settings. The prime sub-agent reached the same conclusion for prime-rl.
- **Kernel mismatch.** HF uses hub kernels for GatedDeltaNet (`fla` `chunk_gated_delta_rule`, `causal_conv1d`) with pure-torch fallback (`transformers/models/qwen3_5/modeling_qwen3_5.py:235-287`). vLLM uses its own Triton kernels. The vision tower also differs (bf16 SDPA vs vLLM). Expect a non-trivial train/rollout logprob gap. C0 must log TRL's IS-ratio / mismatch metrics, not assume ≈0.
- **MRoPE across many tool images.** Positions are rebuilt in the trainer from `mm_token_type_ids` + `image_grid_thw` (`grpo_trainer.py:2704-2720`). Correct only if the image list order equals the token order, which it does (images appended in call order).
- **Prefix caching on the hybrid model.** vLLM HEAD supports it only in `mamba_cache_mode="align"` (state cached at block boundaries; `vllm/config/cache.py:304-311`, `config/vllm.py:3543-3548` @ `b8c04dd`). Without it, per-turn prefill equals the Σ column of §3.4 (60k–490k tokens per episode) rather than ≈ the final length (6k–45k). Measure in C0.

### 3.8 Per-episode totals vs PLAN-v3 (~42k prefill + ~3k decode)

| Input | PLAN-v3 | Measured |
|---|---|---|
| Image tokens per view | 576 | 576 for overviews only. Mixed real views: 64–2,112 at default (9,216 native t01), ≤576 with a 768² cap |
| Images in context | ~4 avg, keep-8 | TRL: all (5–23). NativeAgent: up to 20 before trim |
| Text per turn | 1,200 | Base 2.0k / 3.3k, plus ~165–370 per tool result and ~30–800 per assistant turn; reaches ~5–9k text by turn 12–24 |
| Prefill per episode (n=12) | 42,048 | **60k–119k** without prefix cache; ≈7.3k–20k with working prefix cache |
| Decode per episode | 3,000 | 0.5–0.8k at n=12 with a minimal preface. Model-dependent; PLAN's 250 tokens/turn is a plausible upper bound for prose + calls |
| Training-sample length | (not stated) | 7k–20k at n=12; up to 45k at cap 24 with default pixels |

**Verdict.** The 42k figure is within about 1.5–3× of the no-prefix-cache measurement at n=12. It does not hold for the 24-iteration cap PLAN actually configures (170k–490k). The wall-clock band in PLAN (40–85 s per episode) can't be trusted until C0 measures prefix-cache behaviour and the train-side forward on 10k–45k-token multimodal sequences.

---

## 4. Misconfigurations and bugs

**A. PLAN-v3 claims that don't match the code**

1. **"Keep images in context: 8 (`_IMAGE_HISTORY_KEEP_IMAGES`)".** That constant is only the *post-trim* target. The trigger is >20 images or >12 MiB (`providers.py:13-17,219-226`). And the training loop (TRL) never drops images.
2. **"Force views ≤768px → 576 img tokens/view … `render3d.py` default 768".** Only overviews are capped (`session.py:24,504-517`). Trays, sheets, zoomed crops and `overview:false` go to 4096 px (`session.py:21-23,326-330`). 3D comparisons and trays exceed 768 (`session3d.py:559,570-594`). The processor default is 16.7 MP, not 768² (`preprocessor_config.json`).
3. **"Prefill/turn = 4×576 + 1200".** See §3.8: text is about 2–4× larger, and images aren't capped at 4.
4. **The GRPOConfig sketch** sets `max_tool_calling_iterations=24` and `chat_template_kwargs` but not `max_completion_length` (default 512, §1.5) or `vllm_max_model_length`.
5. **"Arm switches live only in the Env … one trainer loop."** With TRL HarborEnv the Env can't grade our tasks (§1.2). Also, TRL builds tool schemas from Python docstrings (`grpo_trainer.py:738-749`; `transformers/utils/chat_template_utils.py:256`), so the 1,688-token MCP schema (enums, `minItems`, nested `views`) cannot be reproduced verbatim. Train and eval schema text will differ unless eval uses the same Env.
6. **"Eval: same Env … and/or `harbor run` with checkpoint policy."** `harbor run` uses NativeAgent, which can't talk to vLLM (no provider) and re-renders history (§3.5). Only the first option is valid.
7. **Harbor pin.** The repo pins `harbor[modal]==0.23.0` (`pyproject.toml:20`), as PLAN says. But TRL's extra floats (`harbor>=0.13.0`, trl `pyproject.toml:58`), and verifiers pins `==0.24.0`. PLAN's "Prime rejects multi-steps tasks" is true but beside the point: our tasks are single-step. Prime's real blockers are Modal removal and the verifier image.
8. **LoRA targets.** The names are right: 8× `self_attn.{q,k,v,o}_proj` plus 24× `linear_attn.{in_proj_qkv,in_proj_z,out_proj}` all match (`meas/lora_targets.log`). But `in_proj_a/b`, all MLPs and **the whole vision tower (`model.visual.*`: 27 blocks of `attn.qkv/proj`, `mlp.linear_fc1/2`, plus the merger) are untouched**. So every PLAN arm trains with a frozen vision encoder. H3/E6 ("vision frozen vs trainable") needs explicit `visual` targets for the trainable arm. Otherwise E6 compares two frozen towers.
9. **"vLLM ↔ TRL: merge LoRA → full-weight sync"** is already what TRL does for PEFT (`vllm_generation.py:446-480`). There is no `vllm_enable_lora` path in TRL 1.17, so this is not a decision to make.

**B. Bugs and confounds that would bias T vs X+P**

1. **Wall-clock text in every observation.** Episode receipts (`episode.py:196-201`) and NativeAgent's Run clock (`providers.py:105`) feed `current_time_utc`, `deadline_epoch` and `remaining_sec` to the policy. Under GRPO, X/X+P arms with code execution, or slower sandboxes, see systematically less "time left" for the same turn. So the observation stream differs by arm for reasons other than the tool set, and differs across group members of the same prompt. The instruction also promises "60 minutes" (`instruction.md:last line`), while training actually cuts at 24 iterations. **Fix:** for training and for checkpoint eval, freeze the clock (fixed budget text, or a turn counter) in a training profile of `Episode`. Record wall-clock out-of-band.
2. **Unequal pixel budgets across views.** With no server-side cap, an arm that learns to request `overview:false`/zoom/tray views gets 4–16× more image tokens per call. X+P additionally gets pixels into code at native resolution. Decide deliberately: cap every image returned to the model at ≤768² (or ≤1024²) in the env for all arms, and log pixel totals per arm as a reported covariate.
3. **Re-tokenization drift between train and eval** (§3.5). A checkpoint trained on token concatenation and evaluated through NativeAgent or a chat server sees a different history (`True` vs `true`, re-spaced JSON, lost `<think>` blocks). The edit-heavy X arms emit more JSON lists and objects, so the drift hits arms unequally.
4. **TRL HarborEnv false negatives** (§1.2): reward would be 0 regardless of the answer, plus answer-key upload into the agent container (`_env.py:163-183`, `tests/test.sh:3`).
5. **Episodes don't stop at submit in TRL** (`grpo_trainer.py:2035,2269-2273`): post-submit turns are trained. NativeAgent stops at `session.finished` (`loop.py:152-153`). That changes the trained token distribution and eats the 24-turn budget unequally across arms.
6. **Silent overlong rollback** (`grpo_trainer.py:2122-2148`). Heavy-viewing episodes (more likely in pixel-hungry arms) end without a stop reason and are still trained unless `mask_truncated_completions=True`.
7. **Parallel tool calls are inconsistent:** OpenAI/Anthropic disabled, Google allowed (`providers.py:275,368` vs `471-478`), TRL allowed. Pin a single policy for Qwen (e.g. execute all, but count calls for the budget).
8. **2D fixed-piece contract bug** from the prior audit (`session.py` `_edit_board` has no fixed check; the grader zeroes moved fixed pieces). This is a reward trap for completion tasks in RL: the policy gets no in-episode feedback, then reward 0. It must be fixed before completion-* is in the curriculum (C0 notes it but includes `completion-a01`).

---

## 5. Concrete changes

### 5.1 PLAN-v3

**1. Replace the token table (§D) with the measured numbers in §3.4/§3.8.** Budget per episode:
- prefill 60k–120k at n=12 without prefix cache, 170k–490k at the 24 cap;
- 7k–45k training-sample length;
- decode TBD by C0 (0.5–3k).

**2. Add these GRPOConfig fields:**
- `max_completion_length=32768`
- `vllm_max_model_length=40960`
- `mask_truncated_completions=True`
- `chat_template_kwargs={"enable_thinking": False}`
- `num_generations_eval`
- `vllm_importance_sampling_correction=True` (log the ratios)
- `log_completions=True`
- `gradient_checkpointing=True`
- `per_device_train_batch_size=1` (sequences are 10k–45k tokens with up to 23 images)

**3. Image policy.**
- **Server-side cap** in a training profile of the MCP session: every returned PNG resized to ≤768² (or ≤1024², if C0 shows that 768 hurts legibility on trays and sheets).
- **Identical for all arms**, applied before the PNG reaches the model *and* the X+P interpreter. Alternatively, document that X+P gets native pixels as part of the P manipulation.
- **Keep-all in context** (TRL). If keep-k is wanted, it must be implemented as per-turn samples, not as history surgery inside one sequence.
- **Delete "keep 8".**

**4. Eval protocol.**
- All checkpoint evals (E4/E5/E8 ID metrics) use the same TRL generation loop and Env, with `trainer.evaluate` or a generation-only script importing the same `_tool_call_loop` subclass.
- `harbor run` + NativeAgent stays only for frontier baselines (E0 H2), labelled as a different harness.
- E0 for Qwen must use the TRL loop too, or it is not comparable to E2/E3.

**5. LoRA.** State explicitly that the vision tower is frozen in E2/E3. For E6's trainable arm, add `model.visual.blocks.*.attn.{qkv,proj}`, `mlp.linear_fc{1,2}`, `merger.*`, or train the vision tower fully.

**6. Harness section (§C).** Replace "TRL GRPO + Harbor env" with "TRL GRPO + custom PuzzleBenchEnv over the real Episode/MCP server; TRL's HarborEnv is not used (cannot grade separate-verifier tasks)". Pin `trl==1.17.0`, `transformers==5.22.x`, and a vLLM build known to run Qwen3.5 with `mamba_cache_mode=align`.

**7. Episode termination.** Subclass `GRPOTrainer._tool_call_loop` to drop an index from `idxs_with_tool` once its env reports `done`, and to record a stop reason (`submitted` / `no_tool_call` / `iteration_cap` / `overlong`). Report the stop-reason mix per arm.

**8. Clock.** For training and checkpoint eval, freeze or remove `clock` from receipts. Rewrite the instruction's "You have 60 minutes" into the actual budget ("You have N tool turns"), identically for every arm.

### 5.2 C0 setup (`/workspace/jigsaw-bench-c0-calibration` @ `3495ae79d`, branch `agent/c0-calibration`; read, not edited)

C0 as committed (`6c194b865`, `3495ae79d`, 2026-11-01 19:10–19:11 EST) has three parts:
- a vLLM **OpenAI chat-completions server** (`scripts/c0/modal_run.py:129-146`);
- a custom chat loop (`jigsawbench/rl/agent_loop.py`, identical to `scripts/c0/agent_loop.py`);
- the in-process `PuzzleToolEnv` (`jigsawbench/rl/env.py`).

So C0 currently measures a **third** harness: neither TRL's token loop (training) nor NativeAgent (baselines). Changes:

1. **Loop shape: re-render vs token concat.** `agent_loop.py:168-182,210-214` keeps OpenAI messages, re-serializes arguments with `json.dumps` (default separators), and lets vLLM re-render every turn. That is exactly the drift path in §3.5 (`True`/spacing), and per-turn prefill then depends on vLLM prefix-cache hits on a re-rendered prefix. **Either** run C0 through the TRL `GRPOTrainer` generation loop (generation-only, `num_generations=8`, the real config), **or** state that C0 timings come from a chat-server loop and re-measure in E1/E2 step 0.
2. **Sampling.** `temperature=0.0` (`agent_loop.py:84`), while GRPO samples at T≈1 with G=8. Greedy decode lengths, tool-call counts and failure rates don't transfer to training. Use the training sampling params.
3. **The "template parity probe" doesn't measure parity** (`agent_loop.py:149-163`). Verified on CPU with the hub tokenizer (§6 cmd 9):
   - It passes `chat_template_kwargs={'enable_thinking': False}` to HF `apply_chat_template`, which treats it as an unused template variable. The probe therefore renders with thinking **on** (prompt ends `<think>\n`, not `<think>\n\n</think>\n\n`).
   - It uses the tokenizer, not the processor, so each image is **one** `<|image_pad|>` instead of 64–9,216.
   - The server's own ids (`return_token_ids`, `:129-132`) are requested but never read (`completion_ids` stays `None`).
   - Fix: read `prompt_token_ids`/`token_ids` from the vLLM response, and compare them against the processor rendering with `enable_thinking=False` passed directly.
4. **Token estimator.** `harness_gate.py:42-44` and `agent_loop.py:20-21` use `ceil(h/32)*ceil(w/32)`. That's wrong below 256² (160² → 25, actual 64) and ignores `max_pixels`. Use the real processor (`image_grid_thw.prod()/4`), as in `meas/count_tokens.py:29-33`.
5. **View coverage.** `gate_images` (`harness_gate.py:99-122`, via `env.save_view_pngs`, `rl/env.py:163-175`) samples only `{target: board}`. Add tray page 0, pieces sheet, zoomed crop, `overview:false` and comparison, which cost 1–16× the board's tokens (§3.1).
6. **Wrapper ≠ eval path.** `PuzzleToolEnv` calls `Session` directly (`rl/env.py:93,140`). That means no Episode receipts, no `_view_summary` (raw sheet `image_box` fields stay), no budget enforcement and no journal. Use `Episode` (or `serve_local`+`PuzzleClient`, as the twin path at `harness_gate.py:47-75` already does) as the training/eval env, so text matches MCP byte for byte.
7. **Prompts differ from every other harness.** The C0 system prompt (`agent_loop.py:90-94`) lists the four tools by name and says "Thinking mode is off", unlike NativeAgent's `INSTRUCTIONS` (`harness/loop.py:18-21`). Use one arm-neutral system string everywhere; tool names come only from the schema.
8. **Context ceiling.** `--max-model-len 32768` (`modal_run.py:135`) is below heavy viewing at default pixels (45k measured). `agent_loop.py:128-141` doesn't catch the resulting 400, so one long episode aborts all of C0. Cap pixels server-side and/or catch it as `stop_reason=context_length`.
9. **Pins.** The image installs unpinned `vllm` from the nightly index, plus `transformers>=4.57.0` and `torch` (`modal_run.py:31-47`); versions are only recorded after the fact (`:103-118`). AGENTS.md requires a committed, reproducible command. Pin an exact vLLM nightly wheel and transformers/TRL versions.
10. **LoRA smoke tests the wrong thing.** `_lora_merge_smoke` (`modal_run.py:261-322`) does a CPU merge on `AutoModelForCausalLM` (text-only) and runs a 4-token forward. PLAN's C0 item is "LoRA→vLLM weight sync with DeltaNet targets". The actual risk is vLLM loading HF `in_proj_qkv`/`in_proj_z` into its packed `in_proj_qkvz` (`vllm/model_executor/models/qwen3_5.py:305-316,479-482`). Test TRL `sync_weights()` into a live vLLM and compare logprobs before and after.
11. **`tasks.json`.** Add `max_completion_length`, `vllm_max_model_length`, `mask_truncated_completions`, pixel cap/image policy, sampling params and exact versions. `"tool_call_parser": "qwen3_coder"` only applies to the chat server; TRL uses its own parser (§3.5).
12. **`token_log.py`.**
    - `count_image_parts` (`:40-54`) counts parts, not tokens.
    - `old_images_still_in_context` (`:125`) is True after any second view. Log the retained-image count.
    - Add stop reason, overlong count, post-submit turns, and the rollout-vs-trainer logprob gap.
13. **Clock gate.** Assert that observations contain no wall-clock fields under the training profile (§4 B1), or record the clock as a known confound.
14. **Measure in C0**, beyond PLAN's list:
    - prefix-cache behaviour (vLLM auto-sets `mamba_cache_mode="align"` when prefix caching is on, `vllm/model_executor/models/config.py:829-845`);
    - per-turn computed prefill tokens;
    - trainer forward time and peak memory at 10k / 20k / 40k-token sequences with 5 / 13 / 23 images;
    - image-processor CPU time (TRL re-processes all episode images every turn, `grpo_trainer.py:2161-2166`);
    - overlong-rollback rate.
15. **`completion-a01`** is fine for timing (the oracle never moves fixed pieces). Keep completion-* out of RL training until the fixed-piece bug (§4 B8) is fixed.

---

## 6. Provenance

- **Model / CLI:** Claude Opus 5.5 (`claude-opus-5-5`); `claude --version` → `2.1.312 (Claude Code)`.
- **Date:** 2026-11-01, written about 19:00–19:40 EST (America/New_York).
- **Repo:** `/workspace/jigsaw-bench-harness-audit-wt` @ `f2db63d53af955d46c3a9e67983b3130bce7ee42`. C0 worktree: `/workspace/jigsaw-bench-c0-calibration`, branch `agent/c0-calibration`. First read at `f2db63d53` + untracked files (18:45), re-read at `3495ae79d` (19:11) after the worker committed; §5.2 cites `3495ae79d`. Read only.
- **Pre-existing file:** `meas/token_counts_mine.json` (timestamp 18:48) predates this run. It looks like output from an earlier session. It agrees (576 at 768²) but isn't used.

**External code read** (clones under `meas/src/`, never executed):

| Code | Version |
|---|---|
| trl | `a03b8fe` (v1.17.0+12); `grpo_trainer.py` byte-identical to the installed 1.17.0 |
| vllm | sparse `b8c04dd` (2026-11-01); sub-agent also read v0.32.0 `5df63a7` |
| verifiers | `eaab317` |
| renderers | `4de618e` |
| prime-rl | `/workspace/prime-rl` `a566e5d` |
| harbor | 0.23.0 wheel in `/workspace/jigsaw-bench/.venv`; 0.24.0 `b53b813` |
| langchain | `7dc5cdd` |
| langchain-mcp-adapters | `52a4535` |
| langgraph | `/workspace/langgraph` `e5c961d` |
| mini-swe-agent | `04d809c` |
| OpenHands software-agent-sdk | `9884945` |
| SkyRL | `4060675` |
| others | in `meas/harness-rlframeworks.md` |

**Commands run** (cwd `/workspace/puzzler-state/harness-audit` unless noted):

1. `venv/bin/python -I -c "snapshot_download('Qwen/Qwen3.5-9B', allow_patterns=['*.json','*.jinja','*.txt','README.md'])"` → `meas/hf/Qwen3.5-9B` (no safetensors).
2. `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/workspace/jigsaw-bench-harness-audit-wt /workspace/jigsaw-bench/.venv/bin/python meas/render_views.py` → `meas/views/`, `render_views.log`.
3. `venv/bin/python -I meas/count_tokens.py` → `count_tokens.log`, `tokens.json`.
4. `venv/bin/pip install trl==1.17.0`; `venv/bin/python -I meas/drift_test.py` → `drift_test.log`, `drift_test.json`.
5. `… /workspace/jigsaw-bench/.venv/bin/python meas/render_episodes.py` → `meas/episodes/`, `render_episodes.log`.
6. `venv/bin/python -I meas/episode_tokens.py` → `episode_tokens.log`, `episode_tokens.json` (asserts replay == exact TRL concatenation for every episode).
7. `venv/bin/python -I meas/receipt_tokens.py` → `receipt_tokens.log`.
8. `venv/bin/python -I meas/lora_targets.py` (meta-device model, no weights) → `lora_targets.log`.
9. `git clone --depth 50 https://github.com/huggingface/trl.git meas/src/trl`; sparse `git clone --depth 1 --filter=blob:none --sparse https://github.com/vllm-project/vllm.git meas/src/vllm`.
10. Read-only `grep`/`sed` over the repo, C0 worktree, Harbor 0.23 site-packages, and clones (citations inline).
11. Three read-only sub-agents (`general-purpose`) wrote `meas/harness-prime.md`, `meas/harness-agentloops.md` and `meas/harness-rlframeworks.md`.
12. C0 parity-probe check (inline `venv/bin/python -I -`): `tok.apply_chat_template(msgs, add_generation_prompt=True, chat_template_kwargs={'enable_thinking': False})` ends `<think>\n`; with `enable_thinking=False` it ends `<think>\n\n</think>\n\n`; the tokenizer-only image is 1 `<|image_pad|>`.
13. Read C0 @ `3495ae79d` via `git -C /workspace/jigsaw-bench-c0-calibration log/show` and `cat` (no writes).
