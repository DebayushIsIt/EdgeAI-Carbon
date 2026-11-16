"""Decision function (guide section 2.2): epsilon-constraint on latency, minimise carbon.

for each healthy node that runs the model:
    L = rtt + (queue + 1) * svc
    G = per-task carbon (carbon.estimate)
feasible = L <= headroom * limit
feasible -> min G (tie -> lower L), keep the previous node if within `hysteresis` of the best
none feasible -> min L (fallback; the miss is logged)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from . import carbon
from .carbon_provider import CarbonIntensityProvider, CIReading
from .config import Settings
from .latency import NodeState


class NoHealthyNodeError(RuntimeError):
    """No healthy node can run this model. Raised so a task is never silently lost."""


@dataclass(frozen=True)
class Candidate:
    node: str
    latency_ms: float
    carbon: carbon.CarbonEstimate
    ci: CIReading
    feasible: bool

    @property
    def gco2_ug(self) -> float:
        return self.carbon.total_ug


@dataclass(frozen=True)
class Decision:
    chosen: str
    reason: str                    # "min_carbon" | "hysteresis" | "fallback_fastest"
    latency_limit_ms: float
    candidates: tuple[Candidate, ...]   # ALL evaluated nodes, for the SQLite log

    @property
    def chosen_candidate(self) -> Candidate:
        return next(c for c in self.candidates if c.node == self.chosen)


def evaluate(
    states: Iterable[NodeState],
    model: str,
    latency_limit_ms: float,
    settings: Settings,
    ci: CarbonIntensityProvider,
) -> list[Candidate]:
    origin = ci.get(settings.origin_zone).g_per_kwh
    budget = settings.latency_headroom * latency_limit_ms
    out = []
    for st in states:
        if not st.healthy or not st.supports(model):
            continue
        spec = st.spec
        reading = ci.get(spec.zone)
        est = carbon.estimate(
            p_active_w=spec.p_active_w,
            p_idle_w=spec.p_idle_w,
            service_ms=st.service_ms[model],
            k=spec.k,
            request_kb=settings.request_kb[model],
            kwh_per_gb=settings.network_kwh_per_gb(spec),
            ci_node=reading.g_per_kwh,
            ci_origin=origin,
        )
        lat = st.predict_latency_ms(model)
        out.append(Candidate(spec.name, lat, est, reading, lat <= budget))
    return out


def choose(
    candidates: list[Candidate],
    latency_limit_ms: float,
    hysteresis: float,
    last_choice: str | None = None,
) -> Decision:
    if not candidates:
        raise NoHealthyNodeError("no healthy node can serve this request")
    cands = tuple(candidates)
    feasible = [c for c in cands if c.feasible]
    if not feasible:
        fastest = min(cands, key=lambda c: c.latency_ms)
        return Decision(fastest.node, "fallback_fastest", latency_limit_ms, cands)

    best = min(feasible, key=lambda c: (c.gco2_ug, c.latency_ms))
    prev = next((c for c in feasible if c.node == last_choice), None)
    if prev and prev.node != best.node and prev.gco2_ug <= best.gco2_ug * (1 + hysteresis):
        return Decision(prev.node, "hysteresis", latency_limit_ms, cands)
    return Decision(best.node, "min_carbon", latency_limit_ms, cands)


def decide(
    states: Iterable[NodeState],
    model: str,
    latency_limit_ms: float,
    settings: Settings,
    ci: CarbonIntensityProvider,
    last_choice: str | None = None,
) -> Decision:
    cands = evaluate(states, model, latency_limit_ms, settings, ci)
    return choose(cands, latency_limit_ms, settings.hysteresis, last_choice)
