"""Opus R1: exhaust the assembled component (all six pieces in, no piece yet pulled)
and report which pieces can ever be pulled first, i.e. which can settle last.
Also counts states and how many distinct pieces must move before each first pull.
Usage: python opus_component.py <line> [R] < file.jsonl
"""
import json
import sys
from collections import deque

from opus_certify import DIRS, Inst, disassembly_tree, ray_free

lines = sys.stdin.read().splitlines()
d = json.loads(lines[int(sys.argv[1]) - 1])
R = int(sys.argv[2]) if len(sys.argv) > 2 else 7
p = {n: {tuple(c) for c in cs} for n, cs in d['pieces'].items()}
I = Inst(p, R=R)
s0 = tuple((0, 0, 0) for _ in I.names)
seen = {s0}
q = deque([s0])
first_pull = {}
while q:
    s = q.popleft()
    pl = I.placed(s)
    pullable = [n for n in I.names for dn, dv in DIRS.items() if ray_free(pl, n, dv)]
    for n in pullable:
        first_pull[n] = first_pull.get(n, 0) + 1
    if pullable:
        continue  # do not expand past a pull-ready state
    for _, _, ns in I.neighbours(s):
        if ns not in seen:
            seen.add(ns)
            q.append(ns)
print(json.dumps({'R': R, 'component_states': len(seen),
                  'pull_ready_states_by_piece': first_pull,
                  'levels': disassembly_tree(I)['levels']}))
