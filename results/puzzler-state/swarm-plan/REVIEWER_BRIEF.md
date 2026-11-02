# Hostile review brief — swarm PLAN.md

You are gpt-6-astra doing one adversarial, read-only pass on `/workspace/puzzler-state/swarm-plan/PLAN.md`.

Also skim if needed:
- `/workspace/puzzler-state/research/harness-shapes-behavior/DESIGN.md` (experiment design the plan must serve)
- `/workspace/puzzler-state/swarmory-read/infra.py` (lines 1–50, 135–175, 223–270, 339–349) — verify every claim about what swarmory can/cannot do
- `/workspace/puzzler-state/swarmory-read/README.md`

## Your job
Attack the plan. Do NOT rewrite it. Write `/workspace/puzzler-state/swarm-plan/codex/CRITIQUE.md` with:

1. Verdict: ship / minor revise / major revise / kill
2. Fatal or severe flaws ranked (wrong tool for GPU RL? missing Vivek gates? timeline fantasy? lane conflicts? compute under/over-estimate? p-hack holes?)
3. Claims about swarmory that are false or overstated vs infra.py/README (cite paths)
4. Missing workstreams or dependencies
5. What holds up and should stay
6. Concrete revisions (bullets the author can fold in)

Rules: read-only; no commits; no Modal launches; no Harbor; no dollar-per-run figures. Be pointed and evidence-backed.
