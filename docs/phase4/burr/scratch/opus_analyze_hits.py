"""Opus R1: full certificate report for burr6 search hits (JSONL on stdin)."""
import json
import sys

from opus_certify import report

R = int(sys.argv[1]) if len(sys.argv) > 1 else 7
for line in sys.stdin:
    d = json.loads(line)
    pieces = {n: {tuple(c) for c in cs} for n, cs in d['pieces'].items()}
    r = report(pieces, R)
    r['id'] = f"s{d['seed']}t{d['trial']}"
    print(json.dumps(r), flush=True)
