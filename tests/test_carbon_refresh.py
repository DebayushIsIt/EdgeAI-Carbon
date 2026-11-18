"""Carbon data never stalls routing: failure back-off, background mode, and the
scheduler's background refresh. A slow or dead carbon API must not slow requests."""

import dataclasses
import threading
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from conftest import GRID
from scheduler.carbon_provider import CarbonIntensityProvider
from scheduler.dispatcher import HttpDispatcher
from scheduler.main import create_app


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


class CountingFetcher:
    def __init__(self, values=None, fail=False, delay_s=0.0):
        self.values, self.fail, self.delay_s = values or GRID, fail, delay_s
        self.calls = 0
        self.lock = threading.Lock()

    def __call__(self, zone):
        with self.lock:
            self.calls += 1
        if self.delay_s:
            time.sleep(self.delay_s)
        if self.fail:
            raise TimeoutError("carbon API down")
        return self.values[zone]


# ---------------------------------------------------------------- provider (inline mode)

def test_failed_fetch_backs_off_instead_of_retrying_every_request():
    clock, fetch = Clock(), CountingFetcher(fail=True)
    p = CarbonIntensityProvider(fetch, {"SE-SE3": 35}, ttl_s=300, clock=clock, retry_after_s=60)
    for _ in range(50):                                   # 50 requests while the API is down
        assert p.get("SE-SE3").tier == "default"
    assert fetch.calls == 1                               # not 50
    clock.t = 59
    p.get("SE-SE3")
    assert fetch.calls == 1                               # still inside the back-off
    clock.t = 61
    p.get("SE-SE3")
    assert fetch.calls == 2                               # retried after 60 s


def test_recovery_after_backoff_returns_live_value():
    clock, fetch = Clock(), CountingFetcher(fail=True)
    p = CarbonIntensityProvider(fetch, {"SE-SE3": 35}, clock=clock, retry_after_s=60)
    p.get("SE-SE3")
    fetch.fail = False
    clock.t = 61
    r = p.get("SE-SE3")
    assert (r.tier, r.g_per_kwh) == ("live", 35)


def test_stale_value_served_during_backoff():
    clock, fetch = Clock(), CountingFetcher()
    p = CarbonIntensityProvider(fetch, {}, ttl_s=300, clock=clock, retry_after_s=60)
    assert p.get("IN-SO").tier == "live"
    fetch.fail = True
    clock.t = 400                                         # cache expired, API down
    r = p.get("IN-SO")
    assert (r.tier, r.g_per_kwh, r.age_s) == ("stale", 630, 400)
    clock.t = 420
    p.get("IN-SO")
    assert fetch.calls == 2                               # one success + one failure, no more


# ---------------------------------------------------------------- provider (background mode)

def test_background_mode_never_fetches_in_get():
    clock, fetch = Clock(), CountingFetcher()
    p = CarbonIntensityProvider(fetch, {"IN-SO": 630}, ttl_s=300, clock=clock, background=True)
    assert p.get("IN-SO").tier == "default" and fetch.calls == 0
    assert p.needs_refresh("IN-SO")
    p.record_success("IN-SO", 593)
    assert (p.get("IN-SO").tier, p.get("IN-SO").g_per_kwh) == ("cache", 593)
    assert not p.needs_refresh("IN-SO")
    clock.t = 301
    r = p.get("IN-SO")
    assert (r.tier, r.g_per_kwh) == ("stale", 593)        # old value until the task refreshes
    assert p.needs_refresh("IN-SO") and fetch.calls == 0
    p.record_failure("IN-SO")
    assert not p.needs_refresh("IN-SO")                   # backing off
    clock.t = 362
    assert p.needs_refresh("IN-SO")


# ---------------------------------------------------------------- scheduler integration

def _app(settings, tmp_path, fetcher, **overrides):
    nodes = {n: dataclasses.replace(spec, host=f"{n}.test", port=8000)
             for n, spec in settings.nodes.items()}
    s = dataclasses.replace(settings, nodes=nodes, health_interval_s=3600,
                            carbon_refresh_check_s=3600, **overrides)

    def handler(request):
        if request.url.path == "/health":
            return httpx.Response(200, json={"node": "x"})
        return httpx.Response(200, json={"label": "x", "score": 1.0, "service_ms": 50.0,
                                         "infer_ms": 40.0, "wait_ms": 0.0})
    return create_app(s, HttpDispatcher(transport=httpx.MockTransport(handler)),
                      fetcher=fetcher, db_path=tmp_path / "log.db")


IMG = b"\xff\xd8fake" * 100


def test_scheduler_uses_live_values_fetched_at_startup(settings, tmp_path):
    live = {"IN-SO": 593, "IN-WE": 710, "US-MIDA-PJM": 403, "SE-SE3": 37}
    fetch = CountingFetcher(values=live)
    with TestClient(_app(settings, tmp_path, fetch)) as client:
        calls_after_start = fetch.calls
        assert calls_after_start == 4                     # one per zone, at startup
        for _ in range(20):
            out = client.post("/schedule", params={"latency_limit_ms": 1000}, content=IMG).json()
            assert out["ci_tier"] == "cache"
        assert fetch.calls == calls_after_start           # requests never fetch
        zones = client.get("/carbon").json()["zones"]
        assert {z: v["g_per_kwh"] for z, v in zones.items()} == live
        assert all(v["tier"] == "cache" for v in zones.values())


def test_dead_slow_carbon_api_does_not_slow_requests(settings, tmp_path):
    # every fetch hangs 1.5 s and then fails: the worst case for the old inline provider
    fetch = CountingFetcher(fail=True, delay_s=1.5)
    # retry_after 0: without background mode, every request would fetch again
    with TestClient(_app(settings, tmp_path, fetch, carbon_retry_after_s=0)) as client:
        t0 = time.perf_counter()
        for _ in range(10):
            out = client.post("/schedule", params={"latency_limit_ms": 1000}, content=IMG).json()
            assert out["ci_tier"] == "default"            # routing continues on defaults
        elapsed = time.perf_counter() - t0
        assert elapsed < 1.0, f"10 requests took {elapsed:.2f} s"   # inline: >= 10 x 1.5 s
        status = client.get("/carbon").json()["zones"]
        assert all(v["last_failure_s_ago"] is not None for v in status.values())
