"""Builds the run result. Provisional M1 shape; milestone 3 replaces it with Exa Agent's exact field names."""
from __future__ import annotations

from .types import FieldType, Submission


def build_result(sub: Submission, ctx, *, status: str, ms: int) -> dict:
    ledger = ctx.ledger
    structured = {k: a.value for k, a in sub.answers.items()}
    grounding = [{"field": k, "url": a.url, "quote": a.quote, "field_type": a.field_type.value,
                  "citation_status": a.citation_status.value, "reason": a.reason}
                 for k, a in sub.answers.items()]
    lines = []
    for k, a in sub.answers.items():
        if a.field_type == FieldType.NOT_FOUND:
            lines.append(f"{k}: not found ({a.reason})")
        else:
            lines.append(f"{k}: {a.value} [{a.url}]")
    if sub.note:
        lines.append(f"Note: {sub.note}")
    return {
        "id": ctx.tracer.run_id,
        "status": status,
        "output": {"text": "\n".join(lines), "structured": structured, "grounding": grounding},
        "costDollars": {"total": float(ledger.spent), "llm": float(ledger.llm_usd),
                        "linkup": float(ledger.linkup_usd), "cap": float(ledger.cap)},
        "usage": {"searches": ledger.searches, "deep_searches": ledger.deep, "fetches": ledger.fetches,
                  "turns": ledger.turns},
        "timing": {"ms": ms},
        "trace_id": ctx.tracer.run_id,
    }
