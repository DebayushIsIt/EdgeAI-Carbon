"""Node addresses: host_env (PHONE_HOST / NODES_HOST) with a `host` fallback, and
scripts/find_nodes.py's identity check and .env update. No network needed."""

import importlib.util
from pathlib import Path

import pytest

from scheduler.config import load_settings

ROOT = Path(__file__).resolve().parent.parent
TOML = """
[scheduler]
latency_headroom = 0.9
hysteresis = 0.05
ewma_alpha = 0.2
[network]
origin_zone = "IN-SO"
wan_kwh_per_gb = 0.002
[carbon]
cache_ttl_s = 300
[carbon.default_ci]
"IN-SO" = 630
[models.mobilenetv2]
request_kb = 120
[nodes.cloud]
kind = "cloud"
zone = "IN-SO"
host_env = "NODES_HOST"
host = "127.0.0.1"
port = 8101
rtt_ms = 30
p_idle_w = 1
p_active_w = 2
k = 1.1
[nodes.cloud.models.mobilenetv2]
service_ms = 5
runtime = "onnxruntime"
precision = "fp32"
"""


@pytest.fixture
def cfg(tmp_path):
    p = tmp_path / "config.toml"
    p.write_text(TOML)
    return p


def test_host_env_wins_when_set(cfg, monkeypatch):
    monkeypatch.setenv("NODES_HOST", "172.17.2.4")
    assert load_settings(cfg).nodes["cloud"].host == "172.17.2.4"


def test_falls_back_to_host_when_env_unset(cfg, monkeypatch):
    monkeypatch.delenv("NODES_HOST", raising=False)
    monkeypatch.setattr("scheduler.config._load_dotenv", lambda: None)   # ignore the real .env
    assert load_settings(cfg).nodes["cloud"].host == "127.0.0.1"


def _find_nodes():
    spec = importlib.util.spec_from_file_location("find_nodes", ROOT / "scripts" / "find_nodes.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_find_nodes_verifies_by_node_name(monkeypatch):
    fn = _find_nodes()
    replies = {8101: "mumbai", 8102: "something_else", 8103: None}   # wrong name / no answer
    monkeypatch.setattr(fn, "health_node", lambda ip, port: replies.get(port))
    assert fn.verify("10.0.0.5", {"mumbai": 8101, "us_east_1": 8102, "stockholm": 8103}) == \
        {"mumbai": True, "us_east_1": False, "stockholm": False}


def test_find_nodes_updates_env_without_touching_other_keys(tmp_path, monkeypatch):
    fn = _find_nodes()
    env = tmp_path / ".env"
    env.write_text("PHONE_HOST=172.17.2.79\nNODES_HOST=10.0.0.9\nELECTRICITY_MAPS_API_KEY=x\n")
    monkeypatch.setattr(fn, "ENV_FILE", env)
    fn.update_env("172.17.2.4")
    fn.update_env("172.17.2.4")                     # idempotent
    lines = env.read_text().splitlines()
    assert lines.count("NODES_HOST=172.17.2.4") == 1 and "NODES_HOST=10.0.0.9" not in lines
    assert "PHONE_HOST=172.17.2.79" in lines and "ELECTRICITY_MAPS_API_KEY=x" in lines


def test_shipped_config_routes_docker_nodes_through_nodes_host():
    import tomllib
    nodes = tomllib.loads((ROOT / "config.toml").read_text(encoding="utf-8"))["nodes"]
    assert {n for n, v in nodes.items() if v.get("host_env") == "NODES_HOST"} == \
        {"edge2", "mumbai", "us_east_1", "stockholm"}
    assert nodes["edge1"]["host_env"] == "PHONE_HOST"
