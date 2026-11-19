"""Sensitivity sweeps (guide 2.6 step 6, slides 18-19), computed from config.toml.

Everything here is the scheduler's own model, evaluated offline: decision.evaluate()
for per-node µg and latency, policies.select() for what carbon_aware would choose.
No devices are needed. Five sweeps:

1. network energy (Wh/GB): cloud carbon rises with it, the phone's doesn't (no WAN);
   crossover = where Stockholm becomes cleaner than the phone
2. wall-plug factor k of the edge nodes: break-even k per model, phone vs Stockholm
3. latency limit: which node carbon_aware picks, idle and with busy edges
4. load (fluid approximation): mean µg/inference vs arrival rate, edges absorb up to
   their service capacity, the rest spills to the cleanest feasible cloud
5. idle power: requests/s the phone must serve before its idle draw is paid back
   (the guide's break-even analysis), vs the phone's capacity
"""

from __future__ import annotations

import dataclasses
import math

from scheduler.carbon_provider import CarbonIntensityProvider, static_fetcher
from scheduler.config import Settings
from scheduler.decision import Candidate, evaluate
from scheduler.latency import NodeState
from scheduler.policies import PolicyState, select

EDGE = "edge1"           # the phone: the edge node the analysis is about
CLEAN_CLOUD = "stockholm"


def _provider(settings: Settings, grid: dict[str, float]) -> CarbonIntensityProvider:
    return CarbonIntensityProvider(static_fetcher(grid), settings.default_ci, settings.cache_ttl_s)


def candidates(settings: Settings, model: str, limit_ms: float, grid: dict[str, float],
               queue_work_ms: dict[str, float] | None = None) -> dict[str, Candidate]:
    """Per-node prediction at the config baselines. queue_work_ms: pending work per node."""
    states = []
    for name, spec in settings.nodes.items():
        if model not in spec.models:
            continue
        st = NodeState(spec)
        if queue_work_ms and name in queue_work_ms:
            st.queue = round(queue_work_ms[name] / st.service_ms[model])
        states.append(st)
    return {c.node: c for c in evaluate(states, model, limit_ms, settings, _provider(settings, grid))}


def choose(settings: Settings, model: str, limit_ms: float, grid: dict[str, float],
           queue_work_ms: dict[str, float] | None = None) -> Candidate:
    cands = candidates(settings, model, limit_ms, grid, queue_work_ms)
    kinds = {n: s.kind for n, s in settings.nodes.items()}
    d = select("carbon_aware", list(cands.values()), limit_ms, settings.hysteresis, kinds,
               model, PolicyState())
    return cands[d.chosen]


def with_wan(settings: Settings, kwh_per_gb: float) -> Settings:
    return dataclasses.replace(settings, wan_kwh_per_gb=kwh_per_gb)


def with_edge_k(settings: Settings, k: float) -> Settings:
    nodes = {n: dataclasses.replace(s, k=k) if s.kind == "edge" else s
             for n, s in settings.nodes.items()}
    return dataclasses.replace(settings, nodes=nodes)


def linear_crossover(f, x0: float, x1: float) -> float | None:
    """x where f(x) = 0 for f linear in x (exact for these models: µg is linear in
    network energy and in k). None if parallel or the root is negative."""
    y0, y1 = f(x0), f(x1)
    if y1 == y0:
        return None
    x = x0 - y0 * (x1 - x0) / (y1 - y0)
    return x if x >= 0 else None


# ---------------------------------------------------------------- 1. network energy
def sweep_network(settings, grid, model="mobilenetv2", wh_per_gb=None, limit_ms=3000):
    xs = wh_per_gb or [i * 0.1 for i in range(41)]                 # 0 .. 4 Wh/GB
    nodes = [n for n in settings.nodes if model in settings.nodes[n].models and n != "edge2"]
    rows = []
    for x in xs:
        c = candidates(with_wan(settings, x / 1000), model, limit_ms, grid)
        rows.append({"wh_per_gb": x, **{n: c[n].gco2_ug for n in nodes},
                     "chosen": choose(with_wan(settings, x / 1000), model, limit_ms, grid).node})
    gap = lambda x: (candidates(with_wan(settings, x / 1000), model, limit_ms, grid)[CLEAN_CLOUD].gco2_ug
                     - candidates(with_wan(settings, x / 1000), model, limit_ms, grid)[EDGE].gco2_ug)
    return {"model": model, "nodes": nodes, "rows": rows,
            "crossover_wh_per_gb": linear_crossover(gap, 0.0, 4.0),
            "configured_wh_per_gb": settings.wan_kwh_per_gb * 1000}


# ---------------------------------------------------------------- 2. wall-plug factor k
def sweep_k(settings, grid, models=("mobilenetv2", "yolov8n_640"), ks=None, limit_ms=3000):
    ks = ks or [1.0 + i * 0.05 for i in range(41)]                 # 1.0 .. 3.0
    out = {}
    for m in models:
        rows = []
        for k in ks:
            c = candidates(with_edge_k(settings, k), m, limit_ms, grid)
            rows.append({"k": k, EDGE: c[EDGE].gco2_ug, CLEAN_CLOUD: c[CLEAN_CLOUD].gco2_ug})
        gap = lambda k: (candidates(with_edge_k(settings, k), m, limit_ms, grid)[EDGE].gco2_ug
                         - candidates(with_edge_k(settings, k), m, limit_ms, grid)[CLEAN_CLOUD].gco2_ug)
        be = linear_crossover(gap, 1.0, 2.0)
        cleaner_at_1 = gap(1.0) < 0           # phone cleaner with a lossless charger?
        if be is not None and be < 1.0:       # k < 1 is physically impossible
            be = None
        out[m] = {"rows": rows, "break_even_k": be, "phone_cleaner_at_k1": cleaner_at_1,
                  "configured_k": settings.nodes[EDGE].k}
    return out


# ---------------------------------------------------------------- 3. latency limit
def sweep_limit(settings, grid, model="mobilenetv2", limits=None, busy_work_ms=2000):
    limits = limits or [50, 75, 100, 150, 200, 250, 300, 400, 500, 700, 900, 1000, 1200,
                        1500, 2000, 2500, 3000]
    busy = {n: busy_work_ms for n, s in settings.nodes.items() if s.kind == "edge"}
    rows = []
    for lim in limits:
        idle = choose(settings, model, lim, grid)
        hot = choose(settings, model, lim, grid, busy)
        rows.append({"limit_ms": lim,
                     "idle_node": idle.node, "idle_ug": idle.gco2_ug, "idle_feasible": idle.feasible,
                     "busy_node": hot.node, "busy_ug": hot.gco2_ug, "busy_feasible": hot.feasible})
    # exact limit from which each node becomes feasible: predicted latency / headroom
    h = settings.latency_headroom
    thresholds = {
        "idle": {n: c.latency_ms / h for n, c in candidates(settings, model, 1000, grid).items()},
        "busy": {n: c.latency_ms / h for n, c in candidates(settings, model, 1000, grid, busy).items()},
    }
    return {"model": model, "busy_work_ms": busy_work_ms, "rows": rows, "feasible_from_ms": thresholds}


# ---------------------------------------------------------------- 4. load (fluid)
def sweep_load(settings, grid, model="mobilenetv2", rates=None, limit_ms=1000):
    """Fluid approximation: carbon_aware keeps the edges while they're feasible, so in
    steady state they absorb up to their service capacity (sum of 1/service time);
    the excess goes to the cleanest cloud that is feasible at this limit. Ignores the
    shared Wi-Fi link (finding 2) and queueing variance, so it's an upper bound on the
    edge share."""
    rates = rates or [0.25 * i for i in range(1, 161)]             # 0.25 .. 40 req/s
    c = candidates(settings, model, limit_ms, grid)
    edges = [n for n, s in settings.nodes.items() if s.kind == "edge" and n in c]
    cap = {n: 1000.0 / NodeState(settings.nodes[n]).service_ms[model] for n in edges}
    edge_cap = sum(cap.values())
    edge_ug = sum(cap[n] * c[n].gco2_ug for n in edges) / edge_cap
    clouds = [x for x in c.values() if settings.nodes[x.node].kind == "cloud"]
    feasible = [x for x in clouds if x.feasible] or clouds
    spill = min(feasible, key=lambda x: x.gco2_ug)
    cloud_only = c.get("us_east_1")
    rows = []
    for lam in rates:
        on_edge = min(lam, edge_cap)
        rows.append({"rate": lam, "carbon_aware_ug": (on_edge * edge_ug + (lam - on_edge) * spill.gco2_ug) / lam,
                     "edge_share": on_edge / lam})
    return {"model": model, "limit_ms": limit_ms, "rows": rows, "edge_capacity_rps": edge_cap,
            "edge_capacity_by_node": cap, "spill_node": spill.node, "spill_ug": spill.gco2_ug,
            "edge_ug": edge_ug, "cloud_only_ug": cloud_only.gco2_ug if cloud_only else None,
            "greenest_grid_ug": c[CLEAN_CLOUD].gco2_ug}


# ---------------------------------------------------------------- 5. idle power break-even
def idle_cost_ug_per_s(p_idle_w: float, k: float, ci_g_per_kwh: float) -> float:
    """µg CO2 per second of idling: W = J/s, J * g/kWh / 3.6 = µg."""
    return p_idle_w * k * ci_g_per_kwh / 3.6


def break_even_rate(idle_ug_per_s: float, saving_ug_per_request: float) -> float:
    """Requests/s at which per-request savings pay for the idle draw."""
    return idle_ug_per_s / saving_ug_per_request if saving_ug_per_request > 0 else math.inf


def sweep_idle(settings, grid, model="mobilenetv2", idle_w=None, limit_ms=3000):
    idle_w = idle_w or [0.1 * i for i in range(1, 31)]             # 0.1 .. 3.0 W
    spec = settings.nodes[EDGE]
    c = candidates(settings, model, limit_ms, grid)
    ci = grid.get(spec.zone, settings.default_ci[spec.zone])
    vs = {n: c[n].gco2_ug - c[EDGE].gco2_ug for n in ("us_east_1", CLEAN_CLOUD) if n in c}
    rows = [{"idle_w": w, **{f"vs_{n}": break_even_rate(idle_cost_ug_per_s(w, spec.k, ci), s)
                             for n, s in vs.items()}} for w in idle_w]
    capacity = 1000.0 / NodeState(spec).service_ms[model]
    measured = {f"vs_{n}": break_even_rate(idle_cost_ug_per_s(spec.p_idle_w, spec.k, ci), s)
                for n, s in vs.items()}
    return {"model": model, "rows": rows, "saving_per_request_ug": vs,
            "measured_idle_w": spec.p_idle_w, "idle_cost_ug_per_s": idle_cost_ug_per_s(spec.p_idle_w, spec.k, ci),
            "break_even_at_measured_idle": measured, "edge_capacity_rps": capacity}


def run_all(settings: Settings, grid: dict[str, float]) -> dict:
    return {"grid_g_per_kwh": grid,
            "network": sweep_network(settings, grid),
            "network_yolo": sweep_network(settings, grid, model="yolov8n_640"),
            "k": sweep_k(settings, grid),
            "limit": sweep_limit(settings, grid),
            "load": sweep_load(settings, grid),
            "idle": sweep_idle(settings, grid)}
