"""Sensitivity sweeps and charts from config.toml (no devices needed).

    python scripts/sensitivity.py                       # static grid defaults from config.toml
    python scripts/sensitivity.py --grid IN-SO=565,IN-WE=670,US-MIDA-PJM=382,SE-SE3=48

Writes results/sensitivity_<date>[_<tag>]/: summary.md (tables, the chart's table view),
summary.json, and 5 PNG charts. Commit the directory.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from evaluation import plotstyle as P  # noqa: E402
from evaluation import sensitivity as S  # noqa: E402
from scheduler.config import load_settings  # noqa: E402

plt = P.plt


def chart_network(r, out: Path):
    fig, ax = plt.subplots(figsize=(8, 4.6))
    fig.subplots_adjust(top=0.85, right=0.80, left=0.09, bottom=0.12)
    xs = [row["wh_per_gb"] for row in r["rows"]]
    for n in r["nodes"]:
        ys = [row[n] for row in r["rows"]]
        ax.plot(xs, ys, color=P.NODE_COLOR[n], label=P.NODE_LABEL[n])
        P.end_label(ax, xs[-1], ys[-1], f"{P.NODE_LABEL[n]}  {ys[-1]:.0f}")
    x0 = r["crossover_wh_per_gb"]
    y0 = r["rows"][0]["edge1"]
    ax.axvline(x0, color=AXIS_LINE, linewidth=1)
    P.marker(ax, x0, y0, P.NODE_COLOR["stockholm"])
    ax.annotate(f"crossover {x0:.2f} Wh/GB: below it,\nStockholm is cleaner than the phone", (x0, y0),
                xytext=(x0 + 0.12, 12), textcoords="data", color=P.INK_2, fontsize=9, va="center")
    xc = r["configured_wh_per_gb"]
    ax.axvline(xc, color=AXIS_LINE, linewidth=1)
    ax.annotate(f"config.toml: {xc:.1f} Wh/GB", (xc, ax.get_ylim()[1]), xytext=(4, -4),
                textcoords="offset points", va="top", color=P.INK_2, fontsize=9)
    ax.set_xlim(0, 4)
    ax.set_ylim(bottom=0)
    ax.set_xlabel("Network energy (Wh per GB transferred)")
    ax.set_ylabel("µg CO₂ per inference")
    ax.legend(loc="upper left", bbox_to_anchor=(0, 1.0), ncol=2, fontsize=9)
    P.title(fig, "The phone's advantage depends on network energy",
            f"{r['model']}, per inference at idle. The phone sends nothing over the WAN, so its line is flat.")
    fig.savefig(out, dpi=200)
    plt.close(fig)


def chart_k(rk, out: Path):
    models = list(rk)
    fig, axes = plt.subplots(1, len(models), figsize=(9, 4.4))
    fig.subplots_adjust(top=0.82, wspace=0.32, left=0.08, right=0.97, bottom=0.13)
    for ax, m in zip(axes, models):
        rows = rk[m]["rows"]
        ks = [row["k"] for row in rows]
        for n in ("edge1", "stockholm"):
            ys = [row[n] for row in rows]
            ax.plot(ks, ys, color=P.NODE_COLOR[n], label=P.NODE_LABEL[n])
        be = rk[m]["break_even_k"]
        if be is not None and ks[0] <= be <= ks[-1]:
            y = rows[0]["stockholm"]
            P.marker(ax, be, y, P.NODE_COLOR["stockholm"])
            right = be > (ks[0] + ks[-1]) / 2
            P.end_label(ax, be, y, f"break-even k = {be:.2f}", dx=-8 if right else 8, dy=14,
                        ha="right" if right else "left")
        kc = rk[m]["configured_k"]
        ax.axvline(kc, color=AXIS_LINE, linewidth=1)
        ax.annotate(f"config k = {kc:.2f}", (kc, 0), xytext=(4, 6), textcoords="offset points",
                    color=P.INK_2, fontsize=9)
        ax.set_title(m, loc="left")
        ax.set_xlabel("Wall-plug factor k (edge nodes)")
        ax.set_ylim(bottom=0)
        ax.set_xlim(ks[0], ks[-1])
    axes[0].set_ylabel("µg CO₂ per inference")
    axes[0].legend(loc="lower right", fontsize=9)
    P.title(fig, "How much charger loss the phone can afford",
            "Phone vs Stockholm per inference as k grows. Left of the break-even point the phone is cleaner.")
    fig.savefig(out, dpi=200)
    plt.close(fig)


def chart_limit(r, out: Path):
    fig, axes = plt.subplots(1, 2, figsize=(9.5, 4.4), sharey=True)
    fig.subplots_adjust(top=0.82, wspace=0.08, left=0.08, right=0.98, bottom=0.14)
    rows = r["rows"]
    for ax, key, name in ((axes[0], "idle", "Edges idle"), (axes[1], "busy", f"Edges busy ({r['busy_work_ms']/1000:.0f} s of queued work)")):
        xs = [row["limit_ms"] for row in rows]
        infeasible = [x for x, row in zip(xs, rows) if not row[f"{key}_feasible"]]
        if infeasible:                                   # one band: from the axis to the threshold
            first_ok = min((x for x, row in zip(xs, rows) if row[f"{key}_feasible"]), default=xs[-1])
            ax.axvspan(40, (max(infeasible) * first_ok) ** 0.5, color=P.BAND, linewidth=0, zorder=0)
        ax.plot(xs, [row[f"{key}_ug"] for row in rows], color=P.AXIS, linewidth=1, zorder=1, drawstyle="steps-mid")
        seen = set()
        for row in rows:
            n = row[f"{key}_node"]
            P.marker(ax, row["limit_ms"], row[f"{key}_ug"], P.NODE_COLOR[n], zorder=3)
            if n not in seen:
                seen.add(n)
                near_right = row["limit_ms"] > 1500
                P.end_label(ax, row["limit_ms"], row[f"{key}_ug"], P.NODE_LABEL[n], dx=4 if near_right else 0,
                            dy=12, ha="right" if near_right else "left")
        ax.set_xlim(40, 3600)
        ax.set_xscale("log")
        ax.set_xticks([50, 100, 250, 500, 1000, 2500])
        ax.set_xticklabels(["50", "100", "250", "500", "1000", "2500"])
        ax.set_title(name, loc="left")
        ax.set_xlabel("Latency limit (ms, log scale)")
        ax.set_ylim(0, max(row["busy_ug"] for row in rows) * 1.2)
    axes[0].set_ylabel("µg CO₂ per inference (chosen node)")
    axes[0].annotate("shaded: no node fast enough,\nso the fastest node is used", (44, 8), color=P.INK_2, fontsize=8.5)
    from matplotlib.lines import Line2D
    used = [n for n in P.NODE_COLOR if any(row["idle_node"] == n or row["busy_node"] == n for row in rows)]
    axes[1].legend([Line2D([], [], marker="o", linestyle="none", markersize=8, color=P.NODE_COLOR[n],
                           markeredgecolor=P.SURFACE, markeredgewidth=2) for n in used],
                   [P.NODE_LABEL[n] for n in used], loc="lower left", fontsize=9)
    P.title(fig, "What carbon_aware picks at each latency limit",
            f"{r['model']}. Each dot is the chosen node; colour = node, as in every chart.")
    fig.savefig(out, dpi=200)
    plt.close(fig)


def chart_load(r, out: Path):
    fig, ax = plt.subplots(figsize=(8, 4.6))
    fig.subplots_adjust(top=0.85, right=0.78, left=0.09, bottom=0.12)
    xs = [row["rate"] for row in r["rows"]]
    ys = [row["carbon_aware_ug"] for row in r["rows"]]
    ax.plot(xs, ys, color=P.INK, label="carbon_aware (ours)")
    P.end_label(ax, xs[-1], ys[-1], f"ours  {ys[-1]:.0f}")
    for key, node, label in (("cloud_only_ug", "us_east_1", "cloud-only (us-east-1)"),
                             ("greenest_grid_ug", "stockholm", "greenest grid (Stockholm)")):
        ax.plot([xs[0], xs[-1]], [r[key]] * 2, color=P.NODE_COLOR[node], linewidth=1.5, label=label)
        P.end_label(ax, xs[-1], r[key], f"{label.split(' (')[0]}  {r[key]:.0f}")
    cap = r["edge_capacity_rps"]
    ax.axvline(cap, color=AXIS_LINE, linewidth=1)
    ax.annotate(f"edge capacity ≈ {cap:.0f} req/s\n(phone + Edge 2)", (cap, 5), xytext=(4, 0),
                textcoords="offset points", color=P.INK_2, fontsize=9)
    ax.set_xlim(0, xs[-1])
    ax.set_ylim(0, max(r["cloud_only_ug"], max(ys)) * 1.15)
    ax.set_xlabel("Arrival rate (requests per second)")
    ax.set_ylabel("Mean µg CO₂ per inference")
    ax.legend(loc="center left", bbox_to_anchor=(0.0, 0.70), fontsize=9)
    P.title(fig, "Carbon per inference as load grows (fluid model)",
            f"{r['model']}, {r['limit_ms']:.0f} ms limit. Edges take load up to capacity, the rest spills to "
            f"{P.NODE_LABEL[r['spill_node']]}. Ignores the shared Wi-Fi link.")
    fig.savefig(out, dpi=200)
    plt.close(fig)


def chart_idle(r, out: Path):
    fig, ax = plt.subplots(figsize=(8, 4.6))
    fig.subplots_adjust(top=0.85, right=0.80, left=0.09, bottom=0.12)
    xs = [row["idle_w"] for row in r["rows"]]
    for node in ("us_east_1", "stockholm"):
        key = f"vs_{node}"
        ys = [row[key] for row in r["rows"]]
        ax.plot(xs, ys, color=P.NODE_COLOR[node], label=f"vs {P.NODE_LABEL[node]}")
        P.end_label(ax, xs[-1], ys[-1], f"vs {P.NODE_LABEL[node]}  {ys[-1]:.1f}/s")
        m = r["break_even_at_measured_idle"][key]
        P.marker(ax, r["measured_idle_w"], m, P.NODE_COLOR[node])
        if node == "stockholm":   # upper line: label above-left; lower line: below-right
            P.end_label(ax, r["measured_idle_w"], m, f"{m:.1f} req/s", dx=-8, dy=10, ha="right")
        else:
            P.end_label(ax, r["measured_idle_w"], m, f"{m:.1f} req/s", dx=8, dy=-10, ha="left")
    cap = r["edge_capacity_rps"]
    ax.axhline(cap, color=AXIS_LINE, linewidth=1)
    ax.annotate(f"phone capacity ≈ {cap:.0f} req/s", (xs[-1], cap), xytext=(0, 4), textcoords="offset points",
                va="bottom", ha="right", color=P.INK_2, fontsize=9)
    ax.axvline(r["measured_idle_w"], color=AXIS_LINE, linewidth=1)
    ax.annotate(f"measured idle {r['measured_idle_w']:.1f} W", (r["measured_idle_w"], cap), xytext=(4, -14),
                textcoords="offset points", color=P.INK_2, fontsize=9)
    ax.set_xlim(0, xs[-1])
    ax.set_ylim(0, cap * 1.12)
    ax.set_xlabel("Phone idle power (W)")
    ax.set_ylabel("Break-even rate (requests per second)")
    ax.legend(loc="lower right", fontsize=9)
    P.title(fig, "When the phone pays back its idle power",
            f"{r['model']}. Below the line the idle draw costs more carbon than serving on the edge saves.")
    fig.savefig(out, dpi=200)
    plt.close(fig)


def summary_md(res: dict, grid_note: str) -> str:
    f = lambda x, nd=1: "n/a" if x is None or (isinstance(x, float) and math.isinf(x)) else f"{x:.{nd}f}"
    n, ny, k, lim, load, idle = (res[x] for x in ("network", "network_yolo", "k", "limit", "load", "idle"))
    L = ["# Sensitivity sweeps", "", f"From `config.toml` at commit `{res['git_commit']}`, {res['generated']}. Grid intensity: {grid_note}.",
         "", "## Key numbers", "", "| Question | Answer |", "|---|---|",
         f"| Network energy at which Stockholm becomes cleaner than the phone (mobilenetv2) | **{f(n['crossover_wh_per_gb'], 2)} Wh/GB** (config: {n['configured_wh_per_gb']:.1f}) |",
         f"| Same for yolov8n_640 | **{f(ny['crossover_wh_per_gb'], 2)} Wh/GB** |",
         *[f"| Wall-plug factor k at which the phone stops being cleaner than Stockholm ({m}) | "
           + (f"**{f(v['break_even_k'], 2)}**" if v['break_even_k'] is not None else
              ("never: cleaner at any k" if v['phone_cleaner_at_k1'] else "none: dirtier even at k = 1"))
           + f" (config: {v['configured_k']:.2f}) |" for m, v in k.items()],
         f"| Phone idle cost at {idle['measured_idle_w']:.1f} W | {f(idle['idle_cost_ug_per_s'])} µg/s |",
         *[f"| Requests/s for the phone to pay back its idle power, {key[3:]} | **{f(v, 2)} req/s** (capacity {idle['edge_capacity_rps']:.1f}) |" for key, v in idle["break_even_at_measured_idle"].items()],
         f"| Edge capacity in the fluid load model (phone + Edge 2) | {f(load['edge_capacity_rps'])} req/s, then spill to {load['spill_node']} ({f(load['spill_ug'])} µg) |",
         "", "## Network energy (mobilenetv2, µg per inference)", "",
         "| Wh/GB | " + " | ".join(n["nodes"]) + " | carbon_aware picks |", "|---|" + "---|" * (len(n["nodes"]) + 1)]
    for row in n["rows"][::5]:
        L.append(f"| {row['wh_per_gb']:.1f} | " + " | ".join(f(row[x]) for x in n["nodes"]) + f" | {row['chosen']} |")
    L += ["", "## Latency limit (mobilenetv2): chosen node and µg", "",
          "| limit ms | idle: node | µg | feasible | edges busy: node | µg | feasible |", "|---|---|---|---|---|---|---|"]
    for row in lim["rows"]:
        L.append(f"| {row['limit_ms']} | {row['idle_node']} | {f(row['idle_ug'])} | {row['idle_feasible']} | "
                 f"{row['busy_node']} | {f(row['busy_ug'])} | {row['busy_feasible']} |")
    L += ["", "Limit from which each node is fast enough (predicted latency / 0.9), ms:", "",
          "| node | edges idle | edges busy |", "|---|---|---|"]
    for node in lim["feasible_from_ms"]["idle"]:
        L.append(f"| {node} | {f(lim['feasible_from_ms']['idle'][node], 0)} | {f(lim['feasible_from_ms']['busy'][node], 0)} |")
    L += ["", "## Load, fluid model (mobilenetv2, 1000 ms)", "", "| req/s | mean µg (ours) | edge share |", "|---|---|---|"]
    for row in load["rows"][3::8]:
        L.append(f"| {row['rate']:.2f} | {f(row['carbon_aware_ug'])} | {100 * row['edge_share']:.0f}% |")
    L += [f"", f"cloud-only {f(load['cloud_only_ug'])} µg, greenest grid {f(load['greenest_grid_ug'])} µg (flat).",
          "", "## Idle power break-even (mobilenetv2)", "", "| idle W | vs us_east_1 req/s | vs stockholm req/s |", "|---|---|---|"]
    for row in idle["rows"][::3]:
        L.append(f"| {row['idle_w']:.1f} | {f(row['vs_us_east_1'], 2)} | {f(row['vs_stockholm'], 2)} |")
    L += ["", "Caveats: model predictions at config baselines (no queueing except where stated); the load sweep is a fluid "
          "approximation that ignores the shared Wi-Fi link; Edge 2 counts as a second phone.", ""]
    return "\n".join(L)


AXIS_LINE = P.AXIS


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--grid", default="", help="zone=g/kWh,... (default: static defaults in config.toml)")
    ap.add_argument("--tag", default="")
    ap.add_argument("--out", type=Path, default=None)
    a = ap.parse_args()
    s = load_settings()
    grid = dict(s.default_ci)
    note = "static defaults from config.toml"
    if a.grid:
        grid.update({k: float(v) for k, v in (p.split("=") for p in a.grid.split(","))})
        note = "given on the command line: " + a.grid
    import subprocess
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    res = {"generated": datetime.now().isoformat(timespec="seconds"), "git_commit": commit, **S.run_all(s, grid)}
    out = a.out or ROOT / "results" / (f"sensitivity_{datetime.now():%Y%m%d}" + (f"_{a.tag}" if a.tag else ""))
    out.mkdir(parents=True, exist_ok=True)
    P.setup()
    chart_network(res["network"], out / "1_network_energy.png")
    chart_k(res["k"], out / "2_wall_plug_k.png")
    chart_limit(res["limit"], out / "3_latency_limit.png")
    chart_load(res["load"], out / "4_load_fluid.png")
    chart_idle(res["idle"], out / "5_idle_break_even.png")
    (out / "summary.json").write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    (out / "summary.md").write_text(summary_md(res, note), encoding="utf-8")
    print((out / "summary.md").read_text(encoding="utf-8").split("## Network energy")[0])
    print(f"saved {out}")


if __name__ == "__main__":
    main()
