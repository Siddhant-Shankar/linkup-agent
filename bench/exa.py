"""Exa Agent API client for the benchmark: create a run, poll it to a terminal state, cancel on timeout."""
from __future__ import annotations

import asyncio
import os
import time
from typing import Any, Awaitable, Callable

import httpx

BASE_URL = "https://api.exa.ai"
EXA_TIMEOUT_S = {"low": 180, "medium": 600, "high": 1800}
TERMINAL = ("completed", "failed", "cancelled")
BACKOFF_S = (2, 4, 8, 16)


class ExaClient:
    def __init__(self, api_key: str | None = None, *, base_url: str = BASE_URL,
                 transport: httpx.AsyncBaseTransport | None = None,
                 sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
                 clock: Callable[[], float] = time.monotonic):
        key = api_key or os.environ.get("EXA_API_KEY")
        if not key:
            raise RuntimeError("EXA_API_KEY is not set")
        self._http = httpx.AsyncClient(
            base_url=base_url, transport=transport, timeout=60.0,
            headers={"x-api-key": key, "Content-Type": "application/json"})
        self._sleep = sleep
        self._clock = clock

    async def aclose(self) -> None:
        await self._http.aclose()

    async def __aenter__(self) -> ExaClient:
        return self

    async def __aexit__(self, *exc) -> None:
        await self.aclose()

    async def _create(self, body: dict) -> tuple[dict | None, str | None]:
        err = None
        for attempt in range(len(BACKOFF_S) + 1):
            try:
                r = await self._http.post("/agent/runs", json=body)
            except httpx.HTTPError as e:
                err = f"{type(e).__name__}: {e}"[:300]
            else:
                if r.status_code < 300:
                    return r.json(), None
                err = f"HTTP {r.status_code}: {r.text[:300]}"
                if r.status_code != 429 and r.status_code < 500:
                    return None, err
            if attempt < len(BACKOFF_S):
                await self._sleep(BACKOFF_S[attempt])
        return None, err

    async def _get(self, run_id: str) -> dict | None:
        try:
            r = await self._http.get(f"/agent/runs/{run_id}")
        except httpx.HTTPError:
            return None
        return r.json() if r.status_code < 300 else None

    async def cancel(self, run_id: str) -> None:
        try:
            await self._http.post(f"/agent/runs/{run_id}/cancel")
        except httpx.HTTPError:
            pass

    async def run(self, request: dict, effort: str, *, timeout_s: float, poll_s: float = 4.0) -> dict[str, Any]:
        body: dict[str, Any] = {"query": request["query"], "effort": effort,
                                "outputSchema": request.get("outputSchema")}
        if request.get("input"):
            body["input"] = request["input"]
        t0 = self._clock()

        def ms() -> int:
            return int((self._clock() - t0) * 1000)

        run, err = await self._create(body)
        if run is None:
            return {"run": None, "polls": 0, "ms": ms(), "timed_out": False, "error": err}
        polls, timed_out = 0, False
        while run.get("status") not in TERMINAL:
            if self._clock() - t0 >= timeout_s:
                timed_out = True
                await self.cancel(run["id"])
                run = (await self._get(run["id"])) or run
                break
            await self._sleep(poll_s)
            polls += 1
            run = (await self._get(run["id"])) or run
        return {"run": run, "polls": polls, "ms": ms(), "timed_out": timed_out, "error": None}
