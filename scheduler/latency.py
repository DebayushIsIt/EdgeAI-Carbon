"""Latency estimator: L = rtt + (queue + 1) * ewma_service_time."""

from __future__ import annotations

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

    def __post_init__(self) -> None:
        if not self.rtt_ms:
            self.rtt_ms = self.spec.rtt_ms
        for model, prof in self.spec.models.items():
            self.service_ms.setdefault(model, prof.service_ms)

    def supports(self, model: str) -> bool:
        return model in self.service_ms

    def predict_latency_ms(self, model: str) -> float:
        return self.rtt_ms + (self.queue + 1) * self.service_ms[model]

    def record_service(self, model: str, measured_ms: float, alpha: float) -> None:
        self.service_ms[model] = ewma(self.service_ms[model], measured_ms, alpha)

    def record_rtt(self, measured_ms: float, alpha: float) -> None:
        self.rtt_ms = ewma(self.rtt_ms, measured_ms, alpha)
