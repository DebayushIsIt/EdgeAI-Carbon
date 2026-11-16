"""Find the edge phone on the current network and point `ssh phone` at it.

The phone's IP changes whenever the hotspot hands out a new address (Android
hotspots cannot reserve IPs). Run this after connecting:

    python scripts/find_phone.py            # find + update ~/.ssh/config and .env
    python scripts/find_phone.py --dry-run  # only report what it found
    python scripts/find_phone.py --scan     # skip the "current IP still works" check

How it finds the phone:
1. Try the HostName already in ~/.ssh/config. If key login works, nothing to do.
2. Otherwise scan the laptop's /24 for anything listening on the Termux sshd port.
3. Verify each candidate with key-only SSH and strict host-key checking. The
   `HostKeyAlias phone` entry means only the real phone's host key is accepted,
   so another device with port 8022 open can never be picked by mistake.

Then it rewrites `HostName` in the `Host phone` block (backup kept as
config.bak) and sets PHONE_HOST in the repo's .env for the scheduler.
"""

from __future__ import annotations

import argparse
import ipaddress
import re
import shutil
import socket
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HOST_ALIAS = "phone"
SSH_CONFIG = Path.home() / ".ssh" / "config"
REPO_ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = REPO_ROOT / ".env"
SCAN_TIMEOUT_S = 0.6
SSH_TIMEOUT_S = 6


def local_ipv4() -> str:
    """IPv4 of the interface that holds the default route (no packet is sent)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]


def read_phone_block() -> tuple[str | None, int]:
    """Return (HostName, Port) of the `Host phone` block in ~/.ssh/config."""
    hostname, port, in_block = None, 22, False
    for line in SSH_CONFIG.read_text(encoding="utf-8").splitlines():
        parts = line.strip().split(None, 1)
        if not parts:
            continue
        key = parts[0].lower()
        if key == "host":
            in_block = HOST_ALIAS in parts[1].split() if len(parts) > 1 else False
        elif in_block and key == "hostname" and len(parts) > 1:
            hostname = parts[1].strip()
        elif in_block and key == "port" and len(parts) > 1:
            port = int(parts[1])
    return hostname, port


def ssh_ok(ip: str) -> bool:
    """Key-only login to `ip` using the phone's alias, so its host key must match."""
    cmd = [
        "ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
        "-o", f"ConnectTimeout={SSH_TIMEOUT_S}", "-o", f"HostName={ip}",
        HOST_ALIAS, "echo EDGE_OK",
    ]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=SSH_TIMEOUT_S + 4)
    except subprocess.TimeoutExpired:
        return False
    return r.returncode == 0 and "EDGE_OK" in r.stdout


def port_open(ip: str, port: int) -> bool:
    try:
        with socket.create_connection((ip, port), timeout=SCAN_TIMEOUT_S):
            return True
    except OSError:
        return False


def scan(subnet: ipaddress.IPv4Network, port: int, skip: set[str]) -> list[str]:
    hosts = [str(h) for h in subnet.hosts() if str(h) not in skip]
    with ThreadPoolExecutor(max_workers=128) as pool:
        hits = pool.map(lambda ip: ip if port_open(ip, port) else None, hosts)
    return [ip for ip in hits if ip]


def update_ssh_config(new_ip: str) -> None:
    # newline="" keeps the file's own line endings (LF or CRLF) untouched.
    with SSH_CONFIG.open(encoding="utf-8", newline="") as f:
        text = f.read()
    eol = "\r\n" if "\r\n" in text else "\n"
    out, in_block, done = [], False, False
    for line in text.splitlines(keepends=True):
        parts = line.strip().split(None, 1)
        if parts and parts[0].lower() == "host":
            in_block = len(parts) > 1 and HOST_ALIAS in parts[1].split()
        elif in_block and not done and parts and parts[0].lower() == "hostname":
            indent = line[: len(line) - len(line.lstrip())]
            line = f"{indent}HostName {new_ip}{eol}"
            done = True
        out.append(line)
    if not done:
        sys.exit(f"No HostName line in a 'Host {HOST_ALIAS}' block of {SSH_CONFIG}")
    shutil.copy2(SSH_CONFIG, SSH_CONFIG.with_suffix(".bak"))
    with SSH_CONFIG.open("w", encoding="utf-8", newline="") as f:
        f.write("".join(out))


def update_env(new_ip: str) -> None:
    lines = ENV_FILE.read_text(encoding="utf-8").splitlines() if ENV_FILE.exists() else []
    pat = re.compile(r"^\s*PHONE_HOST\s*=")
    lines = [l for l in lines if not pat.match(l)] + [f"PHONE_HOST={new_ip}"]
    with ENV_FILE.open("w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dry-run", action="store_true", help="report only, change nothing")
    ap.add_argument("--scan", action="store_true", help="always scan, even if the current IP works")
    args = ap.parse_args()

    if not SSH_CONFIG.exists():
        sys.exit(f"{SSH_CONFIG} not found")
    current, port = read_phone_block()
    me = local_ipv4()
    subnet = ipaddress.ip_network(f"{me}/24", strict=False)
    print(f"laptop {me}  subnet {subnet}  configured phone {current}:{port}")

    found = None
    if current and not args.scan and ssh_ok(current):
        print(f"current address {current} still works")
        found = current
    else:
        candidates = scan(subnet, port, skip={me})
        print(f"port {port} open on: {', '.join(candidates) or 'nothing'}")
        found = next((ip for ip in candidates if ssh_ok(ip)), None)

    if not found:
        print(
            "Phone not found. Check: phone joined this network, Termux is open and "
            "`sshd` is running, and the subnet is a /24.",
            file=sys.stderr,
        )
        return 1

    print(f"phone is at {found}")
    if args.dry_run:
        return 0
    if found != current:
        update_ssh_config(found)
        print(f"updated {SSH_CONFIG} (backup: config.bak)")
    update_env(found)
    print(f"PHONE_HOST={found} written to {ENV_FILE.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
