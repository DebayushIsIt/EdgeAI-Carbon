"""Routing policies: ours plus the baselines from the guide (section 2.6 / slide 17).

Every policy picks from the same candidates (decision.evaluate), so predicted latency,
carbon and carbon-data tier are computed identically and logged the same way. Only the
choice differs. Selected per request: POST /schedule?policy=<name>.

  carbon_aware   ours: latency as a constraint (0.9 x limit), then min gCO2/task,
                 5% hysteresis, fastest node if none is feasible
  cloud_only     always one cloud region (us_east_1, as in the original PRD); if it's
                 down, the fastest other cloud
  edge_only      edge nodes only, least predicted latency (spreads load over the edges)
  round_robin    cycle through the healthy nodes
  latency_only   fastest predicted node, carbon ignored
  greenest_grid  lowest grid intensity (gCO2/kWh) of the node's zone, energy ignored
  prd_score      the original PRD's weighted sum 0.6 * CI + 0.4 * latency_ms
                 (mixes g/kWh with ms on purpose: that's the flaw being evaluated)
"""

from __future__ import annotations

from collections import defaultdict

from .decision import Candidate, Decision, NoHealthyNodeError, choose

POLICIES = ("carbon_aware", "cloud_only", "edge_only", "round_robin",
            "latency_only", "greenest_grid", "prd_score")
CLOUD_ONLY_NODE = "us_east_1"


class PolicyState:
    """Per-policy memory: hysteresis (last choice) and round-robin position."""

    def __init__(self) -> None:
        self.last_choice: dict[tuple[str, str], str] = {}     # (policy, model) -> node
        self.rr_next: dict[str, int] = defaultdict(int)       # model -> counter

    def reset(self) -> None:
        self.last_choice.clear()
        self.rr_next.clear()


def select(policy: str, candidates: list[Candidate], latency_limit_ms: float,
           hysteresis: float, kinds: dict[str, str], model: str,
           state: PolicyState) -> Decision:
    if policy not in POLICIES:
        raise ValueError(f"unknown policy {policy!r}; known: {', '.join(POLICIES)}")
    if not candidates:
        raise NoHealthyNodeError("no healthy node can serve this request")
    cands = tuple(candidates)

    def pick(c: Candidate, reason: str = policy) -> Decision:
        return Decision(c.node, reason, latency_limit_ms, cands)

    if policy == "carbon_aware":
        d = choose(list(cands), latency_limit_ms, hysteresis,
                   state.last_choice.get((policy, model)))
    elif policy == "cloud_only":
        target = next((c for c in cands if c.node == CLOUD_ONLY_NODE), None)
        if target is None:
            clouds = [c for c in cands if kinds.get(c.node) == "cloud"]
            if not clouds:
                raise NoHealthyNodeError("cloud_only: no healthy cloud node")
            return pick(min(clouds, key=lambda c: c.latency_ms), "cloud_only_fallback")
        d = pick(target)
    elif policy == "edge_only":
        edges = [c for c in cands if kinds.get(c.node) == "edge"]
        if not edges:
            raise NoHealthyNodeError("edge_only: no healthy edge node")
        d = pick(min(edges, key=lambda c: (c.latency_ms, c.node)))
    elif policy == "round_robin":
        ordered = sorted(cands, key=lambda c: c.node)
        i = state.rr_next[model]
        state.rr_next[model] = i + 1
        d = pick(ordered[i % len(ordered)])
    elif policy == "latency_only":
        d = pick(min(cands, key=lambda c: (c.latency_ms, c.node)))
    elif policy == "greenest_grid":
        d = pick(min(cands, key=lambda c: (c.ci.g_per_kwh, c.latency_ms)))
    else:  # prd_score
        d = pick(min(cands, key=lambda c: (0.6 * c.ci.g_per_kwh + 0.4 * c.latency_ms, c.node)))

    state.last_choice[(policy, model)] = d.chosen
    return d
