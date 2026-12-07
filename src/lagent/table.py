"""Enrichment tables (input.data): batch first, then fill the gaps (decision 27, T5; milestone 5).

1. Batch stage: rows in chunks of 5. One wide Linkup search per chunk, then one Haiku call that
   fills every cell it can quote from those results (prompt below). Every cell goes through the
   plain-code verifier; only verified cells stand.
2. Gap stage: rows with empty or failed cells, most gaps first, each get a small run of the normal
   agent loop on the tier's own model, under a child ledger, until the table budget is used.
3. Cells still empty are null with a reason.

One table ledger (cap = 2x Exa's price), one page store and one tracer for the whole table.
"""
from __future__ import annotations

import asyncio
import dataclasses
import json
import re
from datetime import date
from decimal import Decimal

from . import config, tools
from .context import LoopState, RunContext
from .llm import LLM, BudgetRefused
from .types import (CitationStatus, Effort, FieldAnswer, FieldType, Hit, RunParams, Submission, TableSpec,
                    table_spec)
from .verify import verify_field

# ---------------------------------------------------------------- batch extraction prompt (Opus)

BATCH_SYSTEM = """You fill cells of a research table from web search results. You use only the search \
results you are given, never your own knowledge, and you copy evidence character for character. \
You answer with JSON only."""

_BATCH_RULES = """Fill a cell only when one of the search results above states that value for that row's entity.
For every cell you fill, give:
- "row": the row id (R1, R2, ...), "field": the column name,
- "value": the plain value in the format the request asks for. Dates as YYYY-MM-DD, or YYYY-MM or YYYY \
when the result gives no more. Integer and number columns as plain digits. Names as the result writes them; \
two people sharing a role as "A and B".
- "url": the URL of the result that states it,
- "quote": one or two sentences copied exactly from that result's text, character for character, that \
contain the value. Never paraphrase, shorten inside, or join two passages. Never quote only the value.

Rules:
- Leave a cell out rather than guess. Cells you leave out are researched separately afterwards, so a \
missing cell costs little and a wrong one costs a lot.
- Never fill a cell from memory, from a result about a different entity (a similarly named company, a \
subsidiary, a parent), or from a result that only implies the value.
- A result may fill cells for several rows, and several cells of one row.
- For a current or latest value (a person in a role, a latest round, a most recent figure), use the newest \
dated result. Leave the cell out when results disagree and none is clearly newest, or when the change is \
announced but not yet in effect on today's date.
- Answer exactly what the column asks: a headquarters city is not a founding city, a founding year is not \
an incorporation of a later entity.

Answer with JSON only, in this shape, listing only the cells you fill:
{"cells": [{"row": "R1", "field": "<column>", "value": "...", "url": "...", "quote": "..."}]}"""


def _column_lines(spec: TableSpec) -> str:
    props = spec.item_schema.get("properties") or {}
    lines = []
    for c in spec.answer_columns:
        p = props.get(c) or {}
        t = p.get("type", "string")
        t = "/".join(x for x in t if x != "null") if isinstance(t, list) else t
        desc = f": {p['description']}" if p.get("description") else ""
        lines.append(f"- {c} ({t}){desc}")
    return "\n".join(lines)


def _hit_block(n: int, h: Hit, snippet_chars: int) -> str:
    lines = [f"[{n}] {h.title}", f"URL: {h.url}"]
    if h.published_at:
        lines.append(f"Published: {h.published_at[:10]}")
    snip = h.snippet if len(h.snippet) <= snippet_chars else h.snippet[:snippet_chars] + "..."
    lines.append(snip)
    return "\n".join(lines)


def batch_prompt(spec: TableSpec, row_indexes: list[int], hits: list[Hit], query: str, today: date,
                 snippet_chars: int) -> str:
    """The user message for one chunk's Haiku extraction. Rows are shown as R1..Rn in chunk order."""
    rows = "\n".join(f"R{k}: " + json.dumps(spec.rows[i], ensure_ascii=False)
                     for k, i in enumerate(row_indexes, 1))
    results = "\n\n".join(_hit_block(n, h, snippet_chars) for n, h in enumerate(hits, 1)) or "No results."
    return (f"Today is {today.isoformat()}.\n\n"
            f"Table request: {query}\n\n"
            f"Rows to fill (fill only these):\n{rows}\n\n"
            f"Columns to fill for each row:\n{_column_lines(spec)}\n\n"
            f"Search results:\n{results}\n\n"
            f"{_BATCH_RULES}")


def parse_cells(text: str, spec: TableSpec, row_indexes: list[int]) -> list[dict]:
    """The extractor's cells, mapped to table row indexes: [{row, field, value, url, quote}].

    Drops anything malformed: unknown row ids or columns, empty values, missing url or quote.
    The first cell given for a (row, field) wins.
    """
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        return []
    try:
        raw = json.loads(m.group()).get("cells")
    except (json.JSONDecodeError, AttributeError):
        return []
    out, seen = [], set()
    for c in raw if isinstance(raw, list) else []:
        if not isinstance(c, dict):
            continue
        rid, col = str(c.get("row", "")).strip().upper(), c.get("field")
        k = int(rid[1:]) if re.fullmatch(r"R\d+", rid) else 0
        if not 1 <= k <= len(row_indexes) or col not in spec.answer_columns:
            continue
        value, url, quote = c.get("value"), c.get("url"), c.get("quote")
        if value is None or (isinstance(value, str) and not value.strip()):
            continue
        if not (isinstance(url, str) and url.strip() and isinstance(quote, str) and quote.strip()):
            continue
        key = (row_indexes[k - 1], col)
        if key in seen:
            continue
        seen.add(key)
        out.append({"row": key[0], "field": col, "value": value.strip() if isinstance(value, str) else value,
                    "url": url.strip(), "quote": quote.strip()})
    return out


# ---------------------------------------------------------------- stages (builder, from an Opus brief)

# A gap-stage row starts only when the table has at least this much left.
ROW_MIN_USD = {Effort.LOW: Decimal("0.007"), Effort.MEDIUM: Decimal("0.03"), Effort.HIGH: Decimal("0.08")}

SKIPPED_REASON = "table budget used up before this row was researched"
NOT_IN_BATCH_REASON = "not found in the batch search"


def chunk_rows(n_rows: int, size: int = config.TABLE_CHUNK) -> list[list[int]]:
    """Row indexes in order, in groups of `size`."""
    return [list(range(i, min(i + size, n_rows))) for i in range(0, n_rows, size)]


def column_phrase(col: str) -> str:
    return col.replace("_", " ")


def batch_query(spec: TableSpec, row_indexes: list[int]) -> str:
    return ("; ".join(spec.label(i) for i in row_indexes) + ": "
            + ", ".join(column_phrase(c) for c in spec.answer_columns))


def _response_text(resp) -> str:
    return " ".join(b.text for b in resp.content if getattr(b, "type", None) == "text")


async def batch_chunk(row_indexes: list[int], spec: TableSpec, ctx: RunContext) -> dict[tuple[int, str], FieldAnswer]:
    """One wide search and one Haiku extraction for a chunk. Returns only verified cells."""
    hits = await tools.batch_search(ctx, batch_query(spec, row_indexes), config.TABLE_BATCH_RESULTS)
    if not hits:
        return {}
    try:
        resp = await ctx.llm.turn(
            model=config.READER_MODEL, effort="low", max_tokens=8000, purpose="table_batch",
            system=BATCH_SYSTEM, thinking={"type": "disabled"}, cache=False,
            messages=[{"role": "user", "content": batch_prompt(spec, row_indexes, hits, ctx.params.query,
                                                               ctx.today, config.TABLE_BATCH_SNIPPET)}])
    except BudgetRefused:
        return {}
    except Exception as e:
        ctx.tracer.emit("table", stage="batch", error=f"{type(e).__name__}: {e}"[:500])
        return {}
    out: dict[tuple[int, str], FieldAnswer] = {}
    for c in parse_cells(_response_text(resp), spec, row_indexes):
        r, col = c["row"], c["field"]
        path = spec.path(r, col)
        ans = FieldAnswer(field=path, value=c["value"], field_type=FieldType.SOURCED, url=c["url"],
                          quote=c["quote"])
        check = verify_field(ans, ctx.store)
        ans.citation_status = check.status
        ctx.tracer.child(r).emit("verify", field=path, status=check.status, detail=check.detail,
                                 value=ans.value, field_type=ans.field_type, url=ans.url, quote=ans.quote,
                                 stage="batch")
        if check.status == CitationStatus.VERIFIED:
            out[(r, col)] = ans
    return out


def gap_list(spec: TableSpec, filled: dict) -> list[tuple[int, list[str]]]:
    """(row, missing columns) for rows with gaps, most gaps first, then row order."""
    gaps = []
    for i in range(len(spec.rows)):
        missing = [c for c in spec.answer_columns if (i, c) not in filled]
        if missing:
            gaps.append((i, missing))
    gaps.sort(key=lambda g: (-len(g[1]), g[0]))
    return gaps


def row_params(spec: TableSpec, row: int, missing: list[str], params: RunParams) -> RunParams:
    item_props = spec.item_schema.get("properties") or {}
    schema = {"type": "object",
              "properties": {c: item_props.get(c, {"type": ["string", "null"]}) for c in missing},
              "required": list(missing), "additionalProperties": False}
    return RunParams(query=f"{spec.label(row)}: {', '.join(column_phrase(c) for c in missing)}",
                     effort=params.effort, output_schema=schema, instructions=params.query)


async def fill_row_gaps(row: int, missing: list[str], spec: TableSpec,
                        ctx: RunContext) -> tuple[dict[str, FieldAnswer], Decimal]:
    """A small run of the normal loop for one row's missing cells.

    Returns ({column: answer}, the row run's own dollars). Answers carry the cell path as `field`.
    """
    from . import agent   # agent.py imports this module

    rt = ctx.tracer.child(row)
    led = ctx.ledger.child(config.row_tier(ctx.params.effort), tracer=rt)
    row_ctx = dataclasses.replace(
        ctx, params=row_params(spec, row, missing, ctx.params), ledger=led, tracer=rt,
        llm=LLM(led, rt, ctx.llm.client), state=LoopState(), row_index=row, table_stats=None)
    try:
        sub = await agent.answer_question(row_ctx)
        answers = {}
        for col in missing:
            a = sub.answers.get(col) or FieldAnswer(field=col, reason="missing from row run")
            answers[col] = dataclasses.replace(a, field=spec.path(row, col))
    except Exception as e:
        reason = f"row run failed: {type(e).__name__}"
        answers = {col: FieldAnswer(field=spec.path(row, col), reason=reason) for col in missing}
    return answers, led.own_spent


async def fill_table(ctx: RunContext) -> Submission:
    spec = table_spec(ctx.params)
    if spec is None:
        raise ValueError("fill_table needs input.data rows")
    effort = Effort(ctx.params.effort)
    ledger = ctx.ledger

    # ---- batch stage
    chunks = chunk_rows(len(spec.rows))
    results = await asyncio.gather(*[batch_chunk(c, spec, ctx) for c in chunks], return_exceptions=True)
    batch: dict[tuple[int, str], FieldAnswer] = {}
    for r in results:
        if isinstance(r, BaseException):
            ctx.tracer.emit("table", stage="batch", error=f"{type(r).__name__}: {r}"[:500])
        else:
            batch.update(r)
    batch_usd = ledger.spent
    ctx.tracer.emit("table", stage="batch", chunks=len(chunks), cells=len(spec.rows) * len(spec.answer_columns),
                    filled=len(batch), spent_usd=batch_usd)

    # ---- gap stage
    gaps = gap_list(spec, batch)
    gap_answers: dict[tuple[int, str], FieldAnswer] = {}
    skipped: set[int] = set()
    started: list[int] = []
    gap_usd = Decimal(0)

    def out_of_time() -> bool:
        return ledger.elapsed() >= 0.85 * ledger.tier.time_s

    # Waves of up to TABLE_ROW_CONCURRENCY rows, most gaps first. A wave takes only as many rows as
    # the money left covers at ROW_MIN_USD each, so rows never start without the money to finish;
    # money a wave does not use goes to the next one.
    queue = list(gaps)
    while queue and not out_of_time():
        n = min(int(ledger.usd_left() // ROW_MIN_USD[effort]), config.TABLE_ROW_CONCURRENCY)
        wave, queue = queue[:n], queue[n:]
        if not wave:
            break
        started.extend(r for r, _ in wave)
        results = await asyncio.gather(*[fill_row_gaps(r, m, spec, ctx) for r, m in wave])
        for (row, _), (answers, spent) in zip(wave, results):
            gap_usd += spent
            for col, a in answers.items():
                gap_answers[(row, col)] = a
    skipped.update(r for r, _ in queue)

    # ---- every cell
    final: dict[str, FieldAnswer] = {}
    for i in range(len(spec.rows)):
        for col in spec.answer_columns:
            path = spec.path(i, col)
            if (i, col) in batch:
                final[path] = batch[(i, col)]
            elif (i, col) in gap_answers:
                final[path] = gap_answers[(i, col)]
            elif i in skipped:
                final[path] = FieldAnswer(field=path, reason=SKIPPED_REASON)
            else:
                final[path] = FieldAnswer(field=path, reason=NOT_IN_BATCH_REASON)

    stats = {"batchFilled": len(batch), "gapRows": len(started),
             "gapFilled": sum(1 for a in gap_answers.values() if a.value is not None),
             "skippedRows": len(skipped), "batchUsd": float(batch_usd), "gapUsd": float(gap_usd)}
    ctx.table_stats = stats
    if skipped:
        ctx.state.stop_cause = "budget_reached"
    ctx.tracer.emit("table", stage="done", **stats)
    return Submission(answers=final)
