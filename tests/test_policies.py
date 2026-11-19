"""Baseline policies (guide slide 17) on the frozen config, idle, mobilenetv2, 1 s limit.

Predicted per node: edge1 103 ms / 47 µg, edge2 82 / 47, mumbai 58 / 187,
us_east_1 298 / 141, stockholm 218 / 82 (grid IN-SO 630, IN-WE 660, PJM 390, SE 35).
"""

import asyncio
import dataclasses
import sqlite3

import httpx
import pytest
from fastapi.testclient import TestClient

from scheduler.decision import NoHealthyNodeError, evaluate
from scheduler.dispatcher import HttpDispatcher
from scheduler.main import create_app
from scheduler.policies import POLICIES, PolicyState, select

MN = "mobilenetv2"


def cands(states, settings, ci, limit=1000):
    return evaluate(states.values(), MN, limit, settings, ci)


def pick(policy, states, settings, ci, state=None, limit=1000):
    kinds = {n: s.spec.kind for n, s in states.items()}
    return select(policy, cands(states, settings, ci, limit), limit, settings.hysteresis,
                  kinds, MN, state or PolicyState())


@pytest.mark.parametrize("policy, expected", [
    ("carbon_aware", "edge2"),      # edges tie on carbon; edge2 is faster
    ("cloud_only", "us_east_1"),
    ("edge_only", "edge2"),         # least predicted latency among edges
    ("latency_only", "mumbai"),     # fastest, dirtiest cloud
    ("greenest_grid", "stockholm"), # cleanest grid, ignores energy
    ("prd_score", "stockholm"),     # 0.6*CI + 0.4*ms: dominated by grid intensity
])
def test_policy_choice(policy, expected, states, settings, ci):
    d = pick(policy, states, settings, ci)
    assert d.chosen == expected
    assert len(d.candidates) == 5                       # every policy logs all candidates


def test_round_robin_cycles_all_healthy_nodes(states, settings, ci):
    st = PolicyState()
    got = [pick("round_robin", states, settings, ci, st).chosen for _ in range(6)]
    assert got == ["edge1", "edge2", "mumbai", "stockholm", "us_east_1", "edge1"]


def test_cloud_only_falls_back_to_fastest_cloud(states, settings, ci):
    states["us_east_1"].healthy = False
    d = pick("cloud_only", states, settings, ci)
    assert (d.chosen, d.reason) == ("mumbai", "cloud_only_fallback")


def test_edge_only_without_edges_fails_loudly(states, settings, ci):
    states["edge1"].healthy = states["edge2"].healthy = False
    with pytest.raises(NoHealthyNodeError):
        pick("edge_only", states, settings, ci)


def test_unknown_policy(states, settings, ci):
    with pytest.raises(ValueError):
        pick("random", states, settings, ci)


def test_policy_hysteresis_is_kept_per_policy(states, settings, ci):
    st = PolicyState()
    pick("carbon_aware", states, settings, ci, st)
    pick("latency_only", states, settings, ci, st)
    assert st.last_choice == {("carbon_aware", MN): "edge2", ("latency_only", MN): "mumbai"}


# ---------------------------------------------------------------- through the API

@pytest.fixture
def api(settings, tmp_path):
    nodes = {n: dataclasses.replace(spec, host=f"{n}.test", port=8000)
             for n, spec in settings.nodes.items()}
    s = dataclasses.replace(settings, nodes=nodes, health_interval_s=3600, carbon_refresh_check_s=3600)

    def handler(request):
        if request.url.path == "/health":
            return httpx.Response(200, json={})
        return httpx.Response(200, json={"label": "x", "score": 1.0, "service_ms": 120.0,
                                         "infer_ms": 90.0, "wait_ms": 0.0})
    db = tmp_path / "log.db"
    app = create_app(s, HttpDispatcher(transport=httpx.MockTransport(handler)), db_path=db)
    with TestClient(app) as client:
        yield client, app, db


def test_api_policy_param_response_and_log(api):
    client, _, db = api
    out = client.post("/schedule", params={"policy": "latency_only"}, content=b"img").json()
    assert out["node"] == "mumbai" and out["policy"] == "latency_only"
    # actual carbon uses the measured 120 ms instead of the predicted 28 ms service time
    assert out["actual_gco2_ug"] > out["gco2_ug"]
    assert out["decision_us"] > 0
    con = sqlite3.connect(db)
    assert con.execute("SELECT policy, actual_ug IS NOT NULL FROM requests").fetchall() == [("latency_only", 1)]
    assert client.post("/schedule", params={"policy": "nope"}, content=b"img").status_code == 400
    assert client.get("/policies").json() == list(POLICIES)


def test_api_reset_restores_baselines(api):
    client, app, _ = api
    eng = app.state.engine
    client.post("/schedule", content=b"img")            # learns 120 ms on edge2
    assert eng.states["edge2"].service_ms[MN] != settings_baseline(eng, "edge2")
    assert client.post("/reset").status_code == 200
    assert eng.states["edge2"].service_ms[MN] == settings_baseline(eng, "edge2")
    assert eng.policy_state.last_choice == {}
    eng.states["mumbai"].queue = 1
    assert client.post("/reset").status_code == 409     # never while tasks are in flight
    eng.states["mumbai"].queue = 0


def settings_baseline(eng, node):
    return eng.settings.nodes[node].models[MN].service_ms
