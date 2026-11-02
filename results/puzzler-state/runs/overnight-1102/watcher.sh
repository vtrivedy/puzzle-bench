#!/usr/bin/env bash
set -uo pipefail
ROOT=/workspace/puzzler-state/runs/overnight-1102
REPO=/workspace/jigsaw-bench-c0-calibration
PY=$REPO/.venv/bin/python
LOG=$ROOT/watcher.log
exec >>"$LOG" 2>&1
log(){ echo "[$(date '+%Y-%m-%d %H:%M:%S %Z')] $*"; }

log "WATCHER START"

# Ensure matplotlib
$PY -c 'import matplotlib' 2>/dev/null || uv pip install matplotlib --python "$PY" -q

ingest_sync(){
  local app=""
  [[ -f $ROOT/launch18/sync_recheck_app2.txt ]] && app=$(cat "$ROOT/launch18/sync_recheck_app2.txt")
  [[ -z $app ]] && app=ap-JqpqfT4IY22aGwZop7E9TJ
  # Prefer stopped; if volume already has sync_recheck.json, ingest anyway
  if ! modal app list 2>/dev/null | rg -q "$app.*stopped"; then
    # also try volume presence
    if ! modal volume ls jigsaw-c0-calibration grpo_smoke/Qwen_Qwen3.5-9B/ 2>/dev/null | rg -q sync_recheck.json; then
      return 1
    fi
  fi
  log "INGEST sync_recheck"
  mkdir -p "$ROOT/launch18"
  modal volume get -f jigsaw-c0-calibration grpo_smoke/Qwen_Qwen3.5-9B/sync_recheck.json "$ROOT/launch18/sync_recheck.json" 2>>"$LOG" || true
  modal volume get -f jigsaw-c0-calibration grpo_smoke/Qwen_Qwen3.5-9B/sync_proof.json "$ROOT/launch18/sync_proof_after_recheck.json" 2>>"$LOG" || true
  modal volume get -f jigsaw-c0-calibration grpo_smoke/Qwen_Qwen3.5-9B/report.json "$ROOT/launch18/report_after_recheck.json" 2>>"$LOG" || true
  if [[ -f $ROOT/launch18/sync_recheck.json ]]; then
    $PY - <<'PY'
import json
from pathlib import Path
r=json.loads(Path("/workspace/puzzler-state/runs/overnight-1102/launch18/sync_recheck.json").read_text())
print("sync_recheck.ok=", r.get("ok"), "gate=", r.get("gate"), "delta=", r.get("image_logprob_delta"))
ok=bool(r.get("ok"))
Path("/workspace/puzzler-state/runs/overnight-1102/launch18/sync_recheck.ok").write_text("true\n" if ok else "false\n")
# If ok, refresh sync_proof used by finalize
if ok:
    Path("/workspace/puzzler-state/runs/overnight-1102/launch18/sync_proof.json").write_text(json.dumps(r, indent=2)+"\n")
PY
  fi
  return 0
}

finish_sealed(){
  local name=$1
  local appfile=$ROOT/$name/app_id.txt
  local app=""
  [[ -f $appfile ]] && app=$(cat "$appfile")
  [[ -z $app ]] && app=$(rg -o 'ap-[A-Za-z0-9]+' "$ROOT/$name/modal_launch.out" 2>/dev/null | head -1 || true)
  [[ -z $app ]] && return 1
  modal app list 2>/dev/null | rg -q "$app.*stopped" || return 1
  [[ -f $ROOT/$name/episodes.json ]] && [[ -s $ROOT/$name/episodes.json ]] && return 0
  log "FINISH $name app=$app"
  # follow log may already have episodes
  if [[ -f $ROOT/$name/follow.log ]]; then
    $PY "$ROOT/analysis/extract_episodes.py" "$ROOT/$name/follow.log" --out "$ROOT/$name/episodes.json" || true
  fi
  if [[ ! -s $ROOT/$name/episodes.json ]]; then
    # try modal_launch.out
    $PY "$ROOT/analysis/extract_episodes.py" "$ROOT/$name/modal_launch.out" --out "$ROOT/$name/episodes.json" || true
  fi
  if [[ -s $ROOT/$name/episodes.json ]]; then
    $PY "$ROOT/analysis/bootstrap_ci.py" --base "$ROOT/$name/episodes.json" --out "$ROOT/$name/summary.json" || true
    log "episodes n=$( $PY -c "import json;print(len(json.load(open('$ROOT/$name/episodes.json'))))" )"
  fi
  return 0
}

compare_and_finalize(){
  log "COMPARE + FINALIZE"
  $PY "$ROOT/analysis/bootstrap_ci.py" \
    --base "$ROOT/baseline9b_r4/episodes.json" \
    --treat "grpo=$ROOT/sealed_eval_grpo/episodes.json" \
    --treat "e1=$ROOT/sealed_eval_e1/episodes.json" \
    --out "$ROOT/analysis/sealed_comparison.json" || \
  $PY "$ROOT/analysis/bootstrap_ci.py" \
    --base "$ROOT/baseline9b_r4/episodes.json" \
    --treat "grpo=$ROOT/sealed_eval_grpo/episodes.json" \
    --out "$ROOT/analysis/sealed_comparison.json" || true
  $PY "$ROOT/analysis/make_plots.py" || true
  $PY "$ROOT/analysis/finalize_report.py" || true
  # Opus skeptical review
  if command -v claude >/dev/null 2>&1; then
    log "OPUS review"
    timeout 600 claude -p --model claude-opus-5-5 "$(cat $ROOT/analysis/opus_review_prompt.txt)" \
      > "$ROOT/analysis/opus_review.txt" 2>"$ROOT/analysis/opus_review.err" || log "opus failed: $?"
    # Apply obvious overclaim fixes if review exists — leave for human; append review to REPORT
    if [[ -s $ROOT/analysis/opus_review.txt ]]; then
      {
        echo ""
        echo "## Opus skeptical review"
        echo ""
        cat "$ROOT/analysis/opus_review.txt"
      } >> "$ROOT/REPORT.md"
    fi
  else
    log "claude CLI missing — skip Opus"
  fi
  # Update HANDOFF
  cat > "$ROOT/HANDOFF.md" << EOF
# Overnight-1102 HANDOFF

**Updated:** $(date '+%Y-%m-%d %H:%M %Z')  
**Repo:** \`$REPO\` · \`agent/c0-calibration\` · PR #36  
**HEAD:** \`$(git -C $REPO rev-parse --short=9 HEAD)\`

## Status
- sync_recheck: $(cat $ROOT/launch18/sync_recheck.ok 2>/dev/null || echo pending)
- sealed_grpo: $( [[ -s $ROOT/sealed_eval_grpo/episodes.json ]] && echo DONE || echo pending)
- sealed_e1: $( [[ -s $ROOT/sealed_eval_e1/episodes.json ]] && echo DONE || echo pending)
- REPORT.md: finalized $(date '+%H:%M')
- Do not cite C0 0.3438
EOF
  # pin + push REPORT into puzzler-state only (not research-brain); also push repo if dirty
  cd "$REPO"
  git status -sb
  log "DONE finalize"
}

SYNC_DONE=0
GRPO_DONE=0
E1_DONE=0
FINAL=0

for i in $(seq 1 200); do
  now_min=$((10#$(date +%H) * 60 + 10#$(date +%M)))
  # sync
  if [[ $SYNC_DONE -eq 0 ]]; then
    if ingest_sync; then SYNC_DONE=1; log "sync ingested"; fi
  fi
  # sealed grpo
  if [[ $GRPO_DONE -eq 0 ]]; then
    if finish_sealed sealed_eval_grpo; then
      if [[ -s $ROOT/sealed_eval_grpo/episodes.json ]]; then GRPO_DONE=1; log "grpo sealed done"; fi
    fi
  fi
  # sealed e1
  if [[ $E1_DONE -eq 0 ]]; then
    if [[ -f $ROOT/sealed_eval_e1/modal_launch.out ]] || [[ -f $ROOT/sealed_eval_e1/app_id.txt ]]; then
      if finish_sealed sealed_eval_e1; then
        if [[ -s $ROOT/sealed_eval_e1/episodes.json ]]; then E1_DONE=1; log "e1 sealed done"; fi
      fi
    fi
  fi
  if [[ $FINAL -eq 0 ]]; then
    if [[ $GRPO_DONE -eq 1 && ( $E1_DONE -eq 1 || $now_min -ge 475 ) ]]; then
      compare_and_finalize
      FINAL=1
      break
    fi
  fi
  if [[ $now_min -ge 485 ]]; then
    log "HARD STOP 8:05 — finalize with what we have"
    compare_and_finalize
    FINAL=1
    break
  fi
  log "tick i=$i sync=$SYNC_DONE grpo=$GRPO_DONE e1=$E1_DONE min=$now_min"
  sleep 45
done

log "WATCHER EXIT final=$FINAL sync=$SYNC_DONE grpo=$GRPO_DONE e1=$E1_DONE"
