#!/usr/bin/env bash
set -euo pipefail
cd /workspace/fleet-map-aerial
export PATH="/home/box/.local/bin:$PATH"
PROMPT=$(cat docs/map-aerial/critique/PROMPT_HARDEN_R2.md)
codex exec -m gpt-6-astra --skip-git-repo-check -s read-only \
  -c 'model_reasoning_effort="high"' \
  "$PROMPT" \
  > docs/map-aerial/critique/astra-harden-r2.out \
  2> docs/map-aerial/critique/astra-harden-r2.err
echo EXIT:$? >> docs/map-aerial/critique/astra-harden-r2.err
