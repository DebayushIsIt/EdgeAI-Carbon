"""Per-policy metrics from a run directory (guide 2.6 steps 5 and 7).

Per (policy, repeat): requests, deadline misses (failed requests count as misses),
mean actual µg CO2 per inference (served requests), p50/p95 latency, routing split,
miss rate per latency limit, decision overhead. Then mean ± sample std across repeats,
and the carbon saving relative to cloud_only.
"""

from __future__ import annotations

import json
import math
import statistics
from collections import Counter, defaultdict
from pathlib import Path


def pct(xs: list[float], p: float) -> float:
    if not xs:
        return float("nan")
    xs = sorted(xs)
    return xs[min(len(xs) - 1, round(p / 100 * (len(xs) - 1)))]


def load_rows(run_dir: Path) -> list[dict]:
    with (run_dir / "rows.jsonl").open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def run_metrics(rows: list[dict]) -> dict:
    ok = [r for r in rows if r["status"] == "ok"]
    lat = [r["latency_ms"] for r in ok]
    n = len(rows)
    by_limit = defaultdict(list)
    for r in rows:
        by_limit[r["limit_ms"]].append(r)
    nodes = Counter(r["node"] for r in ok)
    dec = [r["decision_us"] for r in ok if r.get("decision_us") is not None]
    return {
        "requests": n,
        "failed": n - len(ok),
        "miss_rate": sum(not r.get("met_limit") for r in rows) / n if n else float("nan"),
        "mean_ug": statistics.fmean(r["actual_gco2_ug"] for r in ok) if ok else float("nan"),
        "p50_ms": pct(lat, 50),
        "p95_ms": pct(lat, 95),
        "split": {k: v / len(ok) for k, v in nodes.items()} if ok else {},
        "miss_rate_by_limit": {str(int(k)): sum(not r.get("met_limit") for r in v) / len(v)
                               for k, v in sorted(by_limit.items())},
        "decision_us_mean": statistics.fmean(dec) if dec else float("nan"),
        "decision_us_p95": pct(dec, 95),
    }


def _mean_sd(xs: list[float]) -> tuple[float, float]:
    xs = [x for x in xs if not math.isnan(x)]
    if not xs:
        return float("nan"), float("nan")
    return statistics.fmean(xs), (statistics.stdev(xs) if len(xs) > 1 else 0.0)


def summarize(rows: list[dict]) -> dict:
    groups = defaultdict(list)
    for r in rows:
        groups[(r["policy"], r["repeat"])].append(r)
    per_run = {k: run_metrics(v) for k, v in groups.items()}
    policies = sorted({p for p, _ in per_run})
    out = {}
    for p in policies:
        runs = [m for (pp, _), m in per_run.items() if pp == p]
        agg = {"repeats": len(runs)}
        for key in ("miss_rate", "mean_ug", "p50_ms", "p95_ms", "decision_us_mean", "decision_us_p95"):
            agg[key], agg[key + "_sd"] = _mean_sd([m[key] for m in runs])
        agg["requests_per_run"] = statistics.fmean(m["requests"] for m in runs)
        agg["failed_total"] = sum(m["failed"] for m in runs)
        nodes = sorted({n for m in runs for n in m["split"]})
        agg["split"] = {n: statistics.fmean(m["split"].get(n, 0.0) for m in runs) for n in nodes}
        limits = sorted({l for m in runs for l in m["miss_rate_by_limit"]}, key=float)
        agg["miss_rate_by_limit"] = {l: statistics.fmean(m["miss_rate_by_limit"].get(l, float("nan"))
                                                         for m in runs) for l in limits}
        out[p] = agg
    base = out.get("cloud_only", {}).get("mean_ug")
    for p, agg in out.items():
        agg["saving_vs_cloud_only"] = (1 - agg["mean_ug"] / base) if base else None
    return out


def to_markdown(summary: dict) -> str:
    def f(x, nd=1):
        return "n/a" if x is None or (isinstance(x, float) and math.isnan(x)) else f"{x:.{nd}f}"
    order = ["carbon_aware", "cloud_only", "edge_only", "round_robin", "latency_only",
             "greenest_grid", "prd_score"]
    rows = [p for p in order if p in summary] + [p for p in summary if p not in order]
    lines = ["| policy | µg CO2 / inference | saving vs cloud-only | over limit | p50 ms | p95 ms | routing split | decide µs |",
             "|---|---|---|---|---|---|---|---|"]
    for p in rows:
        a = summary[p]
        split = ", ".join(f"{n} {100 * s:.0f}%" for n, s in sorted(a["split"].items(), key=lambda kv: -kv[1]) if s >= 0.005)
        sav = a["saving_vs_cloud_only"]
        lines.append(
            f"| {p} | {f(a['mean_ug'])} ± {f(a['mean_ug_sd'])} | {'n/a' if sav is None else f'{100 * sav:.0f}%'} "
            f"| {f(100 * a['miss_rate'], 0)}% ± {f(100 * a['miss_rate_sd'], 0)} "
            f"| {f(a['p50_ms'], 0)} | {f(a['p95_ms'], 0)} ± {f(a['p95_ms_sd'], 0)} | {split} "
            f"| {f(a['decision_us_mean'], 0)} |")
    lines.append("")
    lines.append("Over-limit share by latency limit:")
    lines.append("")
    limits = sorted({l for a in summary.values() for l in a["miss_rate_by_limit"]}, key=float)
    lines.append("| policy | " + " | ".join(f"{l} ms" for l in limits) + " |")
    lines.append("|---|" + "---|" * len(limits))
    for p in rows:
        lines.append(f"| {p} | " + " | ".join(f"{f(100 * summary[p]['miss_rate_by_limit'].get(l, float('nan')), 0)}%"
                                             for l in limits) + " |")
    return "\n".join(lines) + "\n"


def analyze(run_dir: Path) -> dict:
    summary = summarize(load_rows(run_dir))
    (run_dir / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    (run_dir / "summary.md").write_text(to_markdown(summary), encoding="utf-8")
    return summary
