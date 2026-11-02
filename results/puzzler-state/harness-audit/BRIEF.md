# Deep read-only audit: training harness + token accounting

You are Claude Opus doing a rigorous, evidence-backed audit for Vivek's harness-shapes-behavior research on PuzzleBench / jigsaw-bench. Read-only. Attack assumptions. Prefer measurements over docs.

## Paths (allowed)
- Repo worktree (cwd): `/workspace/jigsaw-bench-harness-audit-wt` @ `f2db63d53` (detached). Read freely. **Do not modify, commit, push, or create branches.**
- Plan: `/workspace/puzzler-state/swarm-plan/PLAN-v3.md`
- Prior audit: `/workspace/puzzler-state/audit-1101/AUDIT.md`
- Design/lit (context only): `/workspace/puzzler-state/research/harness-shapes-behavior/{DESIGN.md,LIT.md}`
- Concurrent C0 worker (READ ONLY, never edit): `/workspace/jigsaw-bench-c0-calibration` (branch `agent/c0-calibration`, scripts under `scripts/c0/`)
- Scratch + your deliverable ONLY: `/workspace/puzzler-state/harness-audit/`
  - Write full report to: `/workspace/puzzler-state/harness-audit/AUDIT.md`
  - Put measurement scripts / raw outputs under `/workspace/puzzler-state/harness-audit/meas/`
- Also allowed: web docs, pip-installing into a venv under `/workspace/puzzler-state/harness-audit/venv` for CPU-only tokenizer/processor work. **No GPU. No Modal. No Harbor paid runs. No network spend beyond docs + HF processor/tokenizer downloads (CPU).**

## Forbidden
- Commits, pushes, PRs, edits to any jigsaw-bench worktree (including C0)
- Writing to `vtrivedy/research-brain` or any remote
- Messages to anyone
- Launching training / Modal / Harbor evals
- Patching main or inventing fixes in-repo

## Research context (short)
We will GRPO LoRA post-train **Qwen/Qwen3.5-9B** (native VLM, hybrid Gated DeltaNet, **thinking OFF**) on PuzzleBench tasks under arms:
- **T**: tools-only MCP (`view`, `edit_board`, `status`, `submit`)
- **X**: code, no pixels to interpreter
- **X+P**: code + pixels
- **M**: memory (often bundled)

PLAN-v3 stack: HF TRL GRPO + custom `HarborEnv`/`PuzzleBenchEnv` wrapping Harbor **0.23** Modal tasks; vLLM nightly rollouts; merge LoRA then sync full weights. Eval must use the **same** loop as train. NativeAgent loop today lives in `jigsawbench/harness/loop.py` + `providers.py`; MCP in `jigsawbench/mcp/{server,session,session3d,episode,...}.py`.

## Question 1 — Harness choice (decisive)
Should we train inside a **pre-built trusted agent harness** instead of a custom wrapper around NativeAgent/Harbor?

Evaluate **current Nov 2026** versions concretely (read their code/docs, not marketing):
1. LangChain / LangGraph `create_agent` (and any multimodal tool-return path)
2. mini-swe-agent
3. OpenHands
4. Prime Intellect **verifiers** / **prime-rl** environments (HarborTaskset)
5. **TRL's own** environment / tool-calling / agent GRPO path (Harbor env docs)
6. SkyRL / rLLM / ART / Agent Lightning / verl / VAGEN / Atropos (or other current agentic RL frameworks you find that matter)
7. Harbor's own agent interfaces (what Harbor 0.23 actually exposes for custom agents)

For **each**, score against these hard requirements (table + evidence links/file paths):
- Multimodal tool returns (images from `view` into the next model turn)
- MCP support (or clean adapter)
- Exact token-level trajectories for RL: token ids + logprobs, **no re-tokenization drift** between rollout engine and trainer
- Multi-turn loss masking (assistant tokens only; tool/env tokens masked correctly)
- Compaction / context-growth **control** (we must know what stays in context)
- Modal (or easy same-sandbox) deployment
- Running the **SAME loop** at train and eval time
- Ability to flip **only** the tool set for T / X / X+P / M so the harness itself is **not** a confound

**Recommend one** with reasons. Explicitly say what our existing `NativeAgent` loop does differently from the recommended path, and whether keeping a thin custom Env on TRL+Harbor is better or worse than adopting X.

## Question 2 — Token accounting (must measure)
Be **absolutely certain** image tokens, context growth, and compaction are measured and configured correctly for training.

Check and, where possible, **run on CPU** with the actual Qwen3.5 processor/tokenizer (install transformers/tokenizers/pillow in the audit venv; download processor/tokenizer only — avoid full model weights if possible; if HF forces a download, prefer `tokenizer`+`preprocessor_config` artifacts):

1. **Real image token count** at our view sizes: use actual processor with `min_pixels`/`max_pixels`, patch and merge settings. Compute for 768×768 and for real PNGs from a task under `jigsawbench/tasks/` (e.g. match-* or assembly views if present; else synthesize a 768 PNG and also measure whatever resolution `view` actually returns — read `session.py` / `render3d.py` / observations).
2. Whether **old images stay**, get **dropped**, or get **compacted**, and how (`providers.py` IMAGE_HISTORY_* constants; Claude-style compaction blocks; any TRL/vLLM side).
3. Max context and truncation behavior for Qwen3.5-9B + our episode lengths.
4. Chat template application with **thinking off** and tool-call format: do rollout (vLLM) and training (TRL) produce **identical** token ids for the same messages? Flag any known drift sources.
5. Loss masking of tool/env tokens in TRL GRPO agent path.
6. Logprob alignment between vLLM and the trainer (known pitfalls for multimodal + tool calls).
7. Per-episode token totals vs PLAN-v3's **~42k prefill + ~3k decode** estimate — recompute from measured image tokens × keep-window × turns, plus real instruction/tool schema text sizes from the repo.

Also flag PLAN-v3 claims that don't match the code (e.g. image keep limits, Harbor pin, view resolution).

## Output format — write to AUDIT.md
Markdown, rigorous, with `file:line` citations.

1. **Executive recommendation** (≤12 sentences): keep custom TRL Env vs adopt X; measured img tokens/view; whether PLAN-v3 token math holds; top blockers for C0.
2. **Harness comparison table** + recommendation + how NativeAgent differs.
3. **Token accounting** with measured numbers, commands, and raw paths under `meas/`.
4. **Misconfigurations / bugs** (file:line), including anything that would confound T vs X+P.
5. **Concrete changes** to PLAN-v3 and to the C0 setup (`/workspace/jigsaw-bench-c0-calibration/scripts/c0/` — describe changes, do not edit).
6. **Provenance**: model id, `claude --version`, repo commit SHA, date (America/New_York), list of commands you ran.

If you hit Claude concurrency/rate limits, wait and retry. Prefer depth over breadth: better to fully measure tokens and fully judge the top 3 harnesses than to hand-wave ten frameworks.
