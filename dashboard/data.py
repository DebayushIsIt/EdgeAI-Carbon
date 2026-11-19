"""Read-only queries for the dashboard (SQLite decision log + scheduler API).

Kept free of Streamlit so it can be tested. The scheduler writes the log in WAL mode,
so reading while it runs is safe.
"""

from __future__ import annotations

import asyncio
import sqlite3
import time
from pathlib import Path

import httpx

CLOUD_ONLY_NODE = "us_east_1"


def connect(db_path: Path | str) -> sqlite3.Connection | None:
    p = Path(db_path)
    if not p.exists():
        return None
    con = sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True, check_same_thread=False)
    con.row_factory = sqlite3.Row
    return con


def recent_requests(con, since_ts: float, policy: str | None = None, limit: int = 2000) -> list[dict]:
    """Requests since `since_ts` (newest first), with the cloud-only reference: the
    us_east_1 candidate's predicted µg in the same decision (first attempt)."""
    q = """SELECT r.id, r.ts, r.model, r.latency_limit_ms, r.status, r.chosen, r.reason, r.policy,
                  r.actual_latency_ms, r.met_limit, r.predicted_ug, r.actual_ug, r.decision_us,
                  r.wait_ms, r.attempts,
                  (SELECT c.total_ug FROM candidates c WHERE c.request_id = r.id AND c.attempt = 1
                     AND c.node = ?) AS cloud_only_ug,
                  (SELECT c.ci_tier FROM candidates c WHERE c.request_id = r.id AND c.chosen = 1
                     ORDER BY c.attempt DESC LIMIT 1) AS ci_tier
           FROM requests r WHERE r.ts >= ?"""
    args: list = [CLOUD_ONLY_NODE, since_ts]
    if policy:
        q += " AND r.policy = ?"
        args.append(policy)
    q += " ORDER BY r.ts DESC LIMIT ?"
    args.append(limit)
    return [dict(row) for row in con.execute(q, args)]


def policies_seen(con) -> list[str]:
    return [r[0] for r in con.execute("SELECT DISTINCT policy FROM requests WHERE policy IS NOT NULL ORDER BY 1")]


def kpis(rows: list[dict]) -> dict:
    """Headline numbers over served requests (failed ones count against 'within limit')."""
    n = len(rows)
    ok = [r for r in rows if r["status"] == "ok"]
    ug = [r["actual_ug"] if r["actual_ug"] is not None else r["predicted_ug"] for r in ok]
    pairs = [(a, r["cloud_only_ug"]) for a, r in zip(ug, ok) if a is not None and r["cloud_only_ug"]]
    dec = [r["decision_us"] for r in ok if r["decision_us"] is not None]
    return {
        "requests": n,
        "served": len(ok),
        "failed": n - len(ok),
        "mean_ug": sum(ug) / len(ug) if ug else None,
        # same requests, had they gone to us-east-1 (its predicted cost at decision time)
        "saving_vs_cloud_only": (1 - sum(a for a, _ in pairs) / sum(c for _, c in pairs)) if pairs else None,
        "within_limit": sum(bool(r["met_limit"]) for r in rows) / n if n else None,
        "decision_us": sum(dec) / len(dec) if dec else None,
    }


def routing_split(rows: list[dict]) -> dict[str, int]:
    out: dict[str, int] = {}
    for r in rows:
        if r["status"] == "ok" and r["chosen"]:
            out[r["chosen"]] = out.get(r["chosen"], 0) + 1
    return out


# ---------------------------------------------------------------- scheduler API

def api_get(base: str, path: str, timeout: float = 2.0):
    try:
        r = httpx.get(f"{base}{path}", timeout=timeout)
        r.raise_for_status()
        return r.json()
    except (httpx.HTTPError, ValueError):
        return None


async def _send(base: str, image: bytes, model: str, limit_ms: float, policy: str, n: int) -> list[dict]:
    limits = httpx.Limits(max_connections=max(10, n), keepalive_expiry=2.0)
    async with httpx.AsyncClient(timeout=60, limits=limits) as c:
        async def one():
            try:
                r = await c.post(f"{base}/schedule", content=image,
                                 params={"model": model, "latency_limit_ms": limit_ms, "policy": policy})
                return r.json() if r.status_code == 200 else {"error": f"HTTP {r.status_code}"}
            except httpx.HTTPError as e:
                return {"error": type(e).__name__}
        return list(await asyncio.gather(*(one() for _ in range(n))))


def send(base: str, image: bytes, model: str, limit_ms: float, policy: str, n: int = 1) -> dict:
    """Send n requests at once through the scheduler; summarize what happened."""
    t0 = time.perf_counter()
    res = asyncio.run(_send(base, image, model, limit_ms, policy, n))
    ok = [r for r in res if "error" not in r]
    nodes: dict[str, int] = {}
    labels: dict[str, int] = {}
    for r in ok:
        nodes[r["node"]] = nodes.get(r["node"], 0) + 1
        if r.get("label"):
            labels[r["label"]] = labels.get(r["label"], 0) + 1
    return {
        "sent": n, "ok": len(ok), "errors": [r["error"] for r in res if "error" in r],
        "met": sum(bool(r.get("met_limit")) for r in ok),
        "nodes": nodes,
        "labels": labels,                     # what the model saw, e.g. {"tabby": 20}
        "score": max((r.get("score") or 0) for r in ok) if ok else None,
        "mean_ug": sum(r.get("actual_gco2_ug") or r["gco2_ug"] for r in ok) / len(ok) if ok else None,
        "wall_s": time.perf_counter() - t0,
    }
