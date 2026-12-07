"""The run store writer: pure row mapping (always), Postgres round trip (TEST_DATABASE_URL), CLI hook."""
from __future__ import annotations

import copy
import json
import os
import uuid
from decimal import Decimal
from pathlib import Path

import pytest

from lagent import cli
from lagent.db import schema as S
from lagent.db.store import _answer_type, _status, rows_for_run
from lagent.recorder import read_trace

ROOT = Path(__file__).resolve().parents[1]
RESULT = ROOT / "results" / "m5_table_low_v3.json"
TRACE = ROOT / "traces" / "r_20261206T103422Z_fb1b88.jsonl"
URL = os.environ.get("TEST_DATABASE_URL")


def load(with_pages: bool = True):
    result = json.loads(RESULT.read_text(encoding="utf-8"))
    events = read_trace(TRACE)
    if with_pages:
        for e in events:
            if e.get("page_id"):
                e["page_text"] = (ROOT / "traces" / "pages" / f"{e['page_id']}.md").read_text(encoding="utf-8")
    return result, events


def test_table_run_rows():
    result, events = load()
    rows = rows_for_run(result, events, origin="cli", agent_version="v-test")
    run = rows["runs"][0]
    assert run["id"] == uuid.uuid5(uuid.NAMESPACE_URL, "lagent-run:" + result["id"])
    assert run["model"] == "claude-haiku-5-5" and run["status"] == "budget_exceeded"
    assert run["total_cost_usd"] == Decimal("0.044129655")
    b = result["budget"]
    assert run["input_tokens"] == b["inputTokens"] + b["cacheReadTokens"] + b["cacheWriteTokens"]
    assert run["output_tokens"] == b["outputTokens"] and run["wall_ms"] == 21937
    assert run["created_at"].tzinfo is not None and run["finished_at"].tzinfo is not None

    fields = {f["field_path"]: f for f in rows["output_schema_fields"]}
    assert set(fields) == {"rows[].company", "rows[].ceo", "rows[].hq_city", "rows[].founded_year"}
    assert fields["rows[].founded_year"]["field_type"] == "integer"
    assert fields["rows[].ceo"]["field_type"] == "string" and fields["rows[].ceo"]["required"]

    assert len(rows["input_rows"]) == 20
    assert {"row_index": 0, "key": "company", "value": "Mistral AI"} in rows["input_row_values"]

    answers = rows["field_answers"]
    assert len(answers) == 60
    ceo2 = next(a for a in answers if a["field_path"] == "rows[].ceo" and a["row_index"] == 2)
    assert ceo2["value"] == result["citations"]["rows[2].ceo"]["value"]
    assert {a["row_index"] for a in answers} == set(range(20))
    assert all(a["answer_type"] in S.ANSWER_TYPE and a["citation_status"] in S.CITATION_STATUS
               for a in answers)

    steps = rows["trace_steps"]
    assert len(steps) == len(events) and [s["seq"] for s in steps] == sorted(s["seq"] for s in steps)
    assert all(s["kind"] in S.STEP_KIND for s in steps)
    assert {s["kind"] for s in steps} >= {"search", "llm_call", "verify", "run_start", "run_end"}
    assert sum((s["cost_usd"] or 0) for s in steps) == run["total_cost_usd"].quantize(Decimal("1e-9")) \
        or abs(sum((s["cost_usd"] or 0) for s in steps) - run["total_cost_usd"]) < Decimal("0.000001")
    llm = [s for s in steps if s["kind"] == "llm_call"]
    assert sum(s["input_tokens"] for s in llm) == run["input_tokens"]
    assert sum(s["output_tokens"] for s in llm) == run["output_tokens"]
    assert all("page_text" not in s["payload"] and "run_id" not in s["payload"] for s in steps)
    assert "row_index" in steps[0]["payload"]


def test_pages_linked_to_steps_and_answers():
    result, events = load()
    rows = rows_for_run(result, events, origin="cli")
    fetched = [e for e in events if e.get("page_text")]
    if fetched:
        assert rows["pages"] and rows["step_pages"]
    keys = {(p["url"], p["content_hash"]) for p in rows["pages"]}
    assert all(sp["page"] in keys for sp in rows["step_pages"])
    assert all(a["page"] in keys for a in rows["field_answers"] if a["page"])
    # without page text there are no pages
    rows = rows_for_run(*load(with_pages=False), origin="cli")
    assert rows["pages"] == [] and rows["step_pages"] == []


def test_synthetic_pages_and_answer_page_link():
    result = single_result()
    result["citations"]["answer"]["url"] = "https://www.Example.com/a/"
    events = [
        {"run_id": "r_x", "seq": 0, "kind": "run_start", "ts": "2026-12-06T10:00:00.000Z", "row_index": None,
         "model": "claude-haiku-5-5"},
        {"run_id": "r_x", "seq": 1, "kind": "tool_call", "ts": "2026-12-06T10:00:01.000Z", "row_index": None,
         "tool": "fetch", "args": {"url": "https://example.com/a"}, "cost_usd": "0.001", "ms": 10,
         "page_id": "p1", "page_text": "hello\x00 world"},
    ]
    rows = rows_for_run(result, events, origin="cli")
    assert [s["kind"] for s in rows["trace_steps"]] == ["run_start", "fetch"]
    assert len(rows["pages"]) == 1 and "\x00" not in rows["pages"][0]["text"]
    assert rows["field_answers"][0]["page"] == (rows["pages"][0]["url"], rows["pages"][0]["content_hash"])


def single_result(**over):
    r = {
        "id": "r_x", "status": "completed", "stopReason": "answered",
        "createdAt": "2026-12-06T10:00:00.000Z", "completedAt": "2026-12-06T10:00:05.000Z",
        "request": {"query": "Who is CEO?", "effort": "low", "outputSchema": None},
        "citations": {"answer": {"value": 42, "url": "https://example.com/a", "quote": "q",
                                 "field_type": "sourced", "citation_status": "verified", "reason": None}},
        "costDollars": {"total": 0.01}, "timing": {"ms": 5000},
        "budget": {"inputTokens": 10, "outputTokens": 3, "cacheReadTokens": 2, "cacheWriteTokens": 1},
    }
    r.update(over)
    return r


def test_single_question_no_schema():
    rows = rows_for_run(single_result(), [], origin="cli")
    assert rows["output_schema_fields"] == [
        {"field_path": "answer", "field_type": "string", "required": True, "description": None}]
    assert rows["input_rows"] == [] and rows["input_row_values"] == []
    assert rows["field_answers"][0]["row_index"] is None and rows["field_answers"][0]["value"] == "42"
    assert rows["runs"][0]["input_tokens"] == 13 and rows["runs"][0]["model"] == "unknown"


def test_single_question_schema_types():
    schema = {"type": "object", "required": ["a", "d"], "properties": {
        "a": {"type": ["null", "number"], "description": "amount"},
        "d": {"type": "string", "format": "date"}, "o": {"type": "object"}, "b": {"type": "boolean"}}}
    req = {"query": "q", "effort": "medium", "outputSchema": schema}
    rows = rows_for_run(single_result(request=req), [], origin="cli")
    got = {f["field_path"]: (f["field_type"], f["required"], f["description"])
           for f in rows["output_schema_fields"]}
    assert got == {"a": ("number", True, "amount"), "d": ("date", True, None),
                   "o": ("string", False, None), "b": ("boolean", False, None)}


def test_status_mapping():
    assert _status({"status": "failed", "stopReason": "budget_reached"}) == "failed"
    assert _status({"status": "completed", "stopReason": "budget_reached"}) == "budget_exceeded"
    assert _status({"status": "completed", "stopReason": "time_limit_reached"}) == "timed_out"
    assert _status({"status": "completed", "stopReason": "answered"}) == "succeeded"
    assert _status({"status": "completed"}) == "succeeded"


def test_answer_type_mapping():
    assert _answer_type("sourced", None) == "sourced_fact"
    assert _answer_type("estimate", "basis") == "labeled_estimate"
    assert _answer_type("not_found", "unverified: quote not on page") == "unsupported"
    assert _answer_type("not_found", "no page states it") == "not_found"
    assert _answer_type("not_found", None) == "not_found"


# ---------------------------------------------------------------- Postgres

pg = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL not set")


@pytest.fixture(scope="module")
def engine():
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, text

    from lagent.db.url import sqlalchemy_url
    eng = create_engine(sqlalchemy_url(URL))
    with eng.begin() as c:
        c.execute(text("DROP SCHEMA public CASCADE"))
        c.execute(text("CREATE SCHEMA public"))
    os.environ["DATABASE_URL"] = URL
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    command.upgrade(cfg, "head")
    yield eng
    eng.dispose()


def counts(engine) -> dict[str, int]:
    from sqlalchemy import func, select
    with engine.connect() as c:
        return {t.name: c.execute(select(func.count()).select_from(t)).scalar_one()
                for t in (S.models, S.runs, S.output_schema_fields, S.input_rows, S.input_row_values,
                          S.trace_steps, S.pages, S.step_pages, S.field_answers)}


@pg
def test_write_run_round_trip(engine):
    from sqlalchemy import func, select, text

    from lagent.db.store import write_run
    result, events = load()
    rows = rows_for_run(result, events, origin="cli", agent_version="v-test")
    run_id = write_run(engine, rows)
    n = counts(engine)
    assert n["runs"] == 1 and n["input_rows"] == 20 and n["input_row_values"] == 20
    assert n["output_schema_fields"] == 4 and n["field_answers"] == 60
    assert n["trace_steps"] == len(events) and n["models"] == 1
    assert n["pages"] == len(rows["pages"]) and n["step_pages"] == len(rows["step_pages"])

    with engine.connect() as c:
        row = c.execute(text(
            "SELECT v.value, a.value, a.answer_type::text, a.url FROM field_answers a "
            "JOIN input_rows r ON r.id = a.row_id AND r.run_id = a.run_id "
            "JOIN input_row_values v ON v.row_id = r.id AND v.key = 'company' "
            "WHERE a.run_id = :r AND a.field_path = 'rows[].founded_year' AND r.row_index = 0"),
            {"r": run_id}).one()
        assert row[0] == "Mistral AI" and row[1] == result["citations"]["rows[0].founded_year"]["value"]
        cost = c.execute(select(func.sum(S.trace_steps.c.cost_usd)).where(
            S.trace_steps.c.run_id == run_id)).scalar_one()
        total = c.execute(select(S.runs.c.total_cost_usd).where(S.runs.c.id == run_id)).scalar_one()
        # numeric(10,6) rounds each step and the total separately: allow a few micro-dollars
        assert abs(cost - total) <= Decimal("0.000005")
        status = c.execute(select(S.runs.c.status)).scalar_one()
        assert status == "budget_exceeded"

    assert write_run(engine, rows) == run_id          # idempotent re-record
    assert counts(engine) == n


@pg
def test_pages_shared_across_runs(engine):
    from lagent.db.store import write_run
    first = single_result(id="r_share_1")
    second = single_result(id="r_share_2")
    ev = lambda rid: [  # noqa: E731
        {"run_id": rid, "seq": 0, "kind": "run_start", "ts": "2026-12-06T10:00:00.000Z", "row_index": None,
         "model": "claude-haiku-5-5"},
        {"run_id": rid, "seq": 1, "kind": "tool_call", "ts": "2026-12-06T10:00:01.000Z", "row_index": None,
         "tool": "fetch", "args": {"url": "https://example.com/shared"}, "cost_usd": "0.001", "ms": 10,
         "page_id": "p", "page_text": "shared page text"}]
    before = counts(engine)
    write_run(engine, rows_for_run(first, ev("r_share_1"), origin="cli"))
    write_run(engine, rows_for_run(second, ev("r_share_2"), origin="cli"))
    after = counts(engine)
    assert after["runs"] == before["runs"] + 2
    assert after["pages"] == before["pages"] + 1
    assert after["step_pages"] == before["step_pages"] + 2
    assert after["field_answers"] == before["field_answers"] + 2


@pg
def test_db_recorder_records_and_swallows_errors(engine, capsys):
    from lagent.db.store import DbRecorder
    result, events = load()
    result = copy.deepcopy(result)
    result["id"] = "r_recorder_1"
    with DbRecorder(URL, origin="cli") as rec:
        for e in events:
            rec({**e, "run_id": "r_recorder_1"})
        assert rec.record(result) == uuid.uuid5(uuid.NAMESPACE_URL, "lagent-run:r_recorder_1")
        bad = single_result(id="r_recorder_2", request={"query": "q", "effort": "bogus"})
        assert rec.record(bad) is None
    assert "db: run r_recorder_2 not recorded" in capsys.readouterr().err


# ---------------------------------------------------------------- CLI hook

def test_run_one_records_with_db(monkeypatch, tmp_path, capsys):
    import lagent.agent
    result = single_result()
    seen = []

    async def fake_run(params, on_event=None, **kw):
        on_event({"run_id": "r_x", "seq": 0, "kind": "run_start", "ts": "2026-12-06T10:00:00.000Z",
                  "row_index": None})
        return result

    class Stub:
        def __call__(self, event):
            seen.append(event)

        def record(self, res):
            self.recorded = res
            return uuid.UUID(int=7)

    monkeypatch.setattr(lagent.agent, "run", fake_run)
    stub = Stub()
    import asyncio
    from lagent.types import RunParams
    out = asyncio.run(cli.run_one(RunParams("q"), tmp_path, db=stub))
    assert out is result and stub.recorded is result and len(seen) == 1
    assert f"db: recorded run {uuid.UUID(int=7)}" in capsys.readouterr().out


def test_db_recorder_helper_off_without_url(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert cli._db_recorder() is None
