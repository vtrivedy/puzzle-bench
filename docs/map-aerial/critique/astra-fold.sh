#!/usr/bin/env bash
set -euo pipefail
cd /workspace/fleet-map-aerial
export PATH="/home/box/.local/bin:$PATH"
PROMPT=$(cat docs/map-aerial/critique/PROMPT_ASTRA_FOLD.md)
codex exec -m gpt-6-astra --skip-git-repo-check -s read-only \
  -c 'model_reasoning_effort="high"' \
  "$PROMPT" \
  > docs/map-aerial/critique/astra-fold.out \
  2> docs/map-aerial/critique/astra-fold.err
echo EXIT:$? >> docs/map-aerial/critique/astra-fold.err
