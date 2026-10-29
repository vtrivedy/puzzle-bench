#!/usr/bin/env bash
set -euo pipefail
cd /workspace/fleet-manual-build
export PATH="/home/box/.local/bin:$PATH"
PROMPT=$(cat /workspace/riyu-state/fleet/logs/opus-ikea-r1.prompt.txt)
echo START_OPUS_IKEA_R1_WAIT $(date -Iseconds) | tee /workspace/riyu-state/fleet/logs/opus-ikea-r1.wrap.log
flock /workspace/riyu-state/locks/claude.lock bash -c '
  echo GOT_LOCK $(date -Iseconds) | tee -a /workspace/riyu-state/fleet/logs/opus-ikea-r1.wrap.log
  claude -p --model claude-opus-5-5 --dangerously-skip-permissions "$(cat /workspace/riyu-state/fleet/logs/opus-ikea-r1.prompt.txt)" \
    > /workspace/riyu-state/fleet/logs/opus-ikea-r1.log 2>&1
  ec=$?
  echo EXIT:$ec END $(date -Iseconds) | tee -a /workspace/riyu-state/fleet/logs/opus-ikea-r1.wrap.log
  # If claude wrote to stdout only, copy into the critique path if missing
  if [[ ! -f docs/design/critique/opus-ikea-r1.md ]] && [[ -s /workspace/riyu-state/fleet/logs/opus-ikea-r1.log ]]; then
    # Prefer extracting if the log IS the memo; else leave for human
    cp /workspace/riyu-state/fleet/logs/opus-ikea-r1.log docs/design/critique/opus-ikea-r1.md || true
  fi
  exit $ec
'
