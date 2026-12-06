import re
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

import pytest

from lagent.recorder import JsonlRecorder, MultiSink, read_trace
from lagent.trace import Tracer, new_run_id
from lagent.types import Effort


@dataclass
class _D:
    a: Decimal
    b: tuple


def test_seq_shared_with_child_and_row_index():
    t = Tracer("r1", keep=True)
    c = t.child(3)
    e0 = t.emit("run_start")
    e1 = c.emit("llm_call")
    e2 = t.emit("run_end")
    assert [e0["seq"], e1["seq"], e2["seq"]] == [0, 1, 2]
    assert e0["row_index"] is None and e1["row_index"] == 3
    assert t.events is c.events and len(t.events) == 3
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z", e0["ts"])


def test_reserved_and_unknown():
    t = Tracer("r1")
    with pytest.raises(ValueError):
        t.emit("run_start", seq=5)
    with pytest.raises(ValueError):
        t.emit("nope")


def test_conversion():
    t = Tracer("r1")
    e = t.emit(
        "llm_call",
        cost=Decimal("0.0123"),
        effort=Effort.HIGH,
        d=_D(Decimal("1"), (1, 2)),
        s={"x", },
        p=Path("a/b"),
        nested={"k": [Decimal("2")]},
    )
    assert e["cost"] == "0.0123" and e["effort"] == "high"
    assert e["d"] == {"a": "1", "b": [1, 2]}
    assert e["s"] == ["x"] and e["p"] == str(Path("a/b"))
    assert e["nested"] == {"k": ["2"]}


def test_on_event_exception_propagates():
    def boom(_):
        raise RuntimeError("lost")

    with pytest.raises(RuntimeError):
        Tracer("r1", boom).emit("run_start")


def test_keep_default_off():
    assert Tracer("r1").events is None


def test_recorder_writes_and_splits_pages(tmp_path):
    with JsonlRecorder(tmp_path) as rec:
        t = Tracer("r1", rec)
        ev = {"run_id": "r1", "seq": 0, "kind": "tool_call", "page_id": "p1", "page_text": "héllo"}
        orig = dict(ev)
        rec(ev)
        assert ev == orig
        rec({**ev, "seq": 1})
        t.emit("run_end")
    lines = read_trace(tmp_path / "r1.jsonl")
    assert len(lines) == 3
    assert "page_text" not in lines[0] and lines[0]["page_chars"] == 5
    assert (tmp_path / "pages" / "p1.md").read_text(encoding="utf-8") == "héllo"
    assert lines[2]["kind"] == "run_end"


def test_page_written_once(tmp_path):
    with JsonlRecorder(tmp_path) as rec:
        rec({"run_id": "r", "page_id": "p", "page_text": "one"})
        rec({"run_id": "r", "page_id": "p", "page_text": "two"})
    assert (tmp_path / "pages" / "p.md").read_text(encoding="utf-8") == "one"


def test_multisink():
    a, b = [], []
    MultiSink(a.append, b.append)({"x": 1})
    assert a == b == [{"x": 1}]


def test_round_trip(tmp_path):
    with JsonlRecorder(tmp_path) as rec:
        t = Tracer("rt", rec, keep=True)
        t.emit("run_start", note="ü")
        t.emit("budget", left=Decimal("0.5"))
    assert read_trace(tmp_path / "rt.jsonl") == t.events


def test_new_run_id():
    assert re.fullmatch(r"r_\d{8}T\d{6}Z_[0-9a-f]{6}", new_run_id())
