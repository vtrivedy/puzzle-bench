"""Run clocks and a small, standalone supervisor for installed CLI agents.

The supervisor is copied into the task sandbox. It needs only Python's standard
library and stops the CLI process group before Harbor collects its files.
"""
import argparse
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import signal
import subprocess
import sys
import time


def utc(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat(timespec='seconds')


def validate_budget(value):
    if value is not None and (type(value) not in (int, float) or
                              not math.isfinite(value) or value <= 0):
        raise ValueError('time_budget_sec must be a finite positive number')
    return value


class RunClock:
    def __init__(self, budget_sec):
        self.budget = validate_budget(budget_sec)
        self.started = time.monotonic()
        self.started_epoch = time.time()

    def snapshot(self):
        elapsed = time.monotonic() - self.started
        return {
            'time_budget_sec': self.budget,
            'current_time_utc': utc(self.started_epoch + elapsed),
            'deadline_utc': utc(self.started_epoch + self.budget) if self.budget else None,
            'deadline_epoch': self.started_epoch + self.budget if self.budget else None,
            'elapsed_sec': round(elapsed, 3),
            'remaining_sec': max(0, round(self.budget - elapsed, 3)) if self.budget else None,
        }

    def text(self):
        return 'Run clock: ' + json.dumps(self.snapshot())


def clock_from_file(path):
    state = json.loads(path.read_text())
    now = time.time()
    if state['deadline_epoch'] is None:
        return {**state, 'current_time_utc': utc(now)}
    return {**state, 'current_time_utc': utc(now),
            'elapsed_sec': round(now - state['deadline_epoch'] + state['time_budget_sec'], 3),
            'remaining_sec': max(0, round(state['deadline_epoch'] - now, 3))}


def _kill_group(pid):
    try:
        if pid > 1:
            os.killpg(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def _adopt_children():
    if sys.platform == 'linux':
        # Adopt orphaned grandchildren, including tools which start a new
        # process group. They must not keep changing answers after timeout.
        import ctypes
        libc = ctypes.CDLL(None, use_errno=True)
        if libc.prctl(36, 1, 0, 0, 0) != 0:  # PR_SET_CHILD_SUBREAPER
            raise OSError(ctypes.get_errno(), 'Cannot supervise detached tools')


def _descendants():
    parents = {}
    for path in Path('/proc').glob('[0-9]*/stat'):
        try:
            parents[int(path.parent.name)] = int(path.read_text().rsplit(')', 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            continue  # The process may have exited while /proc was read.
    found = {os.getpid()}
    while True:
        children = {pid for pid, parent in parents.items() if parent in found} - found
        if not children:
            return found - {os.getpid()}
        found.update(children)


def _stop_children():
    if sys.platform != 'linux':
        return
    frozen = set()
    while True:
        children = _descendants() - frozen
        if not children:
            break
        for pid in children:
            try:
                os.kill(pid, signal.SIGSTOP)
            except ProcessLookupError:
                pass
        frozen.update(children)
    for pid in frozen:
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def stop_process(state):
    # The marker also stops a launch whose remote exec arrives after cancellation.
    state.with_suffix('.stop').touch()
    time.sleep(0.2)
    pidfile = state.with_suffix('.pid')
    try:
        pid = int(pidfile.read_text())
    except FileNotFoundError:
        return
    else:
        _kill_group(pid)
        end = time.monotonic() + 5
        while pidfile.exists() and time.monotonic() < end:
            time.sleep(.05)
        if pidfile.exists():
            raise RuntimeError('CLI supervisor did not finish cleanup')


def run_process(state, command):
    stopped = state.with_suffix('.stop')
    remaining = clock_from_file(state)['remaining_sec']
    if stopped.exists() or (remaining is not None and remaining <= 0):
        return 124
    deadline = time.monotonic() + remaining if remaining is not None else math.inf
    _adopt_children()
    process = subprocess.Popen(['bash', '-o', 'pipefail', '-c', command], start_new_session=True)
    try:
        temporary = state.with_suffix('.pid.tmp')
        temporary.write_text(str(process.pid))
        temporary.replace(state.with_suffix('.pid'))
        while True:
            if stopped.exists() or time.monotonic() >= deadline:
                return 124
            code = process.poll()
            if code is not None:
                return code
            time.sleep(min(0.1, max(0, deadline - time.monotonic())))
    finally:
        _stop_children()
        _kill_group(process.pid)
        process.wait()
        state.with_suffix('.pid').unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['clock', 'run', 'stop'])
    parser.add_argument('state', type=Path)
    parser.add_argument('command', nargs='?')
    args = parser.parse_args()
    if args.action == 'clock':
        print(json.dumps(clock_from_file(args.state)))
    elif args.action == 'stop':
        stop_process(args.state)
    else:
        if args.command is None:
            parser.error('run needs a command')
        raise SystemExit(run_process(args.state, args.command))


if __name__ == '__main__':
    main()
