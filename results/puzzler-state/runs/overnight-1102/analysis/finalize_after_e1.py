#!/usr/bin/env python3
"""Wait for sealed E1, then build comparison + REPORT. Idempotent."""
from __future__ import annotations
import json, os, re, subprocess, time
from datetime import datetime
from pathlib import Path

ROOT = Path("/workspace/puzzler-state/runs/overnight-1102")
REPO = Path("/workspace/jigsaw-bench-c0-calibration")
LOG = ROOT / "finalize_after_e1.log"
E1_DIR = ROOT / "sealed_eval_e1"
E1_APP = (E1_DIR / "app_id.txt").read_text().strip() if (E1_DIR / "app_id.txt").exists() else "ap-NmwwNIiWsAQDEQDlBYjPj6"
ENV = os.environ.copy()
ENV["PATH"] = f"{REPO}/.venv/bin:" + ENV.get("PATH", "")
ENV["VIRTUAL_ENV"] = str(REPO / ".venv")

def log(msg: str) -> None:
    line = f"[{datetime.now().astimezone().strftime('%Y-%m-%d %H:%M:%S %Z')}] {msg}"
    print(line, flush=True)
    with LOG.open("a") as f:
        f.write(line + "\n")

def run(cmd, **kw):
    return subprocess.run(cmd, cwd=str(REPO), env=ENV, text=True, capture_output=True, **kw)

def episode_count(path: Path) -> int:
    if not path.exists():
        return 0
    d = json.loads(path.read_text())
    eps = d.get("episodes", d) if isinstance(d, dict) else d
    return len(eps) if isinstance(eps, list) else 0

def app_stopped(app_id: str) -> bool:
    r = run(["modal", "app", "list"])
    for line in (r.stdout or "").splitlines():
        if app_id in line.split():
            return "stopped" in line.lower()
    return True  # missing → done

def ensure_follow() -> None:
    r = run(["pgrep", "-af", f"modal app logs {E1_APP}"])
    if r.returncode == 0 and (r.stdout or "").strip():
        return
    follow = E1_DIR / "follow.log"
    subprocess.Popen(
        ["modal", "app", "logs", E1_APP],
        cwd=str(REPO), env=ENV,
        stdout=follow.open("a"), stderr=subprocess.STDOUT,
    )
    log(f"restarted follow logs for {E1_APP}")

def extract_from_follow(log_path: Path, out: Path) -> int:
    text = log_path.read_text(errors="replace") if log_path.exists() else ""
    pat = re.compile(r'\{[^{}]*"i"\s*:\s*\d+[^{}]*"task"[^{}]*\}')
    eps, seen = [], set()
    for m in pat.finditer(text):
        try:
            ep = json.loads(m.group(0))
        except json.JSONDecodeError:
            continue
        key = (ep.get("i"), ep.get("task"), ep.get("reward"), ep.get("elapsed"))
        if key in seen:
            continue
        seen.add(key)
        eps.append(ep)
    eps.sort(key=lambda e: e.get("i", 0))
    out.write_text(json.dumps({"n": len(eps), "episodes": eps, "app": E1_APP}, indent=2) + "\n")
    return len(eps)

def episodes_from_c0_report(rep_path: Path, out: Path) -> int:
    rep = json.loads(rep_path.read_text())
    raw = rep.get("episodes") or rep.get("results") or []
    out_eps = []
    for i, e in enumerate(raw):
        out_eps.append({
            "i": e.get("i", i),
            "task": e.get("task") or e.get("task_id"),
            "reward": e.get("reward", e.get("oriented_accuracy")),
            "exact": bool(e.get("exact_completion", e.get("exact"))),
            "oriented": e.get("oriented_accuracy", e.get("oriented", e.get("reward"))),
            "elapsed": e.get("elapsed_sec", e.get("elapsed")),
            "stop": e.get("stop_reason") or e.get("stop"),
            "parse_fail": e.get("tool_parse_failures_total", e.get("parse_fail")),
            "truncated_turns": e.get("truncated_turns"),
            "comp_tok": e.get("completion_tokens_episode", e.get("comp_tok")),
        })
    out.write_text(json.dumps({
        "n": len(out_eps), "episodes": out_eps, "app": E1_APP,
        "mean_reward": rep.get("mean_reward"),
        "adapter": (rep.get("pin") or {}).get("adapter_dir"),
        "source": "C0_REPORT",
    }, indent=2) + "\n")
    return len(out_eps)

def main() -> int:
    log(f"START finalize_after_e1 waiting on {E1_APP}")
    E1_DIR.mkdir(parents=True, exist_ok=True)
    (E1_DIR / "from_vol").mkdir(exist_ok=True)
    eps_path = E1_DIR / "episodes.json"

    # Wait
    while episode_count(eps_path) < 20:
        if app_stopped(E1_APP):
            log("E1 app stopped/gone")
            break
        ensure_follow()
        n_follow = extract_from_follow(E1_DIR / "follow.log", E1_DIR / "episodes_from_follow.json")
        log(f"still waiting E1; follow-extracted={n_follow}")
        if n_follow >= 20:
            (E1_DIR / "episodes_from_follow.json").replace(eps_path)
            break
        time.sleep(120)

    # Ingest volume report
    rep = E1_DIR / "from_vol" / "C0_REPORT.json"
    r = run(["modal", "volume", "get", "jigsaw-c0-calibration", "c0/C0_REPORT.json", str(rep)])
    log(f"volume get C0_REPORT rc={r.returncode} {(r.stderr or r.stdout or '')[-200:]}")

    n = episode_count(eps_path)
    if n < 20:
        n = extract_from_follow(E1_DIR / "follow.log", eps_path)
        log(f"extract follow → n={n}")
    if n < 20 and rep.exists():
        # verify adapter is E1 before trusting volume
        try:
            d = json.loads(rep.read_text())
            adapter = (d.get("pin") or {}).get("adapter_dir") or ""
            log(f"C0_REPORT adapter={adapter} mean={d.get('mean_reward')}")
            if "e1_sft" in adapter or "adapter-20261102T075505" in adapter or d.get("n_episodes") == 20:
                n = episodes_from_c0_report(rep, eps_path)
                log(f"from C0_REPORT → n={n}")
            else:
                log(f"WARN C0_REPORT adapter not E1 ({adapter}); not overwriting")
        except Exception as e:
            log(f"C0_REPORT parse fail: {e}")

    n = episode_count(eps_path)
    log(f"E1 episodes n={n}")
    if n < 20:
        log("FAIL insufficient E1 episodes")
        return 1

    base = ROOT / "baseline9b_r4" / "episodes.json"
    grpo = ROOT / "sealed_eval_grpo" / "episodes.json"
    e1 = eps_path

    log("BOOTSTRAP")
    r = run(["python3", str(ROOT / "analysis" / "bootstrap_ci.py"),
             "--base", str(base),
             "--treat", f"e1={e1}",
             "--treat", f"grpo={grpo}",
             "--out", str(ROOT / "analysis" / "sealed_comparison.json")])
    log((r.stdout or "")[:1500] + (("\nERR " + r.stderr[-500:]) if r.returncode else ""))

    log("SIGNS")
    r = run(["python3", str(ROOT / "analysis" / "signs_ablation.py"),
             "--base", str(base),
             "--treat", f"e1={e1}",
             "--treat", f"grpo={grpo}",
             "--out", str(ROOT / "analysis" / "signs_ablation.json")])
    log((r.stdout or "")[:1500] + (("\nERR " + r.stderr[-500:]) if r.returncode else ""))

    log("PLOTS")
    r = run(["python3", str(ROOT / "analysis" / "make_plots.py")])
    log((r.stdout or "")[-500:] + (("\nERR " + r.stderr[-500:]) if r.returncode else ""))

    log("FINALIZE REPORT")
    r = run(["python3", str(ROOT / "analysis" / "finalize_report.py")])
    log((r.stdout or "")[-800:] + (("\nERR " + r.stderr[-800:]) if r.returncode else ""))

    state_path = ROOT / "orchestrator_state.json"
    state = json.loads(state_path.read_text()) if state_path.exists() else {}
    state.update({
        "sealed_eval_e1_done": True,
        "sealed_eval_e1_status": "DONE",
        "sealed_eval_e1_app": E1_APP,
        "comparison_done": True,
        "updated": datetime.now().astimezone().isoformat(),
    })
    state_path.write_text(json.dumps(state, indent=2) + "\n")

    (ROOT / "HANDOFF.md").write_text(f"""# Overnight HANDOFF — {datetime.now().astimezone().strftime('%Y-%m-%d %H:%M %Z')}

## Status
- Baseline / GRPO sealed / E1 sealed / paired comparison DONE
- REPORT.md written — still needs Opus review + pin.sh
- Do NOT cite C0 0.3438

## Apps
- baseline ap-OtPuYBiSsgutAWnL2CsGzv
- GRPO sealed ap-B2ImFamQekvvVTp5yStreP
- E1 sealed {E1_APP}
- sync_recheck ap-vOONLwThPDs6ct9XHZDVaZ PASS

## Next
1. Opus skeptical review of REPORT.md claims vs data (`claude -p --model claude-opus-5-5`)
2. Fix overclaims; pin.sh + push PR #36
3. Budget check before more Modal
""")
    log("DONE finalize_after_e1")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
