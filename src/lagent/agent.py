"""The agent: run(params, on_event) -> result. Shared by the CLI, the bench and any server.

One model loop (decision 27, T1), drawn in docs/diagrams/agent-loop.md section 3:
seed search -> turns of parallel search/fetch -> submit_answer -> gate push-back (once per reason)
-> citation verifier -> one repair turn at medium/high -> failed fields become honest nulls.
"""
from __future__ import annotations

import time
from datetime import date

import anthropic

from . import gate, prompts, tools
from .config import tier_for
from .context import RunContext
from .ledger import Ledger
from .linkup import LinkupClient
from .llm import LLM, BudgetRefused
from .pages import PageStore
from .shape import build_result
from .trace import Tracer, new_run_id
from .types import FieldAnswer, RunParams, Submission
from .verify import nullify_failed, verify_submission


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
            return Submission.all_null(fields, "budget used up before an answer was submitted")
        except anthropic.APIError as e:
            ctx.tracer.emit("budget", call="llm", cap_hit="api_error", error=repr(e)[:500])
            return Submission.all_null(fields, f"model call failed: {type(e).__name__}")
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
            if (report.failed and tier.repair_turn and not st.repaired and not st.final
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
              linkup: LinkupClient | None = None, today: date | None = None) -> dict:
    if isinstance(params, dict):
        params = RunParams.from_request(params)
    tier = tier_for(params.effort)
    tracer = Tracer(new_run_id(), on_event, keep=True)
    ledger = Ledger(tier, tracer=tracer)
    own_linkup = linkup is None
    linkup = linkup or LinkupClient()
    ctx = RunContext(params=params, tier=tier, ledger=ledger, store=PageStore(), tracer=tracer,
                     llm=LLM(ledger, tracer, anthropic_client), linkup=linkup,
                     today=today or date.today())
    tracer.emit("run_start", query=params.query, effort=params.effort, fields=params.fields,
                model=tier.model, cap_usd=ledger.cap, output_schema=params.output_schema,
                input_rows=len(params.input_data or []), today=ctx.today.isoformat())
    t0 = time.perf_counter()
    status = "completed"
    try:
        if params.input_data:
            # Tables (milestone 5) are not built yet: the rows are passed to the loop as context.
            pass
        sub = await answer_question(ctx)
    except Exception as e:  # a run never crashes the caller; the failure is traced
        status = "failed"
        tracer.emit("run_end", status=status, error=repr(e)[:1000], total_usd=ledger.spent)
        sub = Submission.all_null(params.fields, f"run failed: {type(e).__name__}")
        result = build_result(sub, ctx, status=status, ms=int((time.perf_counter() - t0) * 1000))
        if own_linkup:
            await linkup.aclose()
        return result
    ms = int((time.perf_counter() - t0) * 1000)
    tracer.emit("run_end", status=status, total_usd=ledger.spent, llm_usd=ledger.llm_usd,
                linkup_usd=ledger.linkup_usd, ms=ms, searches=ledger.searches, fetches=ledger.fetches,
                turns=ledger.turns,
                answers={k: {"value": a.value, "field_type": a.field_type, "citation_status": a.citation_status}
                         for k, a in sub.answers.items()})
    if own_linkup:
        await linkup.aclose()
    return build_result(sub, ctx, status=status, ms=ms)


__all__ = ["run", "answer_question", "loop", "FieldAnswer"]
