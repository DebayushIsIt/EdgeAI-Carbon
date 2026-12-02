from __future__ import annotations

import math
from dataclasses import dataclass, field

from .config import NodeSpec


def ewma(old: float, sample: float, alpha: float) -> float:
    return alpha * sample + (1 - alpha) * old


@dataclass
class NodeState:
    spec: NodeSpec
    healthy: bool = True
    queue: int = 0
    rtt_ms: float = 0.0
    service_ms: dict[str, float] = field(default_factory=dict)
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
        if half_life_s <= 0:
            return

        def factor(key: str) -> float | None:
            sampled = self._sampled_at.get(key)
            if sampled is None:
                return None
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
