#!/bin/bash
set -uo pipefail
ROOT=/workspace/puzzler-state/runs/overnight-1102
ORCH_PID=3246210
LOG=$ROOT/watchdog.log
log(){ echo "[$(date '+%Y-%m-%d %H:%M:%S %Z')] $*" | tee -a "$LOG"; }
log "watchdog start; watching orch $ORCH_PID"
while kill -0 "$ORCH_PID" 2>/dev/null; do
  n=$(rg -c '"i":' "$ROOT/sealed_eval_grpo/follow.log" 2>/dev/null || echo 0)
  log "orch alive; grpo eps~$n"
  sleep 60
done
log "orch DEAD — launching resume_after_orch.sh"
nohup bash "$ROOT/resume_after_orch.sh" >>"$ROOT/resume.nohup.out" 2>&1 &
echo $! > "$ROOT/resume.pid"
log "resume pid $(cat $ROOT/resume.pid)"
