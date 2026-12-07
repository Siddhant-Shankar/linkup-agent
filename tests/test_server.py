"""The demo server's HTTP API: no network, no spend. Runs are replayed or faked; Postgres tests need TEST_DATABASE_URL."""
from __future__ import annotations

import asyncio
import csv
import json
import os
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import httpx
import pytest

from server.app import create_app
from server.runs import DailyBudget, Refused
from server.settings import Settings
from tests import replay_agent

ROOT = Path(__file__).resolve().parents[1]
URL = os.environ.get("TEST_DATABASE_URL")
KEY = {"X-Demo-Key": "k"}
FIELDS_Q = {"query": "Who is the CEO of Mistral AI?"}
TABLE_Q = {"query": "Fill in the table", "input": {"data": [{"company": "Mistral AI"}, {"company": "Cohere"}]}}


def cfg(tmp_path, **kw) -> Settings:
    return Settings(demo_key="k", trace_dir=tmp_path, static_dir=tmp_path / "none", **kw)


@asynccontextmanager
async def serve(settings, agent, store=None):
    app = create_app(settings, agent, store)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
            yield app, c


def fake(gate=None, extra=(), cost=0.001, boom=None, before=False, hang=False):
    """A stand-in agent: run_start, optional extra events, then wait for the gate and return a minimal result."""
    calls: list = []

    async def run(params, on_event=None, *, cap=None):
        calls.append(cap)
        if before:
            raise boom
        rid = "r_" + uuid.uuid4().hex[:8]
        for i, e in enumerate([{"kind": "run_start"}, *extra]):
            on_event({"run_id": rid, "seq": i, "ts": datetime.now(UTC).isoformat(), **e})
        if boom:
            raise boom
        if hang:
            await asyncio.Event().wait()
        if gate:
            await gate.wait()
        return {"status": "completed", "stopReason": "done", "costDollars": {"total": cost}, "citations": {},
                "output": {"text": ""}, "timing": {"ms": 5}}

    return run, calls


def post(c, body=None, key="k"):
    return c.post("/agent/runs", json=body or FIELDS_Q, headers={"X-Demo-Key": key})


async def finish(app, run_id: str) -> None:
    async for _ in app.state.runs.runs[run_id].follow(-1, 5):
        pass


def sse(text: str) -> list[tuple[str | None, str, dict]]:
    out = []
    for block in text.split("\n\n"):
        lines = [x for x in block.splitlines() if x and not x.startswith(":")]
        if lines:
            f = {k: v for k, _, v in (x.partition(": ") for x in lines)}
            out.append((f.get("id"), f["event"], json.loads(f["data"])))
    return out


async def run_to_end(c, body=None) -> tuple[dict, str]:
    """Start a run, read its stream to the end, return (the run's GET view, the stream text)."""
    started = (await post(c, body)).json()
    stream = (await c.get(started["eventsUrl"])).text
    return (await c.get(f"/agent/runs/{started['id']}", headers=KEY)).json(), stream


async def test_post_then_get_completed(tmp_path):
    async with serve(cfg(tmp_path), replay_agent.replayer()) as (_, c):
        r = await post(c)
        assert r.status_code == 202
        body = r.json()
        assert body["id"] and body["eventsUrl"].startswith(f"/agent/runs/{body['id']}/events?token=")
        await c.get(body["eventsUrl"])
        got = (await c.get(f"/agent/runs/{body['id']}", headers=KEY)).json()
        assert got["status"] == "completed" and got["costUsd"] > 0 and got["trace"]
        assert got["answer"]["kind"] == "fields"
        assert any(f["url"] and f["quote"] for f in got["answer"]["fields"])


async def test_stream_order_done_and_resume(tmp_path):
    async with serve(cfg(tmp_path), replay_agent.replayer()) as (_, c):
        started = (await post(c)).json()
        full = sse((await c.get(started["eventsUrl"])).text)
        steps = [d["seq"] for _, e, d in full if e == "step"]
        assert steps == sorted(steps) and len(steps) > 3
        assert [e for _, e, _ in full].count("done") == 1 and full[-1][1] == "done"
        assert full[-1][2]["status"] == "completed" and full[-1][2]["answer"]["kind"] == "fields"
        n = steps[2]
        part = sse((await c.get(started["eventsUrl"], headers={"Last-Event-ID": str(n)})).text)
        assert [d["seq"] for _, e, d in part if e == "step"] == [s for s in steps if s > n]
        assert part[-1][1] == "done"


async def test_trace_events_are_public_only(tmp_path):
    extra = [{"kind": "tool_call", "tool": "linkup_search", "args": {"query": "q", "secret": "SECRET-ARGS"},
              "error": "SECRET-ERR", "page_text": "SECRET-PAGE", "cost_usd": 0.001},
             {"kind": "llm_call", "purpose": "plan", "messages": "SECRET-MSG"}]
    agent, _ = fake(extra=extra)
    async with serve(cfg(tmp_path), agent) as (_, c):
        view, stream = await run_to_end(c)
        for text in (stream, json.dumps(view)):
            assert "SECRET" not in text
        events = [d for _, e, d in sse(stream) if e == "step"] + view["trace"]
        assert len(events) == 6 and not any({"page_text", "args", "error", "messages"} & set(x) for x in events)
        assert next(x for x in view["trace"] if x["kind"] == "tool_call")["failed"] is True
    async with serve(cfg(tmp_path), replay_agent.replayer()) as (_, c):
        view, _ = await run_to_end(c)
        assert not any({"page_text", "args", "error"} & set(x) for x in view["trace"])


async def test_keys(tmp_path):
    agent, _ = fake()
    async with serve(cfg(tmp_path), agent) as (_, c):
        assert (await post(c, key="wrong")).status_code == 401
        assert (await c.post("/agent/runs", json=FIELDS_Q)).status_code == 401
        rid = str(uuid.uuid4())
        for headers in ({}, {"X-Demo-Key": "wrong"}):
            assert (await c.get(f"/agent/runs/{rid}", headers=headers)).status_code == 401
            assert (await c.get("/runs", headers=headers)).status_code == 401
        started = (await post(c)).json()
        bad = started["eventsUrl"].split("token=")[0] + "token=wrong"
        assert (await c.get(bad)).status_code == 404
        assert (await c.get(started["eventsUrl"])).status_code == 200
        assert (await c.get("/bench")).status_code == 200


async def test_not_configured(tmp_path):
    agent, calls = fake()
    async with serve(Settings(demo_key="", trace_dir=tmp_path, static_dir=tmp_path / "none"), agent) as (_, c):
        assert (await post(c, key="")).status_code == 503
        assert (await post(c)).status_code == 503
    async with serve(cfg(tmp_path, missing=("LINKUP_API_KEY",)), agent) as (_, c):
        r = await post(c)
        assert r.status_code == 503 and r.json()["error"]["code"] == "not_configured"
        assert "LINKUP_API_KEY" in r.json()["error"]["message"]
    assert calls == []


async def test_third_concurrent_run_is_busy(tmp_path):
    gate = asyncio.Event()
    agent, _ = fake(gate=gate)
    async with serve(cfg(tmp_path), agent) as (app, c):
        ids = [(await post(c)).json()["id"] for _ in range(2)]
        r = await post(c)
        assert r.status_code == 429 and r.json()["error"]["code"] == "busy"
        gate.set()
        for i in ids:
            await finish(app, i)
        assert (await post(c)).status_code == 202


async def test_cap_passed_to_agent(tmp_path):
    agent, calls = fake()
    async with serve(cfg(tmp_path), agent) as (app, c):
        for body in (FIELDS_Q, {**FIELDS_Q, "effort": "high"}, {**TABLE_Q, "effort": "high"}, TABLE_Q):
            await finish(app, (await post(c, body)).json()["id"])
    assert calls == [Decimal("0.025"), Decimal("0.50"), Decimal("0.50"), Decimal("0.05")]


async def test_daily_limit_counts_reservations(tmp_path):
    gate = asyncio.Event()
    agent, _ = fake(gate=gate)
    async with serve(cfg(tmp_path, daily_usd=Decimal("0.04")), agent) as (app, c):
        first = (await post(c)).json()["id"]
        r = await post(c)
        assert r.status_code == 503 and r.json()["error"]["code"] == "daily_limit"
        gate.set()
        await finish(app, first)
        assert app.state.runs.budget.spent == Decimal("0.001") and app.state.runs.budget.reserved == 0
        assert (await post(c)).status_code == 202
        app.state.runs.budget.spent = Decimal("0.04")
        r = await post(c)
        assert r.status_code == 503 and r.json()["error"]["code"] == "daily_limit"


def test_daily_budget_resets_on_a_new_day():
    day = [date(2026, 1, 1)]
    b = DailyBudget(Decimal("1"), lambda: day[0])
    b.reserve(Decimal("0.5"))
    b.settle(Decimal("0.5"), Decimal("0.9"))
    with pytest.raises(Refused):
        b.reserve(Decimal("0.5"))
    day[0] = date(2026, 1, 2)
    b.reserve(Decimal("0.5"))
    assert b.spent == 0 and b.reserved == Decimal("0.5")


async def test_agent_raising_after_start_fails_cleanly(tmp_path):
    agent, _ = fake(boom=RuntimeError("SECRET-BOOM key=sk-123"))
    async with serve(cfg(tmp_path), agent) as (app, c):
        started = (await post(c)).json()
        stream = (await c.get(started["eventsUrl"])).text
        got = await c.get(f"/agent/runs/{started['id']}", headers=KEY)
        assert got.json()["status"] == "failed" and got.json()["error"].startswith("The run stopped")
        assert "SECRET-BOOM" not in got.text and "SECRET-BOOM" not in stream and "sk-123" not in stream
        assert app.state.runs.active == 0 and app.state.runs.budget.reserved == 0


async def test_agent_raising_before_start_is_503(tmp_path):
    agent, _ = fake(boom=RuntimeError("SECRET-BOOM"), before=True)
    async with serve(cfg(tmp_path), agent) as (app, c):
        r = await post(c)
        assert r.status_code == 503 and r.json()["error"]["code"] == "start_failed" and "SECRET" not in r.text
        assert app.state.runs.active == 0 and app.state.runs.budget.reserved == 0


async def test_run_past_max_run_s_fails_and_frees_slot(tmp_path):
    agent, _ = fake(hang=True)
    async with serve(cfg(tmp_path, max_run_s=0.05), agent) as (app, c):
        run_id = (await post(c)).json()["id"]
        await finish(app, run_id)
        assert app.state.runs.runs[run_id].status == "failed"
        assert app.state.runs.active == 0 and app.state.runs.budget.reserved == 0


async def test_table_run_and_runs_list(tmp_path):
    async with serve(cfg(tmp_path), replay_agent.replayer()) as (_, c):
        table, _ = await run_to_end(c, TABLE_Q)
        fields, _ = await run_to_end(c)
        assert table["answer"]["kind"] == "table" and len(table["answer"]["rows"]) == len(TABLE_Q["input"]["data"])
        cells = [x for row in table["answer"]["rows"] for x in row["cells"].values()]
        assert cells and all((x["url"] and x["quote"]) or x["reason"] for x in cells)
        listed = (await c.get("/runs", headers=KEY)).json()
        assert listed["stored"] is False and [r["id"] for r in listed["runs"]] == [fields["id"], table["id"]]


@pytest.mark.parametrize("body", [
    {"query": "   "},
    {"query": "q", "effort": "extreme"},
    {"query": "q", "input": {"data": [{"a": "x"}] * 21}},
    {"query": "q", "outputSchema": {"type": "object", "properties": {"a": {"$ref": "#/definitions/x"}}}},
    {"query": "q", "outputSchema": {"type": "object"}},
], ids=["blank", "effort", "rows", "ref", "no_properties"])
async def test_bad_requests_are_422(tmp_path, body):
    agent, calls = fake()
    async with serve(cfg(tmp_path), agent) as (_, c):
        assert (await post(c, body)).status_code == 422
    assert calls == []


async def test_bench_matches_summary_files(tmp_path):
    agent, _ = fake()
    async with serve(cfg(tmp_path), agent) as (_, c):
        view = (await c.get("/bench")).json()
    names = {"agent": "agent", "effort": "effort", "tasks": "tasks", "fields": "fields", "right": "right",
             "partial": "partial", "wrong": "wrong", "blank": "blank", "tasksRight": "tasks_right",
             "costUsd": "cost_usd", "costPerCorrect": "cost_per_correct_task",
             "medianMs": "latency_median_ms", "p90Ms": "latency_p90_ms"}
    assert [s["id"] for s in view["sets"]] == ["A", "B"]
    for s in view["sets"]:
        summary = json.loads((ROOT / s["source"]).read_text(encoding="utf-8"))
        by = {(g["agent"], g["effort"]): g for g in summary["sets"][s["id"]]}
        assert {(g["agent"], g["effort"]) for g in s["groups"]} == \
            {(a, e) for a in ("exa", "linkup") for e in ("low", "medium", "high")}
        for g in s["groups"]:
            for new, old in names.items():
                assert g[new] == by[(g["agent"], g["effort"])][old], (s["id"], g["agent"], g["effort"], new)
    assert view["win"]["points"] and view["headline"].startswith("Exa's Agent is more accurate.")
    assert view["timeNote"].startswith("Exa is faster at medium on Set B")
    # The page's headline: wherever both got the same number of tasks right, ours cost about a third or less.
    pairs = [(x, y) for s in view["sets"] for x in s["groups"] for y in s["groups"]
             if x["agent"] == "exa" and y["agent"] == "linkup" and x["effort"] == y["effort"]]
    ties = [(x, y) for x, y in pairs if x["tasksRight"] == y["tasksRight"]]
    assert len(ties) == 3 and all(y["costPerCorrect"] / x["costPerCorrect"] < 0.34 for x, y in ties)
    with open(ROOT / "results" / "analysis" / "setB_losses.csv", encoding="utf-8", newline="") as fh:
        n = len(list(csv.DictReader(fh)))
    assert sum(x["fields"] for x in view["lose"]) == n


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
    cfg_ = Config(str(ROOT / "alembic.ini"))
    cfg_.set_main_option("script_location", str(ROOT / "migrations"))
    command.upgrade(cfg_, "head")
    yield eng
    eng.dispose()


def cell_values(answer: dict) -> dict:
    if answer["kind"] == "fields":
        return {f["name"]: str(f["value"]) for f in answer["fields"]}
    return {(i, col): str(x["value"]) for i, row in enumerate(answer["rows"]) for col, x in row["cells"].items()}


async def stored(store, run_id: str) -> None:
    for _ in range(100):
        if await asyncio.to_thread(store.get, run_id):
            return
        await asyncio.sleep(0.05)
    raise AssertionError("the run was never written to Postgres")


@pg
async def test_postgres_runs_survive_a_restart(tmp_path, engine):
    from server.store import RunStore

    first, ids = {}, []
    store = RunStore(URL, "v-test")
    async with serve(cfg(tmp_path, database_url=URL), replay_agent.replayer(), store) as (_, c):
        for body in (FIELDS_Q, TABLE_Q):
            view, _ = await run_to_end(c, body)
            await stored(store, view["id"])
            first[view["id"]] = view
            ids.append(view["id"])
    store2 = RunStore(URL, "v-test")
    async with serve(cfg(tmp_path, database_url=URL, daily_usd=Decimal("0.001")), replay_agent.replayer(),
                     store2) as (app2, c):
        listed = (await c.get("/runs", headers=KEY)).json()
        assert listed["stored"] is True and {r["id"] for r in listed["runs"]} == set(ids)
        for i in ids:
            again = (await c.get(f"/agent/runs/{i}", headers=KEY)).json()
            assert cell_values(again["answer"]) == cell_values(first[i]["answer"])
            assert len(again["trace"]) == len(first[i]["trace"])
        spent = await asyncio.to_thread(store2.spent_today)
        assert float(spent) == pytest.approx(sum(first[i]["costUsd"] for i in ids), abs=1e-5)
        r = await post(c)
        assert r.status_code == 503 and r.json()["error"]["code"] == "daily_limit"
        assert app2.state.runs.budget.spent == spent
