"""The demo's HTTP API and static files.

    uv run uvicorn server.app:create_app --factory --port 7860
"""
from __future__ import annotations

import json
import secrets
import sys
import uuid
from contextlib import asynccontextmanager
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from jsonschema.exceptions import SchemaError
from jsonschema.validators import validator_for
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator
from sqlalchemy.exc import SQLAlchemyError

from lagent.types import Effort, RunParams

from .bench_view import bench_view
from .runs import Refused, RunManager
from .settings import Settings

HEARTBEAT_S = 15.0
MAX_ROWS = 20
MAX_SCHEMA_CHARS = 8000


class InputData(BaseModel):
    data: list[dict[str, str | int | float | bool | None]] = Field(min_length=1, max_length=MAX_ROWS)


class RunRequest(BaseModel):
    """Exa Agent's request shape (decision 7)."""

    model_config = ConfigDict(extra="forbid")
    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    effort: Literal["low", "medium", "high"] = "low"
    outputSchema: dict | None = None
    input: InputData | None = None

    @field_validator("outputSchema")
    @classmethod
    def plain_schema(cls, v: dict | None) -> dict | None:
        if v is None:
            return v
        text = json.dumps(v)
        # $ref can make the validator fetch URLs, and a pattern can be slow on purpose.
        if len(text) > MAX_SCHEMA_CHARS or any(k in text for k in ('"$ref"', '"$dynamicRef"', '"pattern')):
            raise ValueError("outputSchema is too long, or uses $ref or pattern")
        if not isinstance(v.get("properties"), dict) or not v["properties"]:
            raise ValueError("outputSchema needs properties")
        try:
            validator_for(v).check_schema(v)
        except SchemaError:
            raise ValueError("outputSchema is not a valid JSON schema") from None
        return v


def _manager(request: Request) -> RunManager:
    return request.app.state.runs


Runs = Annotated[RunManager, Depends(_manager)]   # at module level, where FastAPI can resolve it


def _sse(event: str, data: dict, seq: int | None = None) -> str:
    head = f"id: {seq}\n" if seq is not None else ""
    return f"{head}event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def create_app(settings: Settings | None = None, agent_run=None, store=None) -> FastAPI:
    settings = settings or Settings.from_env()
    if agent_run is None:
        from lagent.agent import run as agent_run
    if store is None and settings.database_url:
        from .store import RunStore
        store = RunStore(settings.database_url, settings.agent_version)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.runs = RunManager(settings, agent_run, store)
        yield
        await app.state.runs.close()

    app = FastAPI(title="Research Agent, built on Linkup", lifespan=lifespan, docs_url=None, redoc_url=None)

    def demo_key(x_demo_key: Annotated[str, Header()] = "") -> None:
        if not settings.demo_key:
            raise Refused(503, "not_configured", "This demo has no DEMO_KEY secret, so runs are off.")
        if not secrets.compare_digest(x_demo_key.encode(), settings.demo_key.encode()):
            raise Refused(401, "bad_key", "That demo key isn't right. Check it in Settings.")

    guarded = [Depends(demo_key)]

    @app.exception_handler(Refused)
    async def refused(_: Request, e: Refused) -> JSONResponse:
        return JSONResponse({"error": {"code": e.code, "message": e.message}}, e.status)

    @app.exception_handler(SQLAlchemyError)
    async def store_down(_: Request, e: SQLAlchemyError) -> JSONResponse:
        print(f"demo: database read failed: {type(e).__name__}", file=sys.stderr)
        return JSONResponse({"error": {"code": "store_unavailable", "message": "Past chats aren't reachable. "
                                       "Try again in a minute."}}, 503)

    @app.post("/agent/runs", status_code=202, dependencies=guarded)
    async def start_run(body: RunRequest, runs: Runs) -> dict:
        run = await runs.start(RunParams(query=body.query, effort=Effort(body.effort), output_schema=body.outputSchema,
                                         input_data=body.input.data if body.input else None))
        return {"id": run.id, "status": "running", "eventsUrl": run.events_url}

    @app.get("/agent/runs/{run_id}", dependencies=guarded)
    async def get_run(run_id: uuid.UUID, runs: Runs) -> dict:
        view = await runs.get(str(run_id))
        if view is None:
            raise Refused(404, "not_found", "This chat isn't stored any more.")
        return view

    @app.get("/agent/runs/{run_id}/events")
    async def run_events(run_id: uuid.UUID, runs: Runs, token: str = "",
                         last_event_id: Annotated[int, Header()] = -1) -> StreamingResponse:
        run = runs.runs.get(str(run_id))
        if run is None or not secrets.compare_digest(token.encode(), run.token.encode()):
            raise HTTPException(404)

        async def stream():
            async for e in run.follow(last_event_id, HEARTBEAT_S):
                yield ": ping\n\n" if e is None else _sse("step", e, e["seq"])
            yield _sse("done", run.view(trace=False))

        return StreamingResponse(stream(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.get("/runs", dependencies=guarded)
    async def list_runs(runs: Runs) -> dict:
        return {"runs": await runs.recent(), "stored": store is not None}

    @app.get("/bench")
    def get_bench() -> dict:
        return bench_view()

    @app.get("/healthz")
    def healthz() -> dict:
        return {"ok": True}

    if settings.static_dir.is_dir():
        app.mount("/", StaticFiles(directory=settings.static_dir, html=True))
    return app
