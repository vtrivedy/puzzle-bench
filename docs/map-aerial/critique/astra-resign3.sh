#!/usr/bin/env bash
set -euo pipefail
cd /workspace/fleet-map-aerial
export PATH="/home/box/.local/bin:$PATH"
PROMPT=$(cat docs/map-aerial/critique/PROMPT_ASTRA_RESIGN3.md)
codex exec -m gpt-6-astra --skip-git-repo-check -s read-only \
  -c 'model_reasoning_effort="high"' \
  "$PROMPT

---
EVIDENCE A (landmark_uniqueness.md):
$(cat docs/map-aerial/audit_harden/landmark_uniqueness.md)

---
EVIDENCE B (visual_uniqueness.md):
$(cat docs/map-aerial/audit_harden/visual_uniqueness.md)

---
EVIDENCE C (visual_uniqueness.json summary fields):
$(python3 -c "import json;d=json.load(open('docs/map-aerial/audit_harden/visual_uniqueness.json'));print({k:d[k] for k in d if k!='decoy_window_reject' and k!='inland_discriminative' and k!='true_ncc_diagnostic'})")

Spot-check PNGs under docs/map-aerial/audit_harden/: landmark_P001.png, landmark_P008.png, inland_disc_P001.png, winreject_P009_a.png, winreject_P006_a.png, corrcheck_P001.png." \
  > docs/map-aerial/critique/astra-resign3.out \
  2> docs/map-aerial/critique/astra-resign3.err
echo EXIT:$? >> docs/map-aerial/critique/astra-resign3.err
