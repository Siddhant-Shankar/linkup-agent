"""Exa Agent API client for the benchmark: create a run, poll it to a terminal state, cancel on timeout.

Billing safety: Exa has no idempotency key, so a create call is repeated only when Exa certainly did not
start a run (429, 503, no connection). Any other failure leaves "maybe started": create_unknown.
Keys are known outside this module by their variable name only, and are redacted from error text.
"""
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
KEY_NAMES = ("EXA_API_KEY", "EXA_API_KEY_2")
# HTTP 402 tags (Exa error-codes page, 2026-12-06). The tag list is open-ended, so any 402 counts.
CREDIT_TAGS = ("NO_MORE_CREDITS", "API_KEY_BUDGET_EXCEEDED", "TEAM_BUDGET_EXCEEDED")


def redact(text: str) -> str:
    """Remove every Exa key from text that may be printed or saved."""
    for name in KEY_NAMES:
        if os.environ.get(name):
            text = text.replace(os.environ[name], f"<{name}>")
    return text


def is_credit_error(run: dict | None) -> bool:
    """A run that failed after creation because the account ran out of credit."""
    if not run or run.get("status") != "failed":
        return False
    err = str(run.get("error") or "").upper()
    return any(t in err for t in CREDIT_TAGS)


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

    async def _create(self, body: dict) -> tuple[dict | None, str | None, str | None]:
        """(run, error, why) where why is out_of_credit, create_unknown or None (refused, not started)."""
        err = None
        for attempt in range(len(BACKOFF_S) + 1):
            try:
                r = await self._http.post("/agent/runs", json=body)
            except (httpx.ConnectError, httpx.ConnectTimeout) as e:   # never reached Exa
                err = redact(f"{type(e).__name__}: {e}")[:300]
            except httpx.HTTPError as e:
                return None, redact(f"{type(e).__name__}: {e}")[:300], "create_unknown"
            else:
                if r.status_code < 300:
                    return r.json(), None, None
                err = f"HTTP {r.status_code}: {redact(r.text)[:300]}"
                if r.status_code == 402 or any(t in r.text for t in CREDIT_TAGS):
                    return None, err, "out_of_credit"
                if r.status_code not in (429, 503):
                    return None, err, "create_unknown" if r.status_code >= 500 else None
            if attempt < len(BACKOFF_S):
                await self._sleep(BACKOFF_S[attempt])
        return None, err, None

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

    async def run(self, request: dict, effort: str, *, timeout_s: float, poll_s: float = 4.0,
                  on_created: Callable[[str], None] | None = None, attach_id: str | None = None) -> dict[str, Any]:
        """on_created gets the run id as soon as Exa starts (and will bill) the run. attach_id picks up
        such a run after an interruption instead of starting, and paying for, a second one."""
        body: dict[str, Any] = {"query": request["query"], "effort": effort,
                                "outputSchema": request.get("outputSchema")}
        if request.get("input"):
            body["input"] = request["input"]
        t0 = self._clock()

        def ms() -> int:
            return int((self._clock() - t0) * 1000)

        why = None
        if attach_id:
            run, err = {"id": attach_id, "status": "running"}, None
        else:
            run, err, why = await self._create(body)
        if run is None:
            return {"run": None, "polls": 0, "ms": ms(), "timed_out": False, "error": err, "why": why}
        if on_created and not attach_id:
            on_created(run["id"])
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
        return {"run": run, "polls": polls, "ms": ms(), "timed_out": timed_out, "error": None,
                "why": "out_of_credit" if is_credit_error(run) else None}


class ExaKeys:
    """The Exa keys in order. A run keeps the key it started with; a key found empty is skipped by the
    runs that start after it. current() is None once every key is out of credit."""

    def __init__(self, names: tuple[str, ...] = KEY_NAMES, make: Callable[[str], Any] = ExaClient):
        self.clients = {n: make(os.environ[n]) for n in names if os.environ.get(n)}
        if not self.clients:
            raise RuntimeError("EXA_API_KEY is not set")
        self.empty: set[str] = set()

    def current(self) -> str | None:
        return next((n for n in self.clients if n not in self.empty), None)

    def mark_empty(self, name: str) -> None:
        self.empty.add(name)

    async def aclose(self) -> None:
        for c in self.clients.values():
            await c.aclose()
