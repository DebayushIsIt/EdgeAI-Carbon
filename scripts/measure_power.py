"""Measure the phone's marginal energy per inference from its battery readings.

    python scripts/measure_power.py --model mobilenetv2 --phase 60 --cycles 2

Requirements: phone UNPLUGGED (battery current is only meaningful while discharging),
Termux:API app installed, node server running (scripts/phone_node.sh start).
Keep the screen state constant for the whole run (best: screen off).

Method
  idle | load | idle | load | idle        (phases of --phase seconds)
  - One ssh stream runs termux-battery-status in a loop on the phone: P = V * I.
  - During a load phase the laptop sends requests back to back (queue never empty
    for long), counting inferences and summing the server-reported service_ms.
  - The first --settle seconds of each phase are dropped (the fuel gauge averages).
  - Each load phase is compared with the mean of the idle phases on both sides,
    so slow drift (temperature, screen, battery level) cancels.
  E_per_inference = (P_load - P_idle) * phase_time / inferences          [J]
  This is the real marginal cost of serving a request (decode, inference, HTTP, Wi-Fi rx).
  For config.toml: p_active_w = p_idle_w + E_per_inference / service_s, so that
  (p_active - p_idle) * service_ms reproduces the measured energy.
"""

from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import threading
import time
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = ROOT / "tests" / "fixtures" / "sample.jpg"

SAMPLER = (
    'while true; do t=$(date +%s.%N); '
    'r=$(timeout 20 termux-battery-status | tr -d "\\n "); echo "$t $r"; sleep 0.5; done'
)


def phone_host() -> str:
    for line in (ROOT / ".env").read_text().splitlines():
        if line.startswith("PHONE_HOST="):
            return line.split("=", 1)[1].strip()
    raise SystemExit("PHONE_HOST missing: run scripts/find_phone.py")


class BatterySampler:
    """Streams (laptop_time, watts, raw) from the phone over a single ssh session."""

    def __init__(self) -> None:
        self.samples: list[tuple[float, float, dict]] = []
        self.proc = subprocess.Popen(
            ["ssh", "-o", "BatchMode=yes", "phone", SAMPLER],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
        )
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        for line in self.proc.stdout:
            try:
                _, js = line.split(" ", 1)
                r = json.loads(js)
            except ValueError:
                continue
            if r.get("plugged") != "UNPLUGGED":
                print("!! phone is plugged in: readings are not valid")
            watts = (r["voltage"] / 1000) * abs(r["current"]) / 1e6   # mV * µA
            self.samples.append((time.time(), watts, r))

    def between(self, t0: float, t1: float) -> list[float]:
        return [w for t, w, _ in self.samples if t0 <= t < t1]

    def stop(self) -> None:
        self.proc.terminate()


def load(url: str, body: bytes, stop: threading.Event, out: dict) -> None:
    while not stop.is_set():
        req = urllib.request.Request(url, data=body, method="POST",
                                     headers={"Content-Type": "application/octet-stream"})
        with urllib.request.urlopen(req, timeout=60) as r:
            d = json.loads(r.read())
        out["n"] += 1
        out["service_ms"].append(d["service_ms"])
        out["meta"] = {k: d[k] for k in ("node", "model", "runtime", "precision", "threads")}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="mobilenetv2")
    ap.add_argument("--phase", type=float, default=60, help="seconds per phase")
    ap.add_argument("--cycles", type=int, default=2, help="number of load phases")
    ap.add_argument("--settle", type=float, default=10, help="seconds dropped at phase start")
    ap.add_argument("--note", default="")
    a = ap.parse_args()

    url = f"http://{phone_host()}:8000/infer?model={a.model}"
    body = SAMPLE.read_bytes()
    urllib.request.urlopen(urllib.request.Request(url, data=body, method="POST"), timeout=60).read()

    sampler = BatterySampler()
    time.sleep(5)
    if not sampler.samples:
        sampler.stop()
        raise SystemExit("no battery readings: is Termux:API installed and the phone reachable?")
    first = sampler.samples[-1][2]
    if first.get("plugged") != "UNPLUGGED":
        sampler.stop()
        raise SystemExit(f"phone must be unplugged (it is {first.get('plugged')})")
    print(f"battery {first['percentage']}%, {first['temperature']} °C, {first['status']}")

    phases = []
    for i in range(2 * a.cycles + 1):
        kind = "idle" if i % 2 == 0 else "load"
        stats = {"n": 0, "service_ms": [], "meta": {}}
        stop = threading.Event()
        t0 = time.time()
        if kind == "load":
            th = threading.Thread(target=load, args=(url, body, stop, stats), daemon=True)
            th.start()
        time.sleep(a.phase)
        t1 = time.time()
        stop.set()
        if kind == "load":
            th.join()
        w = sampler.between(t0 + a.settle, t1)
        phases.append({"kind": kind, "t0": t0, "t1": t1, "watts": w,
                       "mean_w": statistics.fmean(w) if w else None,
                       "n": stats["n"], "service_ms": stats["service_ms"], "meta": stats["meta"]})
        print(f"  {kind:4}  {len(w):3} readings  mean {phases[-1]['mean_w'] or 0:.3f} W"
              + (f"  {stats['n']} inferences" if kind == "load" else ""))
    sampler.stop()

    results = []
    for i in range(1, len(phases), 2):
        idle = statistics.fmean([phases[i - 1]["mean_w"], phases[i + 1]["mean_w"]])
        ld = phases[i]
        dur = ld["t1"] - ld["t0"]
        e_inf = (ld["mean_w"] - idle) * dur / ld["n"]
        svc = statistics.median(ld["service_ms"])
        results.append({"p_idle_w": idle, "p_load_w": ld["mean_w"], "n": ld["n"],
                        "duration_s": dur, "energy_per_inference_j": e_inf,
                        "service_ms_p50": svc,
                        "p_active_w_equiv": idle + e_inf / (svc / 1000)})

    # A cycle whose throughput collapsed (hotspot stall) measures the radio, not inference.
    best_n = max(r["n"] for r in results)
    for r in results:
        r["valid"] = r["n"] >= 0.5 * best_n
    valid = [r for r in results if r["valid"]]

    def agg(k):
        return statistics.median(r[k] for r in valid)

    meta = next(p["meta"] for p in phases if p["kind"] == "load")
    summary = {k: agg(k) for k in ("p_idle_w", "p_load_w", "energy_per_inference_j",
                                   "service_ms_p50", "p_active_w_equiv")}
    summary["valid_cycles"] = len(valid)
    print(f"\n{meta['model']} ({meta['runtime']} {meta['precision']}, {meta['threads']} threads)")
    print(f"  idle {summary['p_idle_w']:.3f} W   under load {summary['p_load_w']:.3f} W   (medians)")
    print(f"  energy per inference {summary['energy_per_inference_j']:.3f} J  per cycle: "
          + ", ".join(f"{r['energy_per_inference_j']:.3f}" + ("" if r["valid"] else f" (dropped: {r['n']} inf)")
                      for r in results))
    print(f"  config: p_active_w = {summary['p_active_w_equiv']:.2f} with service_ms "
          f"{summary['service_ms_p50']:.0f} and p_idle_w {summary['p_idle_w']:.2f}")

    out = ROOT / "measurements"
    out.mkdir(exist_ok=True)
    f = out / f"power_{meta['node']}_{meta['model']}_t{meta['threads']}_{datetime.now():%Y%m%d_%H%M%S}.json"
    f.write_text(json.dumps({
        "timestamp": datetime.now().isoformat(timespec="seconds"), "note": a.note,
        "phase_s": a.phase, "settle_s": a.settle, **meta, "summary": summary, "cycles": results,
        "phases": [{k: v for k, v in p.items() if k != "meta"} for p in phases],
        "battery_start": first,
    }, indent=1))
    print(f"  saved {f.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
