"""TC1-TC10 from the presenter guide (slide 20), with the phone as Edge 1.

Inputs are the frozen ⚑ estimates in tests/fixtures/config_frozen.toml.
Edge 2 has the same profile as Edge 1, so "edge" cases busy or check both.
"""

import dataclasses

import pytest

from conftest import GRID, queue_work
from scheduler.carbon import CarbonEstimate
from scheduler.carbon_provider import CarbonIntensityProvider, CIReading
from scheduler.decision import Candidate, NoHealthyNodeError, choose, decide

MN = "mobilenetv2"
EDGES = ("edge1", "edge2")
CLOUDS = ("mumbai", "us_east_1", "stockholm")


def by_node(decision):
    return {c.node: c for c in decision.candidates}


# ---------------------------------------------------------------- normal and load

def test_tc1_idle_routes_to_edge(states, settings, ci):
    d = decide(states.values(), MN, 1000, settings, ci)
    c = by_node(d)
    assert d.chosen in EDGES and d.reason == "min_carbon"
    assert all(c[e].feasible for e in c)
    # the edge beats every cloud on carbon, despite the dirtiest grid
    assert max(c[e].gco2_ug for e in EDGES) < min(c[n].gco2_ug for n in CLOUDS)


def test_tc2_busy_edge_spills_to_greenest_feasible_cloud(states, settings, ci):
    for e in EDGES:
        queue_work(states[e], MN, 2000)          # ~2 s of queued work
    d = decide(states.values(), MN, 1000, settings, ci)
    c = by_node(d)
    assert not any(c[e].feasible for e in EDGES)
    assert d.chosen == "stockholm" and d.reason == "min_carbon"


def test_tc3_tight_limit_filters_out_far_cloud(states, settings, ci):
    for e in EDGES:
        queue_work(states[e], MN, 2000)
    d = decide(states.values(), MN, 250, settings, ci)   # budget 225 ms
    c = by_node(d)
    assert not c["us_east_1"].feasible                   # ~298 ms
    assert c["stockholm"].feasible                       # ~218 ms
    assert d.chosen == "stockholm"


# ---------------------------------------------------------------- edge cases

def test_tc4_nothing_feasible_falls_back_to_fastest(states, settings, ci):
    d = decide(states.values(), MN, 5, settings, ci)
    assert not any(c.feasible for c in d.candidates)
    assert d.reason == "fallback_fastest"
    assert d.chosen == min(d.candidates, key=lambda c: c.latency_ms).node == "mumbai"


def test_tc5_unhealthy_node_is_skipped(states, settings, ci):
    states["edge1"].healthy = False
    d = decide(states.values(), MN, 1000, settings, ci)
    assert "edge1" not in by_node(d)
    assert d.chosen == "edge2"


def test_tc6_all_down_raises_instead_of_losing_task(states, settings, ci):
    for s in states.values():
        s.healthy = False
    with pytest.raises(NoHealthyNodeError):
        decide(states.values(), MN, 1000, settings, ci)


# ---------------------------------------------------------------- robustness

def test_tc7_carbon_api_down_uses_last_known_then_default(settings, states):
    now = [0.0]
    up = [True]

    def fetch(zone):
        if not up[0]:
            raise TimeoutError("Electricity Maps unreachable")
        return GRID[zone]

    p = CarbonIntensityProvider(fetch, settings.default_ci, ttl_s=300, clock=lambda: now[0])

    assert p.get("SE-SE3").tier == "live"
    now[0] = 100
    assert p.get("SE-SE3").tier == "cache"

    up[0] = False
    now[0] = 400                                         # cache expired, API down
    r = p.get("SE-SE3")
    assert (r.tier, r.g_per_kwh, r.age_s) == ("stale", 35, 400)

    r = p.get("IN-WE")                                   # never fetched -> static default
    assert (r.tier, r.g_per_kwh, r.age_s) == ("default", settings.default_ci["IN-WE"], None)

    # routing still works with the API down, and the tier is logged per candidate
    d = decide(states.values(), MN, 1000, settings, p)
    assert d.chosen in EDGES
    assert {c.ci.tier for c in d.candidates} <= {"stale", "default"}


def _cand(node, ug, latency=50.0):
    return Candidate(node, latency, CarbonEstimate(ug, 0.0, 0.0, 0.0),
                     CIReading("Z", 0.0, "live", 0.0), True)


def test_tc8_hysteresis_prevents_flapping():
    a, b = _cand("a", 100.0), _cand("b", 103.0)          # b within 5% of a
    assert choose([a, b], 1000, 0.05, last_choice="b").chosen == "b"
    assert choose([a, b], 1000, 0.05, last_choice="b").reason == "hysteresis"
    assert choose([a, b], 1000, 0.05, last_choice=None).chosen == "a"

    b_far = _cand("b", 110.0)                            # 10% worse: switch
    assert choose([a, b_far], 1000, 0.05, last_choice="b").chosen == "a"

    # values wobbling by ±2% around each other: routing stays put
    last = "b"
    for ua, ub in [(100, 102), (102, 100), (100, 101), (101, 100)]:
        last = choose([_cand("a", ua), _cand("b", ub)], 1000, 0.05, last_choice=last).chosen
        assert last == "b"


# ---------------------------------------------------------------- sensitivity

def test_tc9_zero_network_energy_favours_clean_cloud(states, settings, ci):
    free_net = dataclasses.replace(settings, wan_kwh_per_gb=0.0)
    d = decide(states.values(), MN, 1000, free_net, ci)
    assert d.chosen == "stockholm"


def test_tc10_heavy_model_on_edge_goes_to_cloud(states, settings, ci):
    d = decide(states.values(), "yolov8n_640", 3000, settings, ci)
    c = by_node(d)
    assert all(c[e].feasible for e in EDGES)             # edge is fast enough...
    assert d.chosen in CLOUDS                            # ...but not greener
    assert d.chosen == "stockholm"
