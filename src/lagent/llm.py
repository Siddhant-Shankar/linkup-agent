"""LLM: every Claude call goes through LLM.turn, which checks the Ledger, charges it, and traces it.

Messages API with our own loop (decision 1). Adaptive thinking with an explicit effort, top-level
automatic prompt caching, no forced tool_choice (BUILD.md, Claude API rules).
"""
from __future__ import annotations

import time
from decimal import Decimal

import anthropic

from .config import claude_cost
from .ledger import Ledger
from .trace import Tracer


NEW_INPUT_TOKENS = 2000   # rough size of one turn's new tool results, for the reserve estimate


class BudgetRefused(RuntimeError):
    """The Ledger refused a Claude call: it would cross the $ cap."""


class LLM:
    def __init__(self, ledger: Ledger, tracer: Tracer, client: anthropic.AsyncAnthropic | None = None):
        self.ledger = ledger
        self.tracer = tracer
        self.client = client or anthropic.AsyncAnthropic(timeout=90.0, max_retries=2)

    async def turn(self, *, model: str, effort: str, messages: list, max_tokens: int,
                   system: str | list | None = None, tools: list | None = None,
                   purpose: str = "loop", main: bool = False, final: bool = False,
                   estimate: Decimal | None = None, thinking: dict | None = None, cache: bool = True,
                   **extra):
        """thinking overrides adaptive thinking (Haiku 5.5 accepts {"type": "disabled"} at effort high or
        below); cache=False skips the cache write for a one-shot call that is never re-read."""
        est = estimate if estimate is not None else self.ledger.reserve
        if not self.ledger.admit_llm(est, final=final):
            raise BudgetRefused(f"{purpose}: ${self.ledger.spent} spent of ${self.ledger.cap}")
        if main:
            self.ledger.turns += 1
        kwargs = dict(model=model, max_tokens=max_tokens, messages=messages,
                      thinking=thinking or {"type": "adaptive"}, output_config={"effort": effort}, **extra)
        if cache:
            kwargs["cache_control"] = {"type": "ephemeral"}
        if system is not None:
            kwargs["system"] = system
        if tools:
            kwargs["tools"] = tools
        t0 = time.perf_counter()
        try:
            resp = await self.client.messages.create(**kwargs)
        except BaseException:
            self.ledger.release_llm(est)
            raise
        ms = int((time.perf_counter() - t0) * 1000)
        u = resp.usage
        cache_read = u.cache_read_input_tokens or 0
        cache_write = u.cache_creation_input_tokens or 0
        cost = claude_cost(model, u.input_tokens, u.output_tokens, cache_read, cache_write)
        # The next turn re-reads this whole prompt from cache, adds new tool results, writes similar output.
        next_est = claude_cost(model, NEW_INPUT_TOKENS, u.output_tokens,
                               cache_read=u.input_tokens + cache_read + cache_write)
        self.ledger.charge_llm(cost, main=main, next_estimate=next_est, held=est)
        self.tracer.emit(
            "llm_call", purpose=purpose, model=model, effort=effort, turn=self.ledger.turns if main else None,
            input_tokens=u.input_tokens, output_tokens=u.output_tokens,
            cache_read_tokens=cache_read, cache_write_tokens=cache_write,
            cost_usd=cost, ms=ms, stop_reason=resp.stop_reason,
            tool_calls=[b.name for b in resp.content if b.type == "tool_use"],
            text=" ".join(b.text for b in resp.content if b.type == "text")[:2000] or None,
            request_id=getattr(resp, "_request_id", None),
            refusal_category=(resp.stop_details.category
                              if resp.stop_reason == "refusal" and getattr(resp, "stop_details", None) else None),
            spent_usd=self.ledger.spent,
        )
        return resp
