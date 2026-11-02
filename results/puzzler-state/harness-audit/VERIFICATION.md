# Verification notes on Opus AUDIT.md (harness + tokens)

**Verifier:** Grok Bot executor (independent of Opus).
**Date:** 2026-11-01 ~19:15 America/New_York.
**Opus AUDIT:** `/workspace/puzzler-state/harness-audit/AUDIT.md` (406 lines; Opus exited on Claude 5-hour limit after filling §2.1).
**Provenance:** Claude Code `2.1.312`, model `claude-opus-5-5` (high effort), repo `f2db63d53af955d46c3a9e67983b3130bce7ee42` (detached worktree `jigsaw-bench-harness-audit-wt`). C0 worktree read-only.

## Recommendation (agreed)

**Keep a thin custom `PuzzleBenchEnv` on TRL GRPO 1.17; do not adopt LangChain / mini-swe / OpenHands / prime-rl / NativeAgent as the train loop.**

Decisive reasons (verified):
1. TRL's tool loop already concatenates sampled token ids + template-diff suffixes with image tool returns and `tool_mask` (`grpo_trainer.py:2106-2237`). Agent harnesses re-render; measured drift in `meas/drift_test.log` (`true`→`True`, compact JSON→spaced `tojson`).
2. Stock TRL `HarborEnv` cannot grade our tasks: verifier runs against the agent sandbox (`_env.py:163-183`), while our `tests/test.sh` reads `/episode/workspace/answer.json` and needs `environment_mode=separate` + `[[verifier.collect]]`.
3. mini-swe is bash-only; OpenHands silently drops images unless vision is forced and injects schema/nudges; prime-rl deleted Modal (`682e8dfb`) and rejects our verifier Dockerfile layout.
4. SkyRL `harbor_skycap` is the only serious "adopt X" candidate (exact tokens + Harbor Trial + Modal), but Harbor pin ~0.13, thinking-on default, LoRA-to-base risk, and tunnel constraints make it a research fork, not a drop-in. Switch only after the four smoke tests in AUDIT §2.2.

NativeAgent stays for frontier E0 baselines only; checkpoint eval must use the same TRL loop as training.

## Image tokens (remeasured)

Processor: `Qwen3VLProcessor` + `Qwen2VLImageProcessorFast`, patch 16, merge 2, `shortest_edge=65536`, `longest_edge=16777216`.

| Input | `<\|image_pad\|>` count | Status |
|---|---:|---|
| synth 160² / 256² | 64 (min upscale) | verified |
| synth 512² | 256 | verified |
| synth 768² | **576** | verified (matches PLAN for overviews) |
| synth 1024² / 1536² | 1024 / 2304 | verified |
| `match-market-flat` board overview 768² | 576 | verified |
| `completion-a01` tray page0 1456×1344 | **1932** | verified |
| `assembly-t01` board native 3072² | **9216** | verified |
| `assembly-n02` reference native 1818² | **3249** | verified |

**Conclusion:** PLAN's "576 @ 768" holds only for overview-sized views. Trays/native/zoom explode without a server-side cap. Cap PNGs in the MCP/env before both vLLM and the trainer see them (do not rely on asymmetric `max_pixels` processor kwargs).

## Per-episode budget vs PLAN-v3 ~42k prefill + ~3k decode

From `meas/episode_tokens.json` (scripted episodes, TRL-style concat):

- Easy/median tasks (~8–9 turns, 5–6 images): final seq ~7–12k; Σ prefill no-cache ~37–68k; decode with minimal preface ~0.4–1.8k.
- AUDIT's n=12 / heavy24 ranges (60k–119k / up to ~490k Σ prefill) are consistent with keep-all + uncapped views.
- PLAN 42k is in the right order of magnitude for a frugal keep-8 overview-only episode with working prefix cache; it understates uncapped keep-all and the 24-iter cap. Wall-clock 40–85s/episode is not trustworthy until C0 measures GDN prefix cache (`mamba_cache_mode=align`) and train forwards on 10k–45k multimodal seqs.

Receipt clock: mean **143.5 tokens/call** (`receipt_tokens.log`). NativeAgent Run clock: **128 tokens/request**.

## Thinking-off / chat_template_kwargs

Independently confirmed:
- `apply_chat_template(..., enable_thinking=False)` → ends `<think>\n\n</think>\n\n` (correct).
- `apply_chat_template(..., chat_template_kwargs={'enable_thinking': False})` → **ignored**; ends open `<think>\n`.

TRL stores `GRPOConfig.chat_template_kwargs` and unpacks as `**self.chat_template_kwargs` into `apply_chat_template` (`grpo_trainer.py:1989,1997,1786,…`). So PLAN's `chat_template_kwargs={"enable_thinking": False}` **is correct for TRL**. C0's parity probe that nests `chat_template_kwargs=` is wrong and will report thinking-on falsely.

Hub template is prefix-preserving; TRL keeps it (`grpo_trainer.py:821-826`, `chat_template=None`). `drift_test.log` line "TRL swaps in training template: True" only means `get_training_chat_template()` returns a non-identical string — not that TRL selects it. AUDIT prose is right; the log label is misleading.

## Claims verified vs not / corrections

| Claim | Verdict |
|---|---|
| Image 576 @ 768; min 64; native/tray >> 576 | **Verified** (remeasured) |
| NativeAgent trim hysteresis 20 imgs / 12 MiB → keep 8 / 4 MiB (`providers.py:13-16,219-226`) | **Verified** |
| Episode receipt embeds live clock (`episode.py` receipt block) | **Verified** |
| PROVIDERS = openai/anthropic/google only; no vLLM | **Verified** (`providers.py:559`) |
| TRL `max_completion_length` default 512 | **Verified** (`grpo_config.py:70,496`) |
| TRL keeps all tool images; overlong rollback | **Verified** (`grpo_trainer.py:2030,2122-2148`) |
| TRL does not stop on submit | **Verified** (loop is tool-call / iteration / overlong only) |
| Fixed-piece: `_edit_board` no fixed check; grader zeroes (`grader.py:129`) | **Verified** |
| C0 estimator `ceil(h/32)*ceil(w/32)` ignores min_pixels | **Verified** at `harness_gate.py:42-44` and `rl/agent_loop.py:20` — AUDIT's cited lines **177-179 are wrong** (those are `report['ok']`) |
| `save_view_pngs` only `{target:board}` | **Verified** (`rl/env.py:167`) — AUDIT's "gate_images 234-257" line refs are stale |
| `token_log.count_image_parts` / `old_images_still_in_context` | **Verified** (`token_log.py:40-54,125`) |
| LoRA PLAN targets miss vision tower + `in_proj_a/b` + MLPs | **Verified** (`lora_targets.log`) |
| Re-tokenization drift bool/JSON spacing | **Verified** (`drift_test.log`) |
| Stock HarborEnv can't grade separate-verifier tasks | **Directionally verified** (verifier bound to agent `self._env`; our `test.sh` needs `/episode/...`) |
| HarborEnv "uploads tests/key.json into agent container" | **Overstated.** `_upload_build_files` re-uploads environment Dockerfile `COPY` files only, not `tests/key.json`. Drop or rephrase. |
| prime-rl Modal removed; SkyRL ranking | **Not re-verified end-to-end** (accepted from sub-agent notes + spot checks Opus claimed; Modal deletion commit cited) |
| vLLM `mamba_cache_mode=align` requirement | **Not runtime-verified** (code cite only; must measure in C0) |
| Episode Σ prefill 60k–119k at n=12 | **Plausible / partially verified** via median episodes + heavy policies; did not re-run `episode_tokens.py` |

## Concrete PLAN-v3 / C0 changes (priority)

**Blockers before counting C0 timings as science:**
1. Set `max_completion_length≈32768`, `vllm_max_model_length≈40960`, `mask_truncated_completions=True`. Default 512 would end every episode after one view.
2. Server-side pixel cap (≤768² or ≤1024²) identical for all arms; log pixels/arm.
3. Subclass `_tool_call_loop` to stop on env `done`/submit; record stop reasons.
4. Freeze/remove wall-clock from training observations; rewrite "60 minutes" instruction to turn budget.
5. Do not use stock `HarborEnv` for reward; grade via real Episode finalize + separate verifier (or in-process grader on `answer.json`).
6. Checkpoint eval = same TRL loop (not NativeAgent / chat-completions re-render).
7. Fix C0 token estimator to real processor (`image_grid_thw`); expand view coverage beyond board; drive C0 through TRL loop or label chat-server timings as non-train-loop.
8. Pass thinking-off the way TRL expects (`GRPOConfig.chat_template_kwargs` unpack); fix C0 probe nesting.
9. State vision tower frozen in E2/E3; add visual LoRA targets for E6 trainable arm.
10. Keep `completion-*` out of RL until fixed-piece session bug is fixed (OK in C0 timing with oracle).

## Process note

Opus hit Claude Code 5-hour limit (`resets 8pm America/New_York`) after writing AUDIT + filling §2.1. AUDIT is complete enough to act on; no retry performed (usage limit, not concurrency). Scratch clones/measurements under `meas/` only; repo worktrees untouched; no commits/pushes/PRs/messages.
