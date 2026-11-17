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


# ---------------------------------------------------------------- Electricity Maps

EM_API_URL = "https://api.electricitymap.org/v3"
EM_KEY_ENV = "ELECTRICITY_MAPS_API_KEY"


def electricity_maps_fetcher(
    api_key: str,
    base_url: str = EM_API_URL,
    timeout_s: float = 5.0,
    opener: Callable | None = None,
) -> Fetcher:
    """Live grid intensity from Electricity Maps (v3 `carbon-intensity/latest`).

    Returns gCO2eq/kWh for a zone key such as "SE-SE3". Raises on any problem
    (network, HTTP error, bad key, zone not in the plan, missing value), so the
    provider falls back to the last known value or the static default.
    `opener` replaces urllib.request.urlopen in tests.
    """
    import json
    import urllib.parse
    import urllib.request

    open_url = opener or urllib.request.urlopen

    def fetch(zone: str) -> float:
        url = f"{base_url}/carbon-intensity/latest?{urllib.parse.urlencode({'zone': zone})}"
        req = urllib.request.Request(url, headers={"auth-token": api_key})
        with open_url(req, timeout=timeout_s) as r:
            data = json.loads(r.read())
        value = data.get("carbonIntensity")
        if value is None:
            raise ValueError(f"Electricity Maps returned no carbonIntensity for {zone}: {data}")
        return float(value)

    return fetch


def make_provider(settings, api_key: str | None = None) -> CarbonIntensityProvider:
    """Provider for the running scheduler: live Electricity Maps when a key is set
    (ELECTRICITY_MAPS_API_KEY in .env), otherwise the static defaults only."""
    import os

    key = api_key if api_key is not None else os.environ.get(EM_KEY_ENV, "").strip()
    if key:
        fetch = electricity_maps_fetcher(key)
    else:
        def fetch(zone: str) -> float:
            raise RuntimeError(f"{EM_KEY_ENV} not set; using static defaults")
    return CarbonIntensityProvider(fetch, settings.default_ci, settings.cache_ttl_s)
