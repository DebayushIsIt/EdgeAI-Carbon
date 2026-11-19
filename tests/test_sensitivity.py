"""Sensitivity sweeps agree with the scheduler's own decisions and the guide's maths."""

import pytest

from conftest import GRID
from evaluation import sensitivity as S

EDGES = ("edge1", "edge2")


def test_network_crossover_matches_decisions(settings):
    r = S.sweep_network(settings, GRID)
    x = r["crossover_wh_per_gb"]
    assert 0 < x < 4
    below = S.choose(S.with_wan(settings, (x - 0.05) / 1000), "mobilenetv2", 3000, GRID)
    above = S.choose(S.with_wan(settings, (x + 0.05) / 1000), "mobilenetv2", 3000, GRID)
    assert below.node == "stockholm" and above.node in EDGES
    # the phone sends nothing over the WAN: flat line
    assert len({round(row["edge1"], 6) for row in r["rows"]}) == 1


def test_k_break_even_matches_decisions(settings):
    res = S.sweep_k(settings, GRID)
    # frozen config: yolo on the phone is the old 600 ms estimate, dirtier than Stockholm
    # even with a lossless charger -> no break-even at a physical k (>= 1)
    assert res["yolov8n_640"]["break_even_k"] is None and not res["yolov8n_640"]["phone_cleaner_at_k1"]
    for model, v in res.items():
        be = v["break_even_k"]
        if be is None:
            continue
        assert be > 1
        cheap = S.candidates(S.with_edge_k(settings, be - 0.01), model, 3000, GRID)
        dear = S.candidates(S.with_edge_k(settings, be + 0.01), model, 3000, GRID)
        assert cheap["edge1"].gco2_ug < cheap["stockholm"].gco2_ug
        assert dear["edge1"].gco2_ug > dear["stockholm"].gco2_ug


def test_idle_break_even_reproduces_guide_example():
    # guide section 4: Pi idle 2.7 W on a 630 g/kWh grid; saving 141.4 - 40.1 µg vs us-east-1
    cost = S.idle_cost_ug_per_s(2.7, 1.0, 630)
    assert cost == pytest.approx(472.5)
    assert S.break_even_rate(cost, 141.4 - 40.1) == pytest.approx(4.66, abs=0.01)
    assert S.break_even_rate(cost, 0) == float("inf")


def test_linear_crossover():
    assert S.linear_crossover(lambda x: 2 * x - 3, 0, 1) == pytest.approx(1.5)
    assert S.linear_crossover(lambda x: 5.0, 0, 1) is None          # parallel
    assert S.linear_crossover(lambda x: x + 3, 0, 1) is None         # root below zero


def test_limit_sweep_thresholds_and_busy_spill(settings):
    r = S.sweep_limit(settings, GRID)
    th = r["feasible_from_ms"]
    # just above a node's threshold it's feasible, just below it isn't
    for node in ("edge1", "stockholm"):
        c_hi = S.candidates(settings, "mobilenetv2", th["idle"][node] + 1, GRID)[node]
        c_lo = S.candidates(settings, "mobilenetv2", th["idle"][node] - 1, GRID)[node]
        assert c_hi.feasible and not c_lo.feasible
    rows = {row["limit_ms"]: row for row in r["rows"]}
    assert rows[1000]["idle_node"] in EDGES
    assert rows[1000]["busy_node"] == "stockholm"                # TC2 through the sweep
    assert not rows[50]["busy_feasible"]                         # fallback region


def test_load_fluid_model(settings):
    r = S.sweep_load(settings, GRID, rates=[1.0, r_cap := 10.0, 1000.0])
    cap = r["edge_capacity_rps"]
    first, _, last = r["rows"]
    assert first["edge_share"] == 1 and first["carbon_aware_ug"] == pytest.approx(r["edge_ug"])
    assert last["edge_share"] == pytest.approx(cap / 1000)
    assert r["edge_ug"] < last["carbon_aware_ug"] < r["spill_ug"]  # drifts toward the spill node
    assert r["spill_node"] == "stockholm"
