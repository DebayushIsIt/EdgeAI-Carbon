"""Send tasks to nodes. One interface, `dispatch`/`infer`, whatever the transport.

Errors are split by what they mean for routing:
  NodeDown      network error, timeout or 5xx -> mark the node unhealthy, try another node
  NodeRejected  the node refused this task (e.g. model not loaded, 404) -> try another node,
                but the node stays healthy
  BadRequest    the node says the input is bad (400) -> no retry, the client gets a 400
"""

from __future__ import annotations

import time
from abc import ABC, abstractmethod

import httpx

from .latency import NodeState


KEEPALIVE_EXPIRY_S = 3.0      # must stay below the nodes' keep-alive timeout (uvicorn: 5 s)


class DispatchError(Exception):
    pass


class NodeDown(DispatchError):
    pass


class NodeRejected(DispatchError):
    pass


class BadRequest(DispatchError):
    pass


class Dispatcher(ABC):
    @abstractmethod
    async def infer(self, state: NodeState, model: str, image: bytes) -> dict:
        """Run one inference. Returns the node's reply plus e2e_ms and net_ms."""

    @abstractmethod
    async def health(self, state: NodeState) -> bool:
        """True if the node is up and answering."""

    async def aclose(self) -> None:
        pass


class HttpDispatcher(Dispatcher):
    """Talks to node/server.py: POST /infer?model=... (raw image), GET /health."""

    def __init__(self, request_timeout_s: float = 30, health_timeout_s: float = 2,
                 transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.request_timeout_s = request_timeout_s
        self.health_timeout_s = health_timeout_s
        # Drop idle connections before the nodes do: uvicorn closes idle keep-alive
        # connections after 5 s, and httpx's default expiry is also 5 s, so a request
        # sent at that instant can hit a closing socket (ReadError) and the node would
        # be wrongly marked down. 3 s stays clear of that race.
        self.client = httpx.AsyncClient(
            transport=transport, limits=httpx.Limits(keepalive_expiry=KEEPALIVE_EXPIRY_S))

    @staticmethod
    def base_url(state: NodeState) -> str:
        spec = state.spec
        if not spec.host or not spec.port:
            raise NodeDown(f"{spec.name}: no host/port configured")
        return f"http://{spec.host}:{spec.port}"

    async def infer(self, state: NodeState, model: str, image: bytes) -> dict:
        url = f"{self.base_url(state)}/infer"
        t0 = time.perf_counter()
        try:
            r = await self.client.post(
                url, params={"model": model}, content=image,
                headers={"Content-Type": "application/octet-stream"},
                timeout=self.request_timeout_s,
            )
        except httpx.HTTPError as e:
            raise NodeDown(f"{state.spec.name}: {type(e).__name__}: {e}") from e
        e2e_ms = (time.perf_counter() - t0) * 1000
        if r.status_code == 400:
            raise BadRequest(r.text)
        if 400 < r.status_code < 500:
            raise NodeRejected(f"{state.spec.name}: HTTP {r.status_code}: {r.text[:200]}")
        if r.status_code >= 500:
            raise NodeDown(f"{state.spec.name}: HTTP {r.status_code}")
        data = r.json()
        # wait_ms: time the request queued at the node for its lock (reported by
        # node/server.py since PR #2; older nodes don't send it -> 0). Without
        # subtracting it, queueing is learned as network time and then counted again
        # by the latency model's queue term.
        wait_ms = float(data.get("wait_ms") or 0.0)     # data["wait_ms"] left as reported (or absent)
        data["e2e_ms"] = e2e_ms
        data["net_ms"] = max(0.0, e2e_ms - float(data["service_ms"]) - wait_ms)
        return data

    async def health(self, state: NodeState) -> bool:
        try:
            r = await self.client.get(f"{self.base_url(state)}/health",
                                      timeout=self.health_timeout_s)
            return r.status_code == 200
        except (httpx.HTTPError, NodeDown):
            return False

    async def aclose(self) -> None:
        await self.client.aclose()


def make_dispatcher(transport: str, **kw) -> Dispatcher:
    if transport == "http":
        return HttpDispatcher(**kw)
    raise NotImplementedError(f"transport {transport!r} not implemented yet (MQTT is planned)")
