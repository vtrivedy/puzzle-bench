"""Opus R1: wall-free exact certifier for fixture-free burr candidates.

Pieces are given as global voxel sets at their goal pose (orientations fixed).
No fixture, no workspace walls: the only obstacles are other pieces. Offsets are
bounded by a radius R purely to keep the search finite; a piece whose bbox is
disjoint from every other piece's bbox counts as separated, and results are
re-run at a larger R to check they do not depend on it.

Usage: python -I opus_certify.py <instance_name> [R]
"""
from __future__ import annotations

import heapq
import json
import sys
from collections import deque
from itertools import combinations

DIRS = {'+x': (1, 0, 0), '-x': (-1, 0, 0), '+y': (0, 1, 0),
        '-y': (0, -1, 0), '+z': (0, 0, 1), '-z': (0, 0, -1)}


def add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def shift(cells, o):
    return {add(c, o) for c in cells}


def bbox(cells):
    xs, ys, zs = zip(*cells)
    return (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs))


def bb_disjoint(a, b):
    (amn, amx), (bmn, bmx) = a, b
    return any(amx[i] < bmn[i] or bmx[i] < amn[i] for i in range(3))


class Inst:
    def __init__(self, pieces: dict[str, set], R: int):
        self.names = sorted(pieces)
        self.cells = {n: frozenset(pieces[n]) for n in self.names}
        self.R = R
        allc = set()
        for n in self.names:
            assert not (allc & self.cells[n]), f'overlap at goal: {n}'
            allc |= self.cells[n]
        self.target = frozenset(allc)

    # ---- state = tuple of offsets, one per piece (absolute; no normalisation) ----
    def placed(self, state):
        return {n: shift(self.cells[n], o) for n, o in zip(self.names, state)}

    def legal(self, state):
        seen = set()
        for c in self.placed(state).values():
            if seen & c:
                return False
            seen |= c
        return True

    def separated(self, state):
        bbs = [bbox(c) for c in self.placed(state).values()]
        return all(bb_disjoint(a, b) for a, b in combinations(bbs, 2))

    def neighbours(self, state, axes='xyz'):
        occ = {}
        for i, (n, o) in enumerate(zip(self.names, state)):
            for c in shift(self.cells[n], o):
                occ[c] = i
        for i, n in enumerate(self.names):
            o = state[i]
            for dname, d in DIRS.items():
                if dname[1] not in axes:
                    continue
                no = add(o, d)
                if max(abs(v) for v in no) > self.R:
                    continue
                ok = all(occ.get(add(c, no), i) == i for c in self.cells[n])
                if ok:
                    yield i, dname, state[:i] + (no,) + state[i + 1:]

    # ---- single-piece arbitrary-path escape with others fixed at goal ----
    def escapes(self, name, R=None):
        R = R or self.R
        others = set().union(*(self.cells[m] for m in self.names if m != name))
        obb = bbox(others)
        own = self.cells[name]
        start = (0, 0, 0)
        seen = {start}
        q = deque([start])
        while q:
            o = q.popleft()
            if bb_disjoint(bbox(shift(own, o)), obb):
                return True, len(seen)
            for d in DIRS.values():
                no = add(o, d)
                if no in seen or max(abs(v) for v in no) > R:
                    continue
                if any(add(c, no) in others for c in own):
                    continue
                seen.add(no)
                q.append(no)
        return False, len(seen)

    # ---- disassembly searches (reverse of assembly; unit slides are reversible) ----
    def bfs_disassemble(self, axes='xyz', limit=3_000_000):
        s0 = tuple((0, 0, 0) for _ in self.names)
        prev = {s0: None}
        q = deque([s0])
        while q:
            s = q.popleft()
            if self.separated(s):
                path = []
                while prev[s] is not None:
                    ps, i, d = prev[s]
                    path.append((self.names[i], d))
                    s = ps
                return {'solvable': True, 'moves': len(path), 'route': path[::-1],
                        'states': len(prev)}
            if len(prev) > limit:
                return {'solvable': None, 'states': len(prev)}
            for i, d, ns in self.neighbours(s, axes):
                if ns not in prev:
                    prev[ns] = (s, i, d)
                    q.append(ns)
        return {'solvable': False, 'states': len(prev)}

    def min_blocks(self, limit=3_000_000):
        """Minimum number of maximal same-piece segments over all disassemblies."""
        s0 = tuple((0, 0, 0) for _ in self.names)
        dist = {(s0, -1): 0}
        pq = [(0, 0, s0, -1)]
        tie = 0
        while pq:
            b, _, s, last = heapq.heappop(pq)
            if dist.get((s, last)) != b:
                continue
            if self.separated(s):
                return {'min_blocks': b, 'states': len(dist)}
            if len(dist) > limit:
                return {'min_blocks': None, 'states': len(dist)}
            for i, d, ns in self.neighbours(s):
                nb = b + (i != last)
                if nb < dist.get((ns, i), 1 << 30):
                    dist[(ns, i)] = nb
                    tie += 1
                    heapq.heappush(pq, (nb, tie, ns, i))
        return {'min_blocks': None, 'states': len(dist), 'unsolvable': True}

    # ---- exact covers of the target occupancy, fixed orientations ----
    def covers(self):
        tgt = self.target
        tmin, tmax = bbox(tgt)
        opts = {}
        for n in self.names:
            c = self.cells[n]
            mn, mx = bbox(c)
            res = []
            for dx in range(tmin[0] - mn[0], tmax[0] - mx[0] + 1):
                for dy in range(tmin[1] - mn[1], tmax[1] - mx[1] + 1):
                    for dz in range(tmin[2] - mn[2], tmax[2] - mx[2] + 1):
                        s = shift(c, (dx, dy, dz))
                        if s <= tgt:
                            res.append(((dx, dy, dz), frozenset(s)))
            opts[n] = res
        out = []

        def rec(k, used, chosen):
            if k == len(self.names):
                if used == tgt:
                    out.append(dict(chosen))
                return
            n = self.names[k]
            for o, s in opts[n]:
                if not (s & used):
                    chosen[n] = o
                    rec(k + 1, used | s, chosen)
                    del chosen[n]
        rec(0, frozenset(), {})
        return out


def ray_free(cells_by_piece, name, d):
    """Exact straight pull: no other voxel lies ahead of `name` along direction d."""
    i = [k for k in range(3) if d[k]][0]
    sgn = d[i]
    j, k = [a for a in range(3) if a != i]
    back = {}  # rearmost own voxel per line; anything of others ahead of it blocks
    for c in cells_by_piece[name]:
        key = (c[j], c[k])
        v = c[i] * sgn
        back[key] = min(back.get(key, v), v)
    for m, cs in cells_by_piece.items():
        if m == name:
            continue
        for c in cs:
            f = back.get((c[j], c[k]))
            if f is not None and c[i] * sgn > f:
                return False
    return True


def disassembly_tree(I: Inst, axes='xyz', limit=2_000_000):
    """Burr-style disassembly: BFS (one piece, one unit slide per move) until some
    piece has an exact straight pull along an allowed axis; remove it; recurse on
    the rest from that state. Returns per-removal levels and the full witness."""
    names = list(I.names)
    offs = {n: (0, 0, 0) for n in names}
    levels, witness, total_states = [], [], 0
    while len(names) > 1:
        sub = Inst({n: shift(I.cells[n], offs[n]) for n in names}, I.R)
        s0 = tuple((0, 0, 0) for _ in sub.names)
        prev = {s0: None}
        q = deque([s0])
        found = None
        while q and found is None:
            s = q.popleft()
            pl = sub.placed(s)
            for n in sub.names:
                for dname, d in DIRS.items():
                    if dname[1] in axes and ray_free(pl, n, d):
                        found = (s, n, dname)
                        break
                if found:
                    break
            if found or len(prev) > limit:
                break
            for i, dn, ns in sub.neighbours(s, axes):
                if ns not in prev:
                    prev[ns] = (s, i, dn)
                    q.append(ns)
        total_states += len(prev)
        if found is None:
            return {'solvable': None if len(prev) > limit else False,
                    'levels': levels, 'states': total_states,
                    'stuck_with': sub.names}
        s, n, dname = found
        path = []
        while prev[s] is not None:
            ps, i, dn = prev[s]
            path.append((sub.names[i], dn))
            s = ps
        path.reverse()
        levels.append(len(path))
        witness += path + [(n, dname + ' PULL')]
        for (pn, dn) in path:
            offs[pn] = add(offs[pn], DIRS[dn])
        names.remove(n)
    return {'solvable': True, 'levels': levels, 'states': total_states,
            'witness': witness}


def blocks_of(route):
    segs = []
    for n, d in route:
        if segs and segs[-1][0] == n and segs[-1][1] == d:
            segs[-1][2] += 1
        else:
            segs.append([n, d, 1])
    return segs


def report(pieces, R):
    I = Inst(pieces, R)
    out = {'R': R, 'sizes': {n: len(I.cells[n]) for n in I.names},
           'target_cells': len(I.target)}
    cov = I.covers()
    out['n_covers'] = len(cov)
    out['escape'] = {n: I.escapes(n)[0] for n in I.names}
    full = disassembly_tree(I)
    out['disassembly'] = {k: v for k, v in full.items() if k != 'witness'}
    if full.get('witness'):
        out['witness_runs'] = [f'{n}{d}x{k}' for n, d, k in blocks_of(full['witness'])]
    for ax in 'xyz':
        rest = ''.join(a for a in 'xyz' if a != ax)
        out[f'solvable_without_{ax}'] = disassembly_tree(I, axes=rest)['solvable']
    if len(I.names) <= 3:
        out.update(I.min_blocks())
    return out


if __name__ == '__main__':
    from opus_instances import INSTANCES
    name = sys.argv[1]
    R = int(sys.argv[2]) if len(sys.argv) > 2 else 8
    print(json.dumps(report(INSTANCES[name](), R), indent=1))
