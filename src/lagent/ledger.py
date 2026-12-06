"""Ledger: one run's dollars, counts and clock. Every Linkup and Claude call goes through it.

- admit_linkup() runs before each Linkup call. It refuses past a count cap, past the clock, or when
  the call would eat into the reserve kept for the final submit turn (decision 27, T8). On admit it
  counts the call and deducts its exact price up front, so parallel calls can't overspend.
- admit_llm() runs before each Claude call with an estimate; charge_llm() records the real cost.
- must_stop() says the next main-model turn must be the last one (only submit_answer allowed).
"""
from __future__ import annotations

import time
from collections.abc import Callable
from decimal import Decimal

from .config import Tier, linkup_cost
from .trace import Tracer

D = Decimal


class Ledger:
    def __init__(self, tier: Tier, cap: Decimal | None = None, tracer: Tracer | None = None,
                 clock: Callable[[], float] = time.monotonic):
        self.tier = tier
        self.cap = D(cap) if cap is not None else tier.cap_usd
        self.tracer = tracer
        self.clock = clock
        self.t0 = clock()
        self.llm_usd = D(0)
        self.linkup_usd = D(0)
        self.searches = 0
        self.deep = 0
        self.fetches = 0
        self.turns = 0                 # main-model turns started
        self.reserve = tier.reserve_usd
        self.refusals: list[str] = []

    # ---- state ----
    @property
    def spent(self) -> Decimal:
        return self.llm_usd + self.linkup_usd

    def elapsed(self) -> float:
        return self.clock() - self.t0

    def usd_left(self) -> Decimal:
        return self.cap - self.spent

    def left(self) -> dict:
        t = self.tier
        return {
            "usd": max(D(0), self.usd_left()).quantize(D("0.0001")),
            "searches": max(0, t.max_searches - self.searches),
            "deep_searches": max(0, t.max_deep - self.deep),
            "fetches": max(0, t.max_fetches - self.fetches),
            "turns": max(0, t.max_turns - self.turns),
            "seconds": max(0, int(t.time_s - self.elapsed())),
        }

    def near_limit(self) -> bool:
        """80% of any cap used (decision 27: the WRAP_UP nudge)."""
        t = self.tier
        return (self.spent >= D("0.8") * self.cap
                or self.searches >= 0.8 * t.max_searches
                or self.fetches >= 0.8 * t.max_fetches
                or self.turns >= 0.8 * t.max_turns
                or self.elapsed() >= 0.8 * t.time_s)

    def must_stop(self) -> bool:
        """The next main turn is the last: turn cap, 85% of the clock, or $ too low for another normal turn.

        A normal turn is admitted only if it leaves the reserve untouched (admit_llm), so it needs about
        2x the reserve. Below that, the next turn must be the final submit turn, which may spend the reserve.
        """
        return (self.turns >= self.tier.max_turns - 1
                or self.elapsed() >= 0.85 * self.tier.time_s
                or self.usd_left() < 2 * self.reserve)

    def _refuse(self, call: str, reason: str) -> str:
        self.refusals.append(reason)
        if self.tracer:
            self.tracer.emit("budget", call=call, cap_hit=reason, spent_usd=self.spent, left=self.left())
        return reason

    # ---- Linkup ----
    def admit_linkup(self, kind: str, depth: str = "standard", render_js: bool = False) -> str | None:
        """None if admitted (count and price deducted now); otherwise the refusal reason."""
        t = self.tier
        price = linkup_cost(kind, depth, render_js)
        if self.elapsed() >= 0.85 * t.time_s:
            return self._refuse(kind, "time")
        if kind == "search":
            if self.searches >= t.max_searches:
                return self._refuse(kind, "search_count")
            if depth == "deep" and self.deep >= t.max_deep:
                return self._refuse(kind, "deep_count")
        elif self.fetches >= t.max_fetches:
            return self._refuse(kind, "fetch_count")
        if self.spent + price > self.cap - self.reserve:
            return self._refuse(kind, "usd")
        if kind == "search":
            self.searches += 1
            self.deep += depth == "deep"
        else:
            self.fetches += 1
        self.linkup_usd += price
        return None

    def refund_linkup(self, kind: str, depth: str = "standard", render_js: bool = False) -> None:
        """A failed call is not billed; give back its count and price."""
        self.linkup_usd -= linkup_cost(kind, depth, render_js)
        if kind == "search":
            self.searches -= 1
            self.deep -= depth == "deep"
        else:
            self.fetches -= 1

    # ---- Claude ----
    def admit_llm(self, estimate: Decimal, final: bool = False) -> bool:
        """A non-final call must leave the reserve untouched; the final turn may spend it."""
        limit = self.cap if final else self.cap - self.reserve
        ok = self.spent + estimate <= limit
        if not ok:
            self._refuse("llm", "usd")
        return ok

    def charge_llm(self, cost: Decimal, main: bool = False, next_estimate: Decimal | None = None) -> None:
        """T8: keep about 1.5x the next main turn's likely cost back for the final submit turn.

        next_estimate (from llm.turn) prices the next turn with the prefix read from cache; without it,
        the last turn's own cost is used, which overstates it when that turn wrote the cache.
        """
        self.llm_usd += cost
        if main:
            basis = next_estimate if next_estimate is not None else cost
            self.reserve = max(self.tier.reserve_usd, (D("1.5") * basis).quantize(D("0.000001")))
