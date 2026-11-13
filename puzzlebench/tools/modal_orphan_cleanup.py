#!/usr/bin/env python3
"""List (and optionally terminate) Harbor Modal sandboxes with no local job dir.

Default is dry-run. Pass --apply to terminate orphans only.

Orphans are sandboxes tagged harbor.managed=true whose harbor.session_id
trial stem (e.g. real-pail-blind-14__DugzxVv) is not present under any of the
given --jobs-dir roots. Active trials whose job folders still exist are never
touched.

Examples:
  python puzzlebench/tools/modal_orphan_cleanup.py \\
      --jobs-dir /workspace/puzzle-extend/jobs \\
      --jobs-dir /workspace/riyu-state/runs/kicklab/jobs
  python puzzlebench/tools/modal_orphan_cleanup.py --jobs-dir ... --apply
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path


def _app_id() -> str:
    import modal

    app = modal.App.lookup("__harbor__", create_if_missing=False)
    return app.app_id


def _list_sandboxes():
    import modal

    app_id = _app_id()
    return list(modal.Sandbox.list(app_id=app_id))


def _trial_stem(session_id: str) -> str:
    # harbor.session_id looks like "<task>__<id>__env"
    if session_id.endswith("__env"):
        return session_id[: -len("__env")]
    return session_id


def _known_trial_dirs(jobs_dirs: list[Path]) -> set[str]:
    known: set[str] = set()
    for root in jobs_dirs:
        if not root.is_dir():
            continue
        for job in root.iterdir():
            if not job.is_dir():
                continue
            for child in job.iterdir():
                if child.is_dir() and "__" in child.name:
                    known.add(child.name)
    return known


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--jobs-dir",
        action="append",
        type=Path,
        required=True,
        help="Local Harbor jobs root (repeatable). Trial dirs look like task__id.",
    )
    p.add_argument(
        "--apply",
        action="store_true",
        help="Terminate orphan sandboxes. Without this flag, only list.",
    )
    p.add_argument(
        "--include-untagged",
        action="store_true",
        help="Also consider sandboxes lacking harbor.managed tags (off by default).",
    )
    args = p.parse_args(argv)

    known = _known_trial_dirs(args.jobs_dir)
    print(f"known local trial dirs: {len(known)}")
    for d in args.jobs_dir:
        print(f"  jobs-dir {d} exists={d.is_dir()}")

    sandboxes = _list_sandboxes()
    print(f"live __harbor__ sandboxes: {len(sandboxes)}")

    active = []
    orphans = []
    other = []
    for sb in sandboxes:
        tags = sb.get_tags() or {}
        session = tags.get("harbor.session_id", "")
        env_name = tags.get("harbor.environment_name", "")
        managed = tags.get("harbor.managed") == "true"
        stem = _trial_stem(session) if session else ""
        row = {
            "object_id": sb.object_id,
            "env": env_name,
            "session": session,
            "stem": stem,
            "managed": managed,
            "sb": sb,
        }
        if not managed and not args.include_untagged:
            other.append(row)
            continue
        if stem and stem in known:
            active.append(row)
        else:
            orphans.append(row)

    def _show(label, rows):
        print(f"\n{label} ({len(rows)}):")
        for r in rows:
            print(f"  {r['object_id']}  env={r['env']}  session={r['session']}")

    _show("ACTIVE (have local job dir — will not touch)", active)
    _show("ORPHANS (no local job dir)", orphans)
    if other:
        _show("OTHER (untagged; ignored)", other)

    if not args.apply:
        print("\nDry-run only. Re-run with --apply to terminate ORPHANS.")
        return 0

    if not orphans:
        print("\nNothing to terminate.")
        return 0

    print(f"\nTerminating {len(orphans)} orphan(s)...")
    for r in orphans:
        try:
            r["sb"].terminate()
            print(f"  terminated {r['object_id']}")
        except Exception as e:
            print(f"  FAILED {r['object_id']}: {e}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
