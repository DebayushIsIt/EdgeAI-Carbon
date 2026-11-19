"""Load config.toml into typed objects. All model parameters come from there."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_CONFIG = Path(__file__).resolve().parent.parent / "config.toml"


@dataclass(frozen=True)
class ModelProfile:
    """How one node runs one model. Recorded with every service-time value."""
    service_ms: float
    runtime: str
    precision: str
    measured: bool = False


@dataclass(frozen=True)
class NodeSpec:
    name: str
    kind: str                       # "edge" | "cloud"
    zone: str                       # Electricity Maps zone key
    rtt_ms: float                   # initial RTT incl. upload; refined live by NodeState
    p_idle_w: float
    p_active_w: float
    k: float                        # PUE (cloud) or wall-plug factor (phone)
    models: dict[str, ModelProfile]
    network_kwh_per_gb: float | None = None   # None -> use the WAN value
    transport: str = "http"
    host: str | None = None
    port: int | None = None


@dataclass(frozen=True)
class Settings:
    latency_headroom: float
    hysteresis: float
    ewma_alpha: float
    origin_zone: str
    wan_kwh_per_gb: float
    cache_ttl_s: float
    default_ci: dict[str, float]
    request_kb: dict[str, float]    # per model
    nodes: dict[str, NodeSpec] = field(default_factory=dict)
    health_interval_s: float = 3.0
    health_timeout_s: float = 2.0
    request_timeout_s: float = 30.0
    db_path: Path = DEFAULT_CONFIG.parent / "data" / "scheduler.db"
    carbon_retry_after_s: float = 60.0      # after a failed fetch, wait this long before retrying a zone
    carbon_refresh_check_s: float = 10.0    # how often the background task looks for due zones
    estimate_half_life_s: float = 20.0      # stale RTT/service estimates relax to baseline with this half-life
    estimate_grace_s: float = 5.0           # ...after this long without a reply from the node

    def network_kwh_per_gb(self, node: NodeSpec) -> float:
        return self.wan_kwh_per_gb if node.network_kwh_per_gb is None else node.network_kwh_per_gb


def _load_dotenv() -> None:
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    load_dotenv(DEFAULT_CONFIG.parent / ".env")


def load_settings(path: Path | str = DEFAULT_CONFIG) -> Settings:
    _load_dotenv()
    with open(path, "rb") as f:
        raw = tomllib.load(f)

    nodes: dict[str, NodeSpec] = {}
    for name, n in raw["nodes"].items():
        # host_env (e.g. PHONE_HOST, NODES_HOST from .env) wins; `host` is the fallback
        host = (os.environ.get(n["host_env"]) if "host_env" in n else None) or n.get("host")
        nodes[name] = NodeSpec(
            name=name,
            kind=n["kind"],
            zone=n["zone"],
            rtt_ms=float(n["rtt_ms"]),
            p_idle_w=float(n["p_idle_w"]),
            p_active_w=float(n["p_active_w"]),
            k=float(n["k"]),
            models={m: ModelProfile(**p) for m, p in n["models"].items()},
            network_kwh_per_gb=n.get("network_kwh_per_gb"),
            transport=n.get("transport", "http"),
            host=host,
            port=n.get("port"),
        )

    s = raw["scheduler"]
    return Settings(
        latency_headroom=float(s["latency_headroom"]),
        hysteresis=float(s["hysteresis"]),
        ewma_alpha=float(s["ewma_alpha"]),
        origin_zone=raw["network"]["origin_zone"],
        wan_kwh_per_gb=float(raw["network"]["wan_kwh_per_gb"]),
        cache_ttl_s=float(raw["carbon"]["cache_ttl_s"]),
        default_ci={z: float(v) for z, v in raw["carbon"]["default_ci"].items()},
        request_kb={m: float(v["request_kb"]) for m, v in raw["models"].items()},
        nodes=nodes,
        health_interval_s=float(s.get("health_interval_s", 3)),
        health_timeout_s=float(s.get("health_timeout_s", 2)),
        request_timeout_s=float(s.get("request_timeout_s", 30)),
        db_path=DEFAULT_CONFIG.parent / s.get("db_path", "data/scheduler.db"),
        carbon_retry_after_s=float(raw["carbon"].get("retry_after_s", 60)),
        carbon_refresh_check_s=float(raw["carbon"].get("refresh_check_s", 10)),
        estimate_half_life_s=float(s.get("estimate_half_life_s", 20)),
        estimate_grace_s=float(s.get("estimate_grace_s", 5)),
    )
