from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable

Fetcher = Callable[[str], float]


@dataclass(frozen=True)
class CIReading:
    zone: str
    g_per_kwh: float
    tier: str
    age_s: float | None


class CarbonIntensityProvider:
    def __init__(
        self,
        fetch: Fetcher,
        defaults: dict[str, float],
        ttl_s: float = 300,
        clock: Callable[[], float] = time.monotonic,
        retry_after_s: float = 60,
        background: bool = False,
    ) -> None:
        self.fetch = fetch
        self._defaults = defaults
        self._ttl = ttl_s
        self._clock = clock
        self._retry_after = retry_after_s
        self.background = background
        self._last: dict[str, tuple[float, float]] = {}
        self._failed_at: dict[str, float] = {}
        self.fetch_calls = 0

    def needs_refresh(self, zone: str) -> bool:
        now = self._clock()
        last = self._last.get(zone)
        if last and now - last[1] < self._ttl:
            return False
        failed = self._failed_at.get(zone)
        return failed is None or now - failed >= self._retry_after

    def record_success(self, zone: str, value: float) -> None:
        self._last[zone] = (float(value), self._clock())
        self._failed_at.pop(zone, None)

    def record_failure(self, zone: str) -> None:
        self._failed_at[zone] = self._clock()

    def refresh(self, zone: str) -> bool:
        if not self.needs_refresh(zone):
            return False
        self.fetch_calls += 1
        try:
            value = float(self.fetch(zone))
        except Exception:
            self.record_failure(zone)
            return False
        self.record_success(zone, value)
        return True

    def read(self, zone: str) -> CIReading:
        now = self._clock()
        last = self._last.get(zone)
        if last:
            age = now - last[1]
            return CIReading(zone, last[0], "cache" if age < self._ttl else "stale", age)
        if zone not in self._defaults:
            raise KeyError(f"no carbon data and no default for zone {zone!r}")
        return CIReading(zone, self._defaults[zone], "default", None)

    def get(self, zone: str) -> CIReading:
        if not self.background and self.refresh(zone):
            return CIReading(zone, self._last[zone][0], "live", 0.0)
        return self.read(zone)

    def status(self, zones: list[str]) -> dict[str, dict]:
        now = self._clock()
        out = {}
        for z in zones:
            r = self.read(z)
            failed = self._failed_at.get(z)
            out[z] = {"g_per_kwh": r.g_per_kwh, "tier": r.tier,
                      "age_s": None if r.age_s is None else round(r.age_s, 1),
                      "last_failure_s_ago": None if failed is None else round(now - failed, 1)}
        return out


def static_fetcher(values: dict[str, float]) -> Fetcher:
    def fetch(zone: str) -> float:
        return values[zone]
    return fetch


EM_API_URL = "https://api.electricitymap.org/v3"
EM_KEY_ENV = "ELECTRICITY_MAPS_API_KEY"


def electricity_maps_fetcher(
    api_key: str,
    base_url: str = EM_API_URL,
    timeout_s: float = 5.0,
    opener: Callable | None = None,
) -> Fetcher:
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
    import os

    key = api_key if api_key is not None else os.environ.get(EM_KEY_ENV, "").strip()
    if key:
        fetch = electricity_maps_fetcher(key)
    else:
        def fetch(zone: str) -> float:
            raise RuntimeError(f"{EM_KEY_ENV} not set; using static defaults")
    return CarbonIntensityProvider(fetch, settings.default_ci, settings.cache_ttl_s)
