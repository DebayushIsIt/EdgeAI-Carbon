"""SQLite log of every scheduling decision: the evaluation dataset and the dashboard's source.

requests   one row per POST /schedule: what was asked, what happened, how long it took
candidates one row per node evaluated in each attempt: predicted latency, µg CO2, feasible,
           which carbon-data tier was used and how old it was, the node's live state
"""

from __future__ import annotations

import sqlite3
import time
from pathlib import Path

from dataclasses import dataclass, field

from .decision import Decision
from .latency import NodeState


@dataclass
class Attempt:
    """One decide() + dispatch. `snapshot` is each candidate's (queue, rtt_ms, service_ms)
    exactly as the scheduler saw it when deciding."""
    decision: Decision
    snapshot: dict[str, tuple[int, float, float | None]]
    outcome: str = "pending"                 # ok | node_down | rejected | bad_request
    error: str | None = field(default=None)

SCHEMA = """
PRAGMA journal_mode = WAL;              -- the dashboard can read while the scheduler writes
CREATE TABLE IF NOT EXISTS requests (
    id                    INTEGER PRIMARY KEY,
    ts                    REAL NOT NULL,          -- unix seconds
    model                 TEXT NOT NULL,
    latency_limit_ms      REAL NOT NULL,
    image_kb              REAL,
    status                TEXT NOT NULL,          -- ok | failed | bad_request
    chosen                TEXT,
    reason                TEXT,                   -- min_carbon | hysteresis | fallback_fastest
    attempts              INTEGER,
    predicted_latency_ms  REAL,
    predicted_ug          REAL,
    actual_latency_ms     REAL,                   -- scheduler -> node -> scheduler
    service_ms            REAL,
    net_ms                REAL,                   -- e2e - service - wait: network only
    met_limit             INTEGER,
    label                 TEXT,
    score                 REAL,
    decision_us           REAL,                   -- time spent in decide(), first attempt
    error                 TEXT,
    wait_ms               REAL,                   -- queued at the node for its lock (NULL: node didn't report)
    policy                TEXT,                   -- routing policy (scheduler/policies.py)
    actual_ug             REAL                    -- gCO2 with the measured service time (predicted_ug used the EWMA)
);
CREATE TABLE IF NOT EXISTS candidates (
    request_id            INTEGER NOT NULL REFERENCES requests(id),
    attempt               INTEGER NOT NULL,
    node                  TEXT NOT NULL,
    kind                  TEXT,
    zone                  TEXT,
    predicted_latency_ms  REAL,
    compute_ug            REAL,
    network_ug            REAL,
    total_ug              REAL,
    feasible              INTEGER,
    chosen                INTEGER,
    outcome               TEXT,                   -- ok | node_down | rejected | NULL (not chosen)
    ci_g_per_kwh          REAL,
    ci_tier               TEXT,                   -- cache | live | stale | default
    ci_age_s              REAL,
    queue                 INTEGER,
    rtt_ms                REAL,
    service_ms_ewma       REAL,
    PRIMARY KEY (request_id, attempt, node)
);
CREATE INDEX IF NOT EXISTS idx_requests_ts ON requests(ts);
"""


class DecisionLog:
    def __init__(self, path: Path | str) -> None:
        path = Path(path)
        if str(path) != ":memory:":
            path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.executescript(SCHEMA)
        # Databases created before wait_ms existed: add the column instead of failing.
        cols = {row[1] for row in self.db.execute("PRAGMA table_info(requests)")}
        for col, typ in (("wait_ms", "REAL"), ("policy", "TEXT"), ("actual_ug", "REAL")):
            if col not in cols:
                self.db.execute(f"ALTER TABLE requests ADD COLUMN {col} {typ}")
        self.db.commit()

    def log(
        self,
        *,
        model: str,
        latency_limit_ms: float,
        image_kb: float,
        status: str,
        attempts: list["Attempt"],
        states: dict[str, NodeState],
        result: dict | None = None,
        decision_us: float | None = None,
        error: str | None = None,
        policy: str = "carbon_aware",
        actual_ug: float | None = None,
    ) -> int:
        final = attempts[-1].decision if attempts else None
        chosen = final.chosen_candidate if final and status == "ok" else None
        r = result or {}
        cur = self.db.execute(
            """INSERT INTO requests (ts, model, latency_limit_ms, image_kb, status, chosen, reason,
                   attempts, predicted_latency_ms, predicted_ug, actual_latency_ms, service_ms,
                   net_ms, met_limit, label, score, decision_us, error, wait_ms, policy, actual_ug)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (time.time(), model, latency_limit_ms, image_kb, status,
             final.chosen if chosen else None, final.reason if chosen else None, len(attempts),
             chosen.latency_ms if chosen else None, chosen.gco2_ug if chosen else None,
             r.get("e2e_ms"), r.get("service_ms"), r.get("net_ms"),
             int(r["e2e_ms"] <= latency_limit_ms) if "e2e_ms" in r else None,
             r.get("label"), r.get("score"), decision_us, error, r.get("wait_ms"),
             policy, actual_ug),
        )
        rid = cur.lastrowid
        rows = []
        for i, a in enumerate(attempts, start=1):
            d = a.decision
            for c in d.candidates:
                spec = states[c.node].spec
                queue, rtt, svc = a.snapshot[c.node]
                rows.append((
                    rid, i, c.node, spec.kind, spec.zone, c.latency_ms,
                    c.carbon.compute_ug, c.carbon.network_ug, c.gco2_ug, int(c.feasible),
                    int(c.node == d.chosen), a.outcome if c.node == d.chosen else None,
                    c.ci.g_per_kwh, c.ci.tier, c.ci.age_s, queue, rtt, svc,
                ))
        self.db.executemany(
            "INSERT INTO candidates VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
        self.db.commit()
        return rid

    def close(self) -> None:
        self.db.close()
