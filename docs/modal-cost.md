# Modal cost knobs (Harbor)

Rates for `__harbor__` sandboxes (non-preemptible ×3 list): about **$0.1419/core-hr** and **$0.024/GiB-hr**. Modal bills `max(request, actual)`.

## Easy wins in this branch

| Change | Where | Expected saving | Validity risk |
| --- | --- | --- | --- |
| Right-size sandbox to **1 CPU / 2 GiB** (verifier 1 / 1 GiB) | every `task.toml` + `benchmark/template/task.toml` | ~50% of request CPU+mem vs prior 2c/4GiB (~$0.38/hr → ~$0.19/hr) | Low for jigsaw MCP puzzles; bump back if you see OOM/kill |
| Agent timeout **2400s** on motion-gate / diagnostic-fruit | those candidates' `task.toml` | Caps runaway agent wall; episode `max_seconds` matched to 2400 | Low — those tasks finish in minutes today; blinds stay at 7320 |
| `sandbox_idle_timeout_secs=900` + `sandbox_timeout_secs=10800` | job `environment.kwargs` (see `docs/examples/job-modal-cost.json`) | Stops overnight leaked sandboxes (observed ~7h @ $0.38/hr) | Idle must not fire while agent process is alive; 15m is conservative. 3h hard cap covers ~2h blinds |
| Prebuilt `docker_image` | optional `task.toml` `[environment] docker_image = "..."` | Avoids DinD rebuild each trial (setup often minutes of billed sandbox) | Image must match task Dockerfile digest; pin by digest |
| Orphan cleanup | `scripts/modal_orphan_cleanup.py` | Immediate stop of leaked sandboxes with no local job dir | Dry-run default; `--apply` only kills orphans |

## Job config snippet

```json
"environment": {
  "type": "modal",
  "kwargs": {
    "sandbox_idle_timeout_secs": 900,
    "sandbox_timeout_secs": 10800
  }
}
```

`riyu-state/extend-jigsaw/cfg/TEMPLATE-*.json` already carry these kwargs for new launches. Do not rewrite in-flight job configs.

## Prebuilt images

Harbor skips the in-sandbox Dockerfile build when `[environment] docker_image` is set (registry pull). Compose still brings up `episode` from its Dockerfile unless you also publish that image.

```bash
# Build main image locally, push to a registry you control, then set in task.toml:
#   docker_image = "ghcr.io/<org>/jigsaw-main@sha256:..."
./scripts/build_prebuilt_main.sh jigsawbench/tasks/assembly-u02
```

Until a pinned image is published, leave `docker_image` unset (build-from-Dockerfile path).

## Orphan cleanup

```bash
python scripts/modal_orphan_cleanup.py \
  --jobs-dir /path/to/jobs \
  --jobs-dir /path/to/other/jobs
# review ORPHANS, then:
python scripts/modal_orphan_cleanup.py --jobs-dir ... --apply
```
