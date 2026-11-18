"""Stale estimates relax toward the measured baseline, so a node that isn't chosen
after a burst isn't written off forever (live evaluation 2026-11-18: stockholm's
learned RTT stuck at 1169 ms, so later 1 s bursts could no longer spill to it)."""

import asyncio

import httpx
import pytest

from conftest import queue_work
from scheduler.decision_log import DecisionLog
from scheduler.dispatcher import HttpDispatcher
from scheduler.engine import Engine
from scheduler.latency import NodeState


class Clock:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


def test_relaxes_toward_baseline_after_grace(settings):
    st = NodeState(settings.nodes["stockholm"])            # baseline rtt 190 in the frozen config
    st.record_rtt(1169, alpha=1.0, now=0)                   # burst-time sample
    st.relax(now=4, half_life_s=20, grace_s=5)
    assert st.rtt_ms == 1169                                # still inside the grace period
    st.relax(now=25, half_life_s=20, grace_s=5)             # 20 s past grace: gap halves
    assert st.rtt_ms == pytest.approx(190 + (1169 - 190) / 2)
    st.relax(now=25 + 200, half_life_s=20, grace_s=5)       # long idle: back at baseline
    assert st.rtt_ms == pytest.approx(190, abs=1)


def test_repeated_relax_calls_compound_like_one(settings):
    a, b = NodeState(settings.nodes["mumbai"]), NodeState(settings.nodes["mumbai"])
    for st in (a, b):
        st.record_rtt(1000, alpha=1.0, now=0)
    for t in range(6, 66):                                  # relax every second (as before each decision)
        a.relax(now=t, half_life_s=20, grace_s=5)
    b.relax(now=65, half_life_s=20, grace_s=5)              # once
    assert a.rtt_ms == pytest.approx(b.rtt_ms)


def test_recent_sample_is_not_relaxed_and_service_time_relaxes_too(settings):
    st = NodeState(settings.nodes["edge1"])
    base = settings.nodes["edge1"].models["mobilenetv2"].service_ms
    st.record_service("mobilenetv2", 200, alpha=1.0, now=0)
    st.record_service("mobilenetv2", 200, alpha=1.0, now=30)   # used again
    st.relax(now=33, half_life_s=20, grace_s=5)
    assert st.service_ms["mobilenetv2"] == 200              # fresh sample: untouched
    st.relax(now=30 + 5 + 40, half_life_s=20, grace_s=5)    # 2 half-lives past grace
    assert st.service_ms["mobilenetv2"] == pytest.approx(base + (200 - base) / 4)


def test_never_sampled_estimates_stay_at_baseline(settings):
    st = NodeState(settings.nodes["us_east_1"])
    st.relax(now=10_000, half_life_s=20, grace_s=5)
    assert st.rtt_ms == settings.nodes["us_east_1"].rtt_ms


def _engine(settings, clock):
    def handler(request):
        return httpx.Response(200, json={"label": "x", "score": 1.0, "service_ms": 5.0,
                                         "infer_ms": 4.0, "wait_ms": 0.0})
    return Engine(settings, HttpDispatcher(transport=httpx.MockTransport(handler)),
                  DecisionLog(":memory:"), clock=clock)


def test_stockholm_recovers_after_a_burst_and_takes_the_next_spill(settings):
    """The live-evaluation failure, replayed: stockholm learned 1169 ms in a burst
    (frozen-config baseline 190 ms). Edges are busy again later."""
    clock = Clock(t=1000.0)
    eng = _engine(settings, clock)
    sto = eng.states["stockholm"]
    sto.record_rtt(1169, alpha=1.0, now=clock())               # burst-time estimate
    for e in ("edge1", "edge2"):
        queue_work(eng.states[e], "mobilenetv2", 2000)

    # right after the burst: stockholm (1169 + 28 ms) is over the 900 ms budget, so a
    # dirtier cloud gets the spill (us_east_1 in the frozen config)
    out = asyncio.run(eng.schedule(b"img", "mobilenetv2", 1000))
    assert out["node"] != "stockholm" and out["node"] in ("mumbai", "us_east_1")

    clock.t += 60                                               # a minute without stockholm replies
    out = asyncio.run(eng.schedule(b"img", "mobilenetv2", 1000))
    assert out["node"] == "stockholm"                           # greenest feasible again
    assert eng.states["stockholm"].rtt_ms < 900


def test_busy_node_is_not_relaxed(settings):
    clock = Clock()
    eng = _engine(settings, clock)
    sto = eng.states["stockholm"]
    sto.record_rtt(1169, alpha=1.0, now=clock())
    sto.queue = 3                                               # tasks still in flight
    clock.t += 120
    eng.relax_estimates()
    assert sto.rtt_ms == 1169
