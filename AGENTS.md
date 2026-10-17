# AGENTS.md

Guide for coding agents working on JigsawBench. Setup and commands are in [SETUP.md](SETUP.md). Check with `uv run --no-sync jigsawbench check`.

## Branches and handoff

- 1 task = 1 git worktree = 1 branch: `agent/<short-task>`.
- Push to the remote branch at every milestone. WIP commits are fine.
- On first push, open a draft PR: `gh pr create --draft`.
- Keep `PROGRESS.md` at the repo root on the branch. Update it at each milestone.
- Anyone (another agent, Riyu) must be able to resume from the branch + `PROGRESS.md` alone.
- Never merge to main or push main unless Vivek says so.
- Tests: only minimal ones that guard important behavior. No filler tests.

```markdown
# PROGRESS
- Goal:
- Status:
- Last result: <number> @ <commit sha>
- Blockers:
- Next step:
```
