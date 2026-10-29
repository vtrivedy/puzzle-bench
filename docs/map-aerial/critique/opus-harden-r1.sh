#!/usr/bin/env bash
set -euo pipefail
cd /workspace/fleet-map-aerial
export PATH="/home/box/.local/bin:$PATH"
PROMPT=$(cat docs/map-aerial/critique/PROMPT_HARDEN.md)
# write a short memo then release — flock only around the claude call
flock /workspace/riyu-state/locks/claude.lock \
  claude -p --model claude-opus-5-5 --permission-mode bypassPermissions "$PROMPT" \
  > docs/map-aerial/critique/opus-harden-r1.out \
  2> docs/map-aerial/critique/opus-harden-r1.err
echo EXIT:$? >> docs/map-aerial/critique/opus-harden-r1.err
