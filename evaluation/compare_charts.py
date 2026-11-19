"""Report charts for a policy-comparison run (results/<run>/), from analyze.summarize().

    1_carbon_by_policy.png   mean actual µg CO2 per inference, ± sd over repeats
    2_over_limit.png         share of requests over their latency limit, per limit
    3_routing_split.png      where each policy sent its requests (node colours)
    4_tradeoff.png           carbon vs share over limit, one dot per policy

Same order of policies in every chart (lowest carbon first); ours is drawn in ink,
baselines in a neutral grey, so the eye goes to ours without a new hue. Node colours
come from plotstyle (the same as every other chart).
"""

from __future__ import annotations

import math
from pathlib import Path

from . import plotstyle as P
from .analyze import load_rows, summarize

plt = P.plt

POLICY_LABEL = {
    "carbon_aware": "carbon-aware (ours)",
    "cloud_only": "cloud-only (us-east-1)",
    "edge_only": "edge-only",
    "round_robin": "round-robin",
    "latency_only": "latency-only",
    "greenest_grid": "greenest grid",
    "prd_score": "PRD score",
}
OURS = "carbon_aware"
BASELINE_FILL = "#c3c2b7"                         # neutral grey for baselines
LIMIT_SHADES = {"250": "#1c5cab", "1000": "#3987e5", "3000": "#86b6ef"}   # one-hue ordinal ramp
NODE_ORDER = ["edge1", "edge2", "mumbai", "us_east_1", "stockholm"]


def _label(p: str) -> str:
    return POLICY_LABEL.get(p, p)


def _order(summary: dict) -> list[str]:
    return sorted(summary, key=lambda p: (math.isnan(summary[p]["mean_ug"]), summary[p]["mean_ug"]))


def _subtitle(meta: dict | None, n_repeats: int) -> str:
    if not meta:
        return f"{n_repeats} repeat(s)."
    prof = meta.get("profile", {})
    return (f"Profile {prof.get('name', '?')}, {prof.get('duration_s', 0):.0f} s per run, "
            f"{n_repeats} repeat(s), same seeded workload for every policy.")


def chart_carbon(summary, order, out: Path, sub: str):
    fig, ax = plt.subplots(figsize=(8.5, 0.55 * len(order) + 1.8))
    fig.subplots_adjust(top=1 - 1.0 / fig.get_figheight(), left=0.25, right=0.88,
                        bottom=0.55 / fig.get_figheight())
    ys = list(range(len(order)))[::-1]
    base = summary.get("cloud_only", {}).get("mean_ug")
    for y, p in zip(ys, order):
        a = summary[p]
        color = P.INK if p == OURS else BASELINE_FILL
        ax.barh(y, a["mean_ug"], height=0.5, color=color, zorder=2)
        if a["mean_ug_sd"] and a["repeats"] > 1:
            ax.errorbar(a["mean_ug"], y, xerr=a["mean_ug_sd"], color=P.INK_2, capsize=3,
                        linewidth=1, zorder=3)
        sav = a.get("saving_vs_cloud_only")
        txt = f"{a['mean_ug']:.1f} µg" + (f"  ({100 * sav:.0f}% below cloud-only)" if sav and p != "cloud_only" and sav > 0 else "")
        ax.annotate(txt, (a["mean_ug"] + (a["mean_ug_sd"] or 0), y), xytext=(6, 0),
                    textcoords="offset points", va="center", color=P.INK_2, fontsize=9)
    ax.set_yticks(ys)
    ax.set_yticklabels([_label(p) for p in order])
    ax.set_xlabel("Mean µg CO₂ per inference (actual, served requests)")
    ax.grid(axis="y", visible=False)
    ax.set_xlim(0, max(summary[p]["mean_ug"] + (summary[p]["mean_ug_sd"] or 0) for p in order) * 1.45)
    P.title(fig, "Carbon per inference by routing policy", sub + " Error bars: ± 1 sd over repeats.")
    fig.savefig(out, dpi=200)
    plt.close(fig)


def chart_over_limit(summary, order, out: Path, sub: str):
    limits = sorted({l for a in summary.values() for l in a["miss_rate_by_limit"]}, key=float)
    fig, ax = plt.subplots(figsize=(8.5, 0.75 * len(order) + 2.2))
    fig.subplots_adjust(top=1 - 1.25 / fig.get_figheight(), left=0.25, right=0.95,
                        bottom=0.6 / fig.get_figheight())
    h = 0.8 / max(1, len(limits))
    ys = list(range(len(order)))[::-1]
    for i, l in enumerate(limits):
        vals = [100 * summary[p]["miss_rate_by_limit"].get(l, float("nan")) for p in order]
        offs = [y + 0.4 - h * (i + 0.5) for y in ys]
        ax.barh(offs, vals, height=h * 0.85, color=LIMIT_SHADES.get(l, P.MUTED), label=f"{l} ms limit", zorder=2)
        for y, v in zip(offs, vals):
            if not math.isnan(v):
                ax.annotate(f"{v:.0f}%", (v, y), xytext=(4, 0), textcoords="offset points", va="center",
                            color=P.INK_2, fontsize=8)
    ax.set_yticks(ys)
    ax.set_yticklabels([_label(p) for p in order])
    top = max((100 * v for a in summary.values() for v in a["miss_rate_by_limit"].values()
               if not math.isnan(v)), default=0)
    ax.set_xlim(0, min(110, max(10, top * 1.25)))
    ax.set_xlabel("Requests over their latency limit (%)")
    ax.grid(axis="y", visible=False)
    ax.legend(loc="lower left", bbox_to_anchor=(0, 1.0), ncol=len(limits), fontsize=9,
              handlelength=1.2, borderaxespad=0.3)
    P.title(fig, "How often each policy misses the deadline", sub + " Failed requests count as misses.")
    fig.savefig(out, dpi=200)
    plt.close(fig)


def chart_split(summary, order, out: Path, sub: str):
    nodes = [n for n in NODE_ORDER if any(summary[p]["split"].get(n, 0) > 0 for p in order)]
    fig, ax = plt.subplots(figsize=(8.5, 0.55 * len(order) + 2.0))
    fig.subplots_adjust(top=1 - 1.0 / fig.get_figheight(), left=0.25, right=0.97,
                        bottom=0.95 / fig.get_figheight())
    ys = list(range(len(order)))[::-1]
    for y, p in zip(ys, order):
        left = 0.0
        for n in nodes:
            w = 100 * summary[p]["split"].get(n, 0.0)
            if w <= 0:
                continue
            # 2 px surface gap between segments: white edge around each segment
            ax.barh(y, w, left=left, height=0.5, color=P.NODE_COLOR[n], edgecolor=P.SURFACE,
                    linewidth=1.5, zorder=2)
            if w >= 12:                       # label only where it fits
                ink = "#0b0b0b" if n == "stockholm" else "#ffffff"
                ax.text(left + w / 2, y, f"{w:.0f}%", ha="center", va="center", color=ink, fontsize=8.5, zorder=3)
            left += w
    handles, labels = [], []
    for n in nodes:
        handles.append(plt.Rectangle((0, 0), 1, 1, color=P.NODE_COLOR[n]))
        labels.append(P.NODE_LABEL[n])
    ax.legend(handles, labels, loc="upper center", bbox_to_anchor=(0.5, -0.16), ncol=len(nodes),
              fontsize=9, handlelength=1.2)
    ax.set_yticks(ys)
    ax.set_yticklabels([_label(p) for p in order])
    ax.set_xlim(0, 100)
    ax.set_xlabel("Share of served requests (%)")
    ax.grid(axis="y", visible=False)
    P.title(fig, "Where each policy sent its requests", sub)
    fig.savefig(out, dpi=200)
    plt.close(fig)


def _group_points(pts, xr, yr, tol=0.02):
    """Merge policies whose dots coincide (within tol of each axis range)."""
    groups = []
    for p, x, y in pts:
        for g in groups:
            if abs(g["x"] - x) <= tol * xr and abs(g["y"] - y) <= tol * yr:
                g["names"].append(p)
                break
        else:
            groups.append({"x": x, "y": y, "names": [p]})
    return groups


def _spread(ys, min_gap):
    """Label y positions, in order of ys, nudged apart by at least min_gap."""
    order = sorted(range(len(ys)), key=lambda i: ys[i])
    placed = [0.0] * len(ys)
    last = -math.inf
    for i in order:
        placed[i] = max(ys[i], last + min_gap)
        last = placed[i]
    return placed


def chart_tradeoff(summary, order, out: Path, sub: str):
    fig, ax = plt.subplots(figsize=(8, 5))
    fig.subplots_adjust(top=0.84, left=0.10, right=0.95, bottom=0.12)
    xmax = max(100 * summary[p]["miss_rate"] for p in order) * 1.35 + 2
    ymax = max(summary[p]["mean_ug"] for p in order) * 1.2
    for p in order:
        a = summary[p]
        x, y = 100 * a["miss_rate"], a["mean_ug"]
        if a["repeats"] > 1:
            ax.errorbar(x, y, xerr=100 * a["miss_rate_sd"], yerr=a["mean_ug_sd"], color=P.AXIS,
                        linewidth=1, capsize=2, zorder=2)
        P.marker(ax, x, y, P.INK if p == OURS else P.MUTED, size=10 if p == OURS else 8, zorder=4)
    groups = _group_points([(p, 100 * summary[p]["miss_rate"], summary[p]["mean_ug"]) for p in order],
                           xmax, ymax)
    label_y = _spread([g["y"] for g in groups], min_gap=0.065 * ymax)
    for g, ly in zip(groups, label_y):
        text = ", ".join(_label(n) for n in g["names"])
        ours = OURS in g["names"]
        # start the label past this point's horizontal error bar, so the bar never runs through text
        xerr = max(100 * summary[n]["miss_rate_sd"] if summary[n]["repeats"] > 1 else 0.0 for n in g["names"])
        lx = g["x"] + xerr + 0.02 * xmax
        # ...and past any other dot (with its error bar) at about the label's height
        for o in groups:
            if o is not g and o["x"] >= g["x"] and abs(o["y"] - ly) < 0.05 * ymax:
                oerr = max(100 * summary[n]["miss_rate_sd"] if summary[n]["repeats"] > 1 else 0.0
                           for n in o["names"])
                lx = max(lx, o["x"] + oerr + 0.02 * xmax)
        if abs(ly - g["y"]) > 1e-9:                      # moved: leader line back to the dot
            ax.plot([g["x"], lx], [g["y"], ly], color=P.AXIS, linewidth=0.8, zorder=3)
        ax.annotate(text, (lx, ly), xytext=(3, 0), textcoords="offset points", va="center",
                    color=P.INK if ours else P.INK_2, fontsize=9,
                    fontweight="bold" if ours else "normal", zorder=6,
                    bbox=dict(boxstyle="square,pad=0.15", facecolor=P.SURFACE, edgecolor="none"))
    ax.set_xlim(0, xmax)
    ax.set_ylim(0, ymax)
    ax.set_xlabel("Requests over their latency limit (%)")
    ax.set_ylabel("Mean µg CO₂ per inference")
    ax.annotate("better: lower and further left", (0.99, 0.02), xycoords="axes fraction", ha="right",
                color=P.MUTED, fontsize=8.5)
    P.title(fig, "Carbon vs deadline misses", sub)
    fig.savefig(out, dpi=200)
    plt.close(fig)


def render(run_dir: Path, summary: dict | None = None, meta: dict | None = None) -> list[Path]:
    import json
    run_dir = Path(run_dir)
    if summary is None:
        summary = summarize(load_rows(run_dir))
    if meta is None and (run_dir / "meta.json").exists():
        meta = json.loads((run_dir / "meta.json").read_text(encoding="utf-8"))
    order = _order(summary)
    reps = max((a["repeats"] for a in summary.values()), default=0)
    sub = _subtitle(meta, reps)
    out = run_dir / "charts"
    out.mkdir(exist_ok=True)
    P.setup()
    files = [out / "1_carbon_by_policy.png", out / "2_over_limit.png",
             out / "3_routing_split.png", out / "4_tradeoff.png"]
    chart_carbon(summary, order, files[0], sub)
    chart_over_limit(summary, order, files[1], sub)
    chart_split(summary, order, files[2], sub)
    chart_tradeoff(summary, order, files[3], sub)
    return files
