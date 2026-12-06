"""Writes one finished run (its result dict and trace events) into the Postgres tables.

`rows_for_run` is pure: it maps a result and its events to rows per table, with natural keys (row
index, step seq, page key) where the database would give ids. `write_run` resolves those keys in one
transaction. `DbRecorder` is the event sink + recorder the CLI uses when DATABASE_URL is set.
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import uuid
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from sqlalchemy import create_engine, delete, select, tuple_
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import SQLAlchemyError

from ..pages import norm_url
from ..types import RunParams, table_spec
from . import schema as S
from .url import sqlalchemy_url

ROOT = Path(__file__).resolve().parents[3]

_STEP_KINDS = set(S.STEP_KIND)
_CELL = re.compile(r"^(?P<arr>[^\[\]]+)\[(?P<i>\d+)\]\.(?P<col>.+)$")
_UNKNOWN_MODEL = "unknown"


# ---------------------------------------------------------------- helpers

def _dec(v) -> Decimal | None:
    return None if v is None else Decimal(str(v))


def _ts(v: str) -> datetime:
    return datetime.fromisoformat(v)


def _clean(s: str) -> str:
    return s.replace("\x00", "")


def _safe(v):
    """JSON-safe for jsonb: Decimal to str, no NUL characters."""
    if isinstance(v, Decimal):
        return str(v)
    if isinstance(v, str):
        return _clean(v)
    if isinstance(v, dict):
        return {str(k): _safe(x) for k, x in v.items()}
    if isinstance(v, (list, tuple, set, frozenset)):
        return [_safe(x) for x in v]
    return v


def _text_of(v) -> str | None:
    if v is None:
        return None
    if isinstance(v, (dict, list)):
        return json.dumps(v, ensure_ascii=False)
    return str(v)


def _field_type(prop: dict | None) -> str:
    prop = prop or {}
    t = prop.get("type")
    types = [t] if isinstance(t, str) else list(t or [])
    for one in types:
        if one == "null":
            continue
        if one == "string":
            return "date" if prop.get("format") in ("date", "date-time") else "string"
        if one in ("number", "integer", "boolean"):
            return one
        return "string"
    return "string"


def _schema_rows(props: dict, required: list) -> list[tuple[str, dict, bool]]:
    return [(name, p if isinstance(p, dict) else {}, name in required) for name, p in props.items()]


def _status(result: dict) -> str:
    if result.get("status") == "failed":
        return "failed"
    return {"budget_reached": "budget_exceeded",
            "time_limit_reached": "timed_out"}.get(result.get("stopReason"), "succeeded")


def _answer_type(field_type: str | None, reason: str | None) -> str:
    if field_type == "sourced":
        return "sourced_fact"
    if field_type == "estimate":
        return "labeled_estimate"
    if (reason or "").startswith("unverified"):
        return "unsupported"
    return "not_found"


def _page_url(event: dict) -> str | None:
    url = (event.get("args") or {}).get("url")
    if url:
        return url
    urls = event.get("urls") or []
    return urls[0] if urls else None


# ---------------------------------------------------------------- pure mapping

def rows_for_run(result: dict, events: list[dict], *, origin: str, agent: str = "linkup",
                 agent_version: str | None = None) -> dict[str, list[dict]]:
    events = sorted(events, key=lambda e: e["seq"])
    request = result["request"]
    run_id = uuid.uuid5(uuid.NAMESPACE_URL, "lagent-run:" + result["id"])
    start = next((e for e in events if e["kind"] == "run_start"), {})
    budget = result.get("budget") or {}

    run = {
        "id": run_id, "query": request["query"], "effort": request["effort"], "agent": agent,
        "origin": origin, "model": start.get("model") or _UNKNOWN_MODEL, "agent_version": agent_version,
        "status": _status(result),
        "total_cost_usd": Decimal(str(result["costDollars"]["total"])),
        "input_tokens": int(budget.get("inputTokens") or 0) + int(budget.get("cacheReadTokens") or 0)
        + int(budget.get("cacheWriteTokens") or 0),
        "output_tokens": int(budget.get("outputTokens") or 0),
        "wall_ms": (result.get("timing") or {}).get("ms"),
        "created_at": _ts(result["createdAt"]),
        "finished_at": _ts(result["completedAt"]) if result.get("completedAt") else None,
    }

    # output schema fields
    params = RunParams.from_request(request)
    spec = table_spec(params)
    schema = request.get("outputSchema")
    fields: list[dict] = []

    def add(path: str, prop: dict, required: bool) -> None:
        fields.append({"field_path": path, "field_type": _field_type(prop), "required": required,
                       "description": prop.get("description")})

    if spec is not None:
        item = spec.item_schema
        for name, prop, req in _schema_rows(item.get("properties") or {}, item.get("required") or []):
            add(f"{spec.array_field}[].{name}", prop, req)
    elif schema and (schema.get("properties") or {}):
        for name, prop, req in _schema_rows(schema["properties"], schema.get("required") or []):
            add(name, prop, req)
    else:
        add("answer", {"type": "string"}, True)

    # input rows
    input_rows, input_values = [], []
    for i, row in enumerate(params.input_data or []):
        input_rows.append({"row_index": i})
        for key, v in row.items():
            input_values.append({"row_index": i, "key": key, "value": _text_of(v)})

    # steps and pages
    steps, pages, step_pages = [], {}, []
    for e in events:
        kind = e["tool"] if e["kind"] == "tool_call" else e["kind"]
        step = {"seq": e["seq"], "kind": kind, "model": None, "started_at": _ts(e["ts"]),
                "duration_ms": e.get("ms"), "cost_usd": _dec(e.get("cost_usd")),
                "input_tokens": None, "output_tokens": None,
                "payload": _safe({k: v for k, v in e.items()
                                  if k not in ("run_id", "seq", "kind", "ts", "page_text")})}
        if kind == "llm_call":
            step["model"] = e.get("model")
            step["input_tokens"] = (int(e.get("input_tokens") or 0) + int(e.get("cache_read_tokens") or 0)
                                    + int(e.get("cache_write_tokens") or 0))
            step["output_tokens"] = int(e.get("output_tokens") or 0)
        steps.append(step)
        text, url = e.get("page_text"), _page_url(e)
        if e["kind"] == "tool_call" and e.get("tool") == "fetch" and text is not None and url:
            key = (url, hashlib.sha256(text.encode("utf-8")).hexdigest())
            pages.setdefault(key, {"url": url, "content_hash": key[1], "fetched_at": _ts(e["ts"]),
                                   "text": _clean(text)})
            step_pages.append({"seq": e["seq"], "page": key})

    by_norm = {norm_url(k[0]): k for k in pages}

    # answers
    answers = []
    for path, c in (result.get("citations") or {}).items():
        m = _CELL.match(path)
        field_path, row_index = (f"{m['arr']}[].{m['col']}", int(m["i"])) if m else (path, None)
        url = c.get("url")
        answers.append({
            "field_path": field_path, "row_index": row_index, "value": _text_of(c.get("value")),
            "answer_type": _answer_type(c.get("field_type"), c.get("reason")),
            "citation_status": c.get("citation_status") or "not_checked",
            "page": by_norm.get(norm_url(url)) if url else None,
            "quote": c.get("quote"), "url": url, "reason": c.get("reason"),
        })

    return {"runs": [run], "output_schema_fields": fields, "input_rows": input_rows,
            "input_row_values": input_values, "trace_steps": steps, "pages": list(pages.values()),
            "step_pages": step_pages, "field_answers": answers}


# ---------------------------------------------------------------- writing

def write_run(engine, rows: dict[str, list[dict]]) -> uuid.UUID:
    run = dict(rows["runs"][0])
    run_id = run["id"]
    with engine.begin() as conn:
        names = {run["model"], *(s["model"] for s in rows["trace_steps"] if s["model"])}
        conn.execute(pg_insert(S.models).values([{"name": n} for n in names]).on_conflict_do_nothing(
            index_elements=["name"]))
        model_ids = {name: mid for mid, name in conn.execute(
            select(S.models.c.id, S.models.c.name).where(S.models.c.name.in_(names))).all()}

        conn.execute(delete(S.runs).where(S.runs.c.id == run_id))
        model = run.pop("model")
        conn.execute(S.runs.insert().values(**run, model_id=model_ids[model]))

        if rows["output_schema_fields"]:
            conn.execute(S.output_schema_fields.insert(),
                         [{**f, "run_id": run_id} for f in rows["output_schema_fields"]])

        row_ids: dict[int, int] = {}
        if rows["input_rows"]:
            got = conn.execute(S.input_rows.insert().returning(S.input_rows.c.id, S.input_rows.c.row_index),
                               [{"run_id": run_id, "row_index": r["row_index"]} for r in rows["input_rows"]])
            row_ids = {ri: rid for rid, ri in got.all()}
        if rows["input_row_values"]:
            conn.execute(S.input_row_values.insert(),
                         [{"row_id": row_ids[v["row_index"]], "key": v["key"], "value": v["value"]}
                          for v in rows["input_row_values"]])

        step_ids: dict[int, int] = {}
        if rows["trace_steps"]:
            got = conn.execute(
                S.trace_steps.insert().returning(S.trace_steps.c.id, S.trace_steps.c.seq),
                [{"run_id": run_id, "seq": s["seq"], "kind": s["kind"],
                  "model_id": model_ids[s["model"]] if s["model"] else None,
                  "started_at": s["started_at"], "duration_ms": s["duration_ms"],
                  "cost_usd": s["cost_usd"], "input_tokens": s["input_tokens"],
                  "output_tokens": s["output_tokens"], "payload": s["payload"]}
                 for s in rows["trace_steps"]])
            step_ids = {seq: sid for sid, seq in got.all()}

        page_ids: dict[tuple, int] = {}
        if rows["pages"]:
            conn.execute(pg_insert(S.pages).values(rows["pages"]).on_conflict_do_nothing(
                index_elements=["url", "content_hash"]))
            keys = [(p["url"], p["content_hash"]) for p in rows["pages"]]
            found = conn.execute(select(S.pages.c.id, S.pages.c.url, S.pages.c.content_hash).where(
                tuple_(S.pages.c.url, S.pages.c.content_hash).in_(keys))).all()
            page_ids = {(u, h): pid for pid, u, h in found}
        if rows["step_pages"]:
            links = {(step_ids[sp["seq"]], page_ids[sp["page"]]) for sp in rows["step_pages"]}
            conn.execute(S.step_pages.insert(), [{"step_id": a, "page_id": b} for a, b in links])

        if rows["field_answers"]:
            conn.execute(S.field_answers.insert(), [
                {"run_id": run_id,
                 "row_id": row_ids.get(a["row_index"]) if a["row_index"] is not None else None,
                 "field_path": a["field_path"], "value": a["value"], "answer_type": a["answer_type"],
                 "citation_status": a["citation_status"],
                 "page_id": page_ids.get(a["page"]) if a["page"] else None,
                 "quote": a["quote"], "url": a["url"], "reason": a["reason"]}
                for a in rows["field_answers"]])
    return run_id


# ---------------------------------------------------------------- recorder

def agent_version() -> str | None:
    try:
        out = subprocess.run(["git", "describe", "--tags", "--always", "--dirty"], cwd=ROOT,
                             capture_output=True, text=True, timeout=10, check=True).stdout.strip()
        return out or None
    except Exception:
        return None


class DbRecorder:
    """Buffers events per run; `record(result)` writes the finished run. Use beside JsonlRecorder."""

    def __init__(self, url: str, *, origin: str = "cli", agent_version: str | None = None):
        self.engine = create_engine(sqlalchemy_url(url))
        self.origin = origin
        self.agent_version = agent_version
        self._events: dict[str, list[dict]] = {}

    def __call__(self, event: dict) -> None:
        self._events.setdefault(event["run_id"], []).append(event)

    def record(self, result: dict) -> uuid.UUID | None:
        events = self._events.pop(result["id"], [])
        try:
            rows = rows_for_run(result, events, origin=self.origin, agent_version=self.agent_version)
            return write_run(self.engine, rows)
        except (SQLAlchemyError, LookupError, ValueError, KeyError) as exc:
            msg = " ".join(str(exc).split())[:200]
            print(f"db: run {result.get('id')} not recorded: {type(exc).__name__}: {msg}", file=sys.stderr)
            return None

    def close(self) -> None:
        self.engine.dispose()

    def __enter__(self) -> DbRecorder:
        return self

    def __exit__(self, *exc) -> None:
        self.close()
