#!/bin/bash
set -euo pipefail
cd /workspace/fleet-map-aerial
flock /workspace/riyu-state/locks/claude.lock \
  claude -p --model claude-opus-5-5 --effort high --dangerously-skip-permissions \
  "$(cat docs/map-aerial/critique/PROMPT_R1.md)" \
  > docs/map-aerial/critique/opus-r1.out 2> docs/map-aerial/critique/opus-r1.err
