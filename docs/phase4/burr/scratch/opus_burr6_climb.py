"""Opus R1: hill-climb 6-piece burrs toward deeper disassembly levels.

Fitness = (first-pull level, total prep moves). Constraints kept at every step:
all six pieces wall-free trapped, unique cover, full single-piece disassembly.
Usage: python opus_burr6_climb.py <seed> <seconds> < seeds.jsonl
"""
from __future__ import annotations

import json
import random
import sys
import time

from opus_burr6_search import STICKS, largest_component
from opus_certify import Inst, disassembly_tree

CLAIM = {}
for _n, _cs in STICKS.items():
    for _c in _cs:
        CLAIM.setdefault(_c, []).append(_n)
CONTENDED = sorted(c for c, ns in CLAIM.items() if len(ns) > 1)


def evaluate(pieces):
    if any(len(p) < 10 for p in pieces.values()):
        return None
    I = Inst(pieces, R=7)
    if any(I.escapes(n, R=8)[0] for n in I.names):
        return None
    t = disassembly_tree(I, limit=300_000)
    if not t['solvable']:
        return None
    if len(I.covers()) != 1:
        return None
    return (t['levels'][0], sum(t['levels'])), t


def mutate(rng, pieces):
    owner = {c: n for n, cs in pieces.items() for c in cs}
    new = {n: set(cs) for n, cs in pieces.items()}
    for _ in range(rng.randint(1, 3)):
        c = rng.choice(CONTENDED)
        cur = owner.get(c)
        if cur:
            new[cur].discard(c)
        choice = rng.choice(CLAIM[c] + [None])
        if choice:
            new[choice].add(c)
            owner[c] = choice
        else:
            owner.pop(c, None)
    for n in new:
        new[n] = largest_component(new[n] | {c for c in STICKS[n] if len(CLAIM[c]) == 1})
    return new


def main():
    seed, budget = int(sys.argv[1]), float(sys.argv[2])
    rng = random.Random(seed)
    pool = []
    for line in sys.stdin:
        d = json.loads(line)
        p = {n: {tuple(c) for c in cs} for n, cs in d['pieces'].items()}
        e = evaluate(p)
        if e:
            pool.append((e[0], p))
    best_fit, best = max(pool, key=lambda t: t[0])
    cur_fit, cur = best_fit, best
    t0 = time.time()
    while time.time() - t0 < budget:
        cand = mutate(rng, cur)
        e = evaluate(cand)
        if e is None:
            continue
        if e[0] >= cur_fit:
            cur_fit, cur = e[0], cand
            if e[0] > best_fit:
                best_fit, best = e[0], cand
                print(json.dumps({'seed': seed, 'trial': f'climb{int(time.time()-t0)}',
                                  'fitness': best_fit, 'levels': e[1]['levels'],
                                  'pieces': {n: sorted(c) for n, c in best.items()}}),
                      flush=True)


if __name__ == '__main__':
    main()
