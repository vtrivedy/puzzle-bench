#!/bin/bash
set -euo pipefail
OUT=/workspace/puzzler-state/runs/overnight-1102
L18=$OUT/launch18
B=$OUT/baseline9b_r4
STATUS=$OUT/STATUS_live.md
for i in $(seq 1 25); do
  TS=$(date)
  echo "=== $TS ===" >> $L18/poll_loop.txt
  # Prefer follow-full log if growing
  SRC=$L18/modal_launch18_follow_full.log
  if [[ ! -s $SRC ]]; then SRC=$L18/modal_launch18.log; fi
  STEPS=$(rg -c "'reward':" "$SRC" 2>/dev/null || echo 0)
  LAST=$(rg "'reward':" "$SRC" 2>/dev/null | tail -1 || true)
  PCT=$(rg -o "[0-9]+%\|[█▏▎▍▉▊▋▌▍░ ]+\|[ ]*[0-9]+/12" "$SRC" 2>/dev/null | tail -1 || true)
  BASE_N=$(rg -c '"i":' $B/modal_baseline9b_r4_follow.log $B/modal_baseline9b_r4.log 2>/dev/null | awk -F: '{s+=$2} END{print s+0}')
  APPS=$(modal app list 2>/dev/null | rg "sZdWO|OtPuY" || true)
  DONE18=$(rg -c "App completed|sync_proof" "$SRC" 2>/dev/null || echo 0)
  cat > $STATUS << EOF
# Live status
Updated: $TS
Launch18 steps (reward lines): $STEPS / 12
Last progress: $PCT
Last reward line: $LAST
Baseline episodes (approx): $BASE_N / 20
Launch18 completion hits: $DONE18
Apps:
$APPS
EOF
  cat $STATUS >> $L18/poll_loop.txt
  if ! echo "$APPS" | rg -q "sZdWO"; then
    echo "L18 app gone" >> $L18/poll_loop.txt
  fi
  if ! echo "$APPS" | rg -q "sZdWO|OtPuY"; then
    echo "both done" >> $L18/poll_loop.txt
    break
  fi
  sleep 120
done
