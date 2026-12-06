from datetime import date
from types import SimpleNamespace

from lagent.config import TIERS
from lagent.context import LoopState, SearchRecord
from lagent.gate import check_submission, is_current, looks_non_english
from lagent.ledger import Ledger
from lagent.types import FieldAnswer, FieldType, Submission

TODAY = date(2026, 12, 6)


def make_ctx(query="What is the revenue of X?", effort="low"):
    tier = TIERS[effort]
    return SimpleNamespace(params=SimpleNamespace(query=query), tier=tier, ledger=Ledger(tier),
                           state=LoopState(), today=TODAY)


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
