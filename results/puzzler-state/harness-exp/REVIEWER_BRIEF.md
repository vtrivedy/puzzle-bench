# Hostile review: harness-shapes-behavior DESIGN

You are an independent hostile reviewer. Attack the experiment design; propose a better design where the draft is wrong. Read-only.

## Paths
- Design draft: `/workspace/puzzler-state/research/harness-shapes-behavior/DESIGN.md` (required)
- Lit notes: `/workspace/puzzler-state/research/harness-shapes-behavior/LIT.md`
- Audit: `/workspace/puzzler-state/audit-1101/AUDIT.md`
- Repo worktree: current directory = jigsaw-bench @ f2db63d5 (detached). Read harness/MCP/configs freely.
- Do NOT commit, push, modify the repo, run Harbor/Modal, train anything, or write to research-brain.
- Write your critique ONLY to: OUTPATH (see launch). Also print it to stdout.

## What to attack
1. Are the arms (T, C, C−pix, T+S) well-defined against real code (`loop.py`, `installed.py`, `code-codex.json`, PR #34's mcp_only)? Is conflating Codex-with-code vs NativeAgent a fatal confound?
2. Is H1 falsifiable? Are the token-matching controls enough to rule out Liu & Han 2610.04433 ("tokens, mostly")?
3. Cluster predictions: which are wrong? What did the draft miss about 3D / blinds / status collision feedback?
4. Training design: base model too weak? GRPO+sparse reward doomed? Cold-start underspecified? Cross-eval matrix missing a cell?
5. Probes: will BLINK/CV-Bench/MRT actually detect "spatial skill from tool RL," or is domain gap too large? Are linear probes overclaimed?
6. Phases: is Phase 1 sized to decide go/no-go for RL? What would you cut?
7. Better design: give a concrete alternative if you reject the draft's primary contrast.

## Output format (markdown)
1. Verdict (keep / major revise / kill) — 5–8 sentences
2. Fatal or severe flaws ranked, with file evidence from DESIGN or repo
3. What holds up
4. Concrete better design (bullets; must still be runnable on PuzzleBench)
5. Disagreements with the draft's priors reading (Kim / DCAS / VISTA / Liu&Han)
