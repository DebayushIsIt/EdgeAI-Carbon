"""Per-task carbon model (guide section 2.4).

E_compute = (P_active - P_idle) * service_time * k          [J]   k = PUE or wall-plug factor
E_network = size_GB * network_kWh_per_GB * 3.6e6            [J]
CI_path   = (CI_origin + CI_node) / 2                       [g/kWh]
G         = (E_compute * CI_node + E_network * CI_path) / 3.6   [µg]

Dividing J * g/kWh by 3.6 gives µg directly (3.6e6 J/kWh and 1e6 µg/g cancel).
"""

from __future__ import annotations

from dataclasses import dataclass

J_PER_KWH = 3.6e6
KB_PER_GB = 1e6


def compute_energy_j(p_active_w: float, p_idle_w: float, service_ms: float, k: float) -> float:
    return (p_active_w - p_idle_w) * (service_ms / 1000.0) * k


def network_energy_j(request_kb: float, kwh_per_gb: float) -> float:
    return (request_kb / KB_PER_GB) * kwh_per_gb * J_PER_KWH


def joules_to_ug(energy_j: float, ci_g_per_kwh: float) -> float:
    return energy_j * ci_g_per_kwh / 3.6


@dataclass(frozen=True)
class CarbonEstimate:
    compute_ug: float
    network_ug: float
    compute_j: float
    network_j: float

    @property
    def total_ug(self) -> float:
        return self.compute_ug + self.network_ug


def estimate(
    *,
    p_active_w: float,
    p_idle_w: float,
    service_ms: float,
    k: float,
    request_kb: float,
    kwh_per_gb: float,
    ci_node: float,
    ci_origin: float,
) -> CarbonEstimate:
    e_c = compute_energy_j(p_active_w, p_idle_w, service_ms, k)
    e_n = network_energy_j(request_kb, kwh_per_gb)
    ci_path = (ci_origin + ci_node) / 2
    return CarbonEstimate(
        compute_ug=joules_to_ug(e_c, ci_node),
        network_ug=joules_to_ug(e_n, ci_path),
        compute_j=e_c,
        network_j=e_n,
    )
