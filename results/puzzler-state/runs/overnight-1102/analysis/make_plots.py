#!/usr/bin/env python3
"""Plots for overnight-1102 report: reward curves, sealed comparison, vision."""
from __future__ import annotations
import json, re
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path("/workspace/puzzler-state/runs/overnight-1102")
PLOTS = ROOT / "plots"
PLOTS.mkdir(exist_ok=True)

def parse_reward_curve(log_path: Path):
    text = log_path.read_text(errors="replace")
    steps = []
    # Prefer progress percentage paired with reward dict
    for m in re.finditer(r"\{'loss':[^}]+'reward': '([^']+)'[^}]+'reward_std': '([^']+)'[^}]+'epoch': '([^']+)'\}", text):
        try:
            reward = float(m.group(1)); std = float(m.group(2)); epoch = float(m.group(3))
            steps.append({"epoch": epoch, "reward": reward, "reward_std": std})
        except ValueError:
            pass
    # dedupe by epoch keeping last
    by_e = {}
    for s in steps:
        by_e[round(s["epoch"], 4)] = s
    return [by_e[k] for k in sorted(by_e)]

def plot_reward(steps, title, out):
    if not steps:
        return
    xs = list(range(1, len(steps)+1))
    ys = [s["reward"] for s in steps]
    ss = [s["reward_std"] for s in steps]
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.errorbar(xs, ys, yerr=ss, fmt="-o", capsize=3)
    ax.axhline(0, color="gray", lw=0.8)
    ax.set_xlabel("GRPO step"); ax.set_ylabel("mean Δ reward (oriented − prefill)")
    ax.set_title(title); ax.grid(True, alpha=0.3)
    fig.tight_layout(); fig.savefig(out, dpi=140); plt.close(fig)

def plot_sealed(comp_json: Path, out: Path):
    d = json.loads(comp_json.read_text())
    labels, means, los, his = [], [], [], []
    for key in ["base"] + [k for k in d if k not in ("base", "paired")]:
        if key not in d: continue
        o = d[key]["oriented"]
        labels.append(key); means.append(o["mean"]); los.append(o["ci95"][0]); his.append(o["ci95"][1])
    if not labels: return
    fig, ax = plt.subplots(figsize=(7, 4))
    xs = range(len(labels))
    yerr = [[m-l for m,l in zip(means,los)], [h-m for m,h in zip(means,his)]]
    ax.bar(xs, means, yerr=yerr, capsize=4, color=["#4C78A8", "#F58518", "#54A24B"][:len(labels)])
    ax.set_xticks(list(xs)); ax.set_xticklabels(labels)
    ax.set_ylabel("oriented accuracy"); ax.set_title("Sealed EVAL (bootstrap 95% CI)")
    ax.set_ylim(0, max(0.5, max(his)*1.2 if his else 0.5))
    ax.grid(True, axis="y", alpha=0.3)
    fig.tight_layout(); fig.savefig(out, dpi=140); plt.close(fig)

def plot_vision(report_path: Path, out_delta: Path, out_cos: Path):
    r = json.loads(report_path.read_text())
    deltas = r.get("vision_deltas") or []
    if not deltas:
        alt = report_path.parent / "vision_deltas.json"
        if alt.exists():
            deltas = json.loads(alt.read_text())
    drifts_ext = report_path.parent / "vision_drifts.json"
    if deltas:
        xs = [d["step"] for d in deltas]
        fig, ax = plt.subplots(figsize=(7, 4))
        ax.plot(xs, [d.get("vision_all", 0) for d in deltas], "-o", label="vision_all L2")
        ax.plot(xs, [d.get("lm_all", d.get("lm", 0)) for d in deltas], "-s", label="lm_all L2")
        ax.set_xlabel("step"); ax.set_ylabel("Δ L2 vs post-adapter baseline")
        ax.set_title("Vision vs LM weight deltas"); ax.legend(); ax.grid(True, alpha=0.3)
        fig.tight_layout(); fig.savefig(out_delta, dpi=140); plt.close(fig)
    drifts = r.get("vision_drifts") or []
    if not drifts and drifts_ext.exists():
        drifts = json.loads(drifts_ext.read_text())
    if drifts:
        xs = [d["step"] for d in drifts]
        ys = [d.get("mean_cosine_vs_base", 1.0) for d in drifts]
        fig, ax = plt.subplots(figsize=(7, 3.5))
        ax.plot(xs, ys, "-o")
        ax.set_ylim(0.99, 1.001)
        ax.set_xlabel("step"); ax.set_ylabel("mean cosine vs base embeddings")
        ax.set_title("Probe embedding drift (honest: ~1.0 = no reorganization)")
        ax.grid(True, alpha=0.3)
        fig.tight_layout(); fig.savefig(out_cos, dpi=140); plt.close(fig)


def plot_sealed_per_task(comp_json: Path, out: Path):
    d = json.loads(comp_json.read_text())
    # gather union of tasks
    arms = [k for k in ["base", "e1", "grpo"] if k in d]
    if len(arms) < 2:
        arms = [k for k in d if k not in ("paired",) and isinstance(d[k], dict) and "per_task_oriented_mean" in d[k]]
    tasks = sorted({t for a in arms for t in (d[a].get("per_task_oriented_mean") or {})})
    if not tasks: return
    import numpy as np
    fig, ax = plt.subplots(figsize=(9, 4.5))
    width = 0.8 / max(len(arms), 1)
    xs = list(range(len(tasks)))
    colors = {"base": "#4C78A8", "e1": "#F58518", "grpo": "#54A24B"}
    for i, arm in enumerate(arms):
        means = [(d[arm].get("per_task_oriented_mean") or {}).get(t, 0) for t in tasks]
        offset = (i - (len(arms)-1)/2) * width
        ax.bar([x+offset for x in xs], means, width=width, label=arm, color=colors.get(arm))
    ax.set_xticks(xs)
    ax.set_xticklabels(tasks, rotation=20, ha="right")
    ax.set_ylabel("oriented mean")
    ax.set_title("Sealed EVAL per-task (matched repeats)")
    ax.legend(); ax.grid(True, axis="y", alpha=0.3)
    fig.tight_layout(); fig.savefig(out, dpi=140); plt.close(fig)

def main():
    l18_log = ROOT / "launch18" / "modal_launch18_follow_full.log"
    if l18_log.exists():
        steps = parse_reward_curve(l18_log)
        (ROOT / "launch18" / "reward_curve.json").write_text(json.dumps(steps, indent=2)+"\n")
        plot_reward(steps, "Launch18 9B GRPO (Δ reward ± std)", PLOTS / "launch18_reward_curve.png")
    report = ROOT / "launch18" / "report.json"
    if report.exists():
        plot_vision(report, PLOTS / "launch18_vision_deltas.png", PLOTS / "launch18_probe_cosine.png")
    comp = ROOT / "analysis" / "sealed_comparison.json"
    if comp.exists():
        plot_sealed(comp, PLOTS / "sealed_eval_comparison.png")
        plot_sealed_per_task(comp, PLOTS / "sealed_eval_per_task.png")
    print("plots done", list(PLOTS.glob("launch18*")), list(PLOTS.glob("sealed*")))

if __name__ == "__main__":
    main()
