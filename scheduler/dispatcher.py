from __future__ import annotations

import time
from abc import ABC, abstractmethod

import httpx

from .latency import NodeState


KEEPALIVE_EXPIRY_S = 3.0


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
        pass

    @abstractmethod
    async def health(self, state: NodeState) -> bool:
        pass

    async def aclose(self) -> None:
        pass


class HttpDispatcher(Dispatcher):

    def __init__(self, request_timeout_s: float = 30, health_timeout_s: float = 2,
                 transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.request_timeout_s = request_timeout_s
        self.health_timeout_s = health_timeout_s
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
        wait_ms = float(data.get("wait_ms") or 0.0)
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
