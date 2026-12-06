"""field_answers, with the answer and citation enums

Revision ID: 0004_field_answers
Revises: 0003_trace_and_pages
Create Date: 2026-12-06
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004_field_answers"
down_revision: str | None = "0003_trace_and_pages"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ANSWER_TYPE = postgresql.ENUM("sourced_fact", "labeled_estimate", "unsupported", "not_found",
                              name="answer_type", create_type=False)
# Decision 28: five values from the start; value_not_in_quote is not in decision 24's table.
CITATION_STATUS = postgresql.ENUM("verified", "url_not_seen", "quote_not_on_page", "value_not_in_quote",
                                  "not_checked", name="citation_status", create_type=False)


def upgrade() -> None:
    bind = op.get_bind()
    ANSWER_TYPE.create(bind, checkfirst=False)
    CITATION_STATUS.create(bind, checkfirst=False)
    op.create_table(
        "field_answers",
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("row_id", sa.BigInteger(), nullable=True),
        sa.Column("field_path", sa.Text(), nullable=False),
        sa.Column("value", sa.Text(), nullable=True),
        sa.Column("answer_type", ANSWER_TYPE, nullable=False),
        sa.Column("citation_status", CITATION_STATUS, nullable=False),
        sa.Column("page_id", sa.BigInteger(), nullable=True),
        sa.Column("quote", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["page_id"], ["pages.id"], name=op.f("fk_field_answers_page_id_pages")),
        sa.ForeignKeyConstraint(["row_id"], ["input_rows.id"], name=op.f("fk_field_answers_row_id_input_rows"),
                                ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"], name=op.f("fk_field_answers_run_id_runs"),
                                ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_field_answers")),
    )
    op.create_index(op.f("ix_field_answers_run_id"), "field_answers", ["run_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_field_answers_run_id"), table_name="field_answers")
    op.drop_table("field_answers")
    bind = op.get_bind()
    CITATION_STATUS.drop(bind, checkfirst=False)
    ANSWER_TYPE.drop(bind, checkfirst=False)
