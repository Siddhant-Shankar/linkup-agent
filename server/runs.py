"""Background runs: start agent.run as a task, keep its events for SSE, and hold the spending limits.

One process, one event loop. Slots and dollars are taken before the first await, so two requests
arriving together can't both take the last one.
"""
from __future__ import annotations

import asyncio
import secrets
import sys
from collections.abc import AsyncIterator, Callable
from datetime import UTC, date, datetime
from decimal import Decimal

from lagent import config
from lagent.recorder import JsonlRecorder, MultiSink
from lagent.types import RunParams, table_spec

from .settings import Settings
from .views import answer_view, public_event, public_id

KEEP_FINISHED = 50
FAILED = "The run stopped before it had an answer. Try again in a minute."


class Refused(Exception):
    """A run that was not started. status is the HTTP code, message is shown to the visitor."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


class DailyBudget:
    """Dollars per UTC day: what finished runs cost plus the full cap of every run in progress."""

    def __init__(self, limit: Decimal, today: Callable[[], date] = lambda: datetime.now(UTC).date()):
        self.limit, self._today = limit, today
        self._day = today()
        self.spent = self.reserved = Decimal(0)

    def _roll(self) -> None:
        if self._today() != self._day:
            self._day, self.spent = self._today(), Decimal(0)

    def reserve(self, cap: Decimal) -> None:
        self._roll()
        if self.spent + self.reserved + cap > self.limit:
            raise Refused(503, "daily_limit", "Today's demo budget can't cover this run. "
                          "Try a lower effort, or come back after midnight UTC.")
        self.reserved += cap

    def settle(self, cap: Decimal, cost: Decimal) -> None:
        self._roll()
        self.reserved -= cap
        self.spent += cost


class Run:
    def __init__(self, params: RunParams, cap: Decimal):
        self.params, self.cap = params, cap
        self.id: str | None = None               # set by the agent's first event
        self.token = secrets.token_urlsafe(16)   # EventSource can't send the demo key header
        self.created_at = datetime.now(UTC)
        self.events: list[dict] = []
        self.status = "running"
        self.spent = Decimal(0)
        self.ms: int | None = None
        self.stop_reason: str | None = None
        self.answer: dict | None = None
        self.started = asyncio.Event()
        self._changed = asyncio.Event()

    def on_event(self, e: dict) -> None:
        if self.id is None:
            self.id = public_id(e["run_id"])
            self.started.set()
        self.spent += Decimal(str(e.get("cost_usd") or 0))
        self.events.append({**public_event(e), "spent_usd": float(self.spent)})
        self.wake()

    def wake(self) -> None:
        old, self._changed = self._changed, asyncio.Event()
        old.set()

    async def follow(self, after: int, heartbeat: float) -> AsyncIterator[dict | None]:
        """Events after index `after`, then live ones until the run ends. None means: send a heartbeat."""
        i = after + 1
        while True:
            changed = self._changed
            while i < len(self.events):
                yield self.events[i]
                i += 1
            if self.status != "running":
                return
            if changed is self._changed:
                try:
                    await asyncio.wait_for(changed.wait(), heartbeat)
                except TimeoutError:
                    yield None

    def summary(self) -> dict:
        return {"id": self.id, "query": self.params.query, "effort": self.params.effort.value,
                "status": self.status, "createdAt": self.created_at.isoformat(), "costUsd": float(self.spent)}

    def view(self, trace: bool = True) -> dict:
        out = {**self.summary(), "ms": self.ms, "capUsd": float(self.cap), "stopReason": self.stop_reason,
               "answer": self.answer, "error": FAILED if self.status == "failed" else None,
               "eventsUrl": self.events_url if self.status == "running" else None}
        if trace:
            out["trace"] = self.events
        return out

    @property
    def events_url(self) -> str:
        return f"/agent/runs/{self.id}/events?token={self.token}"


class RunManager:
    def __init__(self, settings: Settings, agent_run, store=None):
        self.settings, self.agent_run, self.store = settings, agent_run, store
        self.budget = DailyBudget(settings.daily_usd)
        self.active = 0
        self.runs: dict[str, Run] = {}
        self._tasks: set[asyncio.Task] = set()
        self._seeded = store is None
        self._seed_lock = asyncio.Lock()

    def cap_for(self, params: RunParams) -> Decimal:
        own = config.table_cap(params.effort) if table_spec(params) else config.tier_for(params.effort).cap_usd
        return min(own, self.settings.max_run_usd)

    async def _seed_budget(self) -> None:
        """After a restart, count what today's web runs in Postgres already cost. No database answer, no run."""
        async with self._seed_lock:
            if self._seeded:
                return
            try:
                self.budget.spent += await asyncio.to_thread(self.store.spent_today)
            except Exception as e:
                print(f"demo: today's spend not readable: {type(e).__name__}", file=sys.stderr)
                raise Refused(503, "store_unavailable", "The run history isn't reachable, so today's budget "
                              "can't be checked. Try again in a minute.") from None
            self._seeded = True

    async def start(self, params: RunParams) -> Run:
        if self.settings.missing:
            raise Refused(503, "not_configured", "This demo is missing a secret: "
                          + ", ".join(self.settings.missing) + ".")
        cap = self.cap_for(params)
        if not self._seeded:
            await self._seed_budget()
        if self.active >= self.settings.max_concurrent:
            raise Refused(429, "busy", f"{self.active} runs are already in progress. Try again when one finishes.")
        self.budget.reserve(cap)
        self.active += 1
        run = Run(params, cap)
        task = asyncio.create_task(self._execute(run))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        started = asyncio.create_task(run.started.wait())
        await asyncio.wait({task, started}, return_when=asyncio.FIRST_COMPLETED)
        started.cancel()
        if run.id is None:
            raise Refused(503, "start_failed", "The agent didn't start. Try again in a minute.")
        return run

    async def _execute(self, run: Run) -> None:
        result = None

        def register(e: dict) -> None:
            run.on_event(e)
            self.runs.setdefault(run.id, run)

        try:
            with JsonlRecorder(self.settings.trace_dir) as rec:
                sinks = [register, rec] + ([self.store.recorder] if self.store else [])
                async with asyncio.timeout(self.settings.max_run_s):
                    result = await self.agent_run(run.params, on_event=MultiSink(*sinks), cap=run.cap)
            run.spent = max(run.spent, Decimal(str(result["costDollars"]["total"])))
            run.ms, run.stop_reason = result["timing"]["ms"], result["stopReason"]
            run.answer = answer_view(result["citations"], run.params.input_data or [], result["output"]["text"])
            status = "failed" if result["status"] == "failed" else "completed"
        except Exception as e:   # the type only: messages can hold request details
            print(f"demo: run failed: {type(e).__name__}", file=sys.stderr)
            run.ms = int((datetime.now(UTC) - run.created_at).total_seconds() * 1000)
            status = "failed"
        finally:
            self.budget.settle(run.cap, run.spent)
            self.active -= 1
        run.status = status
        run.wake()
        if result is not None and self.store:
            await asyncio.to_thread(self.store.recorder.record, result)   # logs and returns None on failure
        self._trim()

    def _trim(self) -> None:
        done = [k for k, r in self.runs.items() if r.status != "running"]
        for k in done[:-KEEP_FINISHED]:
            del self.runs[k]

    async def get(self, run_id: str) -> dict | None:
        if run_id in self.runs:
            return self.runs[run_id].view()
        return await asyncio.to_thread(self.store.get, run_id) if self.store else None

    async def recent(self, limit: int = 50) -> list[dict]:
        stored = await asyncio.to_thread(self.store.recent, limit) if self.store else []
        merged = {r["id"]: r for r in stored} | {k: r.summary() for k, r in self.runs.items()}
        return sorted(merged.values(), key=lambda r: datetime.fromisoformat(r["createdAt"]), reverse=True)[:limit]

    async def close(self) -> None:
        if self._tasks:   # a run that just finished may still be writing to Postgres
            await asyncio.wait(self._tasks, timeout=0 if self.store is None else 5)
        for t in list(self._tasks):
            t.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        if self.store:
            self.store.close()
