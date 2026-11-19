"""Check the Electricity Maps setup: API key, zone keys and live values.

    python scripts/check_carbon.py

Reads ELECTRICITY_MAPS_API_KEY from .env, then for every zone used in
config.toml (each node's zone and the origin zone) fetches the latest carbon
intensity once and prints it next to the static default. A zone that fails
(bad zone key, zone not covered by the key's plan, network) is shown with the
error, and the scheduler would fall back to the default for it.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scheduler.carbon_provider import EM_KEY_ENV, electricity_maps_fetcher  # noqa: E402
from scheduler.config import load_settings  # noqa: E402


def main() -> None:
    settings = load_settings()          # also loads .env
    key = os.environ.get(EM_KEY_ENV, "").strip()
    if not key:
        raise SystemExit(f"{EM_KEY_ENV} is not set. Add it to .env (see .env.example).")
    fetch = electricity_maps_fetcher(key, timeout_s=10)

    zones: dict[str, list[str]] = {settings.origin_zone: ["origin"]}
    for n in settings.nodes.values():
        zones.setdefault(n.zone, []).append(n.name)

    ok = 0
    print(f"{'zone':14} {'live g/kWh':>10} {'default':>8}  used by")
    for zone, users in zones.items():
        default = settings.default_ci.get(zone, float("nan"))
        try:
            live = f"{fetch(zone):10.0f}"
            ok += 1
        except Exception as e:                       # show why, keep going
            live = f"{'FAIL':>10}"
            users = users + [f"<- {type(e).__name__}: {e}"]
        print(f"{zone:14} {live} {default:8.0f}  {', '.join(users)}")
    print(f"\n{ok}/{len(zones)} zones live; the rest fall back to the default in config.toml.")


if __name__ == "__main__":
    main()
