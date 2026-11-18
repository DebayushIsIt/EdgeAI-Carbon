"""wait_ms (PR #2): time a request queued at the node is not learned as network time."""

import asyncio
import sqlite3
import time

import httpx
import pytest

from scheduler.config import NodeSpec, ModelProfile
from scheduler.decision_log import DecisionLog
from scheduler.dispatcher import HttpDispatcher
from scheduler.latency import NodeState


def node_state():
    spec = NodeSpec(name="n", kind="edge", zone="IN-SO", rtt_ms=30, p_idle_w=0.5, p_active_w=3.2,
                    k=1.25, models={"mobilenetv2": ModelProfile(60, "onnxruntime", "fp32")},
                    host="n.test", port=8000)
    return NodeState(spec)


def slow_node(total_s, reply):
    """A node whose reply takes `total_s` seconds end to end."""
    def handler(request: httpx.Request) -> httpx.Response:
        time.sleep(total_s)
        return httpx.Response(200, json={"label": "x", "score": 1.0, "infer_ms": 40, **reply})
    return HttpDispatcher(transport=httpx.MockTransport(handler))


def infer(dispatcher):
    return asyncio.run(dispatcher.infer(node_state(), "mobilenetv2", b"img"))


def test_wait_is_subtracted_from_network_time():
    # 300 ms end to end = 200 ms waiting for the lock + 50 ms service + ~50 ms network
    r = infer(slow_node(0.30, {"service_ms": 50.0, "wait_ms": 200.0}))
    assert r["wait_ms"] == 200.0
    assert 20 <= r["net_ms"] <= 150, r["net_ms"]          # not ~250


def test_missing_wait_ms_counts_as_zero():
    # older nodes (before PR #2) don't report it: same behaviour as before
    r = infer(slow_node(0.30, {"service_ms": 50.0}))
    assert "wait_ms" not in r
    assert 220 <= r["net_ms"] <= 400, r["net_ms"]


def test_net_ms_never_negative():
    r = infer(slow_node(0.0, {"service_ms": 50.0, "wait_ms": 500.0}))
    assert r["net_ms"] == 0.0


def test_old_database_gets_wait_ms_column(tmp_path):
    db = tmp_path / "old.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE requests (id INTEGER PRIMARY KEY, ts REAL NOT NULL, model TEXT NOT NULL, "
                "latency_limit_ms REAL NOT NULL, image_kb REAL, status TEXT NOT NULL, chosen TEXT, "
                "reason TEXT, attempts INTEGER, predicted_latency_ms REAL, predicted_ug REAL, "
                "actual_latency_ms REAL, service_ms REAL, net_ms REAL, met_limit INTEGER, label TEXT, "
                "score REAL, decision_us REAL, error TEXT)")
    con.execute("INSERT INTO requests (ts, model, latency_limit_ms, status) VALUES (1, 'm', 1000, 'ok')")
    con.commit()
    con.close()
    log = DecisionLog(db)                                  # must not fail on the old schema
    cols = {r[1] for r in log.db.execute("PRAGMA table_info(requests)")}
    assert "wait_ms" in cols
    assert log.db.execute("SELECT count(*) FROM requests").fetchone()[0] == 1   # data kept
    log.close()


def test_dispatcher_drops_idle_connections_before_the_nodes_do():
    # uvicorn (node/server.py) closes idle keep-alive connections after 5 s; reusing one
    # at that moment fails with ReadError and would mark a healthy node down
    import inspect
    import uvicorn.config
    from scheduler.dispatcher import KEEPALIVE_EXPIRY_S
    node_timeout = inspect.signature(uvicorn.config.Config.__init__).parameters["timeout_keep_alive"].default
    assert KEEPALIVE_EXPIRY_S < node_timeout
    d = HttpDispatcher()
    assert d.client._transport._pool._keepalive_expiry == KEEPALIVE_EXPIRY_S
    asyncio.run(d.aclose())
