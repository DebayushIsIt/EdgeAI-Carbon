"""Evaluation framework: seeded workloads, replay timing, analysis maths."""

import asyncio
import json
import statistics

import pytest

from evaluation.analyze import run_metrics, summarize, to_markdown
from evaluation.runner import replay
from evaluation.workload import PROFILES, Burst, Profile, Request, generate


def test_workload_is_deterministic_per_seed():
    p = PROFILES["bursty"]
    assert generate(p, 7) == generate(p, 7)
    assert generate(p, 7) != generate(p, 8)


def test_workload_shape():
    p = Profile("t", duration_s=100, base_rate_per_s=1.0, bursts=(Burst(50, 10, 9.0),),
                limits_ms={250: 0.5, 1000: 0.5})
    reqs = generate(p, 1)
    ts = [r.t_s for r in reqs]
    assert ts == sorted(ts) and 0 <= ts[0] and ts[-1] < 100
    in_burst = sum(50 <= t < 60 for t in ts)
    outside = len(ts) - in_burst
    assert in_burst / 10 > 5 * (outside / 90)               # burst ~10/s vs base ~1/s
    assert {r.limit_ms for r in reqs} == {250.0, 1000.0}


def test_expected_request_count_matches_average():
    p = PROFILES["bursty"]
    mean = statistics.fmean(len(generate(p, s)) for s in range(40))
    assert mean == pytest.approx(p.expected_requests(), rel=0.08)


def test_replay_sends_on_schedule_and_keeps_order():
    sent = []

    async def send(r, policy):
        sent.append((r.t_s, policy))
        await asyncio.sleep(0.05)                          # slow scheduler: must not delay others
        return {"status": "ok", "met_limit": True}

    reqs = [Request(0.0, "m", 1000), Request(0.02, "m", 1000), Request(0.10, "m", 250)]
    rows = asyncio.run(replay(reqs, send, "carbon_aware"))
    assert [r["i"] for r in rows] == [0, 1, 2]
    assert all(r["policy"] == "carbon_aware" for r in rows)
    assert all(r["send_lag_ms"] < 30 for r in rows)         # concurrent, on time


def _row(policy, rep, node, ug, lat, limit, met=True, status="ok"):
    return {"policy": policy, "repeat": rep, "status": status, "node": node,
            "actual_gco2_ug": ug, "latency_ms": lat, "limit_ms": limit,
            "met_limit": met, "decision_us": 30.0}


def test_run_metrics():
    rows = [_row("p", 0, "edge1", 30, 100, 1000), _row("p", 0, "edge1", 40, 200, 1000),
            _row("p", 0, "stockholm", 80, 900, 250, met=False),
            {"policy": "p", "repeat": 0, "status": "http_503", "limit_ms": 1000, "met_limit": False}]
    m = run_metrics(rows)
    assert m["requests"] == 4 and m["failed"] == 1
    assert m["miss_rate"] == 0.5                            # one late + one failed
    assert m["mean_ug"] == 50                               # served requests only
    assert m["split"] == {"edge1": 2 / 3, "stockholm": 1 / 3}
    assert m["miss_rate_by_limit"] == {"250": 1.0, "1000": pytest.approx(1 / 3)}   # 2 met, 1 failed


def test_summary_mean_sd_and_saving():
    rows = []
    for rep, (ours, cloud) in enumerate([(40, 140), (60, 140)]):
        rows += [_row("carbon_aware", rep, "edge1", ours, 100, 1000)]
        rows += [_row("cloud_only", rep, "us_east_1", cloud, 300, 1000)]
    s = summarize(rows)
    assert s["carbon_aware"]["mean_ug"] == 50
    assert s["carbon_aware"]["mean_ug_sd"] == pytest.approx(statistics.stdev([40, 60]))
    assert s["carbon_aware"]["saving_vs_cloud_only"] == pytest.approx(1 - 50 / 140)
    assert s["cloud_only"]["saving_vs_cloud_only"] == pytest.approx(0)
    md = to_markdown(s)
    assert "| carbon_aware | 50.0 ± 14.1 | 64% |" in md


def test_compare_charts_render_and_label_layout(tmp_path):
    from evaluation.compare_charts import _group_points, _spread, render
    rows = []
    for rep in range(2):
        rows += [_row("carbon_aware", rep, "edge1", 35 + rep, 120, 1000)]
        rows += [_row("cloud_only", rep, "us_east_1", 126, 400, 1000)]
        rows += [_row("greenest_grid", rep, "stockholm", 80, 300, 250, met=False)]
        rows += [_row("prd_score", rep, "stockholm", 80, 300, 250, met=False)]
    (tmp_path / "rows.jsonl").write_text("\n".join(json.dumps(r) for r in rows))
    files = render(tmp_path)
    assert [f.name for f in files] == ["1_carbon_by_policy.png", "2_over_limit.png",
                                       "3_routing_split.png", "4_tradeoff.png"]
    assert all(f.stat().st_size > 10_000 for f in files)
    # coincident policies share one label; labels never closer than the minimum gap
    groups = _group_points([("a", 0, 80), ("b", 0, 80.5), ("c", 50, 30)], xr=100, yr=150)
    assert [g["names"] for g in groups] == [["a", "b"], ["c"]]
    ys = _spread([40, 41, 42, 100], min_gap=5)
    assert ys == [40, 45, 50, 100]
