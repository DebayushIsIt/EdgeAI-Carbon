"""Formula checks against the guide's hand-worked numbers (section 4), plus estimator basics."""

import pytest

from scheduler.carbon import estimate
from scheduler.config import DEFAULT_CONFIG, load_settings
from scheduler.latency import NodeState, ewma

CLOUD = dict(p_active_w=7.0, p_idle_w=1.48, service_ms=28, k=1.135,
             request_kb=120, kwh_per_gb=0.002, ci_origin=630)


@pytest.mark.parametrize("ci_node, total_ug", [(35, 81.5), (390, 141.4), (660, 187.0)])
def test_cloud_carbon_matches_guide(ci_node, total_ug):
    assert estimate(**CLOUD, ci_node=ci_node).total_ug == pytest.approx(total_ug, abs=0.1)


def test_pi_carbon_matches_guide():
    pi = estimate(p_active_w=6.4, p_idle_w=2.7, service_ms=62, k=1.0, request_kb=120,
                  kwh_per_gb=0.0, ci_node=630, ci_origin=630)
    assert pi.total_ug == pytest.approx(40.1, abs=0.1)
    assert pi.network_ug == 0


def test_network_energy_matches_guide():
    e = estimate(**CLOUD, ci_node=35)
    assert e.network_j == pytest.approx(0.864, abs=1e-3)


def test_latency_and_ewma(settings):
    st = NodeState(settings.nodes["edge1"])
    assert st.predict_latency_ms("mobilenetv2") == 23 + 80
    st.queue = 2
    assert st.predict_latency_ms("mobilenetv2") == 23 + 3 * 80
    st.record_service("mobilenetv2", 180, alpha=0.2)
    assert st.service_ms["mobilenetv2"] == pytest.approx(100)
    assert ewma(10, 20, 0.5) == 15


def test_shipped_config_loads():
    s = load_settings(DEFAULT_CONFIG)
    assert {"edge1", "edge2", "mumbai", "us_east_1", "stockholm"} <= s.nodes.keys()
    for n in s.nodes.values():
        assert n.zone in s.default_ci, f"{n.name}: no static default CI for {n.zone}"
        assert n.p_active_w > n.p_idle_w
        assert set(n.models) <= s.request_kb.keys()
