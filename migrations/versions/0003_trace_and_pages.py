"""the trace and the pages it read: trace_steps, pages, step_pages

Revision ID: 0003_trace_and_pages
Revises: 0002_request_shape
Create Date: 2026-12-06
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003_trace_and_pages"
down_revision: str | None = "0002_request_shape"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STEP_KIND = postgresql.ENUM("search", "fetch", "llm_call", "verify", "agent_call", name="step_kind",
                            create_type=False)


def upgrade() -> None:
    STEP_KIND.create(op.get_bind(), checkfirst=False)
    op.create_table(
        "trace_steps",
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("kind", STEP_KIND, nullable=False),
        sa.Column("model_id", sa.SmallInteger(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("cost_usd", sa.Numeric(10, 6), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        # Decision 24, rule 5: the one JSON column. Details that differ by step kind.
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"),
                  nullable=False),
        sa.CheckConstraint("cost_usd IS NULL OR cost_usd >= 0", name=op.f("ck_trace_steps_cost_not_negative")),
        sa.CheckConstraint("duration_ms IS NULL OR duration_ms >= 0",
                           name=op.f("ck_trace_steps_duration_not_negative")),
        sa.CheckConstraint("(input_tokens IS NULL OR input_tokens >= 0) AND "
                           "(output_tokens IS NULL OR output_tokens >= 0)",
                           name=op.f("ck_trace_steps_tokens_not_negative")),
        sa.ForeignKeyConstraint(["model_id"], ["models.id"], name=op.f("fk_trace_steps_model_id_models")),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"], name=op.f("fk_trace_steps_run_id_runs"),
                                ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_trace_steps")),
        sa.UniqueConstraint("run_id", "seq", name=op.f("uq_trace_steps_run_id_seq")),
    )
    op.create_table(
        "pages",
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.Text(), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.CheckConstraint("content_hash ~ '^[0-9a-f]{64}$'", name=op.f("ck_pages_content_hash_is_sha256")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_pages")),
        sa.UniqueConstraint("url", "content_hash", name=op.f("uq_pages_url_content_hash")),
    )
    op.create_table(
        "step_pages",
        sa.Column("step_id", sa.BigInteger(), nullable=False),
        sa.Column("page_id", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(["page_id"], ["pages.id"], name=op.f("fk_step_pages_page_id_pages")),
        sa.ForeignKeyConstraint(["step_id"], ["trace_steps.id"], name=op.f("fk_step_pages_step_id_trace_steps"),
                                ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("step_id", "page_id", name=op.f("pk_step_pages")),
    )


def downgrade() -> None:
    op.drop_table("step_pages")
    op.drop_table("pages")
    op.drop_table("trace_steps")
    STEP_KIND.drop(op.get_bind(), checkfirst=False)
