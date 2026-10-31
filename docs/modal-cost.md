# Modal cost

Harbor's Modal sandboxes cost about **$0.1419 per core-hour** and **$0.024 per GiB-hour**. Modal bills
the larger of the requested and the used resources.

| Setting | Where | Effect |
| --- | --- | --- |
| **1 CPU / 2 GiB** for the puzzle sandbox, **1 CPU / 1 GiB** for the verifier | every `task.toml` | About $0.19 per sandbox-hour. Raise it if a run runs out of memory. |
| `sandbox_idle_timeout_secs: 900` and `sandbox_timeout_secs` above the run limit | job config `environment.kwargs` ([example](examples/job-modal-cost.json)) | Stops sandboxes left running after a crash. A model that is thinking keeps its sandbox busy, so 15 idle minutes is safe. |
| Prebuilt `docker_image` | optional `[environment] docker_image = "..."` in `task.toml`; build one with `scripts/build_prebuilt_main.sh` | Skips the image build at the start of each trial. Pin it by digest. |
| Orphan cleanup | `scripts/modal_orphan_cleanup.py` | Stops sandboxes whose local job folder no longer exists. |

```json
"environment": {
  "type": "modal",
  "kwargs": {
    "sandbox_idle_timeout_secs": 900,
    "sandbox_timeout_secs": 5400
  }
}
```

A one-hour run needs `sandbox_timeout_secs` above 3,600 to leave time for setup and grading.

```sh
python scripts/modal_orphan_cleanup.py --jobs-dir jobs            # list orphans
python scripts/modal_orphan_cleanup.py --jobs-dir jobs --apply    # stop them
```
