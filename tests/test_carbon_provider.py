"""Electricity Maps fetcher and provider wiring. No network: the HTTP call is faked."""

import io
import json
import urllib.error

import pytest

from scheduler.carbon_provider import electricity_maps_fetcher, make_provider


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def fake_opener(payloads: dict, calls: list):
    def opener(req, timeout):
        calls.append((req.full_url, req.get_header("Auth-token"), timeout))
        zone = req.full_url.split("zone=")[1]
        p = payloads[zone]
        if isinstance(p, Exception):
            raise p
        return FakeResponse(json.dumps(p).encode())
    return opener


def test_fetcher_reads_carbon_intensity_and_sends_key():
    calls = []
    fetch = electricity_maps_fetcher("KEY123", opener=fake_opener(
        {"SE-SE3": {"zone": "SE-SE3", "carbonIntensity": 31, "datetime": "2026-11-18T00:00Z"}}, calls))
    assert fetch("SE-SE3") == 31.0
    url, key, timeout = calls[0]
    assert url.endswith("/v3/carbon-intensity/latest?zone=SE-SE3")
    assert key == "KEY123" and timeout == 5.0


def test_fetcher_raises_on_missing_value():
    fetch = electricity_maps_fetcher("K", opener=fake_opener({"IN-WE": {"zone": "IN-WE"}}, []))
    with pytest.raises(ValueError):
        fetch("IN-WE")


def test_provider_falls_back_when_zone_not_in_plan(settings):
    # e.g. a free key that covers only some zones: 403 for the rest -> static default
    forbidden = urllib.error.HTTPError("u", 403, "Forbidden", {}, None)
    p = make_provider(settings, api_key="K")
    p.fetch = electricity_maps_fetcher("K", opener=fake_opener(
        {"SE-SE3": {"carbonIntensity": 31}, "US-MIDA-PJM": forbidden}, []))
    r = p.get("SE-SE3")
    assert (r.tier, r.g_per_kwh) == ("live", 31.0)
    r = p.get("US-MIDA-PJM")
    assert (r.tier, r.g_per_kwh) == ("default", settings.default_ci["US-MIDA-PJM"])


def test_provider_without_key_uses_defaults(settings, monkeypatch):
    monkeypatch.delenv("ELECTRICITY_MAPS_API_KEY", raising=False)
    r = make_provider(settings).get("IN-SO")
    assert (r.tier, r.g_per_kwh) == ("default", settings.default_ci["IN-SO"])


def test_scheduler_uses_live_data_only_when_key_set(monkeypatch):
    import scheduler.main as m
    from scheduler.engine import offline_fetcher
    monkeypatch.setattr(m, "_load_dotenv", lambda: None)      # ignore a real .env
    monkeypatch.delenv("ELECTRICITY_MAPS_API_KEY", raising=False)
    assert m.fetcher_from_env() is offline_fetcher
    monkeypatch.setenv("ELECTRICITY_MAPS_API_KEY", "K")
    f = m.fetcher_from_env()
    assert f is not offline_fetcher
    assert "electricity_maps_fetcher" in f.__qualname__
