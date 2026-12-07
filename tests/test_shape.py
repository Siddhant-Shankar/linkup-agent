from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace

from lagent import cli
from lagent.config import TIERS
from lagent.ledger import Ledger
from lagent.pages import PageStore
from lagent.shape import build_result, coerce_value, validate_structured
from lagent.trace import Tracer
from lagent.types import (CitationStatus, Effort, FieldAnswer, FieldType, RunParams, Submission)

KEYS = ["id", "object", "status", "stopReason", "createdAt", "completedAt", "request", "error", "output",
        "usage", "costDollars", "citations", "traceId", "timing", "budget", "validation"]
T0 = datetime(2026, 12, 6, 10, 0, 0, 123000, tzinfo=UTC)
T1 = datetime(2026, 12, 6, 10, 0, 9, 456000, tzinfo=UTC)
SCHEMA = {"type": "object",
          "properties": {"a": {"type": ["string", "null"]}, "b": {"type": ["string", "null"]},
                         "c": {"type": ["string", "null"]}, "n": {"type": ["integer", "null"]}},
          "required": ["a", "b", "c", "n"], "additionalProperties": False}


def make_ctx(schema=SCHEMA, input_data=None):
    tracer = Tracer("r_test", keep=True)
    tracer.emit("llm_call", input_tokens=100, output_tokens=20, cache_read_tokens=5, cache_write_tokens=1)
    tracer.emit("llm_call", input_tokens=50, output_tokens=10, cache_read_tokens=0, cache_write_tokens=2)
    ledger = Ledger(TIERS[Effort.LOW], tracer=tracer)
    ledger.llm_usd = Decimal("0.004")
    ledger.linkup_usd = Decimal("0.010")
    ledger.searches, ledger.fetches, ledger.turns = 2, 1, 3
    params = RunParams(query="q?", effort=Effort.LOW, output_schema=schema, input_data=input_data)
    return SimpleNamespace(params=params, ledger=ledger, tracer=tracer, store=PageStore())


def sourced(f, value, status=CitationStatus.VERIFIED, ft=FieldType.SOURCED, url="https://x.test/p"):
    return FieldAnswer(field=f, value=value, field_type=ft, url=url, quote="q", citation_status=status)


def build(ctx, sub):
    return build_result(sub, ctx, status="completed", ms=1234, created_at=T0, completed_at=T1,
                        stop_reason="submitted")


def test_keys_order_and_times():
    ctx = make_ctx()
    sub = Submission({"a": sourced("a", "v"), "b": FieldAnswer("b", reason="none"),
                      "c": FieldAnswer("c", reason="none"), "n": FieldAnswer("n", reason="none")})
    r = build(ctx, sub)
    assert list(r) == KEYS
    assert r["object"] == "agent_run"
    assert r["createdAt"] == "2026-12-06T10:00:00.123Z"
    assert r["completedAt"].endswith("Z")
    assert r["id"] == r["traceId"] == "r_test"
    assert r["request"] == {"query": "q?", "effort": "low", "outputSchema": SCHEMA}
    assert r["timing"] == {"ms": 1234}


def test_request_input_data():
    r = build(make_ctx(input_data=[{"x": 1}]), Submission.all_null(["a", "b", "c", "n"], "r"))
    assert r["request"]["input"] == {"data": [{"x": 1}]}


def test_structured_grounding_and_citations():
    ctx = make_ctx()
    sub = Submission({"a": sourced("a", "v"),
                      "b": sourced("b", "e", status=CitationStatus.NOT_CHECKED, ft=FieldType.ESTIMATE),
                      "c": sourced("c", "w", status=CitationStatus.QUOTE_NOT_ON_PAGE),
                      "n": FieldAnswer("n", reason="nothing")}, note="odd premise")
    r = build(ctx, sub)
    assert r["output"]["structured"] == {"a": "v", "b": "e", "c": "w", "n": None}
    g = r["output"]["grounding"]
    assert [x["field"] for x in g] == ["a", "b", "c"]
    assert [x["confidence"] for x in g] == ["high", "medium", "low"]
    assert g[0]["citations"] == [{"url": "https://x.test/p"}]
    assert all("title" not in c for x in g for c in x["citations"])
    assert r["citations"]["a"]["field_type"] == "sourced"
    assert r["citations"]["a"]["citation_status"] == "verified"
    assert r["citations"]["a"]["title"] is None
    assert r["citations"]["n"]["reason"] == "nothing"
    assert set(r["citations"]) == {"a", "b", "c", "n"}
    assert "n: not found (nothing)" in r["output"]["text"]
    assert "a: v" in r["output"]["text"]
    assert r["output"]["text"].splitlines()[-1] == "Note: odd premise"


def test_usage_cost_budget():
    ctx = make_ctx()
    r = build(ctx, Submission.all_null(["a", "b", "c", "n"], "r"))
    assert r["usage"] == {"agentComputeUnits": 188, "searches": 2, "emails": 0, "phoneNumbers": 0}
    assert r["costDollars"] == {"total": 0.014, "agentCompute": 0.004, "search": 0.01, "emails": 0.0,
                                "phoneNumbers": 0.0}
    b = r["budget"]
    assert (b["inputTokens"], b["outputTokens"], b["cacheReadTokens"], b["cacheWriteTokens"]) == (150, 30, 5, 3)
    assert (b["fetches"], b["deepSearches"], b["turns"]) == (1, 0, 3)
    assert b["capDollars"] == float(ctx.ledger.cap)
    assert r["validation"] == {"valid": True, "errors": []}


def test_no_events():
    ctx = make_ctx()
    ctx.tracer.events = None
    r = build(ctx, Submission.all_null(["a", "b", "c", "n"], "r"))
    assert r["usage"]["agentComputeUnits"] == 0


def test_no_schema():
    ctx = make_ctx(schema=None)
    r = build(ctx, Submission({"answer": sourced("answer", "Paris")}))
    assert r["output"]["structured"] is None
    assert r["output"]["text"] == "Paris\nSources: https://x.test/p"
    assert r["validation"] == {"valid": True, "errors": []}
    assert r["output"]["grounding"][0]["field"] == "answer"
    r = build(ctx, Submission.all_null(["answer"], "nobody says"))
    assert r["output"]["text"] == "No answer found: nobody says"
    assert r["output"]["grounding"] == []


def test_coerce_value():
    ints = {"type": ["integer", "null"]}
    assert coerce_value(None, ints) is None
    assert coerce_value("4,700", ints) == 4700
    assert coerce_value("4700", ints) == 4700
    assert coerce_value("about 4700", ints) == "about 4700"
    assert coerce_value("$1,234.50", {"type": "number"}) == 1234.5
    assert coerce_value("true", {"type": "boolean"}) is True
    assert coerce_value("False", {"type": ["boolean", "null"]}) is False
    assert coerce_value("maybe", {"type": "boolean"}) == "maybe"
    assert coerce_value("4,700", {"type": "string"}) == "4,700"
    assert coerce_value(5, {"type": ["string", "null"]}) == "5"
    assert coerce_value("x", None) == "x"


def test_integer_field_coerced_and_valid():
    ctx = make_ctx()
    sub = Submission({"a": FieldAnswer("a"), "b": FieldAnswer("b"), "c": FieldAnswer("c"),
                      "n": sourced("n", "4,700")})
    r = build(ctx, sub)
    assert r["output"]["structured"]["n"] == 4700
    assert r["validation"]["valid"] is True


def test_validate_structured():
    assert validate_structured({"a": "x", "b": None, "c": None, "n": 1}, SCHEMA) == []
    errs = validate_structured({"a": "x", "b": None, "c": None, "n": "many"}, SCHEMA)
    assert errs and "many" in errs[0]
    assert validate_structured({"a": 1}, None) == []
    assert validate_structured(None, SCHEMA) == ["no structured output"]


def test_all_sample_tasks_validate():
    tasks = cli.load_tasks("A")
    assert len(tasks) == 30
    for t in tasks:
        params = cli.params_for_task(t, "low")
        ctx = make_ctx(schema=params.output_schema)
        ctx.params = params
        first, *rest = params.fields
        answers = {first: sourced(first, "x")}
        answers.update({f: FieldAnswer(f, reason="none") for f in rest})
        r = build(ctx, Submission(answers))
        assert r["validation"]["valid"], (t["id"], r["validation"])
        assert validate_structured(r["output"]["structured"], params.output_schema) == []


# ---- table results (input.data rows) ----

def b01_request():
    import json
    from pathlib import Path
    line = (Path(__file__).parent.parent / "bench" / "set_b.jsonl").read_text(encoding="utf-8").splitlines()[0]
    return json.loads(line)["request"]


def table_ctx(request=None, effort=Effort.LOW):
    req = request or b01_request()
    ctx = make_ctx(schema=req.get("outputSchema"), input_data=req["input"]["data"])
    ctx.params.effort = effort
    return ctx


def test_table_b01_shape():
    ctx = table_ctx()
    sub = Submission({"rows[0].ceo": sourced("rows[0].ceo", "John Ghingo"),
                      "rows[0].ceo_since": FieldAnswer("rows[0].ceo_since", reason="no date"),
                      "rows[2].ceo": sourced("rows[2].ceo", "John Furner")}, note="partial")
    r = build(ctx, sub)
    rows = r["output"]["structured"]["rows"]
    data = ctx.params.input_data
    assert [x["company"] for x in rows] == [d["company"] for d in data]
    assert list(rows[0]) == ["company", "ceo", "ceo_since"]
    assert rows[0] == {"company": "Hormel Foods", "ceo": "John Ghingo", "ceo_since": None}
    assert rows[1] == {"company": "JPMorgan Chase", "ceo": None, "ceo_since": None}
    assert r["validation"] == {"valid": True, "errors": []}
    assert [g["field"] for g in r["output"]["grounding"]] == ["rows[0].ceo", "rows[2].ceo"]
    assert r["output"]["grounding"][0]["confidence"] == "high"
    assert len(r["citations"]) == 16
    assert r["citations"]["rows[1].ceo"]["reason"] is None
    assert r["citations"]["rows[0].ceo_since"]["reason"] == "no date"
    assert not any(k.endswith(".company") for k in r["citations"])
    assert r["request"]["outputSchema"] == ctx.params.output_schema
    assert r["request"]["input"] == {"data": data}


def test_table_integer_column_coerced():
    req = {"query": "q", "input": {"data": [{"company": "A"}, {"company": "B"}]},
           "outputSchema": {"type": "object", "required": ["rows"], "properties": {"rows": {
               "type": "array", "items": {"type": "object", "properties": {
                   "company": {"type": "string"},
                   "founded_year": {"type": ["integer", "null"]}}}}}}}
    ctx = table_ctx(req)
    r = build(ctx, Submission({"rows[0].founded_year": sourced("rows[0].founded_year", "2019")}))
    assert r["output"]["structured"]["rows"][0]["founded_year"] == 2019
    assert r["output"]["structured"]["rows"][1]["founded_year"] is None
    assert r["validation"]["valid"] is True


def test_table_without_schema_uses_synthesized():
    req = {"query": "q", "input": {"data": [{"name": "A", "city": "X"}, {"name": "B", "city": "Y"}]}}
    ctx = table_ctx(req)
    r = build(ctx, Submission({"rows[1].answer": sourced("rows[1].answer", "yes")}))
    assert r["output"]["structured"] == {"rows": [{"name": "A", "city": "X", "answer": None},
                                                  {"name": "B", "city": "Y", "answer": "yes"}]}
    assert r["validation"] == {"valid": True, "errors": []}
    assert r["request"]["outputSchema"] is None
    assert set(r["citations"]) == {"rows[0].answer", "rows[1].answer"}


def test_table_summary_and_stats():
    ctx = table_ctx()
    sub = Submission({"rows[0].ceo": sourced("rows[0].ceo", "A"),
                      "rows[1].ceo": sourced("rows[1].ceo", "B", status=CitationStatus.QUOTE_NOT_ON_PAGE),
                      "rows[2].ceo_since": sourced("rows[2].ceo_since", "2026-02-01")})
    r = build(ctx, sub)
    assert r["table"] == {"rows": 8, "cells": 16, "filled": 3, "verified": 2, "exaPriceDollars": 0.025,
                          "capDollars": float(ctx.ledger.cap)}
    ctx.table_stats = {"rowsFailed": 1, "filled": 99}
    r = build(ctx, sub)
    assert r["table"]["rowsFailed"] == 1 and r["table"]["filled"] == 99
    assert r["table"]["rows"] == 8
    assert "table" not in build(make_ctx(), Submission.all_null(["a", "b", "c", "n"], "r"))


def test_table_text_lines():
    ctx = table_ctx()
    sub = Submission({"rows[0].ceo": sourced("rows[0].ceo", "John Ghingo"),
                      "rows[0].ceo_since": FieldAnswer("rows[0].ceo_since", reason="no date")}, note="partial")
    lines = build(ctx, sub)["output"]["text"].splitlines()
    assert len(lines) == 9
    assert lines[0] == "Hormel Foods, HRL: ceo=John Ghingo; ceo_since=not found (no date)"
    assert lines[1].startswith("JPMorgan Chase, JPM: ceo=not found (None)")
    assert lines[-1] == "Note: partial"
