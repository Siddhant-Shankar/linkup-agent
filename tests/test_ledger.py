"""Ledger budget rules (decision 27, T8) and the cost functions in config."""
import asyncio
from decimal import Decimal
from types import SimpleNamespace

import pytest

from lagent.config import claude_cost, linkup_cost, row_tier, table_cap, tier_for
from lagent.ledger import Ledger
from lagent.trace import Tracer

D = Decimal


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def advance(self, s):
        self.now += s


def make(effort="low", cap=None):
    clock = Clock()
    tracer = Tracer("t", keep=True)
    return Ledger(tier_for(effort), cap=cap, tracer=tracer, clock=clock), clock, tracer


def budget_events(tracer):
    return [e for e in tracer.events if e["kind"] == "budget"]


# ---- admit_linkup ----
def test_admit_search_counts_and_charges():
    led, _, _ = make()
    assert led.admit_linkup("search") is None
    assert led.searches == 1 and led.deep == 0
    assert led.linkup_usd == D("0.005")
    assert led.spent == D("0.005")


def test_admit_fetch_counts_and_charges():
    led, _, _ = make()
    assert led.admit_linkup("fetch") is None
    assert led.fetches == 1 and led.searches == 0
    assert led.linkup_usd == D("0.001")
    assert led.admit_linkup("fetch", render_js=True) is None
    assert led.linkup_usd == D("0.006")


def test_admit_deep_search_counts_deep():
    led, _, _ = make("medium")
    assert led.admit_linkup("search", depth="deep") is None
    assert (led.searches, led.deep) == (1, 1)
    assert led.linkup_usd == D("0.05")


def test_search_count_refusal():
    led, _, tr = make()
    for _ in range(3):
        assert led.admit_linkup("search") is None
    before = (led.searches, led.linkup_usd)
    assert led.admit_linkup("search") == "search_count"
    assert (led.searches, led.linkup_usd) == before
    ev = budget_events(tr)
    assert len(ev) == 1 and ev[0]["cap_hit"] == "search_count"


def test_deep_count_refusal_at_low():
    led, _, tr = make()
    assert led.admit_linkup("search", depth="deep") == "deep_count"
    assert (led.searches, led.deep, led.linkup_usd) == (0, 0, D(0))
    ev = budget_events(tr)
    assert len(ev) == 1 and ev[0]["cap_hit"] == "deep_count"


def test_deep_count_refusal_past_max_deep_at_medium():
    led, _, _ = make("medium")
    assert led.admit_linkup("search", depth="deep") is None
    assert led.admit_linkup("search", depth="deep") == "deep_count"
    assert (led.searches, led.deep) == (1, 1)


def test_fetch_count_refusal():
    led, _, tr = make()
    assert led.admit_linkup("fetch") is None
    assert led.admit_linkup("fetch") is None
    before = (led.fetches, led.linkup_usd)
    assert led.admit_linkup("fetch") == "fetch_count"
    assert (led.fetches, led.linkup_usd) == before
    ev = budget_events(tr)
    assert len(ev) == 1 and ev[0]["cap_hit"] == "fetch_count"


def test_time_refusal_at_85_percent():
    led, clock, tr = make()  # low: 30 s, so 25.5 s
    clock.advance(25.4)
    assert led.admit_linkup("search") is None
    clock.advance(0.2)  # 25.6
    before = (led.searches, led.fetches, led.linkup_usd)
    assert led.admit_linkup("search") == "time"
    assert led.admit_linkup("fetch") == "time"
    assert (led.searches, led.fetches, led.linkup_usd) == before
    ev = budget_events(tr)
    assert len(ev) == 2 and all(e["cap_hit"] == "time" for e in ev)


def test_usd_refusal_respects_reserve():
    led, _, tr = make(cap=D("0.008"))  # cap - reserve = 0.007
    assert led.admit_linkup("search") is None  # 0.005
    before = (led.searches, led.linkup_usd)
    assert led.admit_linkup("search") == "usd"  # 0.010 > 0.007
    assert (led.searches, led.linkup_usd) == before
    # a cheaper fetch still fits: 0.005 + 0.001 <= 0.007
    assert led.admit_linkup("fetch") is None
    ev = budget_events(tr)
    assert len(ev) == 1 and ev[0]["cap_hit"] == "usd"
    assert led.refusals == ["usd"]


def test_refund_restores_counts_and_dollars():
    led, _, _ = make("medium")
    led.admit_linkup("search", depth="deep")
    led.admit_linkup("search")
    led.admit_linkup("fetch", render_js=True)
    led.refund_linkup("search", depth="deep")
    led.refund_linkup("fetch", render_js=True)
    assert (led.searches, led.deep, led.fetches) == (1, 0, 0)
    assert led.linkup_usd == D("0.005")
    led.refund_linkup("search")
    assert (led.searches, led.linkup_usd) == (0, D(0))


# ---- Claude side ----
def test_charge_llm_main_sets_reserve():
    led, _, _ = make()
    assert led.reserve == D("0.001")
    led.charge_llm(D("0.01"), main=True)
    assert led.reserve == D("0.015")
    assert led.llm_usd == D("0.01")
    # small cost: floor at the tier reserve
    led2, _, _ = make()
    led2.charge_llm(D("0.0001"), main=True)
    assert led2.reserve == D("0.001")


def test_charge_llm_uses_next_turn_estimate():
    led, _, _ = make("medium")
    led.charge_llm(D("0.024"), main=True, next_estimate=D("0.010"))
    assert led.reserve == D("0.015")  # 1.5 x the cache-read estimate, not 1.5 x the cache-writing turn
    assert led.llm_usd == D("0.024")


def test_charge_llm_not_main_leaves_reserve():
    led, _, _ = make()
    led.charge_llm(D("0.01"), main=False)
    assert led.reserve == D("0.001")
    assert led.spent == D("0.01")


def test_admit_llm_non_final_keeps_reserve():
    led, _, tr = make()  # cap 0.025, reserve 0.001 -> limit 0.024
    assert led.admit_llm(D("0.024")) is True
    assert budget_events(tr) == []
    assert led.admit_llm(D("0.0241")) is False
    ev = budget_events(tr)
    assert len(ev) == 1 and ev[0]["cap_hit"] == "usd" and ev[0]["call"] == "llm"


def test_admit_llm_counts_spent():
    led, _, _ = make()
    led.admit_linkup("search")  # 0.005
    assert led.admit_llm(D("0.019")) is True
    assert led.admit_llm(D("0.0191")) is False


def test_admit_llm_final_may_use_reserve_but_not_cap():
    led, _, tr = make()
    assert led.admit_llm(D("0.025"), final=True) is True
    assert led.admit_llm(D("0.0251"), final=True) is False
    ev = budget_events(tr)
    assert len(ev) == 1 and ev[0]["cap_hit"] == "usd"


# ---- near_limit ----
def test_near_limit_fresh_false():
    led, _, _ = make()
    assert led.near_limit() is False


def test_near_limit_searches():
    led, _, _ = make()  # 0.8 * 3 = 2.4
    led.searches = 2
    assert led.near_limit() is False
    led.searches = 3
    assert led.near_limit() is True


def test_near_limit_fetches():
    led, _, _ = make()  # 0.8 * 2 = 1.6
    led.fetches = 1
    assert led.near_limit() is False
    led.fetches = 2
    assert led.near_limit() is True


def test_near_limit_turns():
    led, _, _ = make()  # 0.8 * 4 = 3.2
    led.turns = 3
    assert led.near_limit() is False
    led.turns = 4
    assert led.near_limit() is True


def test_near_limit_dollars():
    led, _, _ = make()  # 0.8 * 0.025 = 0.020
    led.charge_llm(D("0.0199"))
    assert led.near_limit() is False
    led.charge_llm(D("0.0001"))
    assert led.near_limit() is True


def test_near_limit_time():
    led, clock, _ = make()  # 24 s
    clock.advance(23.9)
    assert led.near_limit() is False
    clock.advance(0.1)
    assert led.near_limit() is True


# ---- must_stop ----
def test_must_stop_fresh_false():
    led, _, _ = make()
    assert led.must_stop() is False


def test_must_stop_turns():
    led, _, _ = make()  # max_turns 4
    led.turns = 2
    assert led.must_stop() is False
    led.turns = 3
    assert led.must_stop() is True


def test_must_stop_time():
    led, clock, _ = make()
    clock.advance(25.4)
    assert led.must_stop() is False
    clock.advance(0.1)  # 25.5
    assert led.must_stop() is True


def test_must_stop_when_another_normal_turn_would_touch_the_reserve():
    led, _, _ = make()  # reserve 0.001: a normal turn needs about 2x reserve left
    led.charge_llm(D("0.023"))  # left 0.0020
    assert led.must_stop() is False
    assert led.admit_llm(led.reserve) is True
    led.charge_llm(D("0.0001"), held=led.reserve)  # left 0.0019 < 0.002
    assert led.must_stop() is True
    assert led.admit_llm(led.reserve) is False           # a normal turn would be refused...
    assert led.admit_llm(led.reserve, final=True) is True  # ...but the final turn fits


def test_must_stop_uses_raised_reserve():
    led, _, _ = make("medium")  # cap 0.10
    led.charge_llm(D("0.05"), main=True)  # reserve 0.075, left 0.05
    assert led.must_stop() is True


# ---- left ----
def test_left_fresh_low():
    led, _, _ = make()
    assert led.left() == {
        "usd": D("0.0250"), "searches": 3, "deep_searches": 0,
        "fetches": 2, "turns": 4, "seconds": 30,
    }


def test_left_tracks_use():
    led, clock, _ = make()
    led.admit_linkup("search")
    led.admit_linkup("fetch")
    led.turns = 1
    clock.advance(10.5)
    assert led.left() == {
        "usd": D("0.0190"), "searches": 2, "deep_searches": 0,
        "fetches": 1, "turns": 3, "seconds": 19,
    }


def test_left_never_negative():
    led, clock, _ = make()
    led.charge_llm(D("1"))
    led.searches, led.fetches, led.deep, led.turns = 10, 10, 5, 10
    clock.advance(500)
    assert led.left() == {
        "usd": D("0.0000"), "searches": 0, "deep_searches": 0,
        "fetches": 0, "turns": 0, "seconds": 0,
    }


# ---- config cost functions ----
def test_claude_cost_haiku():
    # Per-million rates, exercised at <= 100K prompt tokens (1M tokens would hit the long-prompt rate).
    assert claude_cost("claude-haiku-5-5", 100_000, 0) == D("0.01")      # $0.10 / M
    assert claude_cost("claude-haiku-5-5", 0, 1_000_000) == D("0.50")    # output has no prompt tokens
    assert claude_cost("claude-haiku-5-5", 0, 0, cache_read=100_000) == D("0.001")   # $0.01 / M
    assert claude_cost("claude-haiku-5-5", 0, 0, cache_write=100_000) == D("0.0125")  # $0.125 / M
    assert claude_cost("claude-haiku-5-5", 0, 0) == D(0)


def test_claude_cost_haiku_combined():
    got = claude_cost("claude-haiku-5-5", 10_000, 2_000, cache_read=5_000, cache_write=1_000)
    want = (D(10_000) * D("0.10") + D(2_000) * D("0.50")
            + D(5_000) * D("0.01") + D(1_000) * D("0.125")) / D(1_000_000)
    assert got == want


def test_claude_cost_haiku_long_prompt_rate():
    # 100,000 tokens exactly is not "over"; the standard rate applies.
    assert claude_cost("claude-haiku-5-5", 100_000, 0) == D("0.01")
    # Over 100K prompt tokens: $0.50 in / $2.50 out.
    assert claude_cost("claude-haiku-5-5", 100_001, 0) == D(100_001) * D("0.50") / D(1_000_000)
    assert claude_cost("claude-haiku-5-5", 200_000, 1_000_000) == D("0.10") + D("2.50")


def test_claude_cost_haiku_long_counts_cache_tokens_in_prompt():
    got = claude_cost("claude-haiku-5-5", 50_000, 0, cache_read=60_000)
    want = (D(50_000) * D("0.50") + D(60_000) * D("0.05")) / D(1_000_000)
    assert got == want


def test_claude_cost_sonnet_and_opus_input():
    assert claude_cost("claude-sonnet-5-5", 1_000_000, 0) == D("2")
    assert claude_cost("claude-opus-5-5", 1_000_000, 0) == D("4")
    assert claude_cost("claude-sonnet-5-5", 0, 1_000_000) == D("10")
    assert claude_cost("claude-opus-5-5", 0, 1_000_000) == D("20")


def test_claude_cost_no_long_rate_for_other_models():
    assert claude_cost("claude-sonnet-5-5", 500_000, 0) == D("1")


def test_linkup_cost():
    assert linkup_cost("search") == D("0.005")
    assert linkup_cost("search", "standard") == D("0.005")
    assert linkup_cost("search", "deep") == D("0.05")
    assert linkup_cost("fetch") == D("0.001")
    assert linkup_cost("fetch", render_js=True) == D("0.005")


def test_table_cap():
    assert table_cap("low") == D("0.05")
    assert table_cap("medium") == D("0.20")
    assert table_cap("high") == D("1.00")


# ---- held estimates ----
def test_held_estimate_counts_against_second_admission():
    led, _, _ = make()  # limit 0.024
    assert led.admit_llm(D("0.015")) is True
    assert led.held == D("0.015")
    assert led.committed() == D("0.015")
    assert led.admit_llm(D("0.010")) is False
    assert led.held == D("0.015")
    assert led.spent == D(0)


def test_charge_llm_with_held_releases_it():
    led, _, _ = make()
    led.admit_llm(D("0.015"))
    led.charge_llm(D("0.012"), held=D("0.015"))
    assert led.held == D(0)
    assert led.spent == D("0.012") and led.llm_usd == D("0.012")


def test_release_llm_releases_hold():
    led, _, _ = make()
    led.admit_llm(D("0.015"))
    led.release_llm(D("0.015"))
    assert led.held == D(0) and led.spent == D(0)
    assert led.admit_llm(D("0.024")) is True


def test_usd_left_and_left_include_held():
    led, _, _ = make()
    led.admit_llm(D("0.010"))
    assert led.usd_left() == D("0.015")
    assert led.left()["usd"] == D("0.0150")


def test_near_limit_counts_held():
    led, _, _ = make()
    led.admit_llm(D("0.020"))
    assert led.near_limit() is True


def test_linkup_refused_while_held_fills_cap():
    led, _, tr = make()
    assert led.admit_llm(D("0.021")) is True
    assert led.admit_linkup("search") == "usd"  # 0.021 + 0.005 > 0.024
    assert led.linkup_usd == D(0) and led.searches == 0
    assert budget_events(tr)[-1]["cap_hit"] == "usd"


class _Usage(SimpleNamespace):
    pass


def _llm(create):
    from lagent.llm import LLM
    led, _, tr = make("medium")
    client = SimpleNamespace(messages=SimpleNamespace(create=create))
    return LLM(led, tr, client=client), led


def test_llm_turn_releases_hold_when_client_raises():
    async def boom(**kw):
        raise RuntimeError("api down")

    llm, led = _llm(boom)
    with pytest.raises(RuntimeError):
        asyncio.run(llm.turn(model="claude-haiku-5-5", effort="low", messages=[], max_tokens=10))
    assert led.held == D(0) and led.spent == D(0)


def test_llm_turn_success_leaves_no_hold():
    async def ok(**kw):
        return SimpleNamespace(
            content=[], stop_reason="end_turn", stop_details=None,
            usage=SimpleNamespace(input_tokens=1000, output_tokens=100,
                                  cache_read_input_tokens=0, cache_creation_input_tokens=0))

    llm, led = _llm(ok)
    asyncio.run(llm.turn(model="claude-haiku-5-5", effort="low", messages=[], max_tokens=10, main=True))
    assert led.held == D(0)
    assert led.llm_usd > 0 and led.spent == led.llm_usd


# ---- child ledgers ----
def make_table(effort="medium"):
    clock = Clock()
    tracer = Tracer("t", keep=True)
    parent = Ledger(tier_for(effort), cap=table_cap(effort), tracer=tracer, clock=clock)
    return parent, clock, tracer


def test_child_has_own_count_caps():
    parent, _, _ = make_table()
    child = parent.child(row_tier("low"))
    assert child.admit_linkup("search") is None
    assert child.admit_linkup("search") == "search_count"  # row tier allows 1; parent (medium) would allow
    assert parent.searches == 1 and child.searches == 1
    assert parent.admit_linkup("search") is None


def test_child_dollars_land_in_child_and_parent():
    parent, _, _ = make_table()
    child = parent.child(row_tier("low"))
    child.admit_linkup("search")
    child.charge_llm(D("0.01"))
    assert child.linkup_usd == D("0.005") and child.llm_usd == D("0.01")
    assert child.own_spent == D("0.015")
    assert parent.linkup_usd == D("0.005") and parent.llm_usd == D("0.01")
    parent.admit_linkup("fetch")
    assert child.own_spent == D("0.015")
    assert parent.spent == D("0.016") == child.spent
    assert parent.turns == 0


def test_child_main_charge_sets_child_reserve_only():
    parent, _, _ = make_table()
    child = parent.child(row_tier("low"))
    child.charge_llm(D("0.01"), main=True)
    assert child.reserve == D("0.015")
    assert parent.reserve == parent.tier.reserve_usd


def test_child_refund_flows_to_both():
    parent, _, _ = make_table()
    child = parent.child(row_tier("medium"))
    child.admit_linkup("fetch", render_js=True)
    assert (parent.fetches, child.fetches) == (1, 1)
    child.refund_linkup("fetch", render_js=True)
    assert (parent.fetches, child.fetches) == (0, 0)
    assert parent.linkup_usd == D(0) and child.linkup_usd == D(0)


def test_child_held_goes_to_parent():
    parent, _, _ = make_table()
    child = parent.child(row_tier("low"))
    assert child.admit_llm(D("0.01")) is True
    assert parent.held == D("0.01") and child.held == D("0.01")
    child.charge_llm(D("0.008"), held=D("0.01"))
    assert parent.held == D(0) and parent.spent == D("0.008")


def test_two_children_cannot_commit_past_parent_cap():
    parent = Ledger(tier_for("low"), cap=D("0.05"), tracer=Tracer("t", keep=True), clock=Clock())
    a = parent.child(row_tier("low"))
    b = parent.child(row_tier("low"))
    limit = D("0.05") - a.reserve
    assert a.admit_llm(limit - D("0.001")) is True   # A holds almost everything
    assert b.admit_llm(D("0.002")) is False
    assert b.admit_linkup("search") == "usd"
    assert parent.committed() <= parent.cap


def test_child_refused_when_sibling_used_the_money():
    parent = Ledger(tier_for("low"), cap=D("0.02"), tracer=Tracer("t", keep=True), clock=Clock())
    a = parent.child(row_tier("low"))
    b = parent.child(row_tier("low"))
    a.charge_llm(D("0.018"))
    assert b.admit_linkup("search") == "usd"
    assert b.usd_left() == D("0.002")


def test_parent_clock_makes_child_refuse():
    parent, clock, _ = make_table("low")  # parent 30 s -> 25.5 s
    child = parent.child(row_tier("medium"))  # own clock 60 s
    assert child.admit_linkup("search") is None
    assert child.must_stop() is False
    clock.advance(25.6)
    assert child.admit_linkup("search") == "time"
    assert child.must_stop() is True


def test_child_left_usd_matches_parent():
    parent, _, _ = make_table()
    child = parent.child(row_tier("low"))
    child.admit_linkup("search")
    child.admit_llm(D("0.01"))
    assert child.left()["usd"] == parent.left()["usd"]
    assert child.usd_left() == parent.usd_left()


def test_child_uses_parent_tracer_by_default():
    parent, _, tr = make_table()
    child = parent.child(row_tier("low"))
    child.admit_linkup("search")
    child.admit_linkup("search")
    assert [e["cap_hit"] for e in budget_events(tr)] == ["search_count"]
