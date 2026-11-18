"""Find the laptop running the Docker nodes (edge2 + clouds) and set NODES_HOST in .env.

On a phone hotspot nobody can reserve IPs, so the Docker laptop's address changes like
the phone's. Run this after everyone has joined the network (and `docker compose up -d`):

    python scripts/find_nodes.py            # find + write NODES_HOST to .env
    python scripts/find_nodes.py --dry-run  # only report

How it finds them:
1. Nodes and ports come from config.toml: every node with host_env = "NODES_HOST".
2. Try this laptop first (127.0.0.1): single-laptop setup.
3. Otherwise scan this laptop's /24 for anything listening on those ports.
4. Verify each candidate by GET /health: the reply's "node" must equal the node's name
   in config.toml (mumbai on 8101, ...). A device that just has the port open is ignored.
The address where the most nodes verify wins; every node's status is printed.
"""

from __future__ import annotations

import argparse
import ipaddress
import json
import re
import socket
import sys
import tomllib
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config.toml"
ENV_FILE = ROOT / ".env"
ENV_KEY = "NODES_HOST"
SCAN_TIMEOUT_S = 0.6
HEALTH_TIMEOUT_S = 4


def docker_nodes() -> dict[str, int]:
    """name -> port for every node whose address comes from NODES_HOST."""
    with open(CONFIG, "rb") as f:
        nodes = tomllib.load(f)["nodes"]
    return {name: int(n["port"]) for name, n in nodes.items() if n.get("host_env") == ENV_KEY}


def local_ipv4() -> str:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect(("8.8.8.8", 80))           # no packet is sent
        return s.getsockname()[0]


def port_open(ip: str, port: int) -> bool:
    try:
        with socket.create_connection((ip, port), timeout=SCAN_TIMEOUT_S):
            return True
    except OSError:
        return False


def health_node(ip: str, port: int) -> str | None:
    """The node name a /health endpoint reports, or None."""
    try:
        with urllib.request.urlopen(f"http://{ip}:{port}/health", timeout=HEALTH_TIMEOUT_S) as r:
            return json.loads(r.read()).get("node")
    except (OSError, ValueError):
        return None


def verify(ip: str, nodes: dict[str, int]) -> dict[str, bool]:
    with ThreadPoolExecutor(max_workers=len(nodes)) as pool:
        names = dict(zip(nodes, pool.map(lambda n: health_node(ip, nodes[n]), nodes)))
    return {n: names[n] == n for n in nodes}


def scan(subnet: ipaddress.IPv4Network, ports: list[int], skip: set[str]) -> list[str]:
    targets = [(str(h), p) for h in subnet.hosts() if str(h) not in skip for p in ports]
    with ThreadPoolExecutor(max_workers=256) as pool:
        hits = pool.map(lambda t: t[0] if port_open(*t) else None, targets)
    return sorted({ip for ip in hits if ip}, key=lambda s: tuple(map(int, s.split("."))))


def update_env(value: str) -> None:
    lines = ENV_FILE.read_text(encoding="utf-8").splitlines() if ENV_FILE.exists() else []
    pat = re.compile(rf"^\s*{ENV_KEY}\s*=")
    lines = [l for l in lines if not pat.match(l)] + [f"{ENV_KEY}={value}"]
    with ENV_FILE.open("w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dry-run", action="store_true", help="report only, change nothing")
    a = ap.parse_args()

    nodes = docker_nodes()
    if not nodes:
        sys.exit(f"no node in {CONFIG.name} has host_env = \"{ENV_KEY}\"")
    me = local_ipv4()
    subnet = ipaddress.ip_network(f"{me}/24", strict=False)
    print(f"laptop {me}  subnet {subnet}  looking for: "
          + ", ".join(f"{n}:{p}" for n, p in nodes.items()))

    results: dict[str, dict[str, bool]] = {}
    local = verify("127.0.0.1", nodes)
    if any(local.values()):
        results["127.0.0.1"] = local
    if not all(local.values()):
        for ip in scan(subnet, sorted(set(nodes.values())), skip={me}):
            results[ip] = verify(ip, nodes)

    if not results or not any(any(v.values()) for v in results.values()):
        print("Docker nodes not found. Check: that laptop joined this network, "
              "`docker compose up -d` is running, and its firewall allows ports "
              + ", ".join(str(p) for p in sorted(set(nodes.values()))) + ".", file=sys.stderr)
        return 1

    best = max(results, key=lambda ip: sum(results[ip].values()))
    for ip, ok in results.items():
        mark = "  <- using" if ip == best else ""
        print(f"  {ip:15} " + "  ".join(f"{n} {'up' if v else 'DOWN'}" for n, v in ok.items()) + mark)
    missing = [n for n, v in results[best].items() if not v]
    if missing:
        print(f"warning: not answering at {best}: {', '.join(missing)} "
              "(the scheduler will mark them down)", file=sys.stderr)

    if a.dry_run:
        return 0
    update_env(best)
    print(f"{ENV_KEY}={best} written to {ENV_FILE.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
