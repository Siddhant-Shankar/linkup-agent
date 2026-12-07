"""Tool definitions the model sees, and the guarded execution of its search and fetch calls
(docs/diagrams/agent-loop.md, section 4).

Every search and fetch goes: final-turn check, tool name, deep policy, duplicate cache, Ledger admit,
Linkup call, reader. Each call emits exactly one `tool_call` trace event. The sum of `cost_usd` over
those events equals `ledger.linkup_usd`.
"""
from __future__ import annotations

import asyncio
import re
import time
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from . import config, prompts, reader
from .context import RunContext, SearchRecord
from .linkup import LinkupError
from .llm import BudgetRefused
from .types import FieldAnswer, FieldType, Hit, RunParams, Submission

# ---------------------------------------------------------------- tool definitions

_NULLABLE_STR = {"type": ["string", "null"]}
_STR_LIST = {"type": "array", "items": {"type": "string"}}
# Strict tool schemas allow at most 16 union-typed (nullable) parameters per request, across all tools.
# So only answer values are nullable; every other optional input is a plain string or list where
# "" or [] means "none". parse_submission and the search path treat empty values as unset.
MAX_STRICT_UNIONS = 16

SEARCH: dict = {
    "name": "search",
    "description": ("Web search through Linkup. Returns up to 8 results with title, URL, published date when "
                    "known and a text excerpt. Run independent searches in parallel in one turn. Depth deep is "
                    "slower and costs 10x; use it sparingly."),
    "strict": True,
    "input_schema": {
        "type": "object",
        "properties": {
            "query": {"type": "string"},
            "depth": {"type": "string", "enum": ["standard", "deep"]},
            "from_date": {"type": "string",
                          "description": "YYYY-MM-DD: only results published on or after this date. \"\" for none"},
            "to_date": {"type": "string",
                        "description": "YYYY-MM-DD: only results published on or before this date. \"\" for none"},
            "include_domains": {**_STR_LIST, "description": "only these domains; [] for any"},
            "exclude_domains": {**_STR_LIST, "description": "never these domains; [] for none"},
        },
        "required": ["query", "depth", "from_date", "to_date", "include_domains", "exclude_domains"],
        "additionalProperties": False,
    },
}

FETCH: dict = {
    "name": "fetch",
    "description": ("Reads one page as text and returns the parts of the page relevant to the fields you "
                    "name. Use it when a search excerpt does not state the fact."),
    "strict": True,
    "input_schema": {
        "type": "object",
        "properties": {
            "url": {"type": "string"},
            "fields": {"type": "array", "items": {"type": "string"},
                       "description": "what to look for on the page"},
        },
        "required": ["url", "fields"],
        "additionalProperties": False,
    },
}

_PRIMITIVES = ("string", "number", "integer", "boolean")


def value_schema(prop: dict | None) -> dict:
    """The schema of one answer value, from the caller's output_schema property. Always nullable."""
    prop = prop if isinstance(prop, dict) else {}
    t = prop.get("type")
    types = [t] if isinstance(t, str) else [x for x in t if isinstance(x, str)] if isinstance(t, list) else []
    non_null = [x for x in types if x != "null"]
    out: dict
    if non_null and all(x in _PRIMITIVES for x in non_null):
        out = {"type": [*non_null, "null"]}
    elif non_null == ["array"]:
        items = prop.get("items")
        it = items.get("type") if isinstance(items, dict) else None
        if isinstance(it, str) and it in _PRIMITIVES:
            out = {"type": ["array", "null"], "items": {"type": it}}
        else:
            out = {"type": ["string", "null"]}
    else:
        out = {"type": ["string", "null"]}
    if prop.get("description"):
        out["description"] = prop["description"]
    return out


def submit_tool(params: RunParams) -> dict:
    props = (params.output_schema or {}).get("properties") or {}
    answers: dict[str, dict] = {}
    for f in params.fields:
        answers[f] = {
            "type": "object",
            "properties": {
                "value": value_schema(props.get(f)),
                "field_type": {"type": "string", "enum": ["sourced", "estimate", "not_found"]},
                "url": {"type": "string", "description": "\"\" when not_found"},
                "quote": {"type": "string", "description": "verbatim from the page; \"\" when not_found"},
                "reason": {"type": "string",
                           "description": "why not_found, or the basis of an estimate; \"\" otherwise"},
            },
            "required": ["value", "field_type", "url", "quote", "reason"],
            "additionalProperties": False,
        }
    return {
        "name": "submit_answer",
        "description": ("Ends the run. Every field gets a value with a url and a verbatim quote, or "
                        "field_type not_found with a reason."),
        # One nullable value per field; past the strict-mode limit, fall back to a non-strict tool.
        "strict": len(answers) <= MAX_STRICT_UNIONS,
        "input_schema": {
            "type": "object",
            "properties": {
                "answers": {"type": "object", "properties": answers, "required": list(answers),
                            "additionalProperties": False},
                "note": {"type": "string", "description": "anything the caller should know; \"\" for none"},
            },
            "required": ["answers", "note"],
            "additionalProperties": False,
        },
    }


def tool_list(params: RunParams) -> list[dict]:
    return [SEARCH, FETCH, submit_tool(params)]


# ---------------------------------------------------------------- helpers

def dup_key(query: str, depth: str, from_date, to_date, include_domains, exclude_domains) -> str:
    words = sorted(set(re.findall(r"\w+", query.lower())))
    return "|".join([
        " ".join(words), str(depth), str(from_date or ""), str(to_date or ""),
        ",".join(sorted(include_domains or [])), ",".join(sorted(exclude_domains or [])),
    ])


def is_near_duplicate(key: str, tried: dict[str, str]) -> str | None:
    return tried.get(key)


def format_hits(hits: list[Hit], snippet_chars: int) -> str:
    if not hits:
        return "No results."
    blocks = []
    for i, h in enumerate(hits, 1):
        lines = [f"[{i}] {h.title}", f"URL: {h.url}"]
        if h.published_at:
            lines.append(f"Published: {h.published_at}")
        snip = h.snippet
        if len(snip) > snippet_chars:
            snip = snip[:snippet_chars] + "..."
        lines.append(snip)
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


_PRIMARY_RE = re.compile(
    r"\b(site:|register|registre|handelsregister|sirene|siren|insee|annual report|10-k|10-q|filing|"
    r"press release|investor relations|official)", re.I)

DUP_PREFIX = "(Same as an earlier search; shown again at no cost.)\n"
SHORT_PAGE_CHARS = 500


@dataclass
class _Out:
    text: str = ""
    is_error: bool = False
    cost: Decimal = field(default_factory=lambda: Decimal(0))
    cache: str | None = None
    refused: str | None = None
    error: str | None = None
    urls: list[str] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)
    hits: list[Hit] = field(default_factory=list)   # search only: the raw hits, for the table batch stage


def _refusal(ctx: RunContext, reason: str) -> str:
    return f"Refused: {reason} limit reached. " + prompts.budget_line(ctx.ledger.left())


# ---------------------------------------------------------------- search

async def _search(inp: dict, ctx: RunContext, seeded: bool = False, max_results: int | None = None) -> _Out:
    out = _Out()
    query = inp.get("query") or ""
    depth = inp.get("depth") or "standard"
    from_date, to_date = inp.get("from_date"), inp.get("to_date")
    inc, exc = inp.get("include_domains"), inp.get("exclude_domains")
    ledger, state = ctx.ledger, ctx.state

    if depth == "deep":
        policy = ctx.tier.deep_policy
        if policy == "never" or (policy == "after_miss" and ledger.searches < 2):
            out.is_error, out.refused = True, "deep_policy"
            out.text = ("Refused: deep search is not available at this effort. " if policy == "never"
                        else "Refused: deep search is only allowed after standard searches have missed. ")
            out.text += prompts.budget_line(ledger.left())
            return out

    key = dup_key(query, depth, from_date, to_date, inc, exc)
    earlier = is_near_duplicate(key, state.queries_tried)
    if earlier is not None:
        out.cache, out.text = "duplicate", DUP_PREFIX + earlier
        return out

    reason = ledger.admit_linkup("search", depth, False)
    if reason:
        out.is_error, out.refused, out.text = True, reason, _refusal(ctx, reason)
        return out

    price = config.linkup_cost("search", depth)
    try:
        res = await ctx.linkup.search(query, depth, max_results=max_results or ctx.tier.max_results,
                                      from_date=from_date,
                                      to_date=to_date, include_domains=inc, exclude_domains=exc)
    except Exception as e:  # LinkupError or anything the client raises
        ledger.refund_linkup("search", depth, False)
        out.is_error, out.error = True, f"{type(e).__name__}: {e}"
        out.text = f"Search failed: {e}"
        return out

    out.cost = price
    for h in res.hits:
        ctx.store.add_snippet(h.url, h.snippet, h.published_at)
    out.hits = list(res.hits)
    out.urls = [h.url for h in res.hits]
    out.text = format_hits(res.hits, ctx.tier.snippet_chars)
    state.queries_tried[key] = out.text
    state.searches.append(SearchRecord(query=query, depth=depth, from_date=from_date,
                                       include_domains=inc, urls=out.urls, seeded=seeded))
    if from_date:
        try:
            if date.fromisoformat(from_date) >= ctx.today - timedelta(days=400):
                state.dated_search_done = True
        except ValueError:
            pass
    if inc or _PRIMARY_RE.search(query):
        state.primary_query_done = True
    return out


async def seed_search(ctx: RunContext) -> str:
    inp = {"query": ctx.params.query, "depth": "standard", "from_date": None, "to_date": None,
           "include_domains": None, "exclude_domains": None}
    t0 = time.perf_counter()
    out = await _safe(_search(inp, ctx, seeded=True), "Search")
    _emit(ctx, "search", inp, out, t0)
    return out.text


async def batch_search(ctx: RunContext, query: str, max_results: int) -> list[Hit]:
    """One guarded, traced search for the table batch stage (decision 27, T5). Returns the raw hits;
    [] when refused, failed, or a duplicate (a duplicate's hits are already in the store)."""
    inp = {"query": query, "depth": "standard", "from_date": None, "to_date": None,
           "include_domains": None, "exclude_domains": None, "max_results": max_results}
    t0 = time.perf_counter()
    out = await _safe(_search(inp, ctx, max_results=max_results), "Search")
    _emit(ctx, "search", inp, out, t0)
    return out.hits


# ---------------------------------------------------------------- fetch

async def _fetch(inp: dict, ctx: RunContext) -> _Out:
    out = _Out()
    url = inp.get("url") or ""
    fields = list(inp.get("fields") or []) or ctx.params.fields
    out.urls = [url]
    ledger = ctx.ledger

    page = ctx.store.get(url)
    if page is not None:
        out.cache = "store"
    else:
        reason = ledger.admit_linkup("fetch", "standard", False)
        if reason:
            out.is_error, out.refused, out.text = True, reason, _refusal(ctx, reason)
            return out
        out.cost += config.linkup_cost("fetch", render_js=False)
        try:
            res = await ctx.linkup.fetch(url, render_js=False)
        except Exception as e:
            ledger.refund_linkup("fetch", "standard", False)
            out.cost = Decimal(0)
            out.is_error, out.error = True, f"{type(e).__name__}: {e}"
            out.text = f"Fetch failed: {e}"
            return out
        text, js = res.text or "", False
        if len(text.strip()) < SHORT_PAGE_CHARS and ledger.admit_linkup("fetch", "standard", True) is None:
            try:
                res2 = await ctx.linkup.fetch(url, render_js=True)
            except Exception:
                ledger.refund_linkup("fetch", "standard", True)
            else:
                out.cost += config.linkup_cost("fetch", render_js=True)
                if len(res2.text or "") > len(text):
                    text, js = res2.text, True
        if not text.strip():
            out.text = "The page came back empty."
            return out
        page = ctx.store.put(url, text, render_js=js)
        out.extra = {"page_id": page.page_id, "page_text": page.text}

    if not page.text.strip():
        out.text = "The page came back empty."
        return out

    if ctx.tier.reader:
        try:
            quotes, info = await reader.condense(page.text, url, fields, ctx.params.query, ctx.llm,
                                                 config.READER_MODEL)
        except BudgetRefused:
            pass
        except Exception as e:  # the fetch is already paid: fall back to trim, keep the trace in step
            ctx.tracer.emit("reader", page_id=page.page_id, url=url, fields=fields, quotes=[],
                            error=f"{type(e).__name__}: {e}"[:500])
        else:
            ctx.tracer.emit("reader", page_id=page.page_id, url=url, fields=fields, quotes=quotes, **info)
            if quotes:
                lines = "\n".join(f'- "{q}"' for q in quotes)
                out.text = f"Verbatim quotes from {url} (usable as citations):\n{lines}"
            else:
                out.text = (f"The reader found nothing on {url} for these fields: {', '.join(fields)}. "
                            "You may fetch again with other fields.")
            return out

    t = reader.trim(page.text, fields, ctx.params.query, ctx.tier.trim_tokens)
    ctx.tracer.emit("trim", page_id=page.page_id, url=url, removed_spans=t.removed_spans,
                    removed_chars=t.removed_chars, kept_chars=len(t.text))
    out.text = f"Page {url}:\n{t.text}"
    return out


# ---------------------------------------------------------------- execution

async def _safe(coro, label: str) -> _Out:
    try:
        return await coro
    except Exception as e:  # never let one call take the others down
        return _Out(text=f"{label} failed: {e}", is_error=True, error=f"{type(e).__name__}: {e}")


def _emit(ctx: RunContext, tool: str, inp: dict, out: _Out, t0: float) -> None:
    ctx.tracer.emit("tool_call", tool=tool, args=inp, cost_usd=out.cost,
                    ms=int((time.perf_counter() - t0) * 1000), cache=out.cache, refused=out.refused,
                    error=out.error, urls=out.urls, **out.extra)


async def _one(tu, ctx: RunContext) -> dict:
    name, inp = tu.name, dict(tu.input or {})
    t0 = time.perf_counter()
    if name in ("search", "fetch"):
        if ctx.state.final:
            out = _Out(text="Budget used up: call submit_answer now.", is_error=True, refused="final")
        elif name == "search":
            out = await _safe(_search(inp, ctx), "Search")
        else:
            out = await _safe(_fetch(inp, ctx), "Fetch")
        _emit(ctx, name, inp, out, t0)
    elif ctx.state.final:
        out = _Out(text="Budget used up: call submit_answer now.", is_error=True)
    else:
        out = _Out(text=f"The tool {name!r} is not available here.", is_error=True)
    return {"type": "tool_result", "tool_use_id": tu.id, "content": out.text, "is_error": out.is_error}


async def execute_all(tool_uses: list, ctx: RunContext) -> list[dict]:
    return list(await asyncio.gather(*[_one(tu, ctx) for tu in tool_uses]))


# ---------------------------------------------------------------- submission

def _clean(s: Any) -> str | None:
    if isinstance(s, str):
        s = s.strip()
        return s or None
    return None


def parse_submission(inp: dict, fields: list[str]) -> Submission:
    raw = (inp or {}).get("answers") or {}
    answers: dict[str, FieldAnswer] = {}
    for f in fields:
        a = raw.get(f)
        if not isinstance(a, dict):
            answers[f] = FieldAnswer(field=f, reason="missing from submission")
            continue
        value = a.get("value")
        if isinstance(value, str) and not value.strip():
            value = None
        reason = _clean(a.get("reason"))
        try:
            ft = FieldType(a.get("field_type"))
        except ValueError:
            answers[f] = FieldAnswer(field=f, reason=reason or "invalid field_type")
            continue
        if ft == FieldType.NOT_FOUND:
            answers[f] = FieldAnswer(field=f, reason=reason or "not found")
        elif value is None:
            answers[f] = FieldAnswer(field=f, reason=reason or "no value given")
        else:
            answers[f] = FieldAnswer(field=f, value=value, field_type=ft, url=_clean(a.get("url")),
                                     quote=_clean(a.get("quote")), reason=reason)
    return Submission(answers=answers, note=_clean((inp or {}).get("note")))
