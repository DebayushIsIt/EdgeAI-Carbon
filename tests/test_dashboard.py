"""Dashboard queries against a real decision log written by the scheduler (fake nodes)."""

import dataclasses
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from dashboard import data as D
from scheduler.dispatcher import HttpDispatcher
from scheduler.main import create_app


@pytest.fixture
def db(settings, tmp_path):
    nodes = {n: dataclasses.replace(spec, host=f"{n}.test", port=8000) for n, spec in settings.nodes.items()}
    s = dataclasses.replace(settings, nodes=nodes, health_interval_s=3600, carbon_refresh_check_s=3600)

    def handler(request):
        if request.url.path == "/health":
            return httpx.Response(200, json={})
        return httpx.Response(200, json={"label": "x", "score": 1.0, "service_ms": 50.0,
                                         "infer_ms": 40.0, "wait_ms": 0.0})
    path = tmp_path / "log.db"
    app = create_app(s, HttpDispatcher(transport=httpx.MockTransport(handler)), db_path=path)
    with TestClient(app) as client:
        for policy in ("carbon_aware", "carbon_aware", "cloud_only"):
            assert client.post("/schedule", params={"policy": policy}, content=b"img").status_code == 200
    return path


def test_queries_kpis_and_split(db):
    con = D.connect(db)
    rows = D.recent_requests(con, time.time() - 600)
    assert len(rows) == 3 and rows[0]["ts"] >= rows[-1]["ts"]            # newest first
    assert all(r["cloud_only_ug"] for r in rows)                          # us_east_1 reference found
    assert D.policies_seen(con) == ["carbon_aware", "cloud_only"]
    ours = D.recent_requests(con, time.time() - 600, "carbon_aware")
    k = D.kpis(ours)
    assert k["served"] == 2 and k["within_limit"] == 1.0
    assert 0 < k["saving_vs_cloud_only"] < 1                              # edge is cleaner than us-east-1
    assert D.kpis(D.recent_requests(con, time.time() - 600, "cloud_only"))["saving_vs_cloud_only"] < 0.2
    assert sum(D.routing_split(rows).values()) == 3
    assert D.recent_requests(con, time.time() + 60) == []                 # window filter
    con.close()


def test_missing_db_and_empty_kpis(tmp_path):
    assert D.connect(tmp_path / "nope.db") is None
    k = D.kpis([])
    assert k["requests"] == 0 and k["mean_ug"] is None and k["saving_vs_cloud_only"] is None


def test_api_get_returns_none_when_scheduler_is_down():
    assert D.api_get("http://127.0.0.1:9", "/nodes", timeout=0.5) is None
