"""step_kind: add the harness events the trace already records

trim, reader, gate, budget, table, run_start, run_end. Decision 24's step_kind covers only web and
model calls, but the trace also records page trims (needed for decision 15's reading-error label),
reader results, gate push-backs, budget refusals, table stages and the run's start and end.

Revision ID: 0005_step_kind_harness_events
Revises: 0004_field_answers
Create Date: 2026-12-06
"""
from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0005_step_kind_harness_events"
down_revision: str | None = "0004_field_answers"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD = ("search", "fetch", "llm_call", "verify", "agent_call")
ADDED = ("trim", "reader", "gate", "budget", "table", "run_start", "run_end")


def _values(vals) -> str:
    return ", ".join(f"'{v}'" for v in vals)


def upgrade() -> None:
    for v in ADDED:   # one value per statement; Postgres 12+ allows this inside the transaction
        op.execute(f"ALTER TYPE step_kind ADD VALUE '{v}'")


def downgrade() -> None:
    # Decision 24, Alembic rule 3: rebuild the type without the added values. Steps of those kinds
    # cannot exist under the old type, so they are deleted first (their step_pages rows cascade).
    op.execute(f"DELETE FROM trace_steps WHERE kind::text IN ({_values(ADDED)})")
    op.execute("ALTER TYPE step_kind RENAME TO step_kind_old")
    op.execute(f"CREATE TYPE step_kind AS ENUM ({_values(OLD)})")
    op.execute("ALTER TABLE trace_steps ALTER COLUMN kind TYPE step_kind USING kind::text::step_kind")
    op.execute("DROP TYPE step_kind_old")
