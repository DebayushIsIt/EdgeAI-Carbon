"""Print one scheduling decision from the decision log: the request and EVERY candidate node
the scheduler weighed (predicted latency, carbon split, feasibility, grid value and tier).

    python scripts/show_decision.py          # the latest request
    python scripts/show_decision.py 433      # request id 433
    python scripts/show_decision.py --db data/scheduler.db
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scheduler.config import load_settings  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("request_id", nargs="?", type=int, help="default: the latest request")
    ap.add_argument("--db", help="default: db_path from config.toml")
    a = ap.parse_args()

    settings = load_settings()
    db = Path(a.db) if a.db else settings.db_path
    if not db.exists():
        raise SystemExit(f"no decision log at {db}; start the scheduler and send a request first")
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    r = (con.execute("SELECT * FROM requests WHERE id = ?", (a.request_id,)) if a.request_id
         else con.execute("SELECT * FROM requests ORDER BY id DESC LIMIT 1")).fetchone()
    if r is None:
        raise SystemExit("no such request" if a.request_id else "the log is empty; send a request first")

    when = datetime.fromtimestamp(r["ts"]).strftime("%H:%M:%S")
    print(f"request {r['id']} at {when}: model {r['model']}, limit {r['latency_limit_ms']:.0f} ms, "
          f"policy {r['policy']}, status {r['status']}")
    print(f"  -> {r['chosen']} ({r['reason']}), attempts {r['attempts']}, decided in {r['decision_us'] or 0:.0f} us")
    if r["status"] == "ok":
        print(f"  measured: {r['actual_latency_ms']:.0f} ms total = service {r['service_ms']:.0f} + "
              f"network {r['net_ms']:.0f} + queue {r['wait_ms'] or 0:.0f}; within limit: {bool(r['met_limit'])}; "
              f"carbon {r['actual_ug'] or r['predicted_ug']:.1f} ug CO2; model saw: {r['label']}")
    print(f"  feasible = predicted latency <= {settings.latency_headroom:g} x limit "
          f"= {settings.latency_headroom * r['latency_limit_ms']:.0f} ms\n")

    rows = con.execute("SELECT * FROM candidates WHERE request_id = ? ORDER BY attempt, total_ug",
                       (r["id"],)).fetchall()
    hdr = f"{'':2}{'node':<10} {'zone':<12} {'grid g/kWh':>10} {'tier':<7} {'queue':>5} {'pred ms':>8} " \
          f"{'compute ug':>10} {'network ug':>10} {'total ug':>9}  feasible"
    print(hdr)
    print("-" * len(hdr))
    for c in rows:
        mark = "->" if c["chosen"] else ""
        print(f"{mark:<2}{c['node']:<10} {c['zone']:<12} {c['ci_g_per_kwh']:>10.0f} {c['ci_tier']:<7} "
              f"{c['queue']:>5} {c['predicted_latency_ms']:>8.0f} {c['compute_ug']:>10.1f} "
              f"{c['network_ug']:>10.2f} {c['total_ug']:>9.1f}  {'yes' if c['feasible'] else 'no'}"
              + (f"  [{c['outcome']}]" if c["outcome"] not in (None, "ok") else ""))


if __name__ == "__main__":
    main()
