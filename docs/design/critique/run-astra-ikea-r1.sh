#!/usr/bin/env bash
set -euo pipefail
cd /workspace/fleet-manual-build
export PATH="/home/box/.local/bin:$PATH"
PROMPT=$(cat /workspace/riyu-state/fleet/logs/astra-ikea-r1.prompt.txt)
echo START_ASTRA_IKEA_R1 $(date -Iseconds) | tee /workspace/riyu-state/fleet/logs/astra-ikea-r1.wrap.log
# danger-full-access so Astra can write the memo file (matches prior manual R3/R4)
codex exec -m gpt-6-astra --skip-git-repo-check -s danger-full-access \
  -c 'model_reasoning_effort="high"' \
  "$PROMPT" \
  > /workspace/riyu-state/fleet/logs/astra-ikea-r1.log 2>&1
ec=$?
echo EXIT:$ec END $(date -Iseconds) | tee -a /workspace/riyu-state/fleet/logs/astra-ikea-r1.wrap.log
exit $ec
