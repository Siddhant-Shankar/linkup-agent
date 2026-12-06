"""The agent: run(params, on_event) -> result. Shared by the CLI, the bench and any server.

One model loop (decision 27, T1), drawn in docs/diagrams/agent-loop.md section 3:
seed search -> turns of parallel search/fetch -> submit_answer -> gate push-back (once per reason)
-> citation verifier -> one repair turn (at low: a better quote only) -> failed fields become honest nulls.
"""
from __future__ import annotations

import dataclasses
import time
from datetime import UTC, date, datetime
from decimal import Decimal

import anthropic

from . import config, gate, prompts, table, tools
from .config import tier_for
from .context import RunContext
from .ledger import Ledger
from .linkup import LinkupClient
from .llm import LLM, NEW_INPUT_TOKENS, BudgetRefused
from .pages import PageStore
from .shape import build_result
from .trace import Tracer, new_run_id
from .types import CitationStatus, FieldAnswer, RunParams, Submission, table_spec
from .verify import nullify_failed, verify_field, verify_submission


def _tool_result(tool_use_id: str, text: str, is_error: bool = False) -> dict:
    return {"type": "tool_result", "tool_use_id": tool_use_id, "content": text, "is_error": is_error}


def _user(results: list[dict], ctx: RunContext) -> dict:
    return {"role": "user", "content": results + [
        {"type": "text", "text": prompts.budget_line(ctx.ledger.left())}]}


def _verify(sub: Submission, ctx: RunContext):
    report = verify_submission(sub, ctx.store)
    for name, c in report.checks.items():
        a = sub.answers[name]
        ctx.tracer.emit("verify", field=name, status=c.status, detail=c.detail, value=a.value,
                        field_type=a.field_type, url=a.url, quote=a.quote)
    return report


async def _repair_quotes(sub: Submission, report, results: list[dict], submit_id: str, resp, ctx: RunContext,
                         system: str, tool_defs: list) -> None:
    """Low effort (decision 34): one turn to give each failed field a better quote from text the run already has.

    Only the url and quote are taken from the reply, and only if they pass the same check. The value and
    its field_type stay as submitted, and no tool runs. It is skipped past the turn cap, past 85% of the
    clock, or when its worst case (whole prompt written to cache, max_tokens out) would cross the $ cap.
    """
    st, tier, ledger = ctx.state, ctx.tier, ctx.ledger
    if st.repaired or ledger.left()["turns"] == 0 or ledger._time_up():
        return
    st.repaired = True
    content = results + [_tool_result(submit_id, prompts.repair_quote(sub, report), True)]
    u = resp.usage
    new = max(NEW_INPUT_TOKENS, sum(len(r["content"]) for r in content) // 3)
    prompt = (u.input_tokens + (u.cache_read_input_tokens or 0) + (u.cache_creation_input_tokens or 0)
              + u.output_tokens + new)
    worst = config.claude_cost(tier.model, 0, tier.max_tokens, cache_write=prompt)
    ctx.tracer.emit("gate", repair=report.failed, mode="quote")
    st.messages.append({"role": "user", "content": content})
    try:
        # A table row must also leave the reserve, which other rows may need.
        reply = await ctx.llm.turn(model=tier.model, effort=tier.model_effort, system=system, tools=tool_defs,
                                   messages=st.messages, max_tokens=tier.max_tokens, purpose="repair", main=True,
                                   final=ctx.row_index is None, estimate=worst)
    except BudgetRefused:
        return
    except anthropic.APIError as e:   # the verified fields still stand
        ctx.tracer.emit("gate", repair_error=f"{type(e).__name__}: {e}"[:500])
        return
    submit = next((b for b in reply.content if b.type == "tool_use" and b.name == "submit_answer"), None)
    if submit is None or reply.stop_reason in ("max_tokens", "refusal"):
        return
    fixed = tools.parse_submission(submit.input, ctx.params.fields)
    for name in report.failed:
        if not fixed.answers[name].quote:
            continue
        a = dataclasses.replace(sub.answers[name], url=fixed.answers[name].url, quote=fixed.answers[name].quote)
        c = verify_field(a, ctx.store)
        ctx.tracer.emit("verify", field=name, status=c.status, detail=c.detail, value=a.value,
                        field_type=a.field_type, url=a.url, quote=a.quote, stage="repair",
                        offered_value=fixed.answers[name].value)
        if c.status == CitationStatus.VERIFIED:
            a.citation_status = c.status
            sub.answers[name], report.checks[name] = a, c


async def loop(ctx: RunContext) -> Submission:
    """Runs turns until submit_answer is accepted or the budget ends. Messages are append-only."""
    st, tier, ledger = ctx.state, ctx.tier, ctx.ledger
    fields = ctx.params.fields
    system = prompts.system_prompt(tier)
    tool_defs = tools.tool_list(ctx.params)
    msgs = st.messages

    while True:
        try:
            resp = await ctx.llm.turn(model=tier.model, effort=tier.model_effort, system=system,
                                      tools=tool_defs, messages=msgs, max_tokens=tier.max_tokens,
                                      purpose="loop", main=True, final=st.final)
        except BudgetRefused:
            st.stop_cause = "budget_reached"
            return Submission.all_null(fields, "budget used up before an answer was submitted")
        # anthropic.APIError propagates: run() reports the run as failed, with the error.
        msgs.append({"role": "assistant", "content": resp.content})

        if resp.stop_reason in ("max_tokens", "refusal"):
            return Submission.all_null(fields, f"model stopped: {resp.stop_reason}")
        uses = [b for b in resp.content if b.type == "tool_use"]
        if not uses:
            if st.final or st.nudged:
                return Submission.all_null(fields, "no answer submitted")
            st.nudged = True
            msgs.append({"role": "user", "content": prompts.NUDGE})
            continue

        submit = next((b for b in uses if b.name == "submit_answer"), None)
        others = [b for b in uses if b is not submit]
        results = await tools.execute_all(others, ctx) if others else []

        if submit is not None:
            sub = tools.parse_submission(submit.input, fields)
            reasons = gate.check_submission(sub, ctx)
            if reasons:
                keys = [k for k, _ in reasons]
                st.pushbacks_used.update(keys)
                ctx.tracer.emit("gate", pushbacks=keys, messages=[m for _, m in reasons])
                results.append(_tool_result(submit.id, prompts.pushback([m for _, m in reasons]), True))
                msgs.append(_user(results, ctx))
                _after_tools(ctx)
                continue
            report = _verify(sub, ctx)
            if report.failed and tier.repair_turn == "quote":
                await _repair_quotes(sub, report, results, submit.id, resp, ctx, system, tool_defs)
            elif (report.failed and tier.repair_turn == "full" and not st.repaired and not st.final
                    and not ledger.must_stop()):
                st.repaired = True
                ctx.tracer.emit("gate", repair=report.failed)
                results.append(_tool_result(submit.id, prompts.repair(report), True))
                msgs.append(_user(results, ctx))
                _after_tools(ctx)
                continue
            nullify_failed(sub, report)
            return sub

        msgs.append(_user(results, ctx))
        _after_tools(ctx)


def _after_tools(ctx: RunContext) -> None:
    """Budget messages go after the tool results, as mid-conversation system messages."""
    st, ledger = ctx.state, ctx.ledger
    if st.final:
        return
    if ledger.must_stop():
        st.final = True
        if ledger.usd_left() <= ledger.reserve:
            st.stop_cause = "budget_reached"
        elif ledger.elapsed() >= 0.85 * ledger.tier.time_s:
            st.stop_cause = "time_limit_reached"
        else:
            st.stop_cause = "iteration_limit_reached"
        st.messages.append({"role": "system", "content": prompts.FINAL_TURN})
        ctx.tracer.emit("budget", call="loop", cap_hit="final_turn", spent_usd=ledger.spent, left=ledger.left())
    elif ledger.near_limit() and not st.wrapped:
        st.wrapped = True
        st.messages.append({"role": "system", "content": prompts.WRAP_UP})


async def answer_question(ctx: RunContext) -> Submission:
    seed = await tools.seed_search(ctx)
    ctx.state.messages.append({"role": "user", "content": prompts.first_message(ctx.params, seed, ctx.today)})
    return await loop(ctx)


async def run(params: RunParams | dict, on_event=None, *, anthropic_client=None,
              linkup: LinkupClient | None = None, today: date | None = None,
              cap: Decimal | None = None) -> dict:
    """cap overrides the tier's $ cap (tests and the forced-cap check); never above the tier's own."""
    if isinstance(params, dict):
        params = RunParams.from_request(params)
    tier = tier_for(params.effort)
    tracer = Tracer(new_run_id(), on_event, keep=True)
    is_table = table_spec(params) is not None
    if is_table:   # one ledger for the whole table: cap 2x Exa's price, clock 4x the tier's
        ledger = Ledger(config.table_tier(params.effort), tracer=tracer,
                        cap=min(Decimal(cap), config.table_cap(params.effort)) if cap is not None else None)
    else:
        ledger = Ledger(tier, cap=min(Decimal(cap), tier.cap_usd) if cap is not None else None, tracer=tracer)
    own_linkup = linkup is None
    linkup = linkup or LinkupClient()
    ctx = RunContext(params=params, tier=tier, ledger=ledger, store=PageStore(), tracer=tracer,
                     llm=LLM(ledger, tracer, anthropic_client), linkup=linkup,
                     today=today or date.today())
    tracer.emit("run_start", query=params.query, effort=params.effort, fields=params.fields,
                model=tier.model, cap_usd=ledger.cap, output_schema=params.output_schema,
                input_rows=len(params.input_data or []), today=ctx.today.isoformat())
    created_at = datetime.now(UTC)
    t0 = time.perf_counter()
    status, error = "completed", None
    try:
        sub = await (table.fill_table(ctx) if is_table else answer_question(ctx))
    except Exception as e:  # a run never crashes the caller; the failure is traced
        status = "failed"
        kind = "INVALID_REQUEST" if isinstance(e, anthropic.BadRequestError) else "SERVER_ERROR"
        error = {"type": kind, "code": kind, "message": f"{type(e).__name__}: {e}"[:500]}
        sub = Submission.all_null(params.fields, f"run failed: {type(e).__name__}")
    finally:
        if own_linkup:
            await linkup.aclose()
    ms = int((time.perf_counter() - t0) * 1000)
    stop_reason = "error" if status == "failed" else (ctx.state.stop_cause or "schema_satisfied")
    tracer.emit("run_end", status=status, stop_reason=stop_reason, error=error, total_usd=ledger.spent,
                llm_usd=ledger.llm_usd, linkup_usd=ledger.linkup_usd, ms=ms, searches=ledger.searches,
                fetches=ledger.fetches, turns=ledger.turns,
                answers={k: {"value": a.value, "field_type": a.field_type, "citation_status": a.citation_status}
                         for k, a in sub.answers.items()})
    return build_result(sub, ctx, status=status, ms=ms, created_at=created_at,
                        completed_at=datetime.now(UTC), stop_reason=stop_reason, error=error)


__all__ = ["run", "answer_question", "loop", "FieldAnswer"]
