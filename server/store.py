"""Past chats in Postgres. Writing is lagent's DbRecorder (origin "web"); this module only reads."""
from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import create_engine, func, select

from lagent.db import schema as S
from lagent.db.store import DbRecorder
from lagent.db.url import sqlalchemy_url

from .runs import FAILED
from .views import answer_view, public_event

_TYPES = {"sourced_fact": "sourced", "labeled_estimate": "estimate"}


def _status(db_status: str) -> str:
    return "failed" if db_status == "failed" else "completed"


def _value(text: str | None):
    """The store keeps a list answer as JSON text."""
    if text and text[0] in "[{":
        try:
            return json.loads(text)
        except ValueError:
            pass
    return text


class RunStore:
    def __init__(self, url: str, agent_version: str | None):
        # Neon closes idle connections; pre-ping replaces a dead one instead of losing the run.
        self.engine = create_engine(sqlalchemy_url(url), pool_pre_ping=True, connect_args={"connect_timeout": 15})
        self.recorder = DbRecorder(url, origin="web", agent_version=agent_version)
        self.recorder.engine.dispose()
        self.recorder.engine = self.engine

    def spent_today(self) -> Decimal:
        midnight = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        with self.engine.connect() as c:
            return Decimal(c.scalar(select(func.coalesce(func.sum(S.runs.c.total_cost_usd), 0)).where(
                S.runs.c.origin == "web", S.runs.c.created_at >= midnight)))

    def recent(self, limit: int) -> list[dict]:
        r = S.runs.c
        with self.engine.connect() as c:
            rows = c.execute(select(r.id, r.query, r.effort, r.status, r.created_at, r.total_cost_usd)
                             .where(r.origin == "web").order_by(r.created_at.desc()).limit(limit)).all()
        return [self._summary(x) for x in rows]

    @staticmethod
    def _summary(x) -> dict:
        return {"id": str(x.id), "query": x.query, "effort": x.effort, "status": _status(x.status),
                "createdAt": x.created_at.isoformat(), "costUsd": float(x.total_cost_usd)}

    def get(self, run_id: str) -> dict | None:
        rid = uuid.UUID(run_id)
        with self.engine.connect() as c:
            run = c.execute(select(S.runs).where(S.runs.c.id == rid, S.runs.c.origin == "web")).first()
            if run is None:
                return None
            inputs = c.execute(
                select(S.input_rows.c.id, S.input_rows.c.row_index, S.input_row_values.c.key, S.input_row_values.c.value)
                .outerjoin_from(S.input_rows, S.input_row_values, S.input_row_values.c.row_id == S.input_rows.c.id)
                .where(S.input_rows.c.run_id == rid)
                .order_by(S.input_rows.c.row_index, S.input_row_values.c.id)).all()
            answers = c.execute(select(S.field_answers).where(S.field_answers.c.run_id == rid)
                                .order_by(S.field_answers.c.id)).all()
            steps = c.execute(select(S.trace_steps).where(S.trace_steps.c.run_id == rid)
                              .order_by(S.trace_steps.c.seq)).all()

        index_of = {x.id: x.row_index for x in inputs}
        input_rows: list[dict] = [{} for _ in range(max(index_of.values(), default=-1) + 1)]
        for x in inputs:
            if x.key is not None:
                input_rows[x.row_index][x.key] = x.value
        citations = {}
        for a in answers:
            path = a.field_path if a.row_id is None else a.field_path.replace("[]", f"[{index_of[a.row_id]}]", 1)
            citations[path] = {"value": _value(a.value), "url": a.url, "quote": a.quote, "reason": a.reason,
                               "field_type": _TYPES.get(a.answer_type, "not_found"),
                               "citation_status": a.citation_status}
        trace, spent, cap, stop = [], Decimal(0), None, None
        for s in steps:
            e = {**s.payload, "seq": s.seq, "ts": s.started_at.isoformat(),
                 "kind": "tool_call" if s.kind in ("search", "fetch") else s.kind}
            spent += s.cost_usd or 0
            cap, stop = cap or e.get("cap_usd"), e.get("stop_reason") or stop
            trace.append({**public_event(e), "spent_usd": float(spent)})
        status = _status(run.status)
        return {**self._summary(run), "ms": run.wall_ms, "capUsd": float(cap) if cap else None, "stopReason": stop,
                "answer": answer_view(citations, input_rows), "error": FAILED if status == "failed" else None,
                "eventsUrl": None, "trace": trace}

    def close(self) -> None:
        self.engine.dispose()
