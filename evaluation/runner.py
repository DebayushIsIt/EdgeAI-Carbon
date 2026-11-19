"""Replay a workload against the scheduler API, once per policy (guide 2.6 step 4).

Fairness rules:
- every policy in a repeat gets the identical request list (same seed);
- POST /reset before each policy, so learned estimates and policy memory start equal;
- the policy order is shuffled per repeat, so slow drift (hotspot load, time of day)
  doesn't always hit the same policy;
- a cooldown between policies lets queues drain.
"""

from __future__ import annotations

import asyncio
import json
import random
import subprocess
import time
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Awaitable, Callable

import httpx

from .workload import Profile, Request, generate

ROOT = Path(__file__).resolve().parent.parent

Send = Callable[[Request, str], Awaitable[dict]]


async def replay(requests: list[Request], send: Send, policy: str) -> list[dict]:
    """Send each request at its scheduled time (concurrently), return one row each."""
    loop = asyncio.get_running_loop()
    start = loop.time()

    async def one(i: int, r: Request) -> dict:
        delay = start + r.t_s - loop.time()
        if delay > 0:
            await asyncio.sleep(delay)
        lag_ms = (loop.time() - (start + r.t_s)) * 1000
        row = await send(r, policy)
        return {"i": i, "t_s": r.t_s, "send_lag_ms": round(lag_ms, 2), "model": r.model,
                "limit_ms": r.limit_ms, "policy": policy, **row}

    return list(await asyncio.gather(*(one(i, r) for i, r in enumerate(requests))))


def http_sender(client: httpx.AsyncClient, base_url: str, image: bytes) -> Send:
    keep = ("node", "reason", "attempts", "latency_ms", "service_ms", "wait_ms", "net_ms",
            "met_limit", "predicted_latency_ms", "gco2_ug", "actual_gco2_ug", "ci_tier",
            "decision_us", "request_id")

    async def send(r: Request, policy: str) -> dict:
        t0 = time.perf_counter()
        try:
            resp = await client.post(f"{base_url}/schedule", content=image,
                                     params={"model": r.model, "latency_limit_ms": r.limit_ms,
                                             "policy": policy})
        except httpx.HTTPError as e:
            return {"status": "client_error", "error": f"{type(e).__name__}: {e}"[:300],
                    "client_ms": (time.perf_counter() - t0) * 1000, "met_limit": False}
        client_ms = (time.perf_counter() - t0) * 1000
        if resp.status_code != 200:
            return {"status": f"http_{resp.status_code}", "error": resp.text[:300],
                    "client_ms": client_ms, "met_limit": False}
        d = resp.json()
        return {"status": "ok", "client_ms": client_ms, **{k: d.get(k) for k in keep}}

    return send


def _git_commit() -> str | None:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                              capture_output=True, text=True, timeout=10).stdout.strip() or None
    except Exception:
        return None


async def _reset(client: httpx.AsyncClient, base_url: str) -> None:
    for _ in range(60):                                   # wait for in-flight tasks to finish
        r = await client.post(f"{base_url}/reset")
        if r.status_code == 200:
            return
        await asyncio.sleep(1)
    raise RuntimeError("scheduler never became idle for /reset")


async def run(*, base_url: str, profile: Profile, policies: list[str], repeats: int,
              seed: int, cooldown_s: float, image: bytes, out_dir: Path, note: str = "",
              log: Callable[[str], None] = print) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    rows_path = out_dir / "rows.jsonl"
    limits = httpx.Limits(max_connections=200, max_keepalive_connections=50, keepalive_expiry=2.0)
    async with httpx.AsyncClient(timeout=120, limits=limits) as client:
        known = (await client.get(f"{base_url}/policies")).json()
        unknown = [p for p in policies if p not in known]
        if unknown:
            raise SystemExit(f"scheduler doesn't know policies {unknown}; it has {known}")
        meta = {
            "started": datetime.now().isoformat(timespec="seconds"),
            "git_commit": _git_commit(), "note": note, "scheduler": base_url,
            "profile": profile.to_dict(), "policies": policies, "repeats": repeats,
            "seed": seed, "cooldown_s": cooldown_s, "image_kb": len(image) / 1000,
            "config_toml": (ROOT / "config.toml").read_text(encoding="utf-8"),
            "nodes_at_start": (await client.get(f"{base_url}/nodes")).json(),
            "carbon_at_start": (await client.get(f"{base_url}/carbon")).json(),
            "runs": [],
        }
        send = http_sender(client, base_url, image)
        with rows_path.open("a", encoding="utf-8") as f:
            for rep in range(repeats):
                requests = generate(profile, seed + rep)
                order = list(policies)
                random.Random(seed * 1000 + rep).shuffle(order)
                for policy in order:
                    await _reset(client, base_url)
                    t0 = time.time()
                    rows = await replay(requests, send, policy)
                    for row in rows:
                        f.write(json.dumps({"repeat": rep, **row}) + "\n")
                    f.flush()
                    ok = [r for r in rows if r["status"] == "ok"]
                    met = sum(bool(r.get("met_limit")) for r in rows)
                    ug = sum(r["actual_gco2_ug"] for r in ok) / len(ok) if ok else float("nan")
                    meta["runs"].append({"repeat": rep, "policy": policy, "started": t0,
                                         "duration_s": round(time.time() - t0, 1),
                                         "requests": len(rows), "ok": len(ok)})
                    log(f"repeat {rep} {policy:13} {len(rows):4} req  ok {len(ok):4}  "
                        f"met {met:4}  mean {ug:7.1f} µg")
                    await asyncio.sleep(cooldown_s)
        meta["finished"] = datetime.now().isoformat(timespec="seconds")
        meta["carbon_at_end"] = (await client.get(f"{base_url}/carbon")).json()
        meta["nodes_at_end"] = (await client.get(f"{base_url}/nodes")).json()
    (out_dir / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    return out_dir
