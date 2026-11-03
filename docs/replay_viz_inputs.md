# Inputs for replay videos

`scripts/replay_viz.py` renders an MP4 of up to three 3D runs side by side. It reads only the
puzzle server's action log and the public task, so it works with runs from any harness. The script
needs `ffmpeg` on your `PATH`.

```sh
uv run --no-sync python scripts/replay_viz.py TRIAL_A TRIAL_B --labels A,B --out output/viz/replay.mp4
```

Each input can be a job folder, a trial folder or an episode folder. All runs in one video must be
of the same task kind, such as `vase` or `motion`. The script also writes a JSON summary next to
the MP4, for example `output/viz/replay.json`. Run
`uv run --no-sync python scripts/replay_viz.py --help` for the other options.

## Required files

Each run needs an episode folder with these two files. The parent folders can have any names.

```text
<episode>/
	events.jsonl
	puzzle/task.json
```

`events.jsonl` is the puzzle server's action log, with one JSON object per line. Each tool call
has `tool`, `arguments` and `state`, which holds the placements after the call. The script also
reads `elapsed_sec` and `is_error` when they are present. These tools change the video:

- `edit_board` animates placements, and it replays `moves` one cell at a time.
- `view` and `status` show as steps where the model looks or checks, between its edits.
- `submit` ends the run.

`puzzle/task.json` is the public task that the model saw. A run without `edit_board` states in
`events.jsonl` can't be replayed.

The script looks for the episode folder in these places, in this order:

1. The input folder itself
2. `artifacts/episode/`, `episode/`, `logs/episode/` or `output/episode/` under the input
3. The trials under the input, such as the trials in a job folder. The script picks the trial with
   the highest reward, then the highest `occupancy_iou`.

## Optional files

The script uses these files when they are present:

| File | Use |
| --- | --- |
| `<trial>/verifier/grade.json`, or `grade.json` in the episode folder | `reward` sets PASS or FAIL, and `occupancy_iou` sets the match percentage |
| `<trial>/agent/trajectory.json`, or `trajectory.json` in the episode folder | Short quotes from the model's own text |

## What the video shows

Every pose on screen comes from a logged `state`, or from a step-by-step replay of a logged
`moves` batch that uses the puzzle server's collision rules. The video moves pieces smoothly
between two logged poses, but it never adds a tool call. A rejected edit leaves the board as it
was and shows a rejection caption.

## Copy runs from another machine

For each trial, copy `artifacts/episode/events.jsonl` and `artifacts/episode/puzzle/task.json`,
and `verifier/grade.json` and `agent/trajectory.json` if you want them. One archive per trial
keeps these paths. The script needs no Modal sandbox files, raw model API logs or other Harbor job
files.
