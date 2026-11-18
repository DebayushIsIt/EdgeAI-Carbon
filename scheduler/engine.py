"""Scheduling loop: decide -> dispatch -> learn -> log, with retries and health checks.

- Queue: a node's queue counts tasks dispatched to it and not yet answered. It goes up
  before the dispatch is awaited, so concurrent requests see each other (asyncio runs
  decide() and the increment without interleaving).
- Learning: each reply updates the node's EWMA service time (per model) and its RTT
  (e2e - service_ms, i.e. upload + HTTP + network).
- Failure: a node that times out / errors is marked down and the task is re-decided
  among the remaining nodes. Only if no node is left does the request fail (TC6: an
  error, never a silently lost task). Every attempt is logged.
- Health: every health_interval_s each node's GET /health sets healthy up or down.
"""

from __future__ import annotations

import asyncio
import time

from .carbon_provider import CarbonIntensityProvider, Fetcher
from .config import Settings
from .decision import NoHealthyNodeError, decide
from .decision_log import Attempt, DecisionLog
from .dispatcher import BadRequest, Dispatcher, NodeDown, NodeRejected
from .latency import NodeState


def offline_fetcher(zone: str) -> float:
    """Placeholder until Electricity Maps is wired in: always fails, so the provider
    falls back to the static defaults in config.toml (logged as tier 'default')."""
    raise RuntimeError("live carbon data not configured")


class ScheduleError(Exception):
    def __init__(self, status: int, message: str, request_id: int | None = None) -> None:
        super().__init__(message)
        self.status, self.request_id = status, request_id


class Engine:
    def __init__(self, settings: Settings, dispatcher: Dispatcher, log: DecisionLog,
                 fetcher: Fetcher = offline_fetcher) -> None:
        self.settings = settings
        self.dispatcher = dispatcher
        self.log = log
        self.ci = CarbonIntensityProvider(fetcher, settings.default_ci, settings.cache_ttl_s)
        self.states = {name: NodeState(spec) for name, spec in settings.nodes.items()}
        self.last_choice: dict[str, str] = {}       # per model, for hysteresis
        self._health_task: asyncio.Task | None = None

    # ------------------------------------------------------------ health
    async def check_health(self) -> dict[str, bool]:
        names = list(self.states)
        results = await asyncio.gather(*(self.dispatcher.health(self.states[n]) for n in names))
        for n, ok in zip(names, results):
            self.states[n].healthy = ok
        return dict(zip(names, results))

    async def _health_loop(self) -> None:
        while True:
            await asyncio.sleep(self.settings.health_interval_s)
            try:
                await self.check_health()
            except Exception:           # a health round must never kill the loop
                pass

    async def start(self) -> None:
        await self.check_health()
        self._health_task = asyncio.create_task(self._health_loop())

    async def stop(self) -> None:
        if self._health_task:
            self._health_task.cancel()
        await self.dispatcher.aclose()
        self.log.close()

    # ------------------------------------------------------------ scheduling
    async def schedule(self, image: bytes, model: str, latency_limit_ms: float) -> dict:
        s = self.settings
        if model not in s.request_kb:
            raise ScheduleError(400, f"unknown model {model!r}; known: {sorted(s.request_kb)}")
        if not image:
            raise ScheduleError(400, "empty request body; send the image bytes")
        if latency_limit_ms <= 0:
            raise ScheduleError(400, "latency_limit_ms must be > 0")

        attempts: list[Attempt] = []
        excluded: set[str] = set()
        decision_us = None
        common = dict(model=model, latency_limit_ms=latency_limit_ms,
                      image_kb=len(image) / 1000, states=self.states)

        while True:
            # Hard cap: one try per node at most, so a bug can never loop forever on a dead node.
            if len(attempts) >= len(self.states):
                rid = self.log.log(status="failed", attempts=attempts, decision_us=decision_us,
                                   error="every node failed this request", **common)
                raise ScheduleError(503, "every node failed this request", rid)
            candidates = [st for n, st in self.states.items() if n not in excluded]
            t0 = time.perf_counter()
            try:
                d = decide(candidates, model, latency_limit_ms, s, self.ci,
                           self.last_choice.get(model))
            except NoHealthyNodeError:
                rid = self.log.log(status="failed", attempts=attempts, decision_us=decision_us,
                                   error="no healthy node can serve this request", **common)
                raise ScheduleError(503, "no healthy node can serve this request", rid)
            if decision_us is None:
                decision_us = (time.perf_counter() - t0) * 1e6

            snapshot = {c.node: (self.states[c.node].queue, self.states[c.node].rtt_ms,
                                 self.states[c.node].service_ms.get(model)) for c in d.candidates}
            attempt = Attempt(d, snapshot)
            attempts.append(attempt)
            st = self.states[d.chosen]
            st.queue += 1
            try:
                res = await self.dispatcher.infer(st, model, image)
            except BadRequest as e:
                attempt.outcome = "bad_request"
                rid = self.log.log(status="bad_request", attempts=attempts,
                                   decision_us=decision_us, error=str(e)[:500], **common)
                raise ScheduleError(400, f"node rejected the image: {e}", rid)
            except NodeRejected as e:
                attempt.outcome, attempt.error = "rejected", str(e)
                excluded.add(d.chosen)
                continue
            except NodeDown as e:
                attempt.outcome, attempt.error = "node_down", str(e)
                st.healthy = False
                excluded.add(d.chosen)
                continue
            finally:
                st.queue -= 1

            attempt.outcome = "ok"
            st.record_service(model, float(res["service_ms"]), s.ewma_alpha)
            st.record_rtt(float(res["net_ms"]), s.ewma_alpha)
            self.last_choice[model] = d.chosen
            rid = self.log.log(status="ok", attempts=attempts, result=res,
                               decision_us=decision_us, **common)
            c = d.chosen_candidate
            return {
                "request_id": rid,
                "node": d.chosen,
                "reason": d.reason,
                "attempts": len(attempts),
                "label": res.get("label"),
                "score": res.get("score"),
                "latency_ms": res["e2e_ms"],
                "service_ms": res["service_ms"],
                "wait_ms": res.get("wait_ms"),       # None if the node doesn't report it
                "net_ms": res["net_ms"],
                "met_limit": res["e2e_ms"] <= latency_limit_ms,
                "predicted_latency_ms": c.latency_ms,
                "gco2_ug": c.gco2_ug,
                "ci_tier": c.ci.tier,
                "runtime": res.get("runtime"),
                "precision": res.get("precision"),
            }

    def nodes_view(self) -> list[dict]:
        return [{
            "node": n, "kind": st.spec.kind, "zone": st.spec.zone, "healthy": st.healthy,
            "host": st.spec.host, "port": st.spec.port, "queue": st.queue,
            "rtt_ms": round(st.rtt_ms, 1),
            "service_ms": {m: round(v, 1) for m, v in st.service_ms.items()},
        } for n, st in self.states.items()]
