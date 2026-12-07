from datetime import date
from types import SimpleNamespace

from lagent.config import TIERS
from lagent.context import LoopState, SearchRecord
from lagent.gate import check_submission, is_current, is_primary, looks_non_english
from lagent.ledger import Ledger
from lagent.pages import PageStore
from lagent.trace import Tracer
from lagent.types import FieldAnswer, FieldType, Submission

TODAY = date(2026, 12, 6)


def make_ctx(query="What is the revenue of X?", effort="low"):
    tier = TIERS[effort]
    return SimpleNamespace(params=SimpleNamespace(query=query), tier=tier, ledger=Ledger(tier),
                           state=LoopState(), today=TODAY, store=PageStore(), tracer=Tracer("t", keep=True))


def sub(*types):
    return Submission({f"f{i}": FieldAnswer(field=f"f{i}", field_type=t)
                       for i, t in enumerate(types)})


NF = FieldType.NOT_FOUND
OK = FieldType.SOURCED


def rec(seeded):
    return SearchRecord(query="q", depth="standard", from_date=None, include_domains=None,
                        urls=[], seeded=seeded)


def keys(res):
    return [k for k, _ in res]


def test_is_current():
    assert is_current("Who is the current CEO of X?")
    assert is_current("Quelle est la dernière version")
    assert is_current("As of today, who leads X")
    assert not is_current("Who founded X in 1998?")
    assert not is_current("knowledge")  # 'now' inside a word


def test_looks_non_english():
    assert looks_non_english("Qui est le maire de Paris")
    assert looks_non_english("Café Müller")
    assert not looks_non_english("Who is the CEO of the company")
    assert not looks_non_english("Where is the bakery")


def test_rewrite_only_seeded():
    ctx = make_ctx()
    ctx.state.searches = [rec(True)]
    assert keys(check_submission(sub(NF), ctx)) == ["t7_rewrite"]
    ctx.state.searches.append(rec(False))
    assert check_submission(sub(NF), ctx) == []


def test_rewrite_language_clause():
    ctx = make_ctx("Quelle est la forme juridique de la société")
    ctx.state.searches = [rec(True)]
    msg = check_submission(sub(NF), ctx)[0][1]
    assert msg.endswith("as short keywords in the task's language and in English.")
    ctx = make_ctx("What is the legal form of X?")
    ctx.state.searches = [rec(True)]
    assert check_submission(sub(NF), ctx)[0][1].endswith("as short keywords.")


def test_primary_tiers():
    ctx = make_ctx(effort="low")
    ctx.state.searches = [rec(False)]
    assert check_submission(sub(NF), ctx) == []
    for effort in ("medium", "high"):
        ctx = make_ctx(effort=effort)
        ctx.state.searches = [rec(False)]
        assert keys(check_submission(sub(NF), ctx)) == ["t7_primary"]
        ctx.state.primary_query_done = True
        assert check_submission(sub(NF), ctx) == []


def test_dated():
    q = "Who is the current CEO of X?"
    ctx = make_ctx(q)
    res = check_submission(sub(OK), ctx)
    assert keys(res) == ["t4_dated"]
    assert "from_date 2025-12-06 " in res[0][1]
    ctx.state.dated_search_done = True
    assert check_submission(sub(OK), ctx) == []
    assert check_submission(sub(OK), make_ctx("Who founded X?")) == []
    ctx = make_ctx(q)
    ctx.state.searches = [rec(False)]
    assert check_submission(sub(NF), ctx) == []


def test_used_keys_skipped():
    ctx = make_ctx("Who is the current CEO of X?", effort="medium")
    ctx.state.searches = [rec(True)]
    assert keys(check_submission(sub(NF, OK), ctx)) == ["t7_rewrite", "t7_primary", "t4_dated"]
    ctx.state.pushbacks_used = {"t7_rewrite", "t4_dated"}
    assert keys(check_submission(sub(NF, OK), ctx)) == ["t7_primary"]


def test_early_returns():
    ctx = make_ctx("Who is the current CEO of X?")
    ctx.state.final = True
    assert check_submission(sub(OK), ctx) == []

    ctx = make_ctx("Who is the current CEO of X?")
    ctx.ledger.searches = ctx.tier.max_searches
    assert check_submission(sub(OK), ctx) == []

    ctx = make_ctx("Who is the current CEO of X?")
    ctx.ledger.turns = ctx.tier.max_turns - 1
    assert ctx.ledger.must_stop()
    assert check_submission(sub(OK), ctx) == []


def sub_urls(*pairs):
    """pairs of (field_type, url)."""
    return Submission({f"f{i}": FieldAnswer(field=f"f{i}", field_type=t, url=u)
                       for i, (t, u) in enumerate(pairs)})


def test_is_primary():
    q = "Who is the CFO of Shopify"
    assert is_primary("https://www.sec.gov/Archives/edgar/data/1/10k.htm", q)
    assert is_primary("https://www.shopify.com/investors", q)
    assert is_primary("https://investor.anthropic.com/x", q)
    assert not is_primary("https://startupcfo.ca/who-is", q)
    assert is_primary("https://www.insee.fr/fr/statistiques", q)
    assert not is_primary("https://en.wikipedia.org/wiki/X", q)
    assert is_primary("https://www.bbc.co.uk/news", "Latest headline from BBC")
    assert not is_primary("https://fortune.com/x", "Who is the CFO of Datadog")


BAD = "https://startupcfo.ca/who-is"
GOOD = "https://www.shopify.com/investors"


def test_confirm_high_only():
    q = "Who is the CFO of Shopify"
    ctx = make_ctx(q, effort="high")
    assert keys(check_submission(sub_urls((OK, BAD)), ctx)) == ["t4_confirm"]
    for effort in ("low", "medium"):
        assert check_submission(sub_urls((OK, BAD)), make_ctx(q, effort=effort)) == []


def test_confirm_not_when_primary_or_other_types():
    q = "Who is the CFO of Shopify"
    assert check_submission(sub_urls((OK, GOOD)), make_ctx(q, effort="high")) == []
    est = sub_urls((FieldType.ESTIMATE, BAD), (NF, BAD))
    assert "t4_confirm" not in keys(check_submission(est, make_ctx(q, effort="high")))


def test_confirm_skipped_and_names_only_weak_fields():
    q = "Who is the CFO of Shopify"
    s = sub_urls((OK, GOOD), (OK, BAD), (OK, BAD))
    ctx = make_ctx(q, effort="high")
    msg = check_submission(s, ctx)[0][1]
    assert msg.startswith("Confirm f1, f2 from a primary source")
    assert "f0" not in msg
    ctx.state.pushbacks_used = {"t4_confirm"}
    assert check_submission(s, ctx) == []


# ---------------------------------------------------------------- decision 29: a recent cited source meets T4

CEO_Q = "Who is the current CEO of Apple?"
NEWS = "https://www.apple.com/newsroom/2026/04/ternus-ceo"


def test_recent_cited_source_meets_dated_check():
    ctx = make_ctx(CEO_Q)
    ctx.store.add_snippet(NEWS, "John Ternus to become CEO", "2026-04-20T13:00:00Z")
    assert check_submission(sub_urls((OK, NEWS)), ctx) == []
    gates = [e for e in ctx.tracer.events if e["kind"] == "gate"]
    assert gates == [gates[0]] and gates[0]["t4_met_by"] == "cited_source_dated"
    assert gates[0]["url"] == NEWS and gates[0]["published"] == "2026-04-20"


def test_stale_undated_or_uncited_source_still_pushes_back():
    old = make_ctx(CEO_Q)
    old.store.add_snippet(NEWS, "x", "2025-12-05")               # one day past 12 months
    assert keys(check_submission(sub_urls((OK, NEWS)), old)) == ["t4_dated"]
    edge = make_ctx(CEO_Q)
    edge.store.add_snippet(NEWS, "x", "2025-12-06")              # exactly 12 months: counts
    assert check_submission(sub_urls((OK, NEWS)), edge) == []
    undated = make_ctx(CEO_Q)
    undated.store.add_snippet(NEWS, "x", None)
    assert keys(check_submission(sub_urls((OK, NEWS)), undated)) == ["t4_dated"]
    uncited = make_ctx(CEO_Q)                                    # a recent page seen but not cited
    uncited.store.add_snippet("https://news.example/recent", "x", "2026-11-30")
    assert keys(check_submission(sub_urls((OK, NEWS)), uncited)) == ["t4_dated"]
    bad = make_ctx(CEO_Q)
    bad.store.add_snippet(NEWS, "x", "not a date")
    assert keys(check_submission(sub_urls((OK, NEWS)), bad)) == ["t4_dated"]


def test_one_recent_source_among_several_is_enough():
    ctx = make_ctx(CEO_Q)
    ctx.store.add_snippet("https://old.example/a", "x", "2019-01-01")
    ctx.store.add_snippet(NEWS, "x", "2026-11-17")
    assert check_submission(sub_urls((OK, "https://old.example/a"), (OK, NEWS)), ctx) == []


def test_not_found_field_url_does_not_count():
    ctx = make_ctx(CEO_Q)
    ctx.store.add_snippet(NEWS, "x", "2026-11-17")
    s = sub_urls((NF, NEWS), (OK, "https://old.example/a"))
    assert "t4_dated" in keys(check_submission(s, ctx))


def test_store_keeps_newest_date_per_url():
    st = PageStore()
    st.add_snippet("https://www.a.example/x/", "s", "2026-01-01")
    st.add_snippet("https://a.example/x", "s", "2025-01-01")
    assert st.published("https://a.example/x") == date(2026, 1, 1)
    assert st.published("https://never.example") is None


def test_row_run_reads_current_from_the_table_instructions():
    ctx = make_ctx("Hormel Foods, HRL: ceo, ceo since")
    assert check_submission(sub(OK), ctx) == []
    ctx = make_ctx("Hormel Foods, HRL: ceo, ceo since")
    ctx.params.instructions = "For each company in the input, give its current chief executive officer"
    assert keys(check_submission(sub(OK), ctx)) == ["t4_dated"]
