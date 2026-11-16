"""Benchmark one node's service time and network overhead from the laptop.

    python scripts/bench_node.py --model mobilenetv2 -n 100
    python scripts/bench_node.py --host 127.0.0.1 --port 8001 --node edge2

Sends the sample image sequentially (queue always empty), after a warm-up, and
reports per request:
  service_ms  measured on the node: decode + preprocess + inference + postprocess
  infer_ms    the model call alone
  e2e_ms      wall time seen by the laptop
  net_ms      e2e - service: upload + HTTP + RTT, i.e. the scheduler's `rtt` term
Writes the raw samples and a summary (with runtime, precision, threads) to
measurements/<node>_<model>_<timestamp>.json.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import time
import urllib.request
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


def post(url: str, body: bytes) -> tuple[dict, float]:
    req = urllib.request.Request(url, data=body, method="POST",
                                 headers={"Content-Type": "application/octet-stream"})
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=60) as r:
        data = json.loads(r.read())
    return data, (time.perf_counter() - t0) * 1000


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
    ap.add_argument("--no-save", action="store_true")
    a = ap.parse_args()

    host = a.host or phone_host()
    if not host:
        raise SystemExit("no host: pass --host or run scripts/find_phone.py")
    url = f"http://{host}:{a.port}/infer?model={a.model}"
    body = a.image.read_bytes()

    for _ in range(a.warmup):
        post(url, body)
    rows = []
    for _ in range(a.n):
        r, e2e = post(url, body)
        rows.append({"service_ms": r["service_ms"], "infer_ms": r["infer_ms"],
                     "e2e_ms": e2e, "net_ms": e2e - r["service_ms"]})
    meta = {k: r[k] for k in ("node", "model", "runtime", "precision", "threads")}

    result = {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "host": host, "request_kb": len(body) / 1000, "n": a.n, "warmup": a.warmup,
        "note": a.note, **meta,
        "summary": {k: summary([row[k] for row in rows]) for k in rows[0]},
        "samples": rows,
    }

    print(f"{meta['node']} {meta['model']} ({meta['runtime']} {meta['precision']}, "
          f"{meta['threads']} threads), n={a.n}, image {len(body)/1000:.0f} KB")
    for k, s in result["summary"].items():
        print(f"  {k:11} mean {s['mean']:7.1f}  p50 {s['p50']:7.1f}  p95 {s['p95']:7.1f}  "
              f"min {s['min']:7.1f}  max {s['max']:7.1f} ms")

    if not a.no_save:
        out = ROOT / "measurements"
        out.mkdir(exist_ok=True)
        f = out / f"{meta['node']}_{a.model}_t{meta['threads']}_{datetime.now():%Y%m%d_%H%M%S}.json"
        f.write_text(json.dumps(result, indent=1))
        print(f"  saved {f.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
