"""Grid carbon intensity with a fallback chain that never stops routing.

cache (< ttl) -> live fetch -> last known value (stale, age logged) -> static default

Two rules keep a slow or dead carbon API from stalling the scheduler:
- Back-off: after a failed fetch, a zone isn't fetched again for `retry_after_s`;
  reads return the last known value (stale) or the default meanwhile.
- Background mode (`background=True`, what the scheduler uses): `get()` never touches
  the network. A background task calls `fetch` off the event loop for zones that
  `needs_refresh()` and stores the result with `record_success` / `record_failure`.
  Inline mode (the default) fetches inside `get()`, for scripts and tests.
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
        retry_after_s: float = 60,
        background: bool = False,
    ) -> None:
        self.fetch = fetch
        self._defaults = defaults
        self._ttl = ttl_s
        self._clock = clock
        self._retry_after = retry_after_s
        self.background = background
        self._last: dict[str, tuple[float, float]] = {}    # zone -> (value, fetched_at)
        self._failed_at: dict[str, float] = {}              # zone -> time of last failed fetch
        self.fetch_calls = 0                                # for tests and /carbon

    # ------------------------------------------------------------ refresh bookkeeping
    def needs_refresh(self, zone: str) -> bool:
        """True if the zone has no fresh value and isn't inside its failure back-off."""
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
        """Fetch now (blocking) if due. True if a new value was stored."""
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

    # ------------------------------------------------------------ reads
    def read(self, zone: str) -> CIReading:
        """What we know right now, without fetching: cache / stale / default."""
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
    """Mock provider for tests and offline runs: fixed values, KeyError if unknown."""
    def fetch(zone: str) -> float:
        return values[zone]
    return fetch
