#!/bin/bash
set -euo pipefail
OUT=/workspace/puzzler-state/runs/overnight-1102/launch18
cd /workspace/jigsaw-bench-c0-calibration
# Pull key artifacts (not full merged weights)
modal volume get jigsaw-c0-calibration grpo_smoke/Qwen_Qwen3.5-9B/report.json $OUT/from_vol/report.json || true
modal volume get jigsaw-c0-calibration grpo_smoke/Qwen_Qwen3.5-9B/sync_proof.json $OUT/from_vol/sync_proof.json || true
modal volume get jigsaw-c0-calibration grpo_smoke/Qwen_Qwen3.5-9B/vision_deltas.json $OUT/from_vol/vision_deltas.json || true
# adapter sha only
modal volume get jigsaw-c0-calibration grpo_smoke/Qwen_Qwen3.5-9B/adapter_trained/ADAPTER_SHA256 $OUT/from_vol/ADAPTER_SHA256 || true
# probe jsons (small)
mkdir -p $OUT/from_vol/probes
for s in base post_adapter $(seq 1 12); do
  modal volume get jigsaw-c0-calibration grpo_smoke/Qwen_Qwen3.5-9B/probe_embeddings_step${s}.json $OUT/from_vol/probes/step${s}.json 2>/dev/null || true
done
modal volume get jigsaw-c0-calibration grpo_smoke/Qwen_Qwen3.5-9B/probe_embeddings_base.json $OUT/from_vol/probes/base.json 2>/dev/null || true
modal volume get jigsaw-c0-calibration grpo_smoke/Qwen_Qwen3.5-9B/probe_embeddings_post_adapter.json $OUT/from_vol/probes/post_adapter.json 2>/dev/null || true
cp -f $OUT/from_vol/report.json $OUT/report.json 2>/dev/null || true
cp -f $OUT/from_vol/sync_proof.json $OUT/sync_proof.json 2>/dev/null || true
ls -la $OUT/from_vol/
