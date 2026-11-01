#!/usr/bin/env bash
# Cursor cloud-agent Build step ("install" in environment.json). Idempotent: runs
# on every Build, possibly over a prepared disk. Docs: https://cursor.com/docs/cloud-agent/setup
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"

# Pinned uv; Python 3.12 and packages from uv.lock.
export PATH="$HOME/.local/bin:$PATH"
[ "$(uv --version 2>/dev/null | cut -d' ' -f2)" = 0.13.1 ] || curl -LsSf https://astral.sh/uv/0.13.1/install.sh | sh
line='export PATH="$HOME/.local/bin:$PATH"'
grep -qxF "$line" ~/.bashrc 2>/dev/null || echo "$line" >> ~/.bashrc

PIN_ALLOW_DIRTY=1 bash .cursor/pin.sh # locked, non-editable install + provenance check
uv run --no-sync puzzlebench check
