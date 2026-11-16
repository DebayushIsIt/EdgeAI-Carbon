from pathlib import Path

import pytest

from scheduler.carbon_provider import CarbonIntensityProvider, static_fetcher
from scheduler.config import Settings, load_settings
from scheduler.latency import NodeState

FROZEN = Path(__file__).parent / "fixtures" / "config_frozen.toml"

# Grid intensities used by the guide's worked example (g/kWh).
GRID = {"IN-SO": 630, "IN-WE": 660, "US-MIDA-PJM": 390, "SE-SE3": 35}


@pytest.fixture
def settings() -> Settings:
    return load_settings(FROZEN)


@pytest.fixture
def states(settings) -> dict[str, NodeState]:
    return {name: NodeState(spec) for name, spec in settings.nodes.items()}


@pytest.fixture
def ci(settings) -> CarbonIntensityProvider:
    return CarbonIntensityProvider(static_fetcher(GRID), settings.default_ci, settings.cache_ttl_s)


def queue_work(state: NodeState, model: str, work_ms: float) -> None:
    """Fill a node's queue with about `work_ms` of pending work."""
    state.queue = round(work_ms / state.service_ms[model])
