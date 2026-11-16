"""Grid carbon intensity with a fallback chain that never stops routing.

cache (< ttl) -> live fetch -> last known value (stale, age logged) -> static default
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable

Fetcher = Callable[[str], float]      # zone -> gCO2/kWh, raises on any failure


@dataclass(frozen=True)
class CIReading:
    zone: str
    g_per_kwh: float
    tier: str                 # "cache" | "live" | "stale" | "default"
    age_s: float | None       # seconds since the value was fetched; None for default


class CarbonIntensityProvider:
    def __init__(
        self,
        fetch: Fetcher,
        defaults: dict[str, float],
        ttl_s: float = 300,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._fetch = fetch
        self._defaults = defaults
        self._ttl = ttl_s
        self._clock = clock
        self._last: dict[str, tuple[float, float]] = {}    # zone -> (value, fetched_at)

    def get(self, zone: str) -> CIReading:
        now = self._clock()
        last = self._last.get(zone)
        if last and now - last[1] < self._ttl:
            return CIReading(zone, last[0], "cache", now - last[1])
        try:
            value = float(self._fetch(zone))
        except Exception:
            if last:
                return CIReading(zone, last[0], "stale", now - last[1])
            if zone not in self._defaults:
                raise KeyError(f"no carbon data and no default for zone {zone!r}") from None
            return CIReading(zone, self._defaults[zone], "default", None)
        self._last[zone] = (value, now)
        return CIReading(zone, value, "live", 0.0)


def static_fetcher(values: dict[str, float]) -> Fetcher:
    """Mock provider for tests and offline runs: fixed values, KeyError if unknown."""
    def fetch(zone: str) -> float:
        return values[zone]
    return fetch
