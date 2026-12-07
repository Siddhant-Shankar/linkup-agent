"""What the browser sees of a run: short trace events, and one answer shape for memory and Postgres."""
from __future__ import annotations

import re
import uuid

_CELL = re.compile(r"^(?P<arr>[^\[\]]+)\[(?P<i>\d+)\]\.(?P<col>.+)$")

# Trace keys shown per event kind. Everything else (page text, raw errors, model messages) stays on the server.
_SHOWN = {
    "run_start": ("model", "effort", "cap_usd", "input_rows"),
    "tool_call": ("tool", "cost_usd", "ms", "cache", "urls"),
    "llm_call": ("purpose", "model", "input_tokens", "output_tokens", "cost_usd", "ms"),
    "reader": ("url",),
    "trim": ("url", "kept_chars", "removed_chars"),
    "verify": ("field", "status", "stage", "url"),
    "gate": ("pushbacks", "repair"),
    "table": ("stage", "cells", "filled"),
    "budget": ("call", "cap_hit"),
    "run_end": ("status", "stop_reason", "total_usd", "ms", "searches", "fetches"),
}


def public_id(run_id: str) -> str:
    """The run's id in the API: the same UUID that lagent.db.store gives the run in Postgres."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "lagent-run:" + run_id))


def public_event(e: dict) -> dict:
    kind = e["kind"]
    out = {"seq": e["seq"], "kind": kind, "ts": e["ts"], "row": e.get("row_index")}
    out.update({k: e[k] for k in _SHOWN.get(kind, ()) if e.get(k) is not None})
    if kind == "tool_call":
        args = e.get("args") or {}
        out["target"] = str(args.get("query") or args.get("url") or "")[:300]
        out["failed"] = bool(e.get("error"))
        out["refused"] = bool(e.get("refused"))
    return out


def cell(c: dict) -> dict:
    return {"value": c.get("value"), "url": c.get("url"), "quote": c.get("quote"), "reason": c.get("reason"),
            "type": c.get("field_type") or "not_found", "status": c.get("citation_status") or "not_checked"}


def answer_view(citations: dict, input_rows: list[dict], text: str | None = None) -> dict:
    """citations: field path -> {value, url, quote, field_type, citation_status, reason}.

    A path like "rows[2].ceo" is a table cell; its row's key columns come from the input rows.
    """
    note = next((ln[5:].strip() for ln in (text or "").splitlines() if ln.startswith("Note:")), None)
    if not input_rows:
        return {"kind": "fields", "note": note,
                "fields": [{"name": name, **cell(c)} for name, c in citations.items()]}
    columns: list[str] = []
    rows = [{"keys": [str(v) for v in r.values() if v not in (None, "")], "cells": {}} for r in input_rows]
    for path, c in citations.items():
        m = _CELL.match(path)
        if not m or int(m["i"]) >= len(rows):
            continue
        if m["col"] not in columns:
            columns.append(m["col"])
        rows[int(m["i"])]["cells"][m["col"]] = cell(c)
    return {"kind": "table", "note": note, "keyLabel": ", ".join(input_rows[0]), "columns": columns, "rows": rows}
