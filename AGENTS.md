# AGENTS.md

Guide for coding agents working on JigsawBench. Setup and commands are in [SETUP.md](SETUP.md). Check with `uv run --no-sync jigsawbench check`. Unit tests: `uv run --no-sync python -m unittest discover -s tests`; set `JIGSAW_SLOW=1` to also rebuild every task and re-certify the cavity search (do this when you change the builders). Task folders are fixed files: after an intended change to one, run `jigsawbench check --rehash` and commit the updated `content.sha256.json`.

## Rules for cloud agents

These apply to every agent on an `agent/` branch. Your brief adds the task; it never overrides these.

**Branch and handoff**
- 1 task = 1 branch `agent/<task>` (1 worktree locally). Never merge or push to main; only Vivek merges.
- Open a draft PR on the first push. Its body is the task's only live status; rewrite it in place with `gh pr edit --body-file` on every meaningful push: Goal · Status · Last result: <number> @ <sha> · Repro command · Blockers · Next step · Decisions.
- Before every push, run `uv run --no-sync jigsawbench check` and the unit tests; put both results (pass/fail, test count) in the PR body.
- Push every meaningful step so an interruption loses nothing. Anyone must be able to resume from the branch and PR body alone. When a choice is ambiguous and changes results, pick the more rigorous option, log it under Decisions with a one-line reason, and continue.
- No PROGRESS.md, results.jsonl or other handoff files. Durable learnings go to the research brain.

**Measurements**
- `.cursor/environment.json` preinstalls the locked, non-editable package (Harbor and Modal CLIs included). Run tools with `uv run --no-sync`.
- Before each measurement, commit and then run `bash .cursor/pin.sh`. It reinstalls from the checkout, refuses on a dirty tree or a stale install, and prints the `commit` and `installed_digest`.
- Every number must come from a committed command. No /tmp scripts.
- Put each result in its commit message: value, n, 95% CI (say which kind) or none, model (`<tool>/<model>` or `none/<baseline>`), `commit`, `installed_digest`, exact command, and log path or Modal URL. Never rewrite pushed history; correct a result in a new commit.

**Verification: no garbage evals**
- A task is not done until you are confident it measures what it claims. Keep verifying until then.
- Run it end to end: the oracle or reference solves it, floors (do-nothing, random or blind) fail it, and the grader repeats exactly in a fresh process.
- Try to break it: shortcuts, leaks of the answer, ambiguous or unsolvable instances, and grader false positives and negatives.
- Look with your own eyes on the desktop: open renders, replays or videos and check that what the grader scored is what actually happened. Attach a short video or screenshots to the PR.
- You may play the task yourself through its public tools as a diagnostic solver. Label it `model: cursor/<your model> (diagnostic)` and never as a baseline.
- Record every check the same way, including failed ones.

**Limits**
- No deadline or time pressure. Quality beats speed. Never trim a validation bar.
- Don't run paid model sessions (Claude, Codex, API) on the VM. Model evals run as Harbor tasks on Modal under Vivek's subscriptions. Build the task, then put the exact command and a cost estimate in the PR body.
- Tests: only minimal ones that guard important behavior. No filler tests.
- Keep docs short. Delete what you replace.
