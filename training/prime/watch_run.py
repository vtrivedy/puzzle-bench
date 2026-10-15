"""Stop one Prime run at a time limit or after no new training steps.

Use the Python interpreter from the isolated Prime CLI installation. This is a
local controller, not a provider deadline. The computer and network must remain
available. It reads CLI authentication through Prime's SDK and never logs API
responses, credentials, exception text, or model output.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import fcntl
import json
import math
import os
from pathlib import Path
import re
import tempfile
import time


TERMINAL = {"COMPLETED", "FAILED", "STOPPED", "CANCELLED", "CANCELED", "DELETED"}
STATUSES = TERMINAL | {"QUEUED", "PENDING", "CREATING", "PULLING_IMAGE", "RUNNING", "STOPPING"}
REQUEST_TIMEOUT = 15


def positive_number(value):
    number = float(value)
    if not math.isfinite(number) or number <= 0:
        raise ValueError("Limits must be finite positive numbers")
    return number


def valid_run_id(value):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{5,127}", value):
        raise ValueError("Invalid run ID")
    return value


def timestamp(value):
    if not isinstance(value, str):
        raise ValueError("Missing provider timestamp")
    date = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return date.replace(tzinfo=date.tzinfo or timezone.utc).timestamp()


def new_state(run_id, max_seconds, idle_seconds):
    return {
        "schema_version": 1,
        "run_id": valid_run_id(run_id),
        "max_seconds": positive_number(max_seconds),
        "idle_seconds": positive_number(idle_seconds),
        "verified": False,
        "created_at": None,
        "active_since": None,
        "last_progress_at": None,
        "latest_step": None,
        "status": None,
        "stop_reason": None,
        "stop_attempts": 0,
    }


def load_state(path, run_id, max_seconds, idle_seconds):
    expected = new_state(run_id, max_seconds, idle_seconds)
    if not path.exists():
        return expected
    saved = json.loads(path.read_text())
    for key in ("schema_version", "run_id", "max_seconds", "idle_seconds"):
        if saved.get(key) != expected[key]:
            raise ValueError("Saved state belongs to another run or uses different limits")
    if set(saved) - (set(expected) | {"last_checked_at"}):
        raise ValueError("Unexpected fields in controller state")
    return saved


def write_state(path, state):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as handle:
            temporary = Path(handle.name)
            json.dump(state, handle, indent=2, allow_nan=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def stop_reason(state, now):
    if not state["verified"] or state["status"] in TERMINAL:
        return None
    if state["stop_reason"]:
        return state["stop_reason"]
    if now >= state["created_at"] + state["max_seconds"]:
        return "wall_time_limit"
    last_progress = state["last_progress_at"]
    if last_progress is not None and now >= last_progress + state["idle_seconds"]:
        return "no_progress_limit"
    return None


def check_once(client, state, now, emit):
    """Read and, when due, stop only state['run_id']; return True at terminal status."""
    run_id = state["run_id"]
    endpoint = f"/rft/runs/{run_id}"
    now = max(now, state.get("last_checked_at", now))
    old_status, old_step = state["status"], state["latest_step"]
    try:
        run = client.get(endpoint, timeout=REQUEST_TIMEOUT)["run"]
        if run.get("id") != run_id or run.get("status") not in STATUSES:
            # Never act on a response for another run or an unknown lifecycle.
            raise ValueError("Unexpected run identity or status")
        created_at = timestamp(run.get("createdAt"))
        if state["created_at"] is not None and created_at != state["created_at"]:
            raise ValueError("Run creation time changed")
        state.update(verified=True, created_at=created_at, status=run["status"])
        if state["status"] in TERMINAL:
            state["last_checked_at"] = now
            emit({"event": "terminal", "run_id": run_id, "status": state["status"]})
            return True
        if state["status"] == "RUNNING" and state["active_since"] is None:
            state["active_since"] = min(now, timestamp(run["startedAt"])) if run.get("startedAt") else now
            state["last_progress_at"] = state["active_since"]
    except ValueError:
        # Identity checks are different from a temporary transport failure.
        emit({"event": "identity_check_failed", "run_id": run_id})
        raise
    except Exception as error:
        emit({"event": "api_error", "run_id": run_id, "operation": "read",
              "error_type": type(error).__name__})

    if state["verified"] and state["active_since"] is not None and not state["stop_reason"]:
        try:
            progress = client.get(endpoint + "/progress", timeout=REQUEST_TIMEOUT)
            step = progress.get("latestStep")
            if step is not None and (type(step) is not int or step < 0):
                raise ValueError("Invalid step value")
            if step is not None and (state["latest_step"] is None or step > state["latest_step"]):
                state["latest_step"] = step
                state["last_progress_at"] = now
        except Exception as error:
            emit({"event": "api_error", "run_id": run_id, "operation": "progress",
                  "error_type": type(error).__name__})

    state["last_checked_at"] = now
    reason = stop_reason(state, now)
    if reason:
        state["stop_reason"] = reason
        state["stop_attempts"] += 1
        try:
            client.request("PUT", endpoint + "/stop", timeout=REQUEST_TIMEOUT)
            emit({"event": "stop_requested", "run_id": run_id, "reason": reason,
                  "attempt": state["stop_attempts"]})
        except Exception as error:
            emit({"event": "api_error", "run_id": run_id, "operation": "stop",
                  "error_type": type(error).__name__})
        # An accepted stop request is not proof that GPU resources are released.
        # Continue polling and retry until the provider reports terminal status.
    elif old_status != state["status"] or old_step != state["latest_step"]:
        emit({"event": "progress", "run_id": run_id, "status": state["status"],
              "latest_step": state["latest_step"]})
    return False


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id", type=valid_run_id)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--max-hours", type=positive_number, default=8)
    parser.add_argument("--no-progress-minutes", type=positive_number, default=90)
    parser.add_argument("--poll-seconds", type=positive_number, default=30)
    args = parser.parse_args(argv)
    args.state.parent.mkdir(parents=True, exist_ok=True)

    def emit(event):
        print(json.dumps({"time": datetime.now(timezone.utc).isoformat(), **event}), flush=True)

    try:
        # One controller per state file. The persisted run ID also prevents reuse
        # of that state file for a different run after a controller restart.
        with args.state.with_suffix(args.state.suffix + ".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            state = load_state(args.state, args.run_id, args.max_hours * 3600,
                               args.no_progress_minutes * 60)
            from prime_cli.api.client import APIClient

            client = APIClient()
            emit({"event": "watch_started", "run_id": args.run_id,
                  "max_hours": args.max_hours, "no_progress_minutes": args.no_progress_minutes,
                  "limitation": "Requires this computer and network to remain available"})
            while True:
                done = check_once(client, state, time.time(), emit)
                write_state(args.state, state)
                if done:
                    return 0
                time.sleep(min(args.poll_seconds, 60))
    except KeyboardInterrupt:
        emit({"event": "watch_interrupted", "run_id": args.run_id,
              "run_stop_not_confirmed": True})
        return 130
    except Exception as error:
        emit({"event": "watch_failed", "run_id": args.run_id,
              "error_type": type(error).__name__, "run_stop_not_confirmed": True})
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
