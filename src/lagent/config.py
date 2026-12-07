"""Effort tiers as data (decision 27, T6), plus the prices the Ledger charges.

One loop reads these fields; there is no separate code path per tier.
Prices checked 2026-12-06: Claude from Anthropic's pricing table, Linkup from its docs.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from decimal import Decimal

from .types import Effort

D = Decimal

# Exa Agent's flat price per run at each effort (decision 10). Our hard $ cap per run.
EXA_PRICE = {Effort.LOW: D("0.025"), Effort.MEDIUM: D("0.10"), Effort.HIGH: D("0.50")}

# Claude prices in $ per million tokens: input, output, cache read, cache write (5-minute TTL, 1.25x input).
CLAUDE_PRICES: dict[str, dict[str, Decimal]] = {
    "claude-haiku-5-5": {"input": D("0.10"), "output": D("0.50"), "cache_read": D("0.01"), "cache_write": D("0.125")},
    "claude-sonnet-5-5": {"input": D("2"), "output": D("10"), "cache_read": D("0.10"), "cache_write": D("2.50")},
    "claude-opus-5-5": {"input": D("4"), "output": D("20"), "cache_read": D("0.20"), "cache_write": D("5")},
}
# Haiku 5.5 bills prompts over 100K tokens at $0.50 in / $2.50 out.
HAIKU_LONG = {"threshold": 100_000, "input": D("0.50"), "output": D("2.50"), "cache_read": D("0.05"), "cache_write": D("0.625")}

# Linkup, $ per call.
LINKUP_PRICES = {
    ("search", "standard"): D("0.005"),
    ("search", "fast"): D("0.005"),
    ("search", "deep"): D("0.05"),
    ("fetch", False): D("0.001"),
    ("fetch", True): D("0.005"),
}

READER_MODEL = "claude-haiku-5-5"


@dataclass(frozen=True)
class Tier:
    effort: Effort
    model: str
    model_effort: str          # output_config.effort for the main model
    reader: bool               # Haiku condenses fetched pages (medium, high); low uses reader.trim
    max_searches: int          # includes the seeded first search
    max_deep: int              # deep searches, counted inside max_searches
    deep_policy: str           # "never" | "after_miss" (a standard search came back first) | "allowed"
    max_fetches: int
    max_turns: int             # main-model turns, final submit turn included
    time_s: float
    cap_usd: Decimal
    reserve_usd: Decimal       # starting reserve for the final submit turn (T8)
    max_tokens: int            # per main-model turn
    repair_turn: str           # T3, one turn after a failed citation check: "full" (may search and change
                               # the answer) | "quote" (low: only a better quote, no tools, decision 34)
    primary_source_min: bool   # T7: a primary-source query before "not found"
    confirm_check: bool        # T4, high only: one more search for weakly sourced fields
    snippet_chars: int = 1200  # per search hit shown to the model (probe: 1,200 scored 28/30)
    max_results: int = 8
    trim_tokens: int = 6000    # reader.trim target at low


TIERS: dict[Effort, Tier] = {
    Effort.LOW: Tier(
        effort=Effort.LOW, model="claude-haiku-5-5", model_effort="low", reader=False,
        max_searches=3, max_deep=0, deep_policy="never", max_fetches=2, max_turns=4, time_s=30,
        cap_usd=EXA_PRICE[Effort.LOW], reserve_usd=D("0.001"), max_tokens=4000,
        repair_turn="quote", primary_source_min=False, confirm_check=False,
    ),
    Effort.MEDIUM: Tier(
        effort=Effort.MEDIUM, model="claude-sonnet-5-5", model_effort="low", reader=True,
        max_searches=6, max_deep=1, deep_policy="after_miss", max_fetches=6, max_turns=5, time_s=90,
        cap_usd=EXA_PRICE[Effort.MEDIUM], reserve_usd=D("0.012"), max_tokens=8000,
        repair_turn="full", primary_source_min=True, confirm_check=False,
    ),
    Effort.HIGH: Tier(
        effort=Effort.HIGH, model="claude-opus-5-5", model_effort="medium", reader=True,
        max_searches=16, max_deep=2, deep_policy="allowed", max_fetches=15, max_turns=9, time_s=300,
        cap_usd=EXA_PRICE[Effort.HIGH], reserve_usd=D("0.035"), max_tokens=12000,
        repair_turn="full", primary_source_min=True, confirm_check=True,
    ),
}


def tier_for(effort: str | Effort) -> Tier:
    return TIERS[Effort(effort)]


def table_cap(effort: str | Effort) -> Decimal:
    """One cap per enrichment table: 2x Exa's price at that effort (decision 27, T5)."""
    return 2 * EXA_PRICE[Effort(effort)]


# ---- tables (milestone 5, decision 27 T5) ----
TABLE_CHUNK = 5               # rows per batch search
TABLE_BATCH_RESULTS = 20      # Linkup results per batch search (same $0.005 as 8)
TABLE_BATCH_SNIPPET = 1500    # characters of each result the batch extractor reads
TABLE_ROW_CONCURRENCY = 4     # gap-stage rows run at a time
TABLE_TIME_FACTOR = 4         # a table may take 4x the tier's per-run clock

# A gap-stage row run: small, on the tier's own model. Its dollars come from the table ledger.
_ROW_LIMITS = {
    Effort.LOW: dict(max_searches=1, max_deep=0, max_fetches=0, max_turns=2, time_s=30),
    Effort.MEDIUM: dict(max_searches=2, max_deep=0, max_fetches=1, max_turns=3, time_s=60),
    Effort.HIGH: dict(max_searches=4, max_deep=0, max_fetches=3, max_turns=4, time_s=120),
}


def table_tier(effort: str | Effort) -> Tier:
    """The table ledger's tier: only the table $ cap and a longer clock bind; counts are per row."""
    t = tier_for(effort)
    big = 10**6
    return replace(t, cap_usd=table_cap(effort), max_searches=big, max_deep=big, max_fetches=big,
                   max_turns=big, time_s=t.time_s * TABLE_TIME_FACTOR)


def row_tier(effort: str | Effort) -> Tier:
    """A gap-stage row's own limits (child ledger); its $ cap is the table's."""
    return replace(tier_for(effort), cap_usd=table_cap(effort), **_ROW_LIMITS[Effort(effort)])


def claude_cost(model: str, input_tokens: int, output_tokens: int,
                cache_read: int = 0, cache_write: int = 0) -> Decimal:
    p = CLAUDE_PRICES[model]
    if model == "claude-haiku-5-5" and input_tokens + cache_read + cache_write > HAIKU_LONG["threshold"]:
        p = HAIKU_LONG
    m = D(1_000_000)
    return (D(input_tokens) * p["input"] + D(output_tokens) * p["output"]
            + D(cache_read) * p["cache_read"] + D(cache_write) * p["cache_write"]) / m


def linkup_cost(kind: str, depth: str = "standard", render_js: bool = False) -> Decimal:
    return LINKUP_PRICES[("search", depth)] if kind == "search" else LINKUP_PRICES[("fetch", render_js)]
