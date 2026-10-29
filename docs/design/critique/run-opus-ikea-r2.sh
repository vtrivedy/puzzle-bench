#!/usr/bin/env bash
set -euo pipefail
cd /workspace/fleet-manual-build
export PATH="/home/box/.local/bin:$PATH"
echo START_OPUS_IKEA_R2_WAIT $(date -Iseconds) | tee /workspace/riyu-state/fleet/logs/opus-ikea-r2.wrap.log
flock /workspace/riyu-state/locks/claude.lock bash -c '
  echo GOT_LOCK $(date -Iseconds) | tee -a /workspace/riyu-state/fleet/logs/opus-ikea-r2.wrap.log
  claude -p --model claude-opus-5-5 --dangerously-skip-permissions "$(cat /workspace/riyu-state/fleet/logs/opus-ikea-r2.prompt.txt)" \
    > /workspace/riyu-state/fleet/logs/opus-ikea-r2.log 2>&1
  ec=$?
  echo EXIT:$ec END $(date -Iseconds) | tee -a /workspace/riyu-state/fleet/logs/opus-ikea-r2.wrap.log
  if [[ ! -f docs/design/critique/opus-ikea-r2.md ]] && [[ -s /workspace/riyu-state/fleet/logs/opus-ikea-r2.log ]]; then
    cp /workspace/riyu-state/fleet/logs/opus-ikea-r2.log docs/design/critique/opus-ikea-r2.md || true
  fi
  exit $ec
'
