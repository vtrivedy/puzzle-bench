#!/bin/bash
# Idempotent resume if orchestrator dies. Does NOT touch other bots' apps.
set -uo pipefail
ROOT=/workspace/puzzler-state/runs/overnight-1102
REPO=/workspace/jigsaw-bench-c0-calibration
cd "$REPO"
source .venv/bin/activate
export PATH="$REPO/.venv/bin:$PATH"
LOG=$ROOT/resume.log
STATE=$ROOT/orchestrator_state.json
GRPO_ADAPTER=/out/grpo_smoke/Qwen_Qwen3.5-9B/adapter_trained
E1_ADAPTER=/out/c0/e1_sft/Qwen_Qwen3.5-9B/adapter-20261102T075505
GRPO_APP=ap-B2ImFamQekvvVTp5yStreP

log(){ echo "[$(date '+%Y-%m-%d %H:%M:%S %Z')] $*" | tee -a "$LOG"; }

app_running(){
  local id=$1
  modal app list 2>/dev/null | awk -v id="$id" '$1==id{print}' | grep -qiE 'ephemera|running' && return 0
  return 1
}

wait_app(){
  local id=$1
  while app_running "$id"; do
    local ni; ni=$(rg -c '"i":' "$ROOT/sealed_eval_grpo/follow.log" 2>/dev/null || echo 0)
    log "waiting $id eps~$ni"
    sleep 45
  done
  log "$id stopped/gone"
}

ensure_follow(){
  local id=$1 logfile=$2
  if pgrep -af "modal app logs $id" >/dev/null 2>&1; then return 0; fi
  log "start follow $id"
  ( timeout 10800 modal app logs "$id" -f --timestamps 2>&1 | tee -a "$logfile" ) &
  disown || true
}

finish_grpo(){
  ensure_follow "$GRPO_APP" "$ROOT/sealed_eval_grpo/follow.log"
  if app_running "$GRPO_APP"; then wait_app "$GRPO_APP"; fi
  python "$ROOT/analysis/extract_episodes.py" "$ROOT/sealed_eval_grpo/follow.log" --out "$ROOT/sealed_eval_grpo/episodes.json"
  python3 -c "import json; from pathlib import Path; from datetime import datetime; p=Path('$STATE'); d=json.loads(p.read_text()) if p.exists() else {}; d.update({'sealed_eval_grpo_done':True,'sealed_eval_grpo_status':'DONE','sealed_eval_grpo_app':'$GRPO_APP','updated':datetime.now().astimezone().isoformat()}); p.write_text(json.dumps(d,indent=2)+'\n')"
  log "GRPO sealed ingested"
}

launch_e1_if_needed(){
  local done; done=$(python3 -c "import json;print(json.load(open('$STATE')).get('sealed_eval_e1_done',False))" 2>/dev/null || echo False)
  if [[ "$done" == "True" || "$done" == "true" ]]; then log "E1 already done"; return 0; fi
  local existing; existing=$(python3 -c "import json;print(json.load(open('$STATE')).get('sealed_eval_e1_app',''))" 2>/dev/null || true)
  if [[ -n "$existing" ]] && app_running "$existing"; then
    log "E1 already running $existing"
    ensure_follow "$existing" "$ROOT/sealed_eval_e1/follow.log"
    wait_app "$existing"
  else
    mkdir -p "$ROOT/sealed_eval_e1"
    log "LAUNCH sealed_eval_e1"
    ( cd "$REPO" && modal run --detach scripts/c0/modal_run.py --split eval --model Qwen/Qwen3.5-9B --repeats 4 --adapter-dir "$E1_ADAPTER" >"$ROOT/sealed_eval_e1/modal_launch.out" 2>&1 )
    local app; app=$(rg -o 'ap-[A-Za-z0-9]+' "$ROOT/sealed_eval_e1/modal_launch.out" | head -1 || true)
    echo "$app" > "$ROOT/sealed_eval_e1/app_id.txt"
    python3 -c "import json; from pathlib import Path; from datetime import datetime; p=Path('$STATE'); d=json.loads(p.read_text()); d.update({'sealed_eval_e1_app':'$app','sealed_eval_e1_status':'LAUNCHED','updated':datetime.now().astimezone().isoformat()}); p.write_text(json.dumps(d,indent=2)+'\n')"
    log "E1 app=$app"
    ensure_follow "$app" "$ROOT/sealed_eval_e1/follow.log"
    wait_app "$app"
  fi
  python "$ROOT/analysis/extract_episodes.py" "$ROOT/sealed_eval_e1/follow.log" --out "$ROOT/sealed_eval_e1/episodes.json"
  python3 -c "import json; from pathlib import Path; from datetime import datetime; p=Path('$STATE'); d=json.loads(p.read_text()); d.update({'sealed_eval_e1_done':True,'sealed_eval_e1_status':'DONE','updated':datetime.now().astimezone().isoformat()}); p.write_text(json.dumps(d,indent=2)+'\n')"
  log "E1 sealed ingested"
}

build(){
  log "BUILD comparison"
  python "$ROOT/analysis/bootstrap_ci.py" \
    --base "$ROOT/baseline9b_r4/episodes.json" \
    --treat "grpo=$ROOT/sealed_eval_grpo/episodes.json" \
    --treat "e1=$ROOT/sealed_eval_e1/episodes.json" \
    --out "$ROOT/analysis/sealed_comparison.json" || \
  python "$ROOT/analysis/bootstrap_ci.py" \
    --base "$ROOT/baseline9b_r4/episodes.json" \
    --treat "grpo=$ROOT/sealed_eval_grpo/episodes.json" \
    --out "$ROOT/analysis/sealed_comparison.json"
  python "$ROOT/analysis/signs_ablation.py" \
    --base "$ROOT/baseline9b_r4/episodes.json" \
    --treat "grpo=$ROOT/sealed_eval_grpo/episodes.json" \
    --treat "e1=$ROOT/sealed_eval_e1/episodes.json" \
    --out "$ROOT/analysis/signs_ablation.json" 2>/dev/null || \
  python "$ROOT/analysis/signs_ablation.py" \
    --base "$ROOT/baseline9b_r4/episodes.json" \
    --treat "grpo=$ROOT/sealed_eval_grpo/episodes.json" \
    --out "$ROOT/analysis/signs_ablation.json"
  python "$ROOT/analysis/make_plots.py"
  python "$ROOT/analysis/finalize_report.py"
  log "BUILD done"
}

log "RESUME START"
finish_grpo
hour=$(date +%H)
if (( 10#$hour < 8 )); then
  launch_e1_if_needed
else
  log "Skip E1 by clock hour=$hour"
fi
build
echo DONE_RESUME > "$ROOT/DATA_PHASE_DONE"
log "RESUME COMPLETE"
