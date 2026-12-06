"""field_answers: url and reason

url: the cited URL. page_id links only fetched pages, but most low-effort citations quote a search
result's snippet (decision 28), which has no page row, so without url the citation's source is lost.
reason: why a field is not_found, or an estimate's basis (decision 23's calibration types).

Revision ID: 0006_field_answers_url_reason
Revises: 0005_step_kind_harness_events
Create Date: 2026-12-06
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006_field_answers_url_reason"
down_revision: str | None = "0005_step_kind_harness_events"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("field_answers", sa.Column("url", sa.Text(), nullable=True))
    op.add_column("field_answers", sa.Column("reason", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("field_answers", "reason")
    op.drop_column("field_answers", "url")
