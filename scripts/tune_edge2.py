from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import time
import tomllib
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = ROOT / "tests" / "fixtures" / "sample.jpg"
MODELS = ("mobilenetv2", "yolov8n_320", "yolov8n_640")


def pct(xs: list[float], p: float) -> float:
    xs = sorted(xs)
    return xs[min(len(xs) - 1, round(p / 100 * (len(xs) - 1)))]


def measure(port: int, model: str, n: int, gap: float = 0.0, warmup: int = 5) -> tuple[float, float]:
    url = f"http://127.0.0.1:{port}/infer?model={model}"
    body = SAMPLE.read_bytes()
    xs = []
    for i in range(warmup + n):
        req = urllib.request.Request(url, data=body, method="POST",
                                     headers={"Content-Type": "application/octet-stream"})
        with urllib.request.urlopen(req, timeout=60) as r:
            ms = json.loads(r.read())["service_ms"]
        if i >= warmup:
            xs.append(ms)
        if gap:
            time.sleep(gap)
    return statistics.median(xs), pct(xs, 95)


PERIOD_US = 10_000


def set_cpus(container: str, cpus: float) -> None:
    quota = max(1000, round(cpus * PERIOD_US))
    subprocess.run(["docker", "update", "--cpu-quota", str(quota), container],
                   check=True, capture_output=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--container", default="edgeai-edge2")
    ap.add_argument("--port", type=int, default=8001)
    ap.add_argument("--start", type=float, default=0.5, help="first cpus value")
    ap.add_argument("--tol", type=float, default=0.10, help="accepted relative error")
    ap.add_argument("-n", type=int, default=40)
    ap.add_argument("--max-steps", type=int, default=8)
    ap.add_argument("--gap", type=float, default=1.0,
                    help="idle seconds between requests (default 1, as the phone was measured)")
    a = ap.parse_args()

    cfg = tomllib.loads((ROOT / "config.toml").read_text(encoding="utf-8"))
    phone = {m: v["service_ms"] for m, v in cfg["nodes"]["edge1"]["models"].items()}
    target = phone["mobilenetv2"]

    lo, hi = 0.1, 8.0
    cpus = a.start
    for step in range(a.max_steps):
        set_cpus(a.container, cpus)
        p50, _ = measure(a.port, "mobilenetv2", a.n, a.gap)
        err = p50 / target - 1
        print(f"step {step}: cpus {cpus:.2f} -> mobilenetv2 p50 {p50:.1f} ms "
              f"(phone {target} ms, {err:+.0%})", flush=True)
        if abs(err) <= a.tol:
            break
        if err > 0:
            lo = cpus
        else:
            hi = cpus
        cpus = round((lo * hi) ** 0.5, 2)
    else:
        print("did not converge; using the last value")
        set_cpus(a.container, cpus)

    print(f"\nedge2 cpus = {cpus:.2f} ({a.gap:g} s gap between requests)\n")
    print(f"{'model':12} {'phone p50':>10} {'edge2 p50':>10} {'edge2 p95':>10} {'diff':>6}")
    for m in MODELS:
        if m not in phone:
            continue
        p50, p95 = measure(a.port, m, a.n, a.gap)
        print(f"{m:12} {phone[m]:10.1f} {p50:10.1f} {p95:10.1f} {p50 / phone[m] - 1:+6.0%}")
    print(f"\nRESULT cpus={cpus:.2f} cpu_quota={max(1000, round(cpus * PERIOD_US))}")


if __name__ == "__main__":
    main()
