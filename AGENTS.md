# AGENTS.md

Guide for coding agents working on JigsawBench. Setup and commands are in [SETUP.md](SETUP.md). Check with `uv run --no-sync jigsawbench check`.

## Rules for cloud agents

These apply to every agent on an `agent/` branch. Your brief adds the task; it never overrides these.

**Branch and handoff**
- 1 task = 1 branch `agent/<task>` (1 worktree locally). Never merge or push to main; only Vivek merges.
- Open a draft PR on the first push: `gh pr create --draft --body-file PROGRESS.md`. Push every meaningful step.
- Every push carries its handoff in the same commit: `PROGRESS.md` (all fields current) and a `results.jsonl` row for each new measurement. Then run `gh pr edit --body-file PROGRESS.md`. A push with a stale handoff is incomplete.
- Anyone must be able to resume from the branch and `PROGRESS.md` alone. When a choice is ambiguous and changes results, pick the more rigorous option, log it under Decisions with a one-line reason, and continue.

**Measurements**
- `.cursor/environment.json` preinstalls the locked, non-editable package (Harbor and Modal CLIs included). Run tools with `uv run --no-sync`.
- Before each measurement, commit and then run `bash .cursor/pin.sh`. It reinstalls from the checkout, refuses on a dirty tree or a stale install, and prints the `commit` and `installed_digest` for your row.
- Every number must come from a committed command. No /tmp scripts.
- `results.jsonl` is append-only, one row per measurement. Put superseded or invalid results in a new row; never edit old ones:
  `{"date":"2026-10-18","task":"<task>","metric":"<name>","value":0.9,"n":30,"ci":[0.83,0.97],"model":"<tool>/<model> or none/<baseline>","commit":"<sha>","installed_digest":"<from pin.sh>","run":"<exact committed command>","log":"<path or Modal URL>"}`
  `ci` is a 95% interval (say which kind in PROGRESS.md), or `null` when it doesn't apply.

**Verification: no garbage evals**
- A task is not done until you are confident it measures what it claims. Keep verifying until then.
- Run it end to end: the oracle or reference solves it, floors (do-nothing, random or blind) fail it, and the grader repeats exactly in a fresh process.
- Try to break it: shortcuts, leaks of the answer, ambiguous or unsolvable instances, and grader false positives and negatives.
- Look with your own eyes on the desktop: open renders, replays or videos and check that what the grader scored is what actually happened. Attach a short video or screenshots to the PR.
- You may play the task yourself through its public tools as a diagnostic solver. Label it `model: cursor/<your model> (diagnostic)` and never as a baseline.
- Log every check, including failed ones, as `results.jsonl` rows.

**Limits**
- No deadline or time pressure. Quality beats speed. Never trim a validation bar.
- Don't run paid model sessions (Claude, Codex, API) on the VM. Model evals run as Harbor tasks on Modal under Vivek's subscriptions. Build the task, then put the exact command and a cost estimate in `PROGRESS.md`.
- Tests: only minimal ones that guard important behavior. No filler tests.
- Keep docs short. Delete what you replace.

```markdown
# PROGRESS
- Goal:
- Hypothesis:
- Status:
- Last result: <number> @ <commit sha>
- Repro command:
- Blockers:
- Next step:
- Decisions:
```
