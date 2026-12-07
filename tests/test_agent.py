"""agent.run and agent.loop end to end, offline: a scripted fake Claude client and a fake Linkup.

Each test scripts the model's turns as tool_use / text blocks and checks what the loop does with
them: the seed search, parallel tool results in one message, the gate's push-backs, the verifier
and its repair turn, the final turn, budget refusals, failures, and the trace's cost invariant.
"""
import asyncio
import copy
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import anthropic
import httpx
import pytest

from lagent import agent, prompts
from lagent.linkup import LinkupError, SearchResult
from lagent.types import Hit

TODAY = date(2026, 12, 6)
QUERY = "Who is the CEO of Anthropic?"
CURRENT_Q = "Who is the current CEO of Anthropic?"
SCHEMA = {"type": "object", "properties": {"ceo": {"type": ["string", "null"]}},
          "required": ["ceo"], "additionalProperties": False}

URL = "https://www.anthropic.com/company"
SNIPPET = "Dario Amodei is the co-founder and Chief Executive Officer of Anthropic, an AI safety company."
QUOTE = "Dario Amodei is the co-founder and Chief Executive Officer of Anthropic"


# ---------------------------------------------------------------- fakes

def usage(inp=1000, out=100, read=0, write=0):
    return SimpleNamespace(input_tokens=inp, output_tokens=out,
                           cache_read_input_tokens=read, cache_creation_input_tokens=write)


def tool(name, id, **inp):
    return SimpleNamespace(type="tool_use", id=id, name=name, input=inp)


def text(t):
    return SimpleNamespace(type="text", text=t)


def resp(*blocks, stop=None, u=None):
    stop = stop or ("tool_use" if any(b.type == "tool_use" for b in blocks) else "end_turn")
    return SimpleNamespace(content=list(blocks), stop_reason=stop, usage=u or usage(), stop_details=None)


def search(id, query="anthropic ceo", from_date="", include=()):
    return tool("search", id, query=query, depth="standard", from_date=from_date, to_date="",
                include_domains=list(include), exclude_domains=[])


def answer(value=None, url="", quote="", field_type="sourced", reason=""):
    return {"value": value, "field_type": field_type, "url": url, "quote": quote, "reason": reason}


def submit(id="s1", note="", **answers):
    return tool("submit_answer", id, answers=answers, note=note)


GOOD = dict(ceo=answer("Dario Amodei", URL, QUOTE))
NOT_FOUND = dict(ceo=answer(field_type="not_found", reason="no source states it"))


class FakeMessages:
    def __init__(self, script):
        self.script = list(script)
        self.calls: list[dict] = []

    async def create(self, **kw):
        self.calls.append({**kw, "messages": copy.copy(kw["messages"])})   # snapshot: the loop appends
        if not self.script:
            raise AssertionError("the loop made more Claude calls than the test scripted")
        nxt = self.script.pop(0)
        if isinstance(nxt, BaseException):
            raise nxt
        return nxt


class FakeClaude:
    def __init__(self, *script):
        self.messages = FakeMessages(script)


class FakeLinkup:
    def __init__(self, hits=None, fail=False):
        self.hits = hits if hits is not None else [Hit(URL, "Company", SNIPPET, None)]
        self.fail = fail
        self.searches: list[dict] = []

    async def search(self, query, depth="standard", **kw):
        self.searches.append({"query": query, "depth": depth, **kw})
        if self.fail:
            raise LinkupError("linkup down")
        return SearchResult(hits=self.hits, ms=1)

    async def fetch(self, url, render_js=False):
        raise AssertionError("no fetch is scripted in these tests")


def go(claude, linkup=None, query=QUERY, effort="low", cap=None, schema=SCHEMA):
    events: list[dict] = []
    params = {"query": query, "effort": effort, "outputSchema": schema}
    res = asyncio.run(agent.run(params, events.append, anthropic_client=claude,
                                linkup=linkup or FakeLinkup(), today=TODAY, cap=cap))
    return res, events


def kinds(events, kind):
    return [e for e in events if e["kind"] == kind]


def last_user(call):
    return call["messages"][-1]


# ---------------------------------------------------------------- happy paths

def test_seed_search_then_submit():
    claude, lk = FakeClaude(resp(submit(**GOOD))), FakeLinkup()
    res, ev = go(claude, lk)
    assert res["status"] == "completed" and res["stopReason"] == "schema_satisfied"
    assert res["output"]["structured"] == {"ceo": "Dario Amodei"}
    assert res["citations"]["ceo"]["citation_status"] == "verified"
    assert res["validation"]["valid"]
    # The question as typed is the first search, run by code before the model starts.
    assert lk.searches[0]["query"] == QUERY and lk.searches[0]["depth"] == "standard"
    first = claude.messages.calls[0]
    assert first["model"] == "claude-haiku-5-5" and first["output_config"] == {"effort": "low"}
    assert first["cache_control"] == {"type": "ephemeral"} and "tool_choice" not in first
    assert [t["name"] for t in first["tools"]] == ["search", "fetch", "submit_answer"]
    msg = first["messages"][0]["content"]
    assert msg.startswith(f"Today is {TODAY.isoformat()}.") and SNIPPET in msg
    assert res["usage"]["searches"] == 1 and res["budget"]["turns"] == 1


def test_parallel_tool_calls_come_back_in_one_message_in_call_order():
    lk = FakeLinkup()
    claude = FakeClaude(
        resp(search("a", "anthropic chief executive"), search("b", "anthropic leadership")),
        resp(submit(**GOOD)))
    res, ev = go(claude, lk)
    assert res["status"] == "completed"
    msgs = claude.messages.calls[1]["messages"]
    # 3 of 3 searches used is past 80% of the cap, so a WRAP_UP system message follows the results.
    assert msgs[-1] == {"role": "system", "content": prompts.WRAP_UP}
    content = msgs[-2]["content"]
    assert [c["tool_use_id"] for c in content[:2]] == ["a", "b"]
    assert all(c["type"] == "tool_result" and not c["is_error"] for c in content[:2])
    assert content[2]["type"] == "text" and content[2]["text"].startswith("[Budget left: $")
    assert res["usage"]["searches"] == 3 and len(lk.searches) == 3
    # The second turn re-sends the whole conversation, the assistant turn kept as returned.
    assert [m["role"] for m in msgs] == ["user", "assistant", "user", "system"]


def test_duplicate_search_is_free_and_not_sent_to_linkup():
    lk = FakeLinkup()
    claude = FakeClaude(resp(search("a", QUERY)), resp(submit(**GOOD)))
    res, _ = go(claude, lk)
    assert len(lk.searches) == 1 and res["usage"]["searches"] == 1
    assert last_user(claude.messages.calls[1])["content"][0]["content"].startswith("(Same as an earlier search")


# ---------------------------------------------------------------- turns that are not a submit

def test_text_turn_gets_one_nudge_then_submit():
    claude = FakeClaude(resp(text("Thinking out loud.")), resp(submit(**GOOD)))
    res, _ = go(claude)
    assert res["output"]["structured"] == {"ceo": "Dario Amodei"}
    assert last_user(claude.messages.calls[1]) == {"role": "user", "content": prompts.NUDGE}


def test_two_text_turns_end_all_null():
    claude = FakeClaude(resp(text("hmm")), resp(text("still nothing")))
    res, _ = go(claude)
    assert res["status"] == "completed"
    assert res["output"]["structured"] == {"ceo": None}
    assert res["citations"]["ceo"]["reason"] == "no answer submitted"


@pytest.mark.parametrize("stop", ["max_tokens", "refusal"])
def test_max_tokens_or_refusal_ends_all_null(stop):
    claude = FakeClaude(resp(text("cut off"), stop=stop))
    res, _ = go(claude)
    assert res["output"]["structured"] == {"ceo": None}
    assert res["citations"]["ceo"]["reason"] == f"model stopped: {stop}"
    assert len(claude.messages.calls) == 1


def test_unknown_tool_is_an_error_result():
    claude = FakeClaude(resp(tool("web_browse", "x", url=URL)), resp(submit(**GOOD)))
    res, _ = go(claude)
    r = last_user(claude.messages.calls[1])["content"][0]
    assert r["is_error"] and "not available" in r["content"]
    assert res["output"]["structured"] == {"ceo": "Dario Amodei"}


# ---------------------------------------------------------------- the gate

def test_not_found_after_seed_only_is_pushed_back_once():
    claude = FakeClaude(resp(submit(**NOT_FOUND)), resp(submit("s2", **NOT_FOUND)))
    res, ev = go(claude)
    pb = last_user(claude.messages.calls[1])["content"][0]
    assert pb["tool_use_id"] == "s1" and pb["is_error"]
    assert pb["content"].startswith("Not accepted yet.") and "rewrite the task" in pb["content"]
    assert [g["pushbacks"] for g in kinds(ev, "gate") if "pushbacks" in g] == [["t7_rewrite"]]
    # The second identical submit stands: each push-back is used at most once.
    assert res["output"]["structured"] == {"ceo": None} and len(claude.messages.calls) == 2


def test_search_run_beside_a_submit_counts_toward_the_gate():
    # The rewrite search runs before the gate looks, so t7_rewrite is met and the null stands.
    claude = FakeClaude(resp(search("a", "anthropic ceo name"), submit(**NOT_FOUND)))
    res, ev = go(claude)
    assert not [g for g in kinds(ev, "gate") if "pushbacks" in g]
    assert len(claude.messages.calls) == 1 and res["usage"]["searches"] == 2
    assert res["output"]["structured"] == {"ceo": None}


def test_pushback_message_carries_results_of_tools_run_beside_submit():
    claude = FakeClaude(resp(search("a", "anthropic ceo appointed"), submit(**GOOD)),
                        resp(submit("s2", **GOOD)))
    res, ev = go(claude, query=CURRENT_Q)
    content = last_user(claude.messages.calls[1])["content"]
    assert [c["tool_use_id"] for c in content[:2]] == ["a", "s1"]
    assert not content[0]["is_error"] and content[1]["is_error"]
    assert content[1]["content"].startswith("Not accepted yet.")
    assert content[2]["type"] == "text" and content[2]["text"].startswith("[Budget left")


def test_current_task_with_undated_source_gets_the_dated_pushback():
    claude = FakeClaude(resp(submit(**GOOD)),
                        resp(search("d", "anthropic ceo appointed", from_date="2025-12-06")),
                        resp(submit("s2", **GOOD)))
    lk = FakeLinkup()
    res, ev = go(claude, lk, query=CURRENT_Q)
    assert [g.get("pushbacks") for g in kinds(ev, "gate")] == [["t4_dated"]]
    assert "from_date 2025-12-06" in last_user(claude.messages.calls[1])["content"][0]["content"]
    assert lk.searches[1]["from_date"] == "2025-12-06"
    assert res["output"]["structured"] == {"ceo": "Dario Amodei"}


def test_current_task_with_recently_dated_cited_source_needs_no_dated_search():
    """Decision 29: a cited source dated within 12 months meets the check."""
    lk = FakeLinkup(hits=[Hit(URL, "Company", SNIPPET, "2026-10-01T00:00:00Z")])
    claude = FakeClaude(resp(submit(**GOOD)))
    res, ev = go(claude, lk, query=CURRENT_Q)
    assert len(claude.messages.calls) == 1 and len(lk.searches) == 1
    gate = kinds(ev, "gate")
    assert len(gate) == 1 and gate[0]["t4_met_by"] == "cited_source_dated"
    assert gate[0]["published"] == "2026-10-01"
    assert res["output"]["structured"] == {"ceo": "Dario Amodei"}


# ---------------------------------------------------------------- the verifier

BAD_QUOTE = dict(ceo=answer("Dario Amodei", URL, "Dario Amodei has led Anthropic as its chief since day one"))


def repairs(events):
    return [g["repair"] for g in kinds(events, "gate") if "repair" in g]


def test_low_repair_turn_takes_a_better_quote():
    """Decision 34, the Set A miss: "Gomez is the company's CEO" cited for "Aidan Gomez"."""
    page = "Cohere was started in 2019 by Aidan Gomez and two others. Gomez is the company's CEO."
    lk = FakeLinkup(hits=[Hit(URL, "Cohere", page, None)])
    claude = FakeClaude(resp(submit(ceo=answer("Aidan Gomez", URL, "Gomez is the company's CEO."))),
                        resp(submit("s2", ceo=answer("Aidan Gomez", URL, page))))
    res, ev = go(claude, lk)
    assert res["output"]["structured"] == {"ceo": "Aidan Gomez"}
    c = res["citations"]["ceo"]
    assert c["citation_status"] == "verified" and c["quote"] == page
    assert repairs(ev) == [["ceo"]] and res["stopReason"] == "schema_satisfied"
    assert [v["status"] for v in kinds(ev, "verify")] == ["value_not_in_quote", "verified"]
    msg = last_user(claude.messages.calls[1])["content"]
    assert len(msg) == 1 and msg[0]["tool_use_id"] == "s1" and msg[0]["is_error"]
    assert "ceo: value 'Aidan Gomez'; value_not_in_quote" in msg[0]["content"]
    assert len(lk.searches) == 1 and res["budget"]["turns"] == 2


def test_low_repair_happens_once_and_a_second_bad_quote_is_null():
    claude = FakeClaude(resp(submit(**BAD_QUOTE)), resp(submit("s2", **BAD_QUOTE)))
    res, ev = go(claude)
    assert len(claude.messages.calls) == 2 and repairs(ev) == [["ceo"]]
    c = res["citations"]["ceo"]
    assert res["output"]["structured"] == {"ceo": None}
    assert c["field_type"] == "not_found" and c["reason"].startswith("unverified (quote_not_on_page)")


def test_low_repair_cannot_change_the_value():
    wrong = dict(ceo=answer("Daniela Amodei", URL, QUOTE))
    res, ev = go(FakeClaude(resp(submit(**wrong)), resp(submit("s2", **GOOD))))
    assert res["output"]["structured"] == {"ceo": None}
    last = kinds(ev, "verify")[-1]
    assert last["value"] == "Daniela Amodei" and last["offered_value"] == "Dario Amodei"


def test_low_repair_cannot_dodge_the_check_as_an_estimate():
    """An estimate's quote need not state the value, so the field_type stays as first submitted."""
    wrong = dict(ceo=answer("Daniela Amodei", URL, QUOTE))
    dodge = dict(ceo=answer("Daniela Amodei", URL, QUOTE, field_type="estimate", reason="inferred"))
    res, _ = go(FakeClaude(resp(submit(**wrong)), resp(submit("s2", **dodge))))
    assert res["output"]["structured"] == {"ceo": None}


def test_low_repair_leaves_verified_fields_alone():
    schema = {"type": "object", "properties": {"ceo": {"type": ["string", "null"]}, "kind": {"type": ["string", "null"]}},
              "required": ["ceo", "kind"], "additionalProperties": False}
    kind_bad = answer("AI safety company", URL, "It is an AI safety company through and through")
    kind_ok = answer("AI safety company", URL, "Chief Executive Officer of Anthropic, an AI safety company.")
    claude = FakeClaude(resp(submit(**GOOD, kind=kind_bad)), resp(submit("s2", **NOT_FOUND, kind=kind_ok)))
    res, ev = go(claude, schema=schema)
    assert repairs(ev) == [["kind"]]
    assert res["output"]["structured"] == {"ceo": "Dario Amodei", "kind": "AI safety company"}


@pytest.mark.parametrize("reply", [
    resp(search("x", "anthropic ceo name")),                     # searches instead of submitting
    resp(text("No better quote.")),
    resp(submit("s2", **NOT_FOUND)),
    resp(submit("s2", **GOOD), stop="max_tokens"),
    anthropic.APIConnectionError(request=httpx.Request("POST", "https://api.anthropic.com/v1/messages")),
], ids=["search", "text", "not_found", "max_tokens", "api_error"])
def test_low_repair_that_gives_no_quote_ends_the_run_with_a_null(reply):
    lk = FakeLinkup()
    claude = FakeClaude(resp(submit(**BAD_QUOTE)), reply)
    res, _ = go(claude, lk)
    assert res["status"] == "completed" and res["output"]["structured"] == {"ceo": None}
    assert len(claude.messages.calls) == 2 and len(lk.searches) == 1


def test_low_repair_is_skipped_when_its_worst_case_would_cross_the_cap():
    # Spent after one turn: $0.005 + $0.00015. Worst case of the repair: 4,000 tokens out and 3,100 in, $0.0024.
    claude = FakeClaude(resp(submit(**BAD_QUOTE)))
    res, ev = go(claude, cap=Decimal("0.0075"))
    assert len(claude.messages.calls) == 1 and res["output"]["structured"] == {"ceo": None}
    assert any(b.get("call") == "llm" and b.get("cap_hit") == "usd" for b in kinds(ev, "budget"))
    claude = FakeClaude(resp(submit(**BAD_QUOTE)), resp(submit("s2", **GOOD)))
    res, _ = go(claude, cap=Decimal("0.0076"))
    assert res["output"]["structured"] == {"ceo": "Dario Amodei"}


def test_low_repair_never_goes_past_the_turn_cap():
    two = [resp(search(i, f"q {i}")) for i in ("one", "two")]
    claude = FakeClaude(*two, resp(submit(**BAD_QUOTE)), resp(submit("s2", **GOOD)))   # submit on turn 3 of 4
    res, _ = go(claude)
    assert res["output"]["structured"] == {"ceo": "Dario Amodei"} and res["budget"]["turns"] == 4
    claude = FakeClaude(*two, resp(search("c", "q three")), resp(submit(**BAD_QUOTE)))  # submit on turn 4 of 4
    res, ev = go(claude)
    assert res["output"]["structured"] == {"ceo": None} and len(claude.messages.calls) == 4 and not repairs(ev)


def test_low_repair_is_skipped_late_in_the_clock(monkeypatch):
    claude = FakeClaude(resp(submit(**BAD_QUOTE)))
    real = claude.messages.create

    async def slow(**kw):
        out = await real(**kw)
        monkeypatch.setattr("lagent.ledger.Ledger._time_up", lambda self: True)
        return out
    claude.messages.create = slow
    res, ev = go(claude)
    assert res["output"]["structured"] == {"ceo": None} and not repairs(ev)


def test_url_never_seen_fails_the_check():
    made_up = dict(ceo=answer("Dario Amodei", "https://made.up/page", QUOTE))
    claude = FakeClaude(resp(submit(**made_up)), resp(submit("s2", **made_up)))
    res, _ = go(claude)
    assert res["output"]["structured"] == {"ceo": None}
    assert "url_not_seen" in res["citations"]["ceo"]["reason"]


def test_medium_gets_one_repair_turn_then_verifies():
    claude = FakeClaude(resp(submit(**BAD_QUOTE), u=usage(3000, 300)),
                        resp(submit("s2", **GOOD), u=usage(500, 100, read=3000)))
    res, ev = go(claude, effort="medium")
    assert claude.messages.calls[0]["model"] == "claude-sonnet-5-5"
    rep = last_user(claude.messages.calls[1])["content"][0]
    assert rep["is_error"] and rep["content"].startswith("The citation check failed")
    assert {"repair": ["ceo"]} in [{k: g[k] for k in ("repair",)} for g in kinds(ev, "gate") if "repair" in g]
    assert res["output"]["structured"] == {"ceo": "Dario Amodei"}
    assert res["citations"]["ceo"]["citation_status"] == "verified"


def test_medium_repair_happens_only_once():
    claude = FakeClaude(resp(submit(**BAD_QUOTE)), resp(submit("s2", **BAD_QUOTE)))
    res, _ = go(claude, effort="medium")
    assert len(claude.messages.calls) == 2
    assert res["output"]["structured"] == {"ceo": None}


# ---------------------------------------------------------------- budget and limits

def test_turn_cap_forces_a_final_submit_turn():
    # Low allows 4 turns; once 3 have started the next one is final and every tool is refused.
    claude = FakeClaude(resp(search("a", "q one")), resp(search("b", "q two")),
                        resp(search("c", "q three")), resp(search("d", "q four"), submit(**GOOD)))
    lk = FakeLinkup()
    res, ev = go(claude, lk)
    assert res["stopReason"] == "iteration_limit_reached"
    final_msgs = claude.messages.calls[3]["messages"]
    assert final_msgs[-1] == {"role": "system", "content": prompts.FINAL_TURN}
    assert any(m == {"role": "system", "content": prompts.WRAP_UP} for m in final_msgs)
    assert any(b.get("cap_hit") == "final_turn" for b in kinds(ev, "budget"))
    # The fourth turn's search was refused, not run: 3 searches is the low cap anyway.
    assert len(lk.searches) == 3 and res["budget"]["turns"] == 4
    assert [t["refused"] for t in kinds(ev, "tool_call")][-1] == "final"
    assert res["output"]["structured"] == {"ceo": "Dario Amodei"}


def test_cap_too_small_for_any_claude_call_ends_all_null():
    # $0.006: the $0.005 seed search fits above the $0.001 reserve, then no Claude call does.
    claude = FakeClaude()
    res, ev = go(claude, cap=Decimal("0.006"))
    assert claude.messages.calls == []
    assert res["status"] == "completed" and res["stopReason"] == "budget_reached"
    assert res["output"]["structured"] == {"ceo": None}
    assert res["costDollars"]["total"] == pytest.approx(0.005)
    assert any(b.get("cap_hit") == "usd" and b.get("call") == "llm" for b in kinds(ev, "budget"))


def test_cap_never_exceeds_the_tier_cap():
    res, _ = go(FakeClaude(resp(submit(**GOOD))), cap=Decimal("5"))
    assert res["budget"]["capDollars"] == pytest.approx(0.025)


def test_cost_in_result_equals_the_sum_of_traced_calls():
    claude = FakeClaude(resp(search("a", "anthropic chief executive"), u=usage(4000, 400, write=2000)),
                        resp(submit(**GOOD), u=usage(800, 150, read=6000)))
    res, ev = go(claude)
    llm = sum(Decimal(e["cost_usd"]) for e in kinds(ev, "llm_call"))
    web = sum(Decimal(e["cost_usd"]) for e in kinds(ev, "tool_call"))
    end = kinds(ev, "run_end")[0]
    assert Decimal(end["total_usd"]) == llm + web
    assert res["costDollars"]["total"] == pytest.approx(float(llm + web))
    assert web == Decimal("0.010")
    assert [e["cache_read_tokens"] for e in kinds(ev, "llm_call")] == [0, 6000]
    assert ev[0]["kind"] == "run_start" and ev[-1]["kind"] == "run_end"
    assert [e["seq"] for e in ev] == sorted(e["seq"] for e in ev)


# ---------------------------------------------------------------- failures

def _bad_request():
    req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    return anthropic.BadRequestError("bad tool schema", response=httpx.Response(400, request=req), body=None)


def test_bad_request_from_claude_fails_the_run_without_raising():
    res, ev = go(FakeClaude(_bad_request()))
    assert res["status"] == "failed" and res["stopReason"] == "error"
    assert res["error"]["type"] == "INVALID_REQUEST" and "bad tool schema" in res["error"]["message"]
    assert res["output"]["structured"] == {"ceo": None}
    assert kinds(ev, "run_end")[0]["status"] == "failed"


def test_other_errors_are_server_errors():
    res, _ = go(FakeClaude(RuntimeError("socket closed")))
    assert res["status"] == "failed" and res["error"]["type"] == "SERVER_ERROR"
    assert res["citations"]["ceo"]["reason"] == "run failed: RuntimeError"


def test_linkup_down_still_reaches_the_model_and_is_not_billed():
    claude = FakeClaude(resp(submit(**NOT_FOUND)), resp(submit("s2", **NOT_FOUND)))
    res, ev = go(claude, FakeLinkup(fail=True))
    assert res["status"] == "completed"
    assert "Search failed" in claude.messages.calls[0]["messages"][0]["content"]
    assert res["costDollars"]["search"] == 0 and res["usage"]["searches"] == 0


def test_request_without_schema_uses_one_answer_field():
    claude = FakeClaude(resp(submit(answer=answer("Dario Amodei", URL, QUOTE))))
    res, _ = go(claude, schema=None)
    assert res["output"]["structured"] is None          # no schema, no structured output (Exa's shape)
    assert res["citations"]["answer"]["value"] == "Dario Amodei"
    assert res["citations"]["answer"]["citation_status"] == "verified"
    assert "Dario Amodei" in res["output"]["text"]
