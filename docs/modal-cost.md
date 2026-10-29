# Modal cost knobs (Harbor)

Rates for `__harbor__` sandboxes (non-preemptible ×3 list): about **$0.1419/core-hr** and **$0.024/GiB-hr**. Modal bills `max(request, actual)`.

## Easy wins

| Change | Where | Expected saving | Validity risk |
| --- | --- | --- | --- |
| Right-size sandbox to **1 CPU / 2 GiB** (verifier 1 / 1 GiB) | every `task.toml` + `benchmark/template/task.toml` | ~50% of request CPU+mem vs prior 2c/4GiB (~$0.38/hr → ~$0.19/hr) | Low for jigsaw MCP puzzles; bump back if OOM |
| `sandbox_idle_timeout_secs=900` + `sandbox_timeout_secs=10800` | job `environment.kwargs` (see `docs/examples/job-modal-cost.json`) | Stops overnight leaked sandboxes | Idle = no active `sb.exec`, stdin, or tunnel (Modal). Codex/Claude keep one long exec while thinking, so 15m is safe. Phase gaps are seconds. |
| Prebuilt `docker_image` | optional `task.toml` `[environment] docker_image = "..."` | Avoids DinD rebuild each trial | Pin by digest |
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

## Orphan cleanup

```bash
python scripts/modal_orphan_cleanup.py --jobs-dir /path/to/jobs
python scripts/modal_orphan_cleanup.py --jobs-dir /path/to/jobs --apply
```
