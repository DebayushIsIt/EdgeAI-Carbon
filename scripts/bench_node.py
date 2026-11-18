"""Benchmark one node's service time and network overhead from the laptop.

    python scripts/bench_node.py --model mobilenetv2 -n 100
    python scripts/bench_node.py --host 127.0.0.1 --port 8001 --node edge2

Sends the sample image sequentially (queue always empty), after a warm-up, and
reports per request:
  service_ms  measured on the node: decode + preprocess + inference + postprocess
  infer_ms    the model call alone
  e2e_ms      wall time seen by the laptop
  net_ms      e2e - service: upload + HTTP + RTT, i.e. the scheduler's `rtt` term
Writes the raw samples and a summary (with runtime, precision, threads, connection)
to measurements/<node>_<model>_<timestamp>.json.

Run it FROM THE MACHINE THAT RUNS THE SCHEDULER, against the node's address as the
scheduler reaches it; net_ms is only meaningful along that path.

Connections are reused by default, as the scheduler's httpx client does. Before
2026-11-18 every request opened a new connection, so older net_ms values include a
TCP handshake + slow start per request (~5x the netem delay on the cloud nodes).
Use --new-connection to reproduce that, and --gap to add idle time between requests.
"""

from __future__ import annotations

import argparse
import http.client
import json
import os
import statistics
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = ROOT / "tests" / "fixtures" / "sample.jpg"


def phone_host() -> str | None:
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            if line.startswith("PHONE_HOST="):
                return line.split("=", 1)[1].strip()
    return os.environ.get("PHONE_HOST")


def pct(xs: list[float], p: float) -> float:
    xs = sorted(xs)
    return xs[min(len(xs) - 1, round(p / 100 * (len(xs) - 1)))]


def summary(xs: list[float]) -> dict:
    return {"mean": statistics.fmean(xs), "p50": pct(xs, 50), "p95": pct(xs, 95),
            "min": min(xs), "max": max(xs), "stdev": statistics.pstdev(xs)}


class Client:
    """POSTs the image to /infer.

    reuse=True  keeps one TCP connection open across requests, like the scheduler's
                httpx client does. This is the default: it measures what the scheduler sees.
    reuse=False opens a new connection per request (TCP handshake + slow start every
                time), which inflates net_ms by several round trips on high-delay links.
    """

    def __init__(self, host: str, port: int, reuse: bool = True) -> None:
        self.host, self.port, self.reuse = host, port, reuse
        self.conn: http.client.HTTPConnection | None = None

    def _connection(self) -> http.client.HTTPConnection:
        if self.conn is None or not self.reuse:
            if self.conn is not None:
                self.conn.close()
            self.conn = http.client.HTTPConnection(self.host, self.port, timeout=60)
        return self.conn

    def post(self, path: str, body: bytes) -> tuple[dict, float]:
        headers = {"Content-Type": "application/octet-stream",
                   "Connection": "keep-alive" if self.reuse else "close"}
        t0 = time.perf_counter()
        for retry in (False, True):
            conn = self._connection()
            try:
                conn.request("POST", path, body=body, headers=headers)
                r = conn.getresponse()
                raw = r.read()
                break
            except (http.client.HTTPException, ConnectionError, OSError):
                conn.close()
                self.conn = None
                if retry:
                    raise
                t0 = time.perf_counter()           # don't count the dead connection
        if r.status != 200:
            raise RuntimeError(f"HTTP {r.status}: {raw[:200]!r}")
        return json.loads(raw), (time.perf_counter() - t0) * 1000

    def close(self) -> None:
        if self.conn is not None:
            self.conn.close()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default=None, help="default: PHONE_HOST from .env")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--node", default="edge1")
    ap.add_argument("--model", default="mobilenetv2")
    ap.add_argument("-n", type=int, default=100)
    ap.add_argument("--warmup", type=int, default=10)
    ap.add_argument("--image", type=Path, default=SAMPLE)
    ap.add_argument("--note", default="", help="free text stored with the result")
    ap.add_argument("--new-connection", action="store_true",
                    help="open a new TCP connection per request (old behaviour; inflates net_ms)")
    ap.add_argument("--gap", type=float, default=0.0,
                    help="seconds of idle between requests (bursty traffic; TCP may restart slow start)")
    ap.add_argument("--no-save", action="store_true")
    a = ap.parse_args()

    host = a.host or phone_host()
    if not host:
        raise SystemExit("no host: pass --host or run scripts/find_phone.py")
    path = f"/infer?model={a.model}"
    body = a.image.read_bytes()
    client = Client(host, a.port, reuse=not a.new_connection)
    connection = "new" if a.new_connection else "reused"

    for _ in range(a.warmup):
        client.post(path, body)
    rows = []
    for _ in range(a.n):
        if a.gap:
            time.sleep(a.gap)
        r, e2e = client.post(path, body)
        rows.append({"service_ms": r["service_ms"], "infer_ms": r["infer_ms"],
                     "e2e_ms": e2e, "net_ms": e2e - r["service_ms"]})
    client.close()
    meta = {k: r[k] for k in ("node", "model", "runtime", "precision", "threads")}

    result = {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "host": host, "request_kb": len(body) / 1000, "n": a.n, "warmup": a.warmup,
        "connection": connection, "gap_s": a.gap,
        "note": a.note, **meta,
        "summary": {k: summary([row[k] for row in rows]) for k in rows[0]},
        "samples": rows,
    }

    print(f"{meta['node']} {meta['model']} ({meta['runtime']} {meta['precision']}, "
          f"{meta['threads']} threads), n={a.n}, image {len(body)/1000:.0f} KB, "
          f"{connection} connection" + (f", {a.gap:g} s gap" if a.gap else ""))
    for k, s in result["summary"].items():
        print(f"  {k:11} mean {s['mean']:7.1f}  p50 {s['p50']:7.1f}  p95 {s['p95']:7.1f}  "
              f"min {s['min']:7.1f}  max {s['max']:7.1f} ms")

    if not a.no_save:
        out = ROOT / "measurements"
        out.mkdir(exist_ok=True)
        tag = ("_newconn" if a.new_connection else "") + (f"_gap{a.gap:g}s" if a.gap else "")
        f = out / f"{meta['node']}_{a.model}_t{meta['threads']}{tag}_{datetime.now():%Y%m%d_%H%M%S}.json"
        f.write_text(json.dumps(result, indent=1))
        print(f"  saved {f.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
