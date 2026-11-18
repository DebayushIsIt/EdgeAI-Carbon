"""Scheduler API end to end with fake nodes (httpx.MockTransport): dispatch, learning,
retries, health checks and the SQLite decision log. No network, no real nodes."""

import asyncio
import dataclasses
import json
import sqlite3

import httpx
import pytest
from fastapi.testclient import TestClient

from scheduler.dispatcher import HttpDispatcher
from scheduler.main import create_app

IMG = b"\xff\xd8fake-jpeg-bytes" * 1000          # ~16 KB; fake nodes never decode it


class FakeNodes:
    """Behaviour per node: up, service_ms, and what /infer does (ok | down | 404 | 400)."""

    def __init__(self, names):
        self.cfg = {n: {"up": True, "service_ms": 50.0, "infer": "ok"} for n in names}
        self.calls: list[str] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        node = request.url.host.removesuffix(".test")
        c = self.cfg[node]
        if not c["up"]:
            raise httpx.ConnectError("connection refused", request=request)
        if request.url.path == "/health":
            return httpx.Response(200, json={"node": node})
        self.calls.append(node)
        if c["infer"] == "down":
            raise httpx.ReadTimeout("timed out", request=request)
        if c["infer"] == "404":
            return httpx.Response(404, json={"detail": "model not loaded"})
        if c["infer"] == "400":
            return httpx.Response(400, json={"detail": "body is not a decodable image"})
        return httpx.Response(200, json={
            "label": "pinwheel", "score": 0.9, "service_ms": c["service_ms"],
            **({"wait_ms": c["wait_ms"]} if "wait_ms" in c else {}),
            "infer_ms": c["service_ms"] * 0.7, "model": request.url.params["model"],
            "runtime": "onnxruntime", "precision": "fp32", "threads": 2, "node": node})


@pytest.fixture
def setup(settings, tmp_path):
    nodes = {n: dataclasses.replace(spec, host=f"{n}.test", port=8000)
             for n, spec in settings.nodes.items()}
    s = dataclasses.replace(settings, nodes=nodes, health_interval_s=3600)
    fake = FakeNodes(nodes)
    db = tmp_path / "log.db"
    app = create_app(s, HttpDispatcher(transport=httpx.MockTransport(fake.handler)), db_path=db)
    with TestClient(app) as client:
        yield client, fake, db, app


def rows(db, sql, *args):
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in con.execute(sql, args)]
    finally:
        con.close()


def post(client, model="mobilenetv2", limit=1000, body=IMG):
    return client.post("/schedule", params={"model": model, "latency_limit_ms": limit}, content=body)


def test_routes_to_greenest_feasible_node_and_logs_every_candidate(setup):
    client, fake, db, _ = setup
    r = post(client)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["node"] in ("edge1", "edge2") and out["reason"] == "min_carbon"
    assert out["attempts"] == 1 and out["met_limit"] and out["label"] == "pinwheel"
    assert out["ci_tier"] == "default"                  # no live carbon data configured yet

    req = rows(db, "SELECT * FROM requests")
    assert len(req) == 1 and req[0]["status"] == "ok" and req[0]["chosen"] == out["node"]
    assert req[0]["decision_us"] > 0
    cands = rows(db, "SELECT * FROM candidates WHERE request_id = ?", req[0]["id"])
    assert {c["node"] for c in cands} == {"edge1", "edge2", "mumbai", "us_east_1", "stockholm"}
    assert sum(c["chosen"] for c in cands) == 1
    assert all(c["ci_tier"] == "default" and c["total_ug"] > 0 for c in cands)


def test_reply_updates_ewma_service_time_rtt_and_queue(setup):
    client, fake, _, app = setup
    fake.cfg["edge2"]["service_ms"] = 180.0
    fake.cfg["edge1"]["up"] = False                     # force edge2
    asyncio.run(app.state.engine.check_health())
    before = app.state.engine.states["edge2"].service_ms["mobilenetv2"]
    assert post(client).json()["node"] == "edge2"
    st = app.state.engine.states["edge2"]
    assert st.service_ms["mobilenetv2"] == pytest.approx(0.8 * before + 0.2 * 180.0)
    assert st.queue == 0                                 # back to idle after the reply
    assert st.rtt_ms != 2                                # learned from e2e - service


def test_failed_node_is_marked_down_and_task_retried_elsewhere(setup):
    client, fake, db, app = setup
    fake.cfg["edge2"]["infer"] = "down"                  # edge2 wins on latency, then times out
    out = post(client).json()
    assert out["attempts"] == 2 and out["node"] == "edge1"
    assert app.state.engine.states["edge2"].healthy is False
    chosen = rows(db, "SELECT attempt, node, outcome FROM candidates WHERE chosen = 1 ORDER BY attempt")
    assert chosen == [{"attempt": 1, "node": "edge2", "outcome": "node_down"},
                      {"attempt": 2, "node": "edge1", "outcome": "ok"}]
    # the next request does not try edge2 again
    fake.calls.clear()
    assert post(client).json()["node"] == "edge1" and fake.calls == ["edge1"]


def test_node_without_the_model_is_skipped_but_stays_healthy(setup):
    client, fake, _, app = setup
    fake.cfg["edge2"]["infer"] = "404"
    out = post(client).json()
    assert out["node"] == "edge1" and out["attempts"] == 2
    assert app.state.engine.states["edge2"].healthy is True


def test_all_nodes_down_returns_503_and_is_logged(setup):
    client, fake, db, app = setup
    for c in fake.cfg.values():
        c["up"] = False
    asyncio.run(app.state.engine.check_health())
    r = post(client)
    assert r.status_code == 503
    req = rows(db, "SELECT status, error FROM requests")
    assert req == [{"status": "failed", "error": "no healthy node can serve this request"}]


def test_health_check_brings_a_node_back(setup):
    client, fake, _, app = setup
    eng = app.state.engine
    fake.cfg["mumbai"]["up"] = False
    assert asyncio.run(eng.check_health())["mumbai"] is False
    fake.cfg["mumbai"]["up"] = True
    assert asyncio.run(eng.check_health())["mumbai"] is True
    assert {n["node"]: n["healthy"] for n in client.get("/nodes").json()}["mumbai"] is True


def test_bad_input(setup):
    client, fake, db, _ = setup
    assert post(client, model="resnet50").status_code == 400
    assert post(client, body=b"").status_code == 400
    assert post(client, limit=0).status_code == 400
    fake.cfg["edge1"]["infer"] = fake.cfg["edge2"]["infer"] = "400"   # node can't decode it
    r = post(client)
    assert r.status_code == 400 and len(fake.calls) == 1             # no retry on bad input
    assert rows(db, "SELECT status FROM requests") == [{"status": "bad_request"}]


def test_busy_edges_spill_to_stockholm_through_the_api(setup):
    client, fake, _, app = setup
    for e in ("edge1", "edge2"):
        app.state.engine.states[e].queue = 30            # ~2.4 s of queued work each
    out = post(client, limit=1000).json()
    assert out["node"] == "stockholm"
    for e in ("edge1", "edge2"):
        app.state.engine.states[e].queue = 0


def test_wait_ms_is_returned_and_logged(setup):
    client, fake, db, _ = setup
    fake.cfg["edge2"]["wait_ms"] = 12.5
    out = post(client).json()
    assert out["node"] == "edge2" and out["wait_ms"] == 12.5 and out["net_ms"] >= 0
    assert rows(db, "SELECT wait_ms FROM requests") == [{"wait_ms": 12.5}]
    fake.cfg["edge2"].pop("wait_ms")                       # a node without PR #2
    out = post(client).json()
    assert out["wait_ms"] is None
    assert rows(db, "SELECT wait_ms FROM requests ORDER BY id")[-1] == {"wait_ms": None}
