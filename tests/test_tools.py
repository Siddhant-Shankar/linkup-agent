"""Tool guard, search/fetch execution and submission parsing: fakes only, no network."""
import asyncio
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest

from lagent import tools
from lagent.config import TIERS
from lagent.context import RunContext
from lagent.ledger import Ledger
from lagent.linkup import FetchResult, LinkupError, SearchResult
from lagent.pages import PageStore
from lagent.trace import Tracer
from lagent.types import Effort, FieldType, Hit, RunParams

TODAY = date(2026, 12, 6)
LONG_PAGE = ("Anthropic is an AI safety company based in San Francisco. " * 12 +
             "\n\nDario Amodei is the co-founder and Chief Executive Officer of Anthropic.\n\n" +
             "Filler paragraph about other things entirely. " * 20)


class FakeLinkup:
    def __init__(self, hits=None, pages=None):
        self.hits = hits if hits is not None else [
            Hit("https://a.example/1", "First", "x" * 50 + " first snippet", "2026-11-01"),
            Hit("https://b.example/2", "Second", "second snippet"),
        ]
        self.pages = pages or {}
        self.search_calls: list[dict] = []
        self.fetch_calls: list[tuple[str, bool]] = []
        self.fail_search = False
        self.fail_fetch_js = False
        self.fail_fetch = False

    async def search(self, query, depth="standard", **kw):
        self.search_calls.append({"query": query, "depth": depth, **kw})
        if self.fail_search:
            raise LinkupError("boom")
        return SearchResult(hits=self.hits, ms=1)

    async def fetch(self, url, render_js=False):
        self.fetch_calls.append((url, render_js))
        if self.fail_fetch or (render_js and self.fail_fetch_js):
            raise LinkupError("fetch boom")
        text = self.pages[url][1 if render_js else 0] if isinstance(self.pages[url], tuple) else self.pages[url]
        return FetchResult(text=text, ms=1, render_js=render_js)


class FakeLLM:
    def __init__(self, quotes):
        self.quotes = quotes
        self.calls = 0

    async def turn(self, **kw):
        import json
        self.calls += 1
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=json.dumps({"quotes": self.quotes}))])


def make_ctx(effort=Effort.LOW, linkup=None, llm=None, query="who is the ceo of anthropic", schema=None):
    tier = TIERS[effort]
    tracer = Tracer("t", keep=True)
    params = RunParams(query=query, effort=effort, output_schema=schema)
    return RunContext(params=params, tier=tier, ledger=Ledger(tier, tracer=tracer), store=PageStore(),
                      tracer=tracer, llm=llm, linkup=linkup or FakeLinkup(), today=TODAY)


def tu(name, id="t1", **inp):
    return SimpleNamespace(id=id, name=name, input=inp)


def search_in(query="anthropic ceo", depth="standard", **kw):
    base = {"query": query, "depth": depth, "from_date": None, "to_date": None,
            "include_domains": None, "exclude_domains": None}
    return {**base, **kw}


def run(coro):
    return asyncio.run(coro)


def tool_calls(ctx):
    return [e for e in ctx.tracer.events if e["kind"] == "tool_call"]


def events(ctx, kind):
    return [e for e in ctx.tracer.events if e["kind"] == kind]


# ---------------------------------------------------------------- seed_search

def test_seed_search():
    ctx = make_ctx()
    ctx.linkup.hits[0] = Hit("https://a.example/1", "First", "s" * 2000, "2026-11-01")
    text = run(tools.seed_search(ctx))
    assert len(ctx.linkup.search_calls) == 1
    assert ctx.linkup.search_calls[0]["query"] == ctx.params.query
    assert ctx.linkup.search_calls[0]["depth"] == "standard"
    assert ctx.state.searches[0].seeded is True
    assert ctx.store.was_seen("https://a.example/1") and ctx.store.was_seen("https://b.example/2")
    assert len(ctx.store.snippets["https://a.example/1"]) == 2000          # full snippet stored
    assert text.startswith("[1] First\nURL: https://a.example/1\nPublished: 2026-11-01\n" + "s" * 1200 + "...")
    assert "\n\n[2] Second\nURL: https://b.example/2\nsecond snippet" in text
    assert "Published" not in text.split("[2]")[1]
    assert ctx.ledger.searches == 1 and ctx.state.queries_tried
    assert len(tool_calls(ctx)) == 1


def test_format_hits_empty():
    assert tools.format_hits([], 100) == "No results."


# ---------------------------------------------------------------- guard

def test_duplicate_search_served_from_cache():
    ctx = make_ctx()
    run(tools.seed_search(ctx))
    r = run(tools.execute_all([tu("search", **search_in("CEO of Anthropic, who is the?"))], ctx))
    assert r[0]["is_error"] is False
    assert r[0]["content"].startswith(tools.DUP_PREFIX)
    assert len(ctx.linkup.search_calls) == 1
    assert ctx.ledger.searches == 1
    assert tool_calls(ctx)[-1]["cache"] == "duplicate"


def test_search_past_cap_refused():
    ctx = make_ctx()
    calls = [tu("search", id=f"t{i}", **search_in(f"query number {i}")) for i in range(5)]
    r = run(tools.execute_all(calls, ctx))
    assert [x["is_error"] for x in r] == [False, False, False, True, True]
    assert r[3]["content"].startswith("Refused: search_count limit reached. [Budget left:")
    assert len(ctx.linkup.search_calls) == 3
    assert tool_calls(ctx)[3]["refused"] == "search_count"


def test_deep_refused_at_low():
    ctx = make_ctx()
    r = run(tools.execute_all([tu("search", **search_in(depth="deep"))], ctx))
    assert r[0]["is_error"] and "not available at this effort" in r[0]["content"]
    assert ctx.linkup.search_calls == []


def test_deep_at_medium_after_miss():
    ctx = make_ctx(Effort.MEDIUM)
    r = run(tools.execute_all([tu("search", **search_in("first q", depth="deep"))], ctx))
    assert r[0]["is_error"] and ctx.linkup.search_calls == []
    run(tools.execute_all([tu("search", id="a", **search_in("alpha one")),
                           tu("search", id="b", **search_in("beta two"))], ctx))
    r = run(tools.execute_all([tu("search", **search_in("first q", depth="deep"))], ctx))
    assert r[0]["is_error"] is False
    assert ctx.linkup.search_calls[-1]["depth"] == "deep"
    assert ctx.ledger.deep == 1


def test_final_refuses_everything():
    ctx = make_ctx()
    ctx.state.final = True
    r = run(tools.execute_all([tu("search", id="a", **search_in()), tu("fetch", id="b", url="https://x.example", fields=["f"]),
                               tu("submit_answer", id="c")], ctx))
    assert all(x["is_error"] and x["content"] == "Budget used up: call submit_answer now." for x in r)
    assert ctx.linkup.search_calls == [] and ctx.linkup.fetch_calls == []


def test_unknown_tool():
    ctx = make_ctx()
    r = run(tools.execute_all([tu("submit_answer"), tu("nope", id="x")], ctx))
    assert all(x["is_error"] and "not available" in x["content"] for x in r)
    assert tool_calls(ctx) == []


def test_linkup_error_refunds():
    ctx = make_ctx()
    ctx.linkup.fail_search = True
    r = run(tools.execute_all([tu("search", **search_in())], ctx))
    assert r[0]["is_error"] and r[0]["content"].startswith("Search failed:")
    assert ctx.ledger.searches == 0 and ctx.ledger.linkup_usd == 0
    assert tool_calls(ctx)[0]["error"] and tool_calls(ctx)[0]["cost_usd"] == "0"


def test_fetch_error_refunds():
    ctx = make_ctx()
    ctx.linkup.fail_fetch = True
    r = run(tools.execute_all([tu("fetch", url="https://p.example/a", fields=["f"])], ctx))
    assert r[0]["is_error"] and r[0]["content"].startswith("Fetch failed:")
    assert ctx.ledger.fetches == 0 and ctx.ledger.linkup_usd == 0


# ---------------------------------------------------------------- fetch

def test_fetch_stores_and_trims_then_serves_from_store():
    url = "https://p.example/about"
    ctx = make_ctx(linkup=FakeLinkup(pages={url: LONG_PAGE}))
    r = run(tools.execute_all([tu("fetch", url=url, fields=["ceo"])], ctx))
    assert r[0]["is_error"] is False and r[0]["content"].startswith(f"Page {url}:\n")
    assert ctx.store.get(url).text == LONG_PAGE
    trims = events(ctx, "trim")
    assert len(trims) == 1 and trims[0]["url"] == url and trims[0]["removed_chars"] == 0
    tc = tool_calls(ctx)[0]
    assert tc["page_text"] == LONG_PAGE and tc["page_id"] == trims[0]["page_id"] and tc["urls"] == [url]
    assert ctx.ledger.fetches == 1

    r2 = run(tools.execute_all([tu("fetch", url=url, fields=["ceo"])], ctx))
    assert r2[0]["is_error"] is False
    assert ctx.linkup.fetch_calls == [(url, False)]
    assert ctx.ledger.fetches == 1
    assert tool_calls(ctx)[1]["cache"] == "store" and "page_text" not in tool_calls(ctx)[1]


def test_fetch_js_retry_when_short():
    url = "https://p.example/spa"
    ctx = make_ctx(linkup=FakeLinkup(pages={url: ("tiny", LONG_PAGE)}))
    run(tools.execute_all([tu("fetch", url=url, fields=["ceo"])], ctx))
    assert ctx.linkup.fetch_calls == [(url, False), (url, True)]
    page = ctx.store.get(url)
    assert page.text == LONG_PAGE and page.render_js is True
    assert ctx.ledger.fetches == 2
    assert Decimal(str(tool_calls(ctx)[0]["cost_usd"])) == Decimal("0.006")


def test_fetch_js_retry_error_keeps_first_text():
    url = "https://p.example/spa"
    ctx = make_ctx(linkup=FakeLinkup(pages={url: ("short text", LONG_PAGE)}))
    ctx.linkup.fail_fetch_js = True
    r = run(tools.execute_all([tu("fetch", url=url, fields=["ceo"])], ctx))
    assert r[0]["is_error"] is False and "short text" in r[0]["content"]
    assert ctx.ledger.fetches == 1 and ctx.ledger.linkup_usd == Decimal("0.001")
    assert ctx.store.get(url).render_js is False


def test_fetch_empty_page():
    url = "https://p.example/empty"
    ctx = make_ctx(linkup=FakeLinkup(pages={url: ""}))
    r = run(tools.execute_all([tu("fetch", url=url, fields=["ceo"])], ctx))
    assert r[0] == {"type": "tool_result", "tool_use_id": "t1", "content": "The page came back empty.", "is_error": False}


def test_medium_reader_drops_quotes_not_on_page():
    url = "https://p.example/about"
    good = "Dario Amodei is the co-founder and Chief Executive Officer of Anthropic."
    bad = "Zebulon Quixote has been the chairman of the board of directors since the year nineteen eighty one."
    ctx = make_ctx(Effort.MEDIUM, linkup=FakeLinkup(pages={url: LONG_PAGE}), llm=FakeLLM([good, bad]))
    r = run(tools.execute_all([tu("fetch", url=url, fields=["ceo"])], ctx))
    c = r[0]["content"]
    assert c.startswith(f"Verbatim quotes from {url} (usable as citations):\n")
    assert f'- "{good}"' in c and "Zebulon" not in c
    ev = events(ctx, "reader")[0]
    assert ev["quotes"] == [good] and ev["returned"] == 2 and ev["kept"] == 1
    assert events(ctx, "trim") == []


def test_medium_reader_no_quotes():
    url = "https://p.example/about"
    ctx = make_ctx(Effort.MEDIUM, linkup=FakeLinkup(pages={url: LONG_PAGE}), llm=FakeLLM([]))
    r = run(tools.execute_all([tu("fetch", url=url, fields=["ceo"])], ctx))
    assert "found nothing" in r[0]["content"] and "fetch again" in r[0]["content"]


def test_reader_budget_refused_falls_back_to_trim():
    from lagent.llm import BudgetRefused

    class Refusing:
        async def turn(self, **kw):
            raise BudgetRefused("no")

    url = "https://p.example/about"
    ctx = make_ctx(Effort.MEDIUM, linkup=FakeLinkup(pages={url: LONG_PAGE}), llm=Refusing())
    r = run(tools.execute_all([tu("fetch", url=url, fields=["ceo"])], ctx))
    assert r[0]["content"].startswith(f"Page {url}:\n") and len(events(ctx, "trim")) == 1


# ---------------------------------------------------------------- order, flags, cost invariant

def test_execute_all_call_order_and_cost_invariant():
    url = "https://p.example/about"
    ctx = make_ctx(linkup=FakeLinkup(pages={url: LONG_PAGE}))
    calls = [tu("search", id="s1", **search_in("first query")),
             tu("fetch", id="f1", url=url, fields=["ceo"]),
             tu("search", id="s2", **search_in("second query")),
             tu("search", id="s1b", **search_in("query first")),      # duplicate of s1 (only if s1 ran first)
             tu("nope", id="n1"),
             tu("search", id="s3", **search_in("third query")),
             tu("search", id="s4", **search_in("fourth query"))]      # past the cap of 3
    r = run(tools.execute_all(calls, ctx))
    assert [x["tool_use_id"] for x in r] == ["s1", "f1", "s2", "s1b", "n1", "s3", "s4"]
    total = sum(Decimal(str(e["cost_usd"])) for e in tool_calls(ctx))
    assert total == ctx.ledger.linkup_usd


def test_cost_invariant_with_refund_and_retry():
    url = "https://p.example/spa"
    ctx = make_ctx(Effort.MEDIUM, linkup=FakeLinkup(pages={url: ("tiny", LONG_PAGE)}), llm=FakeLLM([]))
    run(tools.seed_search(ctx))
    run(tools.execute_all([tu("fetch", url=url, fields=["f"])], ctx))
    ctx.linkup.fail_search = True
    run(tools.execute_all([tu("search", **search_in("another one"))], ctx))
    total = sum(Decimal(str(e["cost_usd"])) for e in tool_calls(ctx))
    assert total == ctx.ledger.linkup_usd == Decimal("0.011")


def test_dated_and_primary_flags():
    ctx = make_ctx(Effort.HIGH)
    run(tools.execute_all([tu("search", **search_in("old news", from_date="2020-01-01"))], ctx))
    assert not ctx.state.dated_search_done and not ctx.state.primary_query_done
    run(tools.execute_all([tu("search", id="b", **search_in("new ceo appointed", from_date="2026-01-15"))], ctx))
    assert ctx.state.dated_search_done and not ctx.state.primary_query_done
    run(tools.execute_all([tu("search", id="c", **search_in("acme Handelsregister Berlin"))], ctx))
    assert ctx.state.primary_query_done
    ctx2 = make_ctx(Effort.HIGH)
    run(tools.execute_all([tu("search", **search_in("acme", include_domains=["sec.gov"]))], ctx2))
    assert ctx2.state.primary_query_done


# ---------------------------------------------------------------- submit tool

def _check_strict(node, path="root"):
    if isinstance(node, dict):
        if node.get("type") == "object" or (isinstance(node.get("type"), list) and "object" in node["type"]):
            assert node.get("additionalProperties") is False, path
            assert sorted(node["required"]) == sorted(node["properties"]), path
        for k, v in node.items():
            _check_strict(v, f"{path}.{k}")
    elif isinstance(node, list):
        for i, v in enumerate(node):
            _check_strict(v, f"{path}[{i}]")


def test_submit_tool_schema():
    schema = {"type": "object", "properties": {
        "ceo": {"type": ["string", "null"], "description": "Name"},
        "employees": {"type": "number"},
        "tags": {"type": "array", "items": {"type": "string"}},
        "meta": {"type": "object"},
    }}
    params = RunParams(query="q", output_schema=schema)
    lst = tools.tool_list(params)
    assert [t["name"] for t in lst] == ["search", "fetch", "submit_answer"]
    for t in lst:
        assert t["strict"] is True
        _check_strict(t["input_schema"], t["name"])
    answers = lst[2]["input_schema"]["properties"]["answers"]["properties"]
    assert list(answers) == ["ceo", "employees", "tags", "meta"]
    assert answers["employees"]["properties"]["value"]["type"] == ["number", "null"]
    assert answers["ceo"]["properties"]["value"] == {"type": ["string", "null"], "description": "Name"}
    assert answers["tags"]["properties"]["value"] == {"type": ["array", "null"], "items": {"type": "string"}}
    assert answers["meta"]["properties"]["value"]["type"] == ["string", "null"]
    assert answers["ceo"]["properties"]["field_type"]["enum"] == ["sourced", "estimate", "not_found"]


def test_submit_tool_default_field():
    t = tools.submit_tool(RunParams(query="q"))
    assert list(t["input_schema"]["properties"]["answers"]["properties"]) == ["answer"]


# ---------------------------------------------------------------- parse_submission

def test_parse_submission():
    inp = {"answers": {
        "a": {"value": "Dario", "field_type": "sourced", "url": " https://x.example ", "quote": " q ", "reason": None},
        "b": {"value": "  ", "field_type": "sourced", "url": "https://x.example", "quote": "q", "reason": None},
        "c": {"value": "ignored", "field_type": "not_found", "url": "https://x.example", "quote": "q", "reason": "nothing"},
        "d": {"value": "v", "field_type": "weird", "url": None, "quote": None, "reason": None},
        "e": {"value": None, "field_type": "estimate", "url": None, "quote": None, "reason": "basis"},
        "f": {"value": None, "field_type": "not_found", "url": "", "quote": "", "reason": None},
        "g": {"value": 5, "field_type": "estimate", "url": "  ", "quote": "", "reason": "approx"},
    }, "note": " premise wrong "}
    sub = tools.parse_submission(inp, list("abcdefgh"))
    a = sub.answers
    assert a["a"].value == "Dario" and a["a"].field_type == FieldType.SOURCED
    assert a["a"].url == "https://x.example" and a["a"].quote == "q"
    assert a["b"].value is None and a["b"].field_type == FieldType.NOT_FOUND and a["b"].reason == "no value given"
    assert a["c"].value is None and a["c"].url is None and a["c"].quote is None and a["c"].reason == "nothing"
    assert a["d"].field_type == FieldType.NOT_FOUND and a["d"].value is None
    assert a["e"].field_type == FieldType.NOT_FOUND and a["e"].reason == "basis"
    assert a["f"].reason == "not found"
    assert a["g"].value == 5 and a["g"].url is None and a["g"].quote is None
    assert a["h"].field_type == FieldType.NOT_FOUND and a["h"].reason == "missing from submission"
    assert sub.note == "premise wrong"
    assert list(a) == list("abcdefgh")


def test_dup_key_normalises():
    k1 = tools.dup_key("Anthropic CEO?", "standard", None, None, ["b.com", "a.com"], None)
    k2 = tools.dup_key("ceo anthropic", "standard", None, None, ["a.com", "b.com"], None)
    assert k1 == k2
    assert k1 != tools.dup_key("ceo anthropic", "deep", None, None, ["a.com", "b.com"], None)
    assert tools.is_near_duplicate(k1, {k1: "t"}) == "t" and tools.is_near_duplicate("z", {}) is None


def _unions(schema) -> int:
    """Union-typed parameters as the API counts them: type arrays or anyOf."""
    n = 0
    if isinstance(schema, dict):
        if isinstance(schema.get("type"), list) or "anyOf" in schema:
            n += 1
        for v in schema.values():
            n += _unions(v)
    elif isinstance(schema, list):
        for v in schema:
            n += _unions(v)
    return n


def test_strict_tools_stay_under_the_union_limit():
    from lagent.cli import load_tasks, params_for_task
    for t in load_tasks("A") + load_tasks("probe2"):
        defs = tools.tool_list(params_for_task(t, "low"))
        assert sum(_unions(d["input_schema"]) for d in defs if d.get("strict")) <= tools.MAX_STRICT_UNIONS
    many = RunParams("q", Effort.LOW, {"type": "object", "properties": {f"f{i}": {"type": "string"} for i in range(20)}})
    sub_tool = tools.submit_tool(many)
    assert sub_tool["strict"] is False
    assert sum(_unions(d["input_schema"]) for d in tools.tool_list(many) if d.get("strict")) <= tools.MAX_STRICT_UNIONS
