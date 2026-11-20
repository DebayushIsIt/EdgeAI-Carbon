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
        eng = holder["engine"]
        return {"zones": eng.ci.status(eng.zones), "fetch_calls": eng.ci.fetch_calls}

    @app.post("/reset")
    def reset() -> dict:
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
