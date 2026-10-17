# AGENTS.md

Guide for coding agents working on JigsawBench. Setup and commands are in [SETUP.md](SETUP.md). Check with `uv run --no-sync jigsawbench check`.

## Branches and handoff

- 1 task = 1 git worktree = 1 branch: `agent/<short-task>`. Push at every milestone; WIP commits are fine.
- On first push, open a draft PR: `gh pr create --draft`.
- Keep `PROGRESS.md` at the repo root on the branch, updated at each milestone, and mirror it in the PR description: `gh pr edit --body-file PROGRESS.md`.
- Anyone (another agent, Riyu) must be able to resume from the branch + `PROGRESS.md` alone.
- Each run appends one line to `results.jsonl` at the repo root; never rewrite old lines:
  `{"date":"2026-10-17","task":"<task>","metric":"<name>","value":0.0,"model":"<tool>/<model>","commit":"<sha>","run":"<log or Modal link>"}`
- Never merge to main or push main unless Vivek says so.
- Tests: only minimal ones that guard important behavior. No filler tests.

```markdown
# PROGRESS
- Goal:
- Hypothesis:
- Status:
- Last result: <number> @ <commit sha>
- Repro command:
- Blockers:
- Next step:
```
