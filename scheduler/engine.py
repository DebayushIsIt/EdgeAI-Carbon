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
- Stale estimates: before each decision, estimates of nodes without a reply for
  estimate_grace_s relax toward their config.toml baseline (half-life
  estimate_half_life_s). Without this, a node not chosen after a burst kept its burst
  RTT forever (live evaluation 2026-11-18: stockholm stuck at 1169 ms).
- Carbon data: requests never wait for the carbon API. The provider runs in background
  mode; a task checks every carbon_refresh_check_s and fetches zones that are due
  (older than cache_ttl_s and not in their failure back-off) in worker threads.
"""

from __future__ import annotations

import asyncio
import time

from .carbon_provider import CarbonIntensityProvider, Fetcher
from .config import Settings
from .decision import NoHealthyNodeError, evaluate
from .decision_log import Attempt, DecisionLog
from .dispatcher import BadRequest, Dispatcher, NodeDown, NodeRejected
from .latency import NodeState
from .policies import POLICIES, PolicyState, select


CARBON_FETCH_TIMEOUT_S = 10.0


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
                 fetcher: Fetcher = offline_fetcher, clock=time.monotonic) -> None:
        self.clock = clock
        self.settings = settings
        self.dispatcher = dispatcher
        self.log = log
        self.ci = CarbonIntensityProvider(
            fetcher, settings.default_ci, settings.cache_ttl_s,
            retry_after_s=settings.carbon_retry_after_s, background=True)
        self.zones = sorted({spec.zone for spec in settings.nodes.values()} | {settings.origin_zone})
        self.states = {name: NodeState(spec) for name, spec in settings.nodes.items()}
        self.policy_state = PolicyState()           # hysteresis + round-robin, per policy
        self.kinds = {name: spec.kind for name, spec in settings.nodes.items()}
        self._tasks: list[asyncio.Task] = []

    # ------------------------------------------------------------ carbon data
    async def refresh_carbon(self) -> dict[str, bool]:
        """Fetch every due zone in worker threads (never on the event loop), in parallel.
        Returns zone -> fetched OK, for the zones that were due."""
        due = [z for z in self.zones if self.ci.needs_refresh(z)]
        self.ci.fetch_calls += len(due)
        # wait_for caps a fetcher that ignores its own timeout (the thread is abandoned,
        # the zone counts as failed and backs off)
        results = await asyncio.gather(
            *(asyncio.wait_for(asyncio.to_thread(self.ci.fetch, z), CARBON_FETCH_TIMEOUT_S)
              for z in due),
            return_exceptions=True)
        out = {}
        for z, r in zip(due, results):
            if isinstance(r, BaseException):
                self.ci.record_failure(z)
                out[z] = False
            else:
                try:
                    self.ci.record_success(z, float(r))
                    out[z] = True
                except (TypeError, ValueError):
                    self.ci.record_failure(z)
                    out[z] = False
        return out

    async def _carbon_loop(self) -> None:
        while True:
            await asyncio.sleep(self.settings.carbon_refresh_check_s)
            try:
                await self.refresh_carbon()
            except Exception:           # never let carbon data kill the loop
                pass

    # ------------------------------------------------------------ stale estimates
    def relax_estimates(self) -> None:
        """Let estimates of nodes we haven't heard from drift back to their baseline
        (latency.NodeState.relax), so a node isn't written off by one bad burst."""
        now = self.clock()
        for st in self.states.values():
            if st.queue == 0:           # a node with tasks still in flight is busy, not stale
                st.relax(now, self.settings.estimate_half_life_s, self.settings.estimate_grace_s)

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
        # first carbon fetch and health round in parallel, bounded by their own timeouts
        await asyncio.gather(self.check_health(), self.refresh_carbon(), return_exceptions=True)
        self._tasks = [asyncio.create_task(self._health_loop()),
                       asyncio.create_task(self._carbon_loop())]

    async def stop(self) -> None:
        for t in self._tasks:
            t.cancel()
        await self.dispatcher.aclose()
        self.log.close()

    # ------------------------------------------------------------ scheduling
    async def schedule(self, image: bytes, model: str, latency_limit_ms: float,
                       policy: str = "carbon_aware") -> dict:
        s = self.settings
        if policy not in POLICIES:
            raise ScheduleError(400, f"unknown policy {policy!r}; known: {', '.join(POLICIES)}")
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
                      image_kb=len(image) / 1000, states=self.states, policy=policy)

        while True:
            # Hard cap: one try per node at most, so a bug can never loop forever on a dead node.
            if len(attempts) >= len(self.states):
                rid = self.log.log(status="failed", attempts=attempts, decision_us=decision_us,
                                   error="every node failed this request", **common)
                raise ScheduleError(503, "every node failed this request", rid)
            self.relax_estimates()
            candidates = [st for n, st in self.states.items() if n not in excluded]
            t0 = time.perf_counter()
            try:
                cands = evaluate(candidates, model, latency_limit_ms, s, self.ci)
                d = select(policy, cands, latency_limit_ms, s.hysteresis, self.kinds, model,
                           self.policy_state)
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
            now = self.clock()
            st.record_service(model, float(res["service_ms"]), s.ewma_alpha, now)
            st.record_rtt(float(res["net_ms"]), s.ewma_alpha, now)
            c = d.chosen_candidate
            # carbon of what actually ran: compute energy scales with the measured service
            # time (prediction used the EWMA); network energy doesn't depend on it
            predicted_svc = snapshot[d.chosen][2] or float(res["service_ms"])
            actual_ug = (c.carbon.compute_ug * float(res["service_ms"]) / predicted_svc
                         + c.carbon.network_ug)
            rid = self.log.log(status="ok", attempts=attempts, result=res,
                               decision_us=decision_us, actual_ug=actual_ug, **common)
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
                "gco2_ug": c.gco2_ug,                 # predicted at decision time
                "actual_gco2_ug": actual_ug,          # with the measured service time
                "ci_tier": c.ci.tier,
                "policy": policy,
                "decision_us": decision_us,
                "runtime": res.get("runtime"),
                "precision": res.get("precision"),
            }

    def reset(self) -> None:
        """Forget everything learned (EWMA estimates, hysteresis, round-robin), back to
        config.toml baselines. For evaluation runs: every policy starts from the same
        state. Health flags are kept. Refused while tasks are in flight."""
        if any(st.queue for st in self.states.values()):
            raise ScheduleError(409, "tasks in flight; reset when idle")
        healthy = {n: st.healthy for n, st in self.states.items()}
        self.states = {n: NodeState(spec, healthy=healthy[n])
                       for n, spec in self.settings.nodes.items()}
        self.policy_state.reset()

    def nodes_view(self) -> list[dict]:
        return [{
            "node": n, "kind": st.spec.kind, "zone": st.spec.zone, "healthy": st.healthy,
            "host": st.spec.host, "port": st.spec.port, "queue": st.queue,
            "rtt_ms": round(st.rtt_ms, 1),
            "service_ms": {m: round(v, 1) for m, v in st.service_ms.items()},
        } for n, st in self.states.items()]
