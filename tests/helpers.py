"""Lightweight aiohttp.ClientSession mock helper for unit tests."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any


@dataclass
class FakeResponse:
    """Minimal async context manager mimicking aiohttp.ClientResponse."""

    status: int = 200
    payload: Any = None
    body: bytes | None = None
    headers: dict[str, str] = field(default_factory=dict)

    async def __aenter__(self) -> FakeResponse:
        return self

    async def __aexit__(self, *args: Any) -> None:
        return None

    async def json(self, *, content_type: str | None = None) -> Any:
        if self.payload is not None:
            return self.payload
        if self.body is not None:
            return json.loads(self.body.decode("utf-8"))
        raise ValueError("No JSON body")

    async def read(self) -> bytes:
        if self.body is not None:
            return self.body
        if self.payload is not None:
            return json.dumps(self.payload).encode("utf-8")
        return b""

    async def text(self) -> str:
        return (await self.read()).decode("utf-8", errors="replace")


class FakeSession:
    """Queue-based fake aiohttp session matching (method, url_prefix)."""

    def __init__(self) -> None:
        self._routes: list[tuple[str, str, FakeResponse | Callable[..., FakeResponse]]] = []
        self.calls: list[tuple[str, str, dict[str, Any]]] = []

    def add(
        self,
        method: str,
        url_prefix: str,
        response: FakeResponse | Callable[..., FakeResponse],
    ) -> None:
        self._routes.append((method.upper(), url_prefix, response))

    def _dispatch(self, method: str, url: str, kwargs: dict[str, Any]) -> FakeResponse:
        self.calls.append((method.upper(), url, kwargs))
        for idx, (m, prefix, resp) in enumerate(self._routes):
            if m == method.upper() and url.startswith(prefix):
                self._routes.pop(idx)
                return resp(url, kwargs) if callable(resp) else resp
        raise AssertionError(f"Unmocked {method} {url}")

    def get(self, url: str, **kwargs: Any) -> FakeResponse:
        return self._dispatch("GET", url, kwargs)

    def post(self, url: str, **kwargs: Any) -> FakeResponse:
        return self._dispatch("POST", url, kwargs)
