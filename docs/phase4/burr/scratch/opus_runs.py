"""Opus R1: summarize climb hits by witness runs (piece+direction segments)."""
import json
import sys

from opus_certify import Inst, blocks_of, disassembly_tree

for line in sys.stdin:
    d = json.loads(line)
    p = {n: {tuple(c) for c in cs} for n, cs in d['pieces'].items()}
    t = disassembly_tree(Inst(p, R=7))
    runs = blocks_of(t['witness'])
    first = []
    for n, dn, k in runs:
        first.append(f'{n}{dn}x{k}')
        if 'PULL' in dn:
            break
    pieces_moved = {r.split('+')[0].split('-')[0] for r in first[:-1]}
    print(d['seed'], d['trial'], t['levels'], 'runs_before_first_pull', len(first) - 1,
          'pieces', len(pieces_moved), ' '.join(first))
