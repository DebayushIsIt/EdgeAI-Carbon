"""Scheduler API.

    uvicorn scheduler.main:app --port 8080

POST /schedule?model=mobilenetv2&latency_limit_ms=1000[&policy=carbon_aware]   body = raw image bytes
     -> {request_id, node, reason, attempts, label, score, latency_ms, service_ms,
         met_limit, predicted_latency_ms, gco2_ug, ci_tier, runtime, precision}
     400 bad input, 503 no healthy node (the request is still logged)
GET  /nodes    live state of every node (healthy, queue, rtt, EWMA service times)
GET  /carbon   grid intensity per zone as used for decisions (tier, age, last failure)
GET  /policies routing policies (scheduler/policies.py)
POST /reset    evaluation only: back to config baselines, forget hysteresis/round-robin
GET  /healthz  liveness of the scheduler itself

Carbon data: the module-level `app` uses live Electricity Maps when
ELECTRICITY_MAPS_API_KEY is set (in .env), else the static defaults in config.toml.
`create_app()` itself defaults to offline, so tests never touch the network.
"""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request

from .carbon_provider import EM_KEY_ENV, Fetcher, electricity_maps_fetcher
from .config import Settings, _load_dotenv, load_settings
from .decision_log import DecisionLog
from .dispatcher import Dispatcher, HttpDispatcher
from .engine import Engine, ScheduleError, offline_fetcher
from .policies import POLICIES

log = logging.getLogger("uvicorn.error")


def fetcher_from_env() -> Fetcher:
    """Live Electricity Maps if ELECTRICITY_MAPS_API_KEY is set (.env is read first),
    otherwise offline_fetcher, so every zone uses its static default."""
    _load_dotenv()
    key = os.environ.get(EM_KEY_ENV, "").strip()
    if key:
        log.info("carbon data: live Electricity Maps (%s set)", EM_KEY_ENV)
        return electricity_maps_fetcher(key)
    log.info("carbon data: static defaults (%s not set)", EM_KEY_ENV)
    return offline_fetcher


def create_app(
    settings: Settings | None = None,
    dispatcher: Dispatcher | None = None,
    fetcher: Fetcher = offline_fetcher,
    db_path: Path | str | None = None,
) -> FastAPI:
    holder: dict[str, Engine] = {}

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        s = settings or load_settings()
        d = dispatcher or HttpDispatcher(s.request_timeout_s, s.health_timeout_s)
        engine = Engine(s, d, DecisionLog(db_path or s.db_path), fetcher)
        await engine.start()
        holder["engine"] = app.state.engine = engine
        yield
        await engine.stop()

    app = FastAPI(title="EdgeAI carbon-aware scheduler", lifespan=lifespan)

    @app.post("/schedule")
    async def schedule(request: Request, model: str = "mobilenetv2",
                       latency_limit_ms: float = 1000, policy: str = "carbon_aware") -> dict:
        body = await request.body()
        try:
            return await holder["engine"].schedule(body, model, latency_limit_ms, policy)
        except ScheduleError as e:
            raise HTTPException(e.status, {"error": str(e), "request_id": e.request_id})

    @app.get("/nodes")
    def nodes() -> list[dict]:
        return holder["engine"].nodes_view()

    @app.get("/carbon")
    def carbon() -> dict:
        """Grid intensity per zone as the scheduler sees it right now: value, tier
        (cache / stale / default), age, and how long ago the last fetch failed."""
        eng = holder["engine"]
        return {"zones": eng.ci.status(eng.zones), "fetch_calls": eng.ci.fetch_calls}

    @app.post("/reset")
    def reset() -> dict:
        """Evaluation only: forget learned estimates and policy memory (back to the
        config.toml baselines) so every policy run starts from the same state."""
        try:
            holder["engine"].reset()
        except ScheduleError as e:
            raise HTTPException(e.status, {"error": str(e)})
        return {"ok": True}

    @app.get("/policies")
    def policies() -> list[str]:
        return list(POLICIES)

    @app.get("/healthz")
    def healthz() -> dict:
        return {"ok": True}

    return app


app = create_app(fetcher=fetcher_from_env())
