#!/bin/bash
cd /workspace/jigsaw-bench-c0-calibration
source .venv/bin/activate
exec python3 /workspace/puzzler-state/runs/overnight-1102/analysis/finalize_after_e1.py
