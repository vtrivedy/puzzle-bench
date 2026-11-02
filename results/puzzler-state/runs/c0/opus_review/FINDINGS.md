# Training-setup review: PuzzleBench RL on Qwen3.5 (2B debug / 9B)

Reviewer: `claude/claude-opus-5-5` · 2026-11-01 · worktree `/workspace/jigsaw-bench-c0-calibration` @ `3818128a1` + **uncommitted** working tree (tasks.json, agent_loop.py, env.py, grader*.py, modal_run.py, harness_gate.py are all modified).
Sources read: `PLAN-v3.md`, `runs/c0/GO_NO_GO.md`, `runs/c0/NOTES.md`, `runs/c0/C0_REPORT.json`, `scripts/c0/{tasks.json,modal_run.py,harness_gate.py}`, `jigsawbench/rl/*.py`, `jigsawbench/mcp/{session,episode,server}.py`, `jigsawbench/benchmark/grader{,3d}.py`, the cached Qwen3.5-9B `chat_template.jinja` and `config.json`.
Probe I wrote: `runs/c0/opus_review/probes/template_probe.py`. It renders the real Qwen3.5 template with jinja2 3.1.6.

## Executive summary

**Not train-ready.** There is no training code to review. Nothing in the repo calls `GRPOTrainer`, `GRPOConfig`, `environment_factory` or a PEFT config for training, and TRL is not installed. So scope items 3–11 exist only as intent in `tasks.json` and PLAN-v3. What does exist (the C0 eval loop, the env wrapper and the configs) has defects that would waste a training run or make its numbers invalid:

1. **The C0 thinking-ON rerun result (mean 0.3438) is contaminated.** Each episode reloads the previous run's `board.json`/`answer.json` from the persistent Modal volume (C2).
2. **The stated TRL lengths (131072) cannot fit on 1×H100.** Full-sequence logits alone are about 65 GB in bf16, and vLLM colocate reserves 85% of the GPU (C3).
3. **Rollout context does not match the training context.** The loop drops `reasoning_content` from history, while the Qwen3.5 template keeps reasoning inside a tool chain. Card sampling (presence_penalty 1.5, top_k 20) makes rollouts off-policy against TRL's logprob recompute. Prefix preservation is untested (H2–H4).
4. **The thinking decision contradicts itself.** PLAN-v3 says train with thinking OFF; tasks.json `trl.chat_template_kwargs` says ON (H1).
5. **The reward wiring has gaps.** RL scores an unsubmitted episode 0, but Harbor grades its checkpoint board. 3D tasks crash or always score 0. The fixed 5-task curriculum invites memorization (H5–H7).

**Binary reward into the advantage (scope 2):** no current path feeds the binary reward into an advantage, because no advantage is computed anywhere. The only RL reward is `rl_reward_from_grade` (`env.py:62-78`), reached through `PuzzleToolEnv.grade` (`env.py:328`). Two things would feed binary: TRL's stock `HarborEnv`, or any code that reads Harbor's `reward.json["reward"]` (`grader.py` `main`, which is `exact`). Both stay a live risk until the trainer exists and asserts which key it uses.

## Findings table

| ID | Sev | Claim (short) | Primary evidence |
| --- | --- | --- | --- |
| C1 | CRITICAL | No GRPO/TRL/PEFT training code or dependency exists; scope 3–11 untestable | `rg GRPOTrainer\|GRPOConfig` → none; `pyproject.toml:11`; `runs/c0/grpo_smoke/` empty |
| C2 | CRITICAL | Episodes resume stale board/answer from the persistent Modal volume; rerun numbers invalid | `session.py:126-131`; `modal_run.py:249-252`; `C0_REPORT.json` ep5 |
| C3 | CRITICAL | `max_completion_length`/`max_model_len` = 131072 cannot fit a 9B training forward on 1×H100 | `tasks.json` `trl`; vocab 248320 (`config.json`); `modal_run.py:183` |
| H1 | HIGH | Thinking ON vs OFF for training is contradictory across plan, config and go/no-go | PLAN-v3 §B/§D/§E vs `tasks.json` `trl.chat_template_kwargs` vs GO_NO_GO #3 |
| H2 | HIGH | Rollout loop drops reasoning from history; the Qwen3.5 template keeps it within a tool chain | `agent_loop.py:328`; template `loop.index0 > ns.last_query_index`; probe B vs C |
| H3 | HIGH | Chat-template parity / prefix preservation unverified; JSON-string tool args crash the HF template | `agent_loop.py:336`, `:300`; probe A `TypeError` |
| H4 | HIGH | Card sampling (presence 1.5, top_k 20, top_p 0.95) makes rollouts off-policy vs the trainer's logprobs | `agent_loop.py:117-126`; `tasks.json` `sampling` |
| H5 | HIGH | Unsubmitted episodes: RL reward 0, but Harbor grades the checkpoint board | `env.py:187`, `:317-327` vs `episode.py:214-217`, `session.py:286-290` |
| H6 | HIGH | 3D tasks (vase-02 is in the curriculum) crash in the 2D grader or get reward 0 even when exact | `env.py:56-59`, `:72`; `grader3d.py:425-429` |
| H7 | HIGH | Fixed-instance curriculum: 5–8 tasks × ~100 visits each, so the policy can memorize answer grids | `tasks.json` `unique_tasks`; PLAN-v3 §D (G=8, P=4, 200 steps) |
| H8 | HIGH | LoRA targeting / vision-freeze only smoke-tested on a text-only load; "exclude" is not a PEFT field | `modal_run.py:371`, `:384-390`; NOTES `n_modules_seen: 511` |
| H9 | HIGH | vLLM weight sync after merge never exercised (GDN packed `in_proj_qkvz` name mapping) | `modal_run.py:426` "vLLM reload deferred" |
| H10 | HIGH | C0 measured the thin OpenAI loop, not the TRL tool loop; budget semantics differ | `agent_loop.py:2-7`; GO_NO_GO #9 |
| M1 | MEDIUM | Discrete partial reward + group-std scaling + zero-variance groups (assembly-t06 0/0/0) | `C0_REPORT.json`; PLAN-v3 §D GRPO row |
| M2 | MEDIUM | `oriented_accuracy` pays any valid submit, never penalizes decoys/extras; random floor not measured | `grader.py` `correct()`; `env.py:373-389` |
| M3 | MEDIUM | `mask_truncated_completions` semantics vs our 0-reward truncations unspecified | `tasks.json` `trl`; `agent_loop.py:375-380` |
| M4 | MEDIUM | Config drift: working tree 128/131072 vs GO_NO_GO/pin 64/65536; gate uses lower bounds only | `tasks.json` diff; `harness_gate.py:208-226` |
| M5 | MEDIUM | Image tokens in the training forward: processor kwargs unpinned; `tool_mask` over expanded `<\|image_pad\|>` unverified | `modal_run.py:177-190`; `image_cap.py:15-19` |
| M6 | MEDIUM | `beta=0`, no KL/length monitoring planned, with thinking ON | PLAN-v3 §D |
| M7 | MEDIUM | Reproducibility: unpinned vLLM nightly/torch/transformers; local `modal_vol` is stale; volume committed only at end | `modal_run.py:32-50`, `:354` |
| L1 | LOW | No seeds anywhere (vLLM request, trainer, task order) | `agent_loop.py:236-253`; `modal_run.py` |
| L2 | LOW | No training logging spec (group std, zero-std fraction, think length, truncation) | — |
| L3 | LOW | Suffix LoRA targets may hit MTP layers when loaded; merge must keep MTP if spec-decode is used | `config.json` `mtp_num_hidden_layers` |
| L4 | LOW | Footguns: `run_episode` defaults to thinking ON and 128/131072; `'turn' in dir()`; `summary['reward']` is the RL reward | `agent_loop.py:164-175`, `:441`, `:459` |

## Detail

### C1 · CRITICAL · There is no training stack to review
- **Claim.** The repo contains no use of `GRPOTrainer`, `GRPOConfig`, `environment_factory`, `num_generations`, `beta`, or a training `LoraConfig`. The only `LoraConfig` is the CPU merge smoke at `scripts/c0/modal_run.py:389`. `pyproject.toml:11` dependencies are numpy/Pillow/mcp/uvicorn/httpx. `uv run python -c 'import trl'` → `ModuleNotFoundError`. The Modal image (`modal_run.py:34-50`) installs peft/transformers/vllm but not trl. `runs/c0/grpo_smoke/` is empty.
- **Effect.** Every scope item that depends on the trainer is unverified: group settings, loss masking, `mask_truncated_completions`, KL, weight sync, recompute parity. `tasks.json["trl"]` is a dict the gate reads (`harness_gate.py:219-226`); no trainer consumes it.
- **Fix.** Write `scripts/e2/train_grpo.py` (committed) and a 2B, 2-step smoke on Modal **before** signing GO_NO_GO. Pin `trl==<x>` in the lock. Then re-run this review against real code.

### C2 · CRITICAL · Stale workspace state leaks across runs; rerun mean 0.3438 is not a valid measurement
- **Evidence.**
  - `jigsawbench/mcp/session.py:126-131`: `Session.__init__` loads `workspace/board.json` if it exists and resumes those placements.
  - `scripts/c0/modal_run.py:249-252` uses a fixed path `/out/c0/episodes/{i:02d}_{tid}/workspace` on a persistent `modal.Volume` (`:29`, `:105`), and never clears it.
  - `PuzzleToolEnv.open` (`env.py:175-192`) accepts an existing workspace as-is. `grade()` reads whatever `answer.json` is present.
  - Smoking gun: in the thinking-ON rerun, ep 05 `match-greenhouse-contour` has `stop_reason=truncated_completion` (no submit). Yet it scored `reward=0.1667` with `harbor_reward=0.0`. That is exactly the 1/6 that the previous thinking-off run's ep 05 submitted (`NOTES.md` "greenhouse (5): only P004 correct (1/6)"). `modal_vol/c0/episodes/05_*/workspace/` still holds that `answer.json` and `board.json`.
  - Other suspicious rerun episodes: ep 7 shells, 3 turns / 702 tokens / 0.333; ep 11 market, 3 turns / 950 tokens / 0.667. Both are consistent with starting from pre-placed boards. Six earlier C0 apps wrote to the same paths, so contamination compounds.
- **Effect.** GO_NO_GO's "Modal rerun evidence" (mean_reward 0.3438, per-episode limits and wall) is invalid. The same failure mode inside training would be catastrophic: G rollouts sharing a workspace leak state into one another, and the advantage becomes noise.
- **Fix.** In `PuzzleToolEnv.open`, refuse a non-empty workspace (or `rmtree` it). In `modal_run`, write under `/out/c0/<run_id>/…`. Add a unit test that opens an env on a pre-populated workspace and expects a failure. Re-run C0 and log a correction commit.

### C3 · CRITICAL · Sequence lengths at 131072 do not fit a training forward on 1×H100
- **Evidence.** The working-tree `tasks.json` sets `trl.max_completion_length=131072` and `trl.vllm_max_model_length=131072`, and the gate *requires* ≥131072 (`harness_gate.py:209`, `:224`). Qwen3.5-9B has `vocab_size=248320`. For one 131072-token sequence the LM-head logits alone are 131072 × 248320 × 2 B ≈ **65 GB in bf16** (≈130 GB if upcast to fp32 for log-softmax). Activations, 18 GB of weights, and the vLLM colocate reserve (`--gpu-memory-utilization 0.85`, `modal_run.py:183`, ≈68 GB) come on top. Even 65536 gives ≈32 GB of logits. In the multi-turn tool loop almost every token is "completion", so `logits_to_keep` saves little.
- **Effect.** The first long episode OOMs. Or, if someone shrinks lengths ad hoc, rollout and training budgets diverge from C0.
- **Fix.** Pick lengths from measured p99 episode length. C0-v2: peak prompt 17.4k, max completion 36k. Use chunked/fused logprob (Liger / TRL `use_liger_loss`, or chunked `selective_log_softmax` with `torch.no_grad` for old logprobs). Use vLLM server mode on a separate GPU, or colocate with `vllm_gpu_memory_utilization` ≈ 0.3. Run a VRAM probe at the chosen length before E2 (GO_NO_GO #12 is still UNVERIFIED).

### H1 · HIGH · The thinking-mode decision for training contradicts itself
- **Evidence.** PLAN-v3 §B ("Train with OFF"), §D shared protocol (`enable_thinking=False` train+eval), and §E ("Hard-require `enable_thinking=False` in train configs") all say OFF. `tasks.json` has `"enable_thinking": true` and `trl.chat_template_kwargs.enable_thinking: true`. GO_NO_GO #3 says "ON chosen for chance-to-succeed". The gate only checks that the value is a bool (`harness_gate.py:212`).
- **Effect.** This sets the budget (C3), sampling (H4), history handling (H2) and the H1 science comparison. Thinking ON also gives the policy an unbounded length lever under `beta=0` (M6).
- **Fix.** Vivek decides. Record the choice as a single key that the trainer reads, and assert in the gate that `trl.chat_template_kwargs.enable_thinking == enable_thinking == <decided>`. If ON, also fix H2/H3.

### H2 · HIGH · Rollout history drops the model's reasoning; the Qwen3.5 template keeps it inside a tool chain
- **Evidence.** vLLM runs with `--reasoning-parser qwen3` (`modal_run.py:186`), so thinking lands in `msg.reasoning_content`. `agent_loop.py:328` appends `{'role':'assistant','content': content_s}` only. In the Qwen3.5 template, every assistant message after the last real user query (the entire tool episode) renders `<think>\n{reasoning_content}\n</think>\n\n` (branch `loop.index0 > ns.last_query_index`). Probe B (reasoning dropped) renders an empty `<think>\n\n</think>`. Probe C (reasoning kept) renders the reasoning. The model therefore loses all prior reasoning every turn, which is off-template. All 16 rerun episodes report `reasoning_seen=True`, so this is live.
- **Effect.** (a) Eval measures a degraded mode, not the model's intended behavior. (b) Training mismatch: if TRL concatenates raw generated ids, the trainer conditions on reasoning the rollout never saw, so the logprobs are wrong and the importance ratio is off. If TRL re-renders from messages and drops reasoning, the next prompt is not a prefix of prompt+completion (H3).
- **Fix.** Pass `reasoning_content` back in the assistant message (vLLM accepts it). Ensure the trainer builds turn t+1 from **exact token ids** of prompt_t + completion_t + rendered tool response. Add a parity test that asserts this.

### H3 · HIGH · Template parity between rollout and recompute is untested, and the local path is broken
- **Evidence.**
  - `agent_loop.py:336` sends tool-call `arguments` as a JSON **string**. The Qwen3.5 template does `tool_call.arguments|items`. Probe A: `TypeError: Can only get item pairs from a mapping.` vLLM's chat preprocessing parses the string, which is why C0 ran. HF `apply_chat_template` does not, so the local fallback at `agent_loop.py:300` fails silently into `tokenize_error` for every turn after the first tool call. The "template parity" token logging (`modal_run.py:230`) therefore only ever recorded vLLM's own ids.
  - The template re-serializes args with `tojson` and `|trim`s content and reasoning. Any model output whose JSON spacing or whitespace differs (e.g. `edit_board.placements` lists) re-tokenizes differently from what was sampled. TRL's tool loop relies on prefix preservation to slice tool-response tokens and build `tool_mask`.
- **Effect.** A silently misaligned `tool_mask` trains on tool and image tokens, or masks model tokens. Logprob recompute sees different text than vLLM sampled.
- **Fix.** Store arguments as dicts. Write a committed test on 2–3 real C0 traces. Check that `tokenize(render(msgs[:t+1]))` begins with `prompt_ids_t + completion_ids_t` from vLLM `return_token_ids`. Check that the masked-in token count equals the sum of vLLM completion tokens. If it fails, use a training template (as TRL does for Qwen3) or token-level concatenation.

### H4 · HIGH · Rollout sampling differs from the distribution TRL scores
- **Evidence.** `QWEN35_SAMPLING[True]` = T 1.0, top_p 0.95, top_k 20, presence_penalty 1.5 (`agent_loop.py:117-126`), mirrored in `tasks.json.sampling`. TRL recomputes logprobs as softmax(logits/T). It does not model top-k/top-p truncation or presence penalty. vLLM returns raw logprobs by default.
- **Effect.** The PPO/GRPO ratio and the vLLM importance-sampling correction are biased. Presence penalty 1.5 is a large shift on repeated tokens, and tool calls repeat tokens such as piece ids. Expect clipped ratios and noisy updates.
- **Fix.** For training rollouts use T=1.0, top_p=1.0, top_k=-1, presence_penalty=0, repetition_penalty=1. Keep card sampling for eval only and log it as an eval-vs-train difference. If you keep truncation, enable TRL's vLLM IS correction and confirm vLLM returns *processed* logprobs.

### H5 · HIGH · Unsubmitted episodes are scored differently by RL and by Harbor
- **Evidence.** Harbor's MCP path uses `Episode`: `episode.py:214-217` calls `session.save_final_state()`, which writes the current board as `answer.json` (`session.py:286-290`); the verifier then grades it. `close()` (`episode.py:224-226`) does this even on `model_ended_without_submission`. `PuzzleToolEnv` uses a bare `Session` (`env.py:187`), never calls `save_final_state`, and returns reward 0 for a missing `answer.json` (`env.py:317-327`; `agent_loop.py:427-430`).
- **Effect.** A board that is fully correct at max_turns gets Harbor `exact=1` but RL 0. Partial boards get Harbor-side partial credit but RL 0. Train and eval reward the "forgot to submit" outcome differently, and RL will learn "always submit" faster than Harbor eval would reward it.
- **Fix.** Pick one policy and log it under Decisions: either both grade the checkpoint, or the Harbor eval also requires submit. Implement it in `PuzzleToolEnv.close()/grade()`.

### H6 · HIGH · 3D tasks break the RL reward
- **Evidence.** `env.harbor_grade` (`env.py:56-59`) always calls the 2D `grade_file`. For `kind: vase` (vase-02 is in PLAN-v3's curriculum) `_key` raises `TaskError("Unknown task kind")` before `grade_file`'s try block. `oracle_placements` also raises for non-grid answers (`env.py:49-50`). Even if 3D grading were dispatched correctly, `rl_reward_from_grade` requires `oriented_accuracy` (`env.py:72`). The 3D grader emits `face_accuracy`/`occupancy_iou` (`grader3d.py:428-429`), and link emits binary only (`grader3d.py:472-473`). Result: reward 0.0 even for an exact solve.
- **Fix.** Dispatch on schema (`create_session` already does at `server.py:24-28`). Define the partial metric per kind and a rule that exact ⇒ reward 1. Add a test that runs the oracle on a 3D task and expects RL reward 1.0.

### H7 · HIGH · The fixed curriculum makes reward gains look like learning when they may be memorization
- **Evidence.** `tasks.json.unique_tasks` has 5 fixed instances; PLAN-v3 §D has about 8. Each has one answer grid (`tests/key.json`). G=8, P=4, 200 steps gives 800 prompt draws, so each task is visited about 100–160 times with identical images. The "seed-regenerated cuts" in PLAN-v3 §D are not implemented.
- **Effect.** The ID reward curve can rise by memorizing six cell assignments per task. That poisons the "matched ID exact_success" axis of H1.
- **Fix.** Generate fresh instances per prompt for training. At minimum, keep per-family held-out instances and report the ID curve on unseen instances.

### H8 · HIGH · LoRA targets and vision freeze were not verified on the real VL model
- **Evidence.** The smoke loads `AutoModelForCausalLM` (`modal_run.py:371`). The architecture is `Qwen3_5ForConditionalGeneration`, so this is very likely the text-only stack: `n_modules_seen: 511` ≈ 32 layers × ~16 modules, with no visual blocks. "vision_modules_targeted: false" is therefore vacuous. `tasks.json.lora.exclude: ["model.visual"]` is not a PEFT field. Suffix targets like `out_proj`, `gate_proj`, `up_proj`, `down_proj` also match by leaf name in the vision tower or merger if those names exist there, and in MTP layers.
- **Fix.** Load the full VL class. Use an anchored regex, e.g. `r"model\.language_model\.layers\.\d+\.(self_attn\.(q|k|v|o)_proj|linear_attn\.(in_proj_qkv|in_proj_z|in_proj_a|in_proj_b|out_proj)|mlp\.(gate|up|down)_proj)"`. Assert zero trainable params under `visual`/`mtp`, and log the trainable-param count per module type. `in_proj_a/b` have tiny output dimension (num heads), so r≥that adds nothing; consider dropping them or giving them a lower rank.

### H9 · HIGH · The merged-weight sync to vLLM is unverified
- **Evidence.** The smoke stops at CPU merge + forward. Its note says "vLLM reload deferred to E1" (`modal_run.py:426`). vLLM's Qwen3.5 uses stacked/packed params (`in_proj_qkv` + `in_proj_z` → packed). The HF names after `merge_and_unload` keep `base_model.model.` and `.base_layer` and need the `model.language_model.` → vLLM prefix mapping. A name that silently does not match means rollouts keep coming from the base policy while the trainer updates.
- **Fix.** Committed test: perturb one GDN and one attention weight, sync, and check that vLLM prompt logprobs on a fixed multimodal prompt change and match HF logprobs (|Δ| < 1e-2 per token). Run it before and after a real optimizer step. Also log `max |logp_vllm − logp_trainer|` every step.

### H10 · HIGH · C0 does not measure the training harness
- **Evidence.** `agent_loop.py` is a thin OpenAI loop: a per-turn `max_tokens`, a model-only episode budget (`:420-423`), and turn counting. TRL instead counts `max_completion_length` over model **and** tool/image tokens and caps `max_tool_calling_iterations`. GO_NO_GO #9 is marked PARTIAL. There is no evidence that TRL's tool loop handles Qwen3.5 tool images (PLAN-v3 §B says the TRL VLM path "lags").
- **Fix.** The 2B GRPO smoke (C1) must log the same per-episode stats as C0, and the two must be compared on the same tasks.

### M1 · MEDIUM · Advantage scaling with a discrete, often-constant reward
- **Evidence.** On 6-piece matching, `oriented_accuracy` moves in steps of 1/6. Rerun rewards: assembly-t06 0/0/0 (zero-variance group), market 0.5/0.667/0.667/0.667. Thinking-off C0 even produced byte-identical grids on repeats (eps 8/13, 11/15).
- **Effect.** Groups with zero std are wasted compute. Groups with small std get noise amplified by per-group std scaling.
- **Fix.** Use `scale_rewards="batch"` or `"none"` (Dr.GRPO-style). Log `frac_reward_zero_std`. Drop or resample tasks whose groups stay constant.

### M2 · MEDIUM · The partial reward is easy to farm and its floor is unmeasured
- **Evidence.** In `grader.py`, `correct()` scores only truth ids, so extra or decoy pieces cost nothing in `oriented_accuracy`. Exact requires `set(current)==set(truth)`. Any valid submit beats no submit (0). The random full-assignment floor on matching is about 1/9 per piece. The gate's "random" (`env.py:373-389`) places a single piece, so the floor of the metric RL actually uses is never measured.
- **Fix.** Measure a random-assignment floor per task (committed). Consider an exact bonus or a false-positive penalty for correspondence tasks.

### M3 · MEDIUM · `mask_truncated_completions` semantics are unspecified
- **Evidence.** It is only a config flag (`tasks.json`; `modal_run.py:147` hardcodes `True` into the pin regardless). Truncated episodes here get reward 0 (no `answer.json`) and are dropped from the loss, but they still enter the group mean and std, which lifts siblings' advantages. Episodes that end at `max_tool_calling_iterations` are not "truncated" and stay in the loss with reward 0. With thinking ON, a single turn can run away (rerun ep 5: 36k tokens across 5 turns).
- **Fix.** Decide explicitly whether truncated rewards are excluded from group statistics. Log truncation rate and runaway-think rate per step.

### M4 · MEDIUM · Configs have drifted and the gate cannot catch it
- **Evidence.** Uncommitted `tasks.json` sets 128 turns and 131072 lengths. GO_NO_GO and the last pin say 64 / 65536 were "verified in live run". `harness_gate.py:208-226` asserts `>=128` and `>=131072`, so it now fails on the configuration that was actually measured and passes any larger, unmeasured one. AGENTS.md requires a commit and a pin before each measurement.
- **Fix.** Commit one config. Make the gate check equality against the pinned config plus a VRAM-probe ceiling.

### M5 · MEDIUM · Image tokens in the training forward
- **Evidence.** The server-side cap aligns to 32 px (`image_cap.py:58-71`), which makes counts deterministic. But vLLM (`modal_run.py:177-190`) and the TRL processor are not given explicit `min_pixels`/`max_pixels`, and the piece view sits exactly at `MIN_PIXELS` (256²). TRL keeps all images (peak 22 per episode), so `pixel_values` for every view goes through the vision tower in each training forward, even though it is frozen.
- **Fix.** Pass identical `mm_processor_kwargs` to vLLM and `AutoProcessor`. Assert that `image_grid_thw` matches the vLLM prompt-token count per image. Verify that `tool_mask` covers all expanded `<|image_pad|>` tokens. Run the vision tower under `no_grad`.

### M6 · MEDIUM · KL / ref model
- **Evidence.** PLAN-v3 sets `beta=0.0`, so there is no ref forward and no KL logged. With thinking ON and no length control, length drift goes unseen.
- **Fix.** `beta=0` is acceptable with LoRA, but log mean completion and think length, entropy, and an occasional KL against the adapter-disabled model. Set a stop rule for drift.

### M7 · MEDIUM · Reproducibility and provenance
- **Evidence.** `vllm` comes from the nightly index unpinned, and `torch` and `transformers>=4.57` are unpinned (`modal_run.py:34-50`). The image rebuild is therefore not reproducible. The local `runs/c0/modal_vol/` holds the old thinking-off run (`pin started_utc 2026-11-02T00:52:10Z`, `max_turns 24`), so the per-episode traces for the reported rerun are not on the box. `vol.commit()` runs only at the end (`:354`).
- **Fix.** Pin the exact wheel versions printed in `pin.json`. Commit the volume per episode. Re-pull into `runs/c0/<run_id>/`.

### L1–L4 · LOW
- **L1.** No seed in vLLM requests, trainer or data order. Add `seed` per (step, prompt, generation) and log it.
- **L2.** Define step logging before launch: reward mean/std per group, `frac_reward_zero_std`, truncation, tool-parse failures, turns, think tokens, images per episode, clip ratio, and vLLM-vs-trainer logprob gap.
- **L3.** `config.json` has `mtp_num_hidden_layers`. If MTP is loaded, suffix LoRA attaches there too. If vLLM spec-decode is used, the synced weights must keep the MTP head consistent. Spec-decode stays lossless, but speed degrades.
- **L4.** `run_episode` defaults (`agent_loop.py:164-175`: thinking ON, 128 turns, 131072) silently change any caller. `'turn' in dir()` (`:441`) is fragile. `summary['reward']` is the RL reward while Harbor's `reward` is binary; rename it to `rl_reward`.

## Open questions for Vivek
1. **Thinking ON or OFF for training?** This changes budgets, sampling, history handling and the H1 comparison. (H1)
2. **Unsubmitted episodes:** should RL and Harbor both grade the checkpoint board, or should both require submit? (H5)
3. **Harbor primary score:** keep it binary (GO_NO_GO #8)? If the matching axis stays `exact_success`, it is 0/16 at C0 and the "matched ID" comparison has no range.
4. **Training data:** generator-backed fresh instances per prompt, or fixed ids with a held-out instance split? (H7)
5. **Rollout sampling:** OK to train with T=1, no top-k/top-p/presence penalty, and keep card sampling for eval only? (H4)
6. **Topology:** vLLM server on a second GPU versus colocate, given C3?
7. **Re-run C0 now** with clean workspaces (C2), since the 0.3438 figure cannot be used?
