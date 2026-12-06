"""RunContext and LoopState: one run's shared objects and loop flags (docs/diagrams/agent-loop.md).

Kept in their own module so tools.py, gate.py and agent.py can all import them without cycles.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from .config import Tier
from .ledger import Ledger
from .linkup import LinkupClient
from .llm import LLM
from .pages import PageStore
from .trace import Tracer
from .types import RunParams


@dataclass
class SearchRecord:
    """One search the run actually executed (or served from the duplicate cache)."""

    query: str
    depth: str
    from_date: str | None
    include_domains: list[str] | None
    urls: list[str]
    seeded: bool = False


@dataclass
class LoopState:
    messages: list = field(default_factory=list)
    queries_tried: dict[str, str] = field(default_factory=dict)   # duplicate key -> tool_result text
    searches: list[SearchRecord] = field(default_factory=list)
    dated_search_done: bool = False      # a search with from_date within ~13 months of today (T4)
    primary_query_done: bool = False     # a query aimed at a primary source (T7, medium and high)
    fresh_by_citation: bool = False      # T4 met by a cited source dated within 12 months (decision 29)
    pushbacks_used: set[str] = field(default_factory=set)
    nudged: bool = False
    repaired: bool = False
    wrapped: bool = False                # WRAP_UP already sent
    final: bool = False                  # FINAL_TURN sent: every tool but submit_answer is refused
    stop_cause: str | None = None        # Exa stopReason for the limit that forced the final turn


@dataclass
class RunContext:
    params: RunParams
    tier: Tier
    ledger: Ledger
    store: PageStore
    tracer: Tracer
    llm: LLM
    linkup: LinkupClient
    today: date
    state: LoopState = field(default_factory=LoopState)
    row_index: int | None = None
    table_stats: dict | None = None      # set by table.fill_table; shape.build_result reports it
