import json

import pytest

import lagent.agent
from lagent import cli
from lagent.types import Effort


def canned(trace_id="r_1_abc123", status="completed"):
    return {
        "id": trace_id, "status": status,
        "output": {
            "text": "ceo: Dario Amodei\nNote: premise is odd",
            "structured": {"ceo": "Dario Amodei", "hq_city": None},
            "grounding": [{"field": "ceo", "citations": [{"url": "https://www.anthropic.com/company"}],
                           "confidence": "high"}]},
        "citations": {
            "ceo": {"value": "Dario Amodei", "url": "https://www.anthropic.com/company", "title": None,
                    "quote": "Dario Amodei is the CEO", "field_type": "sourced",
                    "citation_status": "verified", "reason": None},
            "hq_city": {"value": None, "url": None, "title": None, "quote": None,
                        "field_type": "not_found", "citation_status": "not_checked",
                        "reason": "no page states it"},
        },
        "costDollars": {"total": 0.0123, "agentCompute": 0.0023, "search": 0.01, "emails": 0.0,
                        "phoneNumbers": 0.0},
        "usage": {"agentComputeUnits": 100, "searches": 2, "emails": 0, "phoneNumbers": 0},
        "budget": {"capDollars": 0.025, "fetches": 0, "deepSearches": 0, "turns": 2},
        "timing": {"ms": 9800}, "traceId": trace_id,
    }


@pytest.fixture
def fake(monkeypatch):
    calls = []

    async def fake_run(params, on_event=None, **kw):
        calls.append(params)
        return canned()

    monkeypatch.setattr(lagent.agent, "run", fake_run)
    return calls


def test_load_tasks_a():
    tasks = cli.load_tasks("A")
    assert len(tasks) == 30
    assert "siège" in cli.load_task("A", "25")["task"]
    assert cli.fields_of(cli.load_task("A", "1")) == ["ceo", "hq_city"]


def test_load_probe2():
    assert "u1" in [t["id"] for t in cli.load_tasks("probe2")]
    with pytest.raises(KeyError):
        cli.load_task("probe2", "nope")


def test_params_for_task():
    p = cli.params_for_task(cli.load_task("A", "1"), "low")
    assert p.effort == Effort.LOW
    assert p.output_schema["properties"] == {"ceo": {"type": ["string", "null"]},
                                             "hq_city": {"type": ["string", "null"]}}


def test_format_result():
    text = cli.format_result(canned())
    assert "Dario Amodei" in text
    assert "[sourced, verified]" in text
    assert "[not_found] reason: no page states it" in text
    assert "note: premise is odd" in text
    assert "cost $0.0123 of $0.025 cap" in text
    assert "trace traces/r_1_abc123.jsonl" in text


def test_task_command(fake, tmp_path):
    assert cli.main(["task", "1", "--out-dir", str(tmp_path)]) == 0
    assert fake[0].query == cli.load_task("A", "1")["task"]
    assert fake[0].effort == Effort.LOW


def test_batch_command(fake, tmp_path):
    out = tmp_path / "b.jsonl"
    rc = cli.main(["batch", "--set", "probe2", "--ids", "u1,u2", "--out", str(out), "--out-dir", str(tmp_path)])
    assert rc == 0
    rows = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    assert sorted(r["task_id"] for r in rows) == ["u1", "u2"]
    for r in rows:
        assert {"task_id", "set", "category", "task", "effort", "gold", "trap", "result"} <= set(r)


def test_run_request(fake, tmp_path):
    schema = {"type": "object", "properties": {"x": {"type": "string"}}}
    req = tmp_path / "req.json"
    req.write_text(json.dumps({"query": "q?", "effort": "medium", "outputSchema": schema}), encoding="utf-8")
    assert cli.main(["run", "--request", str(req), "--out-dir", str(tmp_path)]) == 0
    assert fake[0].effort == Effort.MEDIUM
    assert fake[0].output_schema == schema
