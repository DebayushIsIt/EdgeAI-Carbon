"""Latency estimator: L = rtt + (queue + 1) * ewma_service_time.

Estimates are learned (EWMA) from replies, but the scheduler only hears from nodes it
chooses. A node that stops being chosen would otherwise keep the last (often worst)
value it saw, e.g. RTT learned during a burst, and stay infeasible forever. So stale
estimates relax back toward the node's measured baseline in config.toml:

    after `grace_s` without a sample, the gap to the baseline halves every `half_life_s`

If the node is still slow when it's next chosen, its replies teach that again.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from .config import NodeSpec


def ewma(old: float, sample: float, alpha: float) -> float:
    return alpha * sample + (1 - alpha) * old


@dataclass
class NodeState:
    """Live view of one node, updated after every task and heartbeat."""
    spec: NodeSpec
    healthy: bool = True
    queue: int = 0                                   # tasks already sent and not finished
    rtt_ms: float = 0.0
    service_ms: dict[str, float] = field(default_factory=dict)   # EWMA per model
    # per estimate ("rtt", "svc:<model>"): when the last real sample arrived, and up to
    # when relaxation has already been applied (so repeated relax() calls compound right)
    _sampled_at: dict[str, float] = field(default_factory=dict, repr=False)
    _relaxed_to: dict[str, float] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        if not self.rtt_ms:
            self.rtt_ms = self.spec.rtt_ms
        for model, prof in self.spec.models.items():
            self.service_ms.setdefault(model, prof.service_ms)

    def supports(self, model: str) -> bool:
        return model in self.service_ms

    def predict_latency_ms(self, model: str) -> float:
        return self.rtt_ms + (self.queue + 1) * self.service_ms[model]

    def record_service(self, model: str, measured_ms: float, alpha: float,
                       now: float | None = None) -> None:
        self.service_ms[model] = ewma(self.service_ms[model], measured_ms, alpha)
        self._mark(f"svc:{model}", now)

    def record_rtt(self, measured_ms: float, alpha: float, now: float | None = None) -> None:
        self.rtt_ms = ewma(self.rtt_ms, measured_ms, alpha)
        self._mark("rtt", now)

    def _mark(self, key: str, now: float | None) -> None:
        if now is not None:
            self._sampled_at[key] = now
            self._relaxed_to[key] = now

    def relax(self, now: float, half_life_s: float, grace_s: float) -> None:
        """Move estimates that haven't had a sample for `grace_s` toward the baseline.
        Estimates never sampled (still at the baseline) are unaffected."""
        if half_life_s <= 0:
            return

        def factor(key: str) -> float | None:
            sampled = self._sampled_at.get(key)
            if sampled is None:
                return None                         # never learned: already the baseline
            start = max(sampled + grace_s, self._relaxed_to.get(key, sampled))
            if now <= start:
                return None
            self._relaxed_to[key] = now
            return math.pow(0.5, (now - start) / half_life_s)

        f = factor("rtt")
        if f is not None:
            base = self.spec.rtt_ms
            self.rtt_ms = base + (self.rtt_ms - base) * f
        for model, prof in self.spec.models.items():
            f = factor(f"svc:{model}")
            if f is not None:
                self.service_ms[model] = prof.service_ms + (self.service_ms[model] - prof.service_ms) * f
