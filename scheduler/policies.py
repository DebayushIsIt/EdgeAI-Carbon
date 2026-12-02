from __future__ import annotations

from collections import defaultdict

from .decision import Candidate, Decision, NoHealthyNodeError, choose

POLICIES = ("carbon_aware", "cloud_only", "edge_only", "round_robin",
            "latency_only", "greenest_grid", "prd_score")
CLOUD_ONLY_NODE = "us_east_1"


class PolicyState:

    def __init__(self) -> None:
        self.last_choice: dict[tuple[str, str], str] = {}
        self.rr_next: dict[str, int] = defaultdict(int)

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
    else:
        d = pick(min(cands, key=lambda c: (0.6 * c.ci.g_per_kwh + 0.4 * c.latency_ms, c.node)))

    state.last_choice[(policy, model)] = d.chosen
    return d
