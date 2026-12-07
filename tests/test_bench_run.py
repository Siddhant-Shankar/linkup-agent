import asyncio
import json

import httpx
import pytest

from bench import run as brun
from bench.exa import ExaClient, ExaKeys, redact
from bench.model import Task


def _client(handler, sleeps=None, clock=None):
    async def sleep(s):
        if sleeps is not None:
            sleeps.append(s)
        if clock is not None:
            clock.t += s
    kw = {"clock": clock} if clock else {}
    return ExaClient("k", base_url="https://exa.test", transport=httpx.MockTransport(handler), sleep=sleep, **kw)


def test_exa_create_and_poll():
    seen = []

    def handler(req):
        seen.append(req)
        if req.method == "POST":
            return httpx.Response(200, json={"id": "r1", "status": "queued"})
        n = sum(1 for r in seen if r.method == "GET")
        return httpx.Response(200, json={"id": "r1", "status": "running" if n == 1 else "completed",
                                         "costDollars": {"total": 0.02}})

    async def go():
        async with _client(handler) as c:
            return await c.run({"query": "q", "outputSchema": {"type": "object"}, "input": {"data": [{"a": 1}]}},
                               "low", timeout_s=100, poll_s=0)

    res = asyncio.run(go())
    assert res["run"]["status"] == "completed" and res["polls"] == 2 and not res["timed_out"]
    post = seen[0]
    assert post.headers["x-api-key"] == "k"
    assert json.loads(post.content) == {"query": "q", "effort": "low", "outputSchema": {"type": "object"},
                                        "input": {"data": [{"a": 1}]}}


def test_exa_no_input_key_when_absent():
    bodies = []

    def handler(req):
        if req.method == "POST":
            bodies.append(json.loads(req.content))
        return httpx.Response(200, json={"id": "r1", "status": "completed"})

    asyncio.run(_client(handler).run({"query": "q"}, "low", timeout_s=10))
    assert "input" not in bodies[0]


def test_exa_retries_429():
    calls, sleeps = [], []

    def handler(req):
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(429, text="slow down")
        return httpx.Response(200, json={"id": "r1", "status": "completed"})

    res = asyncio.run(_client(handler, sleeps).run({"query": "q"}, "low", timeout_s=10))
    assert res["run"]["status"] == "completed" and sleeps == [2] and len(calls) == 2


def test_exa_400_no_retry():
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(400, text="bad " * 200)

    res = asyncio.run(_client(handler).run({"query": "q"}, "low", timeout_s=10))
    assert res["run"] is None and res["error"].startswith("HTTP 400") and len(calls) == 1
    assert len(res["error"]) <= 320


def test_exa_timeout_cancels():
    class Clock:
        t = 0.0

        def __call__(self):
            return self.t

    clock, paths = Clock(), []

    def handler(req):
        paths.append((req.method, req.url.path))
        if req.url.path.endswith("/cancel"):
            return httpx.Response(200, json={})
        if req.method == "POST":
            return httpx.Response(200, json={"id": "r1", "status": "running"})
        return httpx.Response(200, json={"id": "r1", "status": "cancelled" if ("POST", "/agent/runs/r1/cancel") in paths
                                         else "running"})

    res = asyncio.run(_client(handler, clock=clock, sleeps=[]).run({"query": "q"}, "low", timeout_s=10, poll_s=4))
    assert res["timed_out"] and res["run"]["status"] == "cancelled"
    assert ("POST", "/agent/runs/r1/cancel") in paths


# ---- runner ----
def _tasks():
    return [
        Task(set="A", id="1", category="company", scoring="fields",
             request={"query": "q1", "outputSchema": {"properties": {"x": {}}}}, gold={}),
        Task(set="B", id="B01", category="enrichment", scoring="table",
             request={"query": "q2", "input": {"data": [{"company": "x"}]}}, gold={}),
    ]


class FakeExa:
    fail_ids: set = set()
    calls = []
    keys_used = []
    credit: dict = {}      # key -> runs left; missing means unlimited
    late_credit_cost = None   # set: the credit error comes after the run started, with this cost

    def __init__(self, key="k1", **k):
        self.key = key

    async def run(self, request, effort, *, timeout_s, poll_s=4.0, on_created=None, attach_id=None):
        FakeExa.calls.append(request["query"])
        FakeExa.keys_used.append((self.key, attach_id))
        left = FakeExa.credit.get(self.key)
        if left == 0 and not attach_id:
            if FakeExa.late_credit_cost is not None:
                run = {"id": "late", "status": "failed", "error": {"code": "NO_MORE_CREDITS"},
                       "costDollars": {"total": FakeExa.late_credit_cost}}
                return {"run": run, "polls": 1, "ms": 1, "timed_out": False, "error": None, "why": "out_of_credit"}
            return {"run": None, "polls": 0, "ms": 1, "timed_out": False,
                    "error": f"HTTP 402 for {self.key}", "why": "out_of_credit"}
        if left:
            FakeExa.credit[self.key] = left - 1
        if on_created and not attach_id:
            on_created("e1")
        if request["query"] in FakeExa.fail_ids:
            return {"run": {"id": "e1", "status": "running"}, "polls": 3, "ms": 5, "timed_out": True, "error": None}
        run = {"id": "e1", "status": "completed", "stopReason": "done", "costDollars": {"total": 0.02},
               "output": {"text": "t", "structured": {"x": "1"}, "grounding": []}}
        return {"run": run, "polls": 2, "ms": 7, "timed_out": False, "error": None}

    async def aclose(self):
        pass


@pytest.fixture
def env(monkeypatch, tmp_path):
    FakeExa.fail_ids, FakeExa.calls, FakeExa.keys_used = set(), [], []
    FakeExa.credit, FakeExa.late_credit_cost = {}, None
    monkeypatch.setattr(brun, "load_dotenv", lambda *a, **k: None)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("EXA_API_KEY", "secret-one")
    monkeypatch.setenv("EXA_API_KEY_2", "secret-two")
    lcalls = []

    async def fake_run(request, on_event=None, **kw):
        lcalls.append(request)
        if request["query"] == "boom":
            raise RuntimeError("kaput")
        return {"status": "completed", "stopReason": "schema_satisfied", "costDollars": {"total": 0.01},
                "output": {"text": "t", "structured": {"x": "1"}, "grounding": [{"field": "x"}]},
                "citations": {"x": {"url": "u"}}, "traceId": "tr1", "error": None}

    monkeypatch.setattr(brun.lagent_agent, "run", fake_run)
    monkeypatch.setattr(brun, "ExaKeys", lambda: ExaKeys(make=FakeExa))
    monkeypatch.setattr(brun, "load_tasks", lambda sets, ids=None: _tasks())
    monkeypatch.setattr(brun, "git_version", lambda: "v-test")
    out = tmp_path / "out"

    def go(*extra):
        return brun.main(["--sweep", "s", "--efforts", "low", "--out-dir", str(out),
                          "--traces-dir", str(tmp_path / "tr"), *extra])
    go.out, go.lcalls = out / "runs.jsonl", lcalls
    return go


def _recs(p):
    return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines()]


def test_records_and_resume(env):
    assert env() == 0
    recs = _recs(env.out)
    assert len(recs) == 4
    keys = {"sweep", "set", "task_id", "category", "agent", "effort", "started_at", "ms", "status", "stop_reason",
            "cost_usd", "structured", "text", "grounding", "citations", "run_id", "error", "request",
            "agent_version", "raw", "exa_key", "billing"}
    assert all(set(r) == keys for r in recs)
    lk = next(r for r in recs if r["agent"] == "linkup")
    assert lk["run_id"] == "tr1" and lk["raw"] is None and lk["citations"] == {"x": {"url": "u"}}
    assert lk["request"]["effort"] == "low" and lk["agent_version"] == "v-test"
    ex = next(r for r in recs if r["agent"] == "exa")
    assert ex["run_id"] == "e1" and ex["raw"]["id"] == "e1" and ex["citations"] is None and ex["cost_usd"] == 0.02
    # everything completed: a second invocation runs nothing
    assert env() == 0
    assert len(_recs(env.out)) == 4


def test_resume_reruns_failed(env):
    FakeExa.fail_ids = {"q1"}
    env()
    assert next(r for r in _recs(env.out) if r["agent"] == "exa" and r["task_id"] == "1")["status"] == "timed_out"
    FakeExa.fail_ids = set()
    FakeExa.calls.clear()
    env()                       # its cost is unknown, so it is held back by default
    assert FakeExa.calls == []
    env("--retry-unknown")
    assert FakeExa.calls == ["q1"]
    recs = _recs(env.out)
    assert len(recs) == 5 and recs[-1]["status"] == "completed"


def test_spend_guard(env, capsys):
    assert env("--max-usd", "0.01") == 2
    assert not env.out.exists() and env.lcalls == [] and FakeExa.calls == []
    assert "exceeds" in capsys.readouterr().out


def test_plan_only(env, capsys):
    assert env("--plan-only") == 0
    assert not env.out.exists() and env.lcalls == []
    assert "worst-case" in capsys.readouterr().out


def test_error_recorded_and_sweep_continues(env, monkeypatch):
    monkeypatch.setattr(brun, "load_tasks", lambda sets, ids=None: [
        Task(set="A", id="9", category="c", scoring="fields", request={"query": "boom"}, gold={}), *_tasks()])
    assert env() == 0
    recs = _recs(env.out)
    bad = next(r for r in recs if r["task_id"] == "9" and r["agent"] == "linkup")
    assert bad["status"] == "error" and "kaput" in bad["error"] and bad["ms"] is not None
    assert len(recs) == 6


# ---- credit and billing ----
def test_create_402_is_out_of_credit_and_never_retried():
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(402, json={"requestId": "x", "error": "no credits", "tag": "NO_MORE_CREDITS"})

    res = asyncio.run(_client(handler).run({"query": "q"}, "low", timeout_s=10))
    assert res["why"] == "out_of_credit" and res["run"] is None and len(calls) == 1


@pytest.mark.parametrize("fault", ["read_timeout", 500])
def test_create_that_may_have_started_a_run_is_not_repeated(fault):
    calls = []

    def handler(req):
        calls.append(1)
        if fault == "read_timeout":
            raise httpx.ReadTimeout("slow", request=req)
        return httpx.Response(500, text="oops")

    res = asyncio.run(_client(handler).run({"query": "q"}, "low", timeout_s=10))
    assert res["why"] == "create_unknown" and len(calls) == 1


def test_switches_key_between_runs_and_retries_the_unbilled_one(env, capsys):
    FakeExa.credit = {"secret-one": 1}
    assert env("--concurrency", "1") == 0
    ex = [r for r in _recs(env.out) if r["agent"] == "exa"]
    assert [(r["task_id"], r["status"], r["exa_key"], r["billing"]) for r in ex] == [
        ("1", "completed", "EXA_API_KEY", "billed"),
        ("B01", "out_of_credit", "EXA_API_KEY", "not_billed"),
        ("B01", "completed", "EXA_API_KEY_2", "billed")]
    files = "".join(p.read_text(encoding="utf-8") for p in env.out.parent.iterdir())
    out = capsys.readouterr().out
    assert "secret-" not in files + out and "EXA_API_KEY is out of credit; next runs use EXA_API_KEY_2" in out


def test_credit_failure_that_was_billed_is_not_retried(env):
    FakeExa.credit, FakeExa.late_credit_cost = {"secret-one": 1}, 0.01
    assert env("--concurrency", "1") == 0
    ex = [r for r in _recs(env.out) if r["agent"] == "exa"]
    assert [(r["task_id"], r["status"], r["billing"]) for r in ex] == [
        ("1", "completed", "billed"), ("B01", "out_of_credit", "billed")]
    FakeExa.calls.clear()
    env()
    assert FakeExa.calls == []


def test_both_keys_empty_stops_the_sweep(env, capsys):
    FakeExa.credit = {"secret-one": 0, "secret-two": 0}
    assert env("--concurrency", "1") == 3
    recs = _recs(env.out)
    assert [r["status"] for r in recs if r["agent"] == "exa"] == ["out_of_credit"] * 2
    assert len(env.lcalls) == 1          # the second task never started, for either agent
    assert "every Exa key is out of credit" in capsys.readouterr().out
    FakeExa.credit = {}
    assert env() == 0                    # credit added: the same command finishes the rest
    assert sum(r["status"] == "completed" for r in _recs(env.out)) == 4


def test_interrupted_run_is_picked_up_not_started_again(env):
    env.out.parent.mkdir(parents=True)
    (env.out.parent / "exa_started.jsonl").write_text(json.dumps(
        {"set": "A", "task_id": "1", "agent": "exa", "effort": "low", "exa_key": "EXA_API_KEY_2",
         "run_id": "lost"}) + "\n", encoding="utf-8")
    assert env("--concurrency", "1") == 0
    assert FakeExa.keys_used[0] == ("secret-two", "lost") and FakeExa.keys_used[1][1] is None


def test_redact(monkeypatch):
    monkeypatch.setenv("EXA_API_KEY", "abc123")
    assert redact("bad key abc123") == "bad key <EXA_API_KEY>"
