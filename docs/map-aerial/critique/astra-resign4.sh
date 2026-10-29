#!/usr/bin/env bash
set -euo pipefail
cd /workspace/fleet-map-aerial
export PATH="/home/box/.local/bin:$PATH"
PROMPT=$(cat docs/map-aerial/critique/PROMPT_ASTRA_RESIGN4.md)
codex exec -m gpt-6-astra --skip-git-repo-check -s read-only \
  -c 'model_reasoning_effort="high"' \
  "$PROMPT

---
EVIDENCE A (visual_uniqueness.md head + decoy+inland summary):
$(head -80 docs/map-aerial/audit_harden/visual_uniqueness.md)

---
EVIDENCE B (competitive rulings extracted):
$(python3 - <<'PY'
import json
d=json.load(open('docs/map-aerial/audit_harden/visual_uniqueness.json'))
print('blocker', d['visual_blocker_cleared'], 'decoy_comp', d['decoy_competitive_ruled_count'], '/6 inland', d['inland_all_discriminated'])
for row in d['decoy_window_reject']:
    print(row['id'], 'comp_ruled', row['competitive_all_ruled'])
    for r in row['rulings']:
        if r['score'] >= row['competitive_thresh']:
            print(' ', r['cell'], f\"s={r['score']:.3f}\", r['ruling'][:220])
print('INLAND named diffs (no L2):')
for row in d['inland_discriminative']:
    print(row.get('id'))
    for r in row['rulings']:
        print(' ', r['empty_cell'], r['diffs'][:2])
PY
)

Spot-check PNGs: docs/map-aerial/audit_harden/winreject_P006_a.png, winreject_P009_a.png, winreject_P013_a.png, inland_disc_P003.png, landmark_P001.png, landmark_P008.png." \
  > docs/map-aerial/critique/astra-resign4.out \
  2> docs/map-aerial/critique/astra-resign4.err
echo EXIT:$? >> docs/map-aerial/critique/astra-resign4.err
