"""models and runs, with the run enums

Revision ID: 0001_models_and_runs
Revises:
Create Date: 2026-12-06
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_models_and_runs"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

EFFORT_LEVEL = postgresql.ENUM("low", "medium", "high", name="effort_level", create_type=False)
AGENT_KIND = postgresql.ENUM("linkup", "exa", name="agent_kind", create_type=False)
RUN_STATUS = postgresql.ENUM("queued", "running", "succeeded", "failed", "cancelled", "budget_exceeded",
                             "timed_out", name="run_status", create_type=False)
RUN_ORIGIN = postgresql.ENUM("cli", "web", "bench", name="run_origin", create_type=False)
ENUMS = (EFFORT_LEVEL, AGENT_KIND, RUN_STATUS, RUN_ORIGIN)


def upgrade() -> None:
    bind = op.get_bind()
    for e in ENUMS:   # decision 24, Alembic rule 3: types first, explicitly
        e.create(bind, checkfirst=False)

    op.create_table(
        "models",
        sa.Column("id", sa.SmallInteger(), sa.Identity(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_models")),
        sa.UniqueConstraint("name", name=op.f("uq_models_name")),
    )
    op.create_table(
        "runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("query", sa.Text(), nullable=False),
        sa.Column("effort", EFFORT_LEVEL, nullable=False),
        sa.Column("agent", AGENT_KIND, nullable=False),
        sa.Column("origin", RUN_ORIGIN, nullable=False),
        sa.Column("model_id", sa.SmallInteger(), nullable=False),
        sa.Column("agent_version", sa.Text(), nullable=True),
        sa.Column("status", RUN_STATUS, nullable=False),
        sa.Column("total_cost_usd", sa.Numeric(10, 6), server_default=sa.text("0"), nullable=False),
        sa.Column("input_tokens", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("output_tokens", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("wall_ms", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("total_cost_usd >= 0", name=op.f("ck_runs_cost_not_negative")),
        sa.CheckConstraint("input_tokens >= 0 AND output_tokens >= 0", name=op.f("ck_runs_tokens_not_negative")),
        sa.CheckConstraint("wall_ms IS NULL OR wall_ms >= 0", name=op.f("ck_runs_wall_ms_not_negative")),
        sa.ForeignKeyConstraint(["model_id"], ["models.id"], name=op.f("fk_runs_model_id_models")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_runs")),
    )
    op.create_index(op.f("ix_runs_origin"), "runs", ["origin", "created_at"])


def downgrade() -> None:
    op.drop_index(op.f("ix_runs_origin"), table_name="runs")
    op.drop_table("runs")
    op.drop_table("models")
    bind = op.get_bind()
    for e in reversed(ENUMS):   # types last, after every table that used them is gone
        e.drop(bind, checkfirst=False)
