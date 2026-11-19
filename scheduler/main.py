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
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request

from .carbon_provider import Fetcher
from .config import Settings, load_settings
from .decision_log import DecisionLog
from .dispatcher import Dispatcher, HttpDispatcher
from .engine import Engine, ScheduleError, offline_fetcher
from .policies import POLICIES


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


app = create_app()
