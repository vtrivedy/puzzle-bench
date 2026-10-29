"""Opus R1: random search for frameless 6-piece burrs whose assembled state traps
every piece (wall-free single-piece translation), yet which come apart by
one-piece unit slides. Prints JSON lines for hits.

Usage: python opus_burr6_search.py <seed> <trials> [fill]
"""
from __future__ import annotations

import json
import random
import sys
from collections import deque

from opus_certify import DIRS, Inst, add, bb_disjoint, bbox, shift

# 2x2x6 sticks; central region [1..4]^3 is where sticks contend.
STICKS = {
    'X0': {(x, y, z) for x in range(6) for y in (2, 3) for z in (1, 2)},
    'X1': {(x, y, z) for x in range(6) for y in (2, 3) for z in (3, 4)},
    'Y0': {(x, y, z) for x in (1, 2) for y in range(6) for z in (2, 3)},
    'Y1': {(x, y, z) for x in (3, 4) for y in range(6) for z in (2, 3)},
    'Z0': {(x, y, z) for x in (2, 3) for y in (1, 2) for z in range(6)},
    'Z1': {(x, y, z) for x in (2, 3) for y in (3, 4) for z in range(6)},
}


def connected(cells):
    cells = set(cells)
    if not cells:
        return False
    s = next(iter(cells))
    seen = {s}
    q = [s]
    while q:
        c = q.pop()
        for d in DIRS.values():
            n = add(c, d)
            if n in cells and n not in seen:
                seen.add(n)
                q.append(n)
    return len(seen) == len(cells)


def random_burr(rng, fill):
    claim = {}
    for n, cs in STICKS.items():
        for c in cs:
            claim.setdefault(c, []).append(n)
    pieces = {n: set() for n in STICKS}
    for c, ns in claim.items():
        if len(ns) == 1:
            pieces[ns[0]].add(c)
        elif rng.random() < fill:
            pieces[rng.choice(ns)].add(c)
    # Keep each piece's largest component; dropped cells become voids (play).
    for n in pieces:
        pieces[n] = largest_component(pieces[n])
        if len(pieces[n]) < 10:
            return None
    return pieces


def largest_component(cells):
    cells = set(cells)
    best = set()
    while cells:
        s = cells.pop()
        comp = {s}
        q = [s]
        while q:
            c = q.pop()
            for d in DIRS.values():
                n = add(c, d)
                if n in cells:
                    cells.discard(n)
                    comp.add(n)
                    q.append(n)
        if len(comp) > len(best):
            best = comp
    return best


def first_removal(I: Inst, limit):
    """BFS (single-piece unit slides) to the first state where some piece's bbox is
    disjoint from every other piece's bbox. Returns (moves, states) or None."""
    s0 = tuple((0, 0, 0) for _ in I.names)
    dist = {s0: 0}
    q = deque([s0])
    while q:
        s = q.popleft()
        pl = I.placed(s)
        bbs = {n: bbox(c) for n, c in pl.items()}
        for n in I.names:
            if all(bb_disjoint(bbs[n], bbs[m]) for m in I.names if m != n):
                return dist[s], len(dist)
        if len(dist) > limit:
            return None
        for _, _, ns in I.neighbours(s):
            if ns not in dist:
                dist[ns] = dist[s] + 1
                q.append(ns)
    return 'stuck', len(dist)


def main():
    seed, trials = int(sys.argv[1]), int(sys.argv[2])
    fill = float(sys.argv[3]) if len(sys.argv) > 3 else 0.6
    rng = random.Random(seed)
    stats = {'gen': 0, 'all_trapped': 0, 'hits': 0}
    for t in range(trials):
        p = random_burr(rng, fill)
        if p is None:
            continue
        stats['gen'] += 1
        I = Inst(p, R=7)
        if any(I.escapes(n, R=8)[0] for n in I.names):
            continue
        stats['all_trapped'] += 1
        r = first_removal(I, 400_000)
        if r is None or r[0] == 'stuck':
            continue
        stats['hits'] += 1
        print(json.dumps({'seed': seed, 'trial': t, 'first_removal_moves': r[0],
                          'states': r[1],
                          'pieces': {n: sorted(c) for n, c in p.items()}}), flush=True)
    print(json.dumps({'stats': stats}), file=sys.stderr)


if __name__ == '__main__':
    main()
