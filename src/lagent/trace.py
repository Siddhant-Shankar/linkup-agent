"""Trace events: every model call and web call emits one event through a Tracer.

The agent core never touches storage. It calls Tracer.emit(...), which hands a
plain JSON-safe dict to the on_event callback (see recorder.py).
"""
from __future__ import annotations

import dataclasses
import itertools
import secrets
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from enum import Enum
from pathlib import Path
from typing import Any

KINDS = frozenset(
    {"run_start", "llm_call", "tool_call", "budget", "trim", "reader", "gate", "verify", "table", "run_end"}
)
_RESERVED = ("run_id", "seq", "kind", "ts", "row_index")


def new_run_id() -> str:
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    return f"r_{stamp}_{secrets.token_hex(3)}"


def _jsonable(v: Any) -> Any:
    if isinstance(v, Decimal):
        return str(v)
    if isinstance(v, Enum):
        return _jsonable(v.value)
    if dataclasses.is_dataclass(v) and not isinstance(v, type):
        return _jsonable(dataclasses.asdict(v))
    if isinstance(v, dict):
        return {str(k): _jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple, set, frozenset)):
        return [_jsonable(x) for x in v]
    if isinstance(v, datetime):
        return v.isoformat()
    if isinstance(v, Path):
        return str(v)
    return v


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class Tracer:
    def __init__(
        self,
        run_id: str,
        on_event: Callable[[dict], None] | None = None,
        row_index: int | None = None,
        _counter=None,
        keep: bool = False,
        _events: list[dict] | None = None,
    ):
        self.run_id = run_id
        self.on_event = on_event
        self.row_index = row_index
        self._counter = _counter if _counter is not None else itertools.count(0)
        self.events: list[dict] | None = _events if _events is not None else ([] if keep else None)

    def emit(self, kind: str, **fields: Any) -> dict:
        if kind not in KINDS:
            raise ValueError(f"unknown trace kind: {kind!r}")
        clash = [k for k in fields if k in _RESERVED]
        if clash:
            raise ValueError(f"reserved trace keys cannot be set: {clash}")
        event = {
            "run_id": self.run_id,
            "seq": next(self._counter),
            "kind": kind,
            "ts": _now(),
            "row_index": self.row_index,
            **_jsonable(fields),
        }
        if self.events is not None:
            self.events.append(event)
        if self.on_event is not None:
            self.on_event(event)
        return event

    def child(self, row_index: int) -> Tracer:
        return Tracer(
            self.run_id, self.on_event, row_index, _counter=self._counter, _events=self.events
        )
