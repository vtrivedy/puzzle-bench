#!/usr/bin/env python3
"""Extract episode JSON lines from modal follow logs into episodes.json."""
from __future__ import annotations
import argparse, json, re
from pathlib import Path

PAT = re.compile(r'\{[^{}]*"i"\s*:\s*\d+[^{}]*"task"[^{}]*\}')

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("log")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    text = Path(args.log).read_text(errors="replace")
    eps = []
    seen = set()
    for m in PAT.finditer(text):
        try:
            ep = json.loads(m.group(0))
        except json.JSONDecodeError:
            continue
        key = (ep.get("i"), ep.get("task"), ep.get("reward"), ep.get("elapsed"))
        if key in seen:
            continue
        seen.add(key)
        eps.append(ep)
    eps.sort(key=lambda e: e.get("i", 0))
    Path(args.out).write_text(json.dumps({"n": len(eps), "episodes": eps}, indent=2) + "\n")
    print(f"wrote {len(eps)} episodes → {args.out}")

if __name__ == "__main__":
    main()
