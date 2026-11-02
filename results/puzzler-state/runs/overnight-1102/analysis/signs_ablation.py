#!/usr/bin/env python3
"""Check whether sealed gains are driven only by match-signs-contour."""
from __future__ import annotations
import argparse, json, random
from collections import defaultdict
from pathlib import Path

SIGNS = "match-signs-contour"

def oriented(ep):
    o = ep.get("oriented")
    if o is None:
        o = ep.get("oriented_accuracy")
    if o is None:
        o = ep.get("reward")
    return float(o or 0.0)

def load(path):
    raw = json.loads(Path(path).read_text())
    return raw["episodes"] if isinstance(raw, dict) and "episodes" in raw else raw

def boot_mean(vals, n_boot=10000, seed=0):
    if not vals:
        return {"mean": None, "ci95": [None, None], "n": 0}
    n = len(vals); mean = sum(vals)/n
    rng = random.Random(seed)
    boots = sorted(sum(vals[rng.randrange(n)] for _ in range(n))/n for _ in range(n_boot))
    return {"mean": mean, "ci95": [boots[250], boots[9749]], "n": n}

def paired(base, treat, exclude_signs=False):
    bb, tb = defaultdict(list), defaultdict(list)
    for e in base:
        tid = e.get("task") or e.get("task_id")
        if exclude_signs and tid == SIGNS: continue
        bb[tid].append(e)
    for e in treat:
        tid = e.get("task") or e.get("task_id")
        if exclude_signs and tid == SIGNS: continue
        tb[tid].append(e)
    deltas = []
    for tid in sorted(set(bb) & set(tb)):
        n = min(len(bb[tid]), len(tb[tid]))
        for i in range(n):
            deltas.append(oriented(tb[tid][i]) - oriented(bb[tid][i]))
    return boot_mean(deltas, seed=7), sorted(set(bb)&set(tb)), len(deltas)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--treat", action="append", default=[])
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    base = load(args.base)
    out = {"signs_task": SIGNS}
    for spec in args.treat:
        label, path = spec.split("=", 1)
        treat = load(path)
        # per-task means
        def per(eps):
            d=defaultdict(list)
            for e in eps:
                d[e.get("task") or e.get("task_id")].append(oriented(e))
            return {k: sum(v)/len(v) for k,v in sorted(d.items())}
        full, tasks, n = paired(base, treat, exclude_signs=False)
        nosigns, tasks2, n2 = paired(base, treat, exclude_signs=True)
        out[label] = {
            "per_task_base": per(base),
            "per_task_treat": per(treat),
            "paired_all": {"oriented_delta": full, "n_pairs": n, "tasks": tasks},
            "paired_excluding_signs": {"oriented_delta": nosigns, "n_pairs": n2, "tasks": tasks2},
            "signs_dominates_hint": (
                full["mean"] is not None and nosigns["mean"] is not None
                and abs(full["mean"]) > 1e-6
                and abs(nosigns["mean"]) < 0.5 * abs(full["mean"])
            ),
        }
    Path(args.out).write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps(out, indent=2)[:2500])

if __name__ == "__main__":
    main()
