"""Builds the run result in Exa Agent's response shape (decision 13), plus our own citation details.

`output.structured` validates against the caller's schema; per-field url/quote/status live in
`citations`, next to Exa's `output.grounding`.
"""
from __future__ import annotations

from datetime import UTC, datetime

from jsonschema.validators import validator_for

from .config import EXA_PRICE
from .types import FieldAnswer, FieldType, Submission, table_spec


def _iso(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _types(prop: dict | None) -> list[str]:
    t = (prop or {}).get("type")
    if t is None:
        return []
    return [t] if isinstance(t, str) else list(t)


def coerce_value(value, prop: dict | None):
    """Make a string value match the schema's declared type where that is safe; else leave it alone."""
    if value is None:
        return None
    types = _types(prop)
    if "string" in types and "integer" not in types and "number" not in types:
        return str(value) if isinstance(value, int) and not isinstance(value, bool) else value
    if isinstance(value, str):
        s = value.strip()
        if "integer" in types:
            try:
                return int(s.replace(",", "").replace(" ", ""))
            except ValueError:
                pass
        if "number" in types:
            try:
                return float(s.replace(",", "").replace("$", "").replace(" ", ""))
            except ValueError:
                pass
        if "boolean" in types and s.lower() in ("true", "false"):
            return s.lower() == "true"
    return value


def validate_structured(output: dict | None, schema: dict | None) -> list[str]:
    if not schema:
        return []
    if output is None:
        return ["no structured output"]
    cls = validator_for(schema)
    return [e.message for e in cls(schema).iter_errors(output)]


def _title_for(ctx, url: str | None) -> str | None:
    """No title is recorded anywhere yet (PageStore and trace events carry none); a later change fills this."""
    return None


def _confidence(a: FieldAnswer) -> str:
    if a.field_type == FieldType.SOURCED and a.citation_status.value == "verified":
        return "high"
    if a.field_type == FieldType.ESTIMATE:
        return "medium"
    return "low"


def _text(sub: Submission, ctx, structured: dict | None) -> str:
    if ctx.params.output_schema is None:
        a = sub.answers.get("answer")
        if a is None or a.value is None:
            return f"No answer found: {a.reason if a else None}"
        text = str(a.value)
        if a.url:
            text += f"\nSources: {a.url}"
        return text
    lines = []
    for f in ctx.params.fields:
        a = sub.answers.get(f) or FieldAnswer(field=f)
        if a.value is None:
            lines.append(f"{f}: not found ({a.reason})")
        else:
            lines.append(f"{f}: {a.value}")
    if sub.note:
        lines.append(f"Note: {sub.note}")
    return "\n".join(lines)


def _sum(events: list[dict] | None, key: str) -> int:
    return sum(int(e.get(key) or 0) for e in (events or []) if e.get("kind") == "llm_call")


def _grounding_entry(ctx, field: str, a: FieldAnswer) -> dict:
    cite = {"url": a.url}
    title = _title_for(ctx, a.url)
    if title:
        cite["title"] = title
    return {"field": field, "citations": [cite] if a.url else [], "confidence": _confidence(a)}


def _citation_entry(ctx, a: FieldAnswer) -> dict:
    return {"value": a.value, "url": a.url, "title": _title_for(ctx, a.url), "quote": a.quote,
            "field_type": a.field_type.value, "citation_status": a.citation_status.value,
            "reason": a.reason}


def _build_table(sub: Submission, ctx, spec) -> dict:
    """Table result: one object per input row, one cited cell per row and answer column."""
    item_props = spec.item_schema.get("properties") or {}
    structured_rows, grounding, citations, lines = [], [], {}, []
    cells = filled = verified = 0
    for i, row in enumerate(spec.rows):
        out_row, parts = {}, []
        cell_values = {}
        for col in item_props:
            if col in spec.key_columns:
                out_row[col] = row.get(col)
                continue
            path = spec.path(i, col)
            a = sub.answers.get(path) or FieldAnswer(field=path)
            value = coerce_value(a.value, item_props.get(col))
            out_row[col] = value
            cell_values[col] = (a, value)
            citations[path] = _citation_entry(ctx, a)
        for col in spec.answer_columns:
            if col not in cell_values:
                continue
            a, value = cell_values[col]
            cells += 1
            if value is None:
                parts.append(f"{col}=not found ({a.reason})")
                continue
            filled += 1
            verified += a.citation_status.value == "verified"
            grounding.append(_grounding_entry(ctx, spec.path(i, col), a))
            parts.append(f"{col}={value}")
        structured_rows.append(out_row)
        lines.append(f"{spec.label(i)}: {'; '.join(parts)}")
    if sub.note:
        lines.append(f"Note: {sub.note}")
    effort = ctx.params.effort
    table = {"rows": len(spec.rows), "cells": cells, "filled": filled, "verified": verified,
             "exaPriceDollars": float(EXA_PRICE[effort]), "capDollars": float(ctx.ledger.cap)}
    stats = getattr(ctx, "table_stats", None)
    if isinstance(stats, dict):
        table.update(stats)
    return {"structured": {spec.array_field: structured_rows}, "grounding": grounding,
            "citations": citations, "text": "\n".join(lines), "table": table}


def _build_single(sub: Submission, ctx) -> dict:
    schema = ctx.params.output_schema
    fields = ctx.params.fields
    answers = {f: sub.answers.get(f) or FieldAnswer(field=f) for f in fields}

    structured = None
    if schema is not None:
        props = schema.get("properties") or {}
        structured = {f: coerce_value(answers[f].value, props.get(f)) for f in fields}

    grounding = []
    for f in fields:
        a = answers[f]
        value = structured[f] if structured is not None else a.value
        if value is None:
            continue
        grounding.append(_grounding_entry(ctx, f, a))

    citations = {f: _citation_entry(ctx, a) for f, a in answers.items()}
    return {"structured": structured, "grounding": grounding, "citations": citations,
            "text": _text(sub, ctx, structured)}


def build_result(sub: Submission, ctx, *, status: str, ms: int, created_at: datetime,
                 completed_at: datetime, stop_reason: str, error: dict | None = None) -> dict:
    params, ledger, tracer = ctx.params, ctx.ledger, ctx.tracer
    schema = params.output_schema
    spec = table_spec(params)
    built = _build_table(sub, ctx, spec) if spec else _build_single(sub, ctx)
    structured, grounding, citations = built["structured"], built["grounding"], built["citations"]

    events = tracer.events
    tokens = {"inputTokens": _sum(events, "input_tokens"), "outputTokens": _sum(events, "output_tokens"),
              "cacheReadTokens": _sum(events, "cache_read_tokens"),
              "cacheWriteTokens": _sum(events, "cache_write_tokens")}

    request = {"query": params.query, "effort": getattr(params.effort, "value", params.effort),
               "outputSchema": schema}
    if params.input_data is not None:
        request["input"] = {"data": params.input_data}

    errors = validate_structured(structured, spec.output_schema if spec else schema)
    result = {
        "id": tracer.run_id,
        "object": "agent_run",
        "status": status,
        "stopReason": stop_reason,
        "createdAt": _iso(created_at),
        "completedAt": _iso(completed_at),
        "request": request,
        "error": error,
        "output": {"text": built["text"], "structured": structured, "grounding": grounding},
        "usage": {"agentComputeUnits": sum(tokens.values()), "searches": ledger.searches,
                  "emails": 0, "phoneNumbers": 0},
        "costDollars": {"total": float(ledger.spent), "agentCompute": float(ledger.llm_usd),
                        "search": float(ledger.linkup_usd), "emails": 0.0, "phoneNumbers": 0.0},
        "citations": citations,
        "traceId": tracer.run_id,
        "timing": {"ms": ms},
        "budget": {"capDollars": float(ledger.cap), "fetches": ledger.fetches,
                   "deepSearches": ledger.deep, "turns": ledger.turns, **tokens},
        "validation": {"valid": not errors, "errors": errors},
    }
    if "table" in built:
        result["table"] = built["table"]
    return result
