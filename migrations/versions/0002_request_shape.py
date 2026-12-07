"""the request's shape: output_schema_fields, input_rows, input_row_values

Revision ID: 0002_request_shape
Revises: 0001_models_and_runs
Create Date: 2026-12-06
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_request_shape"
down_revision: str | None = "0001_models_and_runs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FIELD_TYPE = postgresql.ENUM("string", "number", "integer", "boolean", "date", name="field_type",
                             create_type=False)


def upgrade() -> None:
    FIELD_TYPE.create(op.get_bind(), checkfirst=False)
    op.create_table(
        "output_schema_fields",
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("field_path", sa.Text(), nullable=False),
        sa.Column("field_type", FIELD_TYPE, nullable=False),
        sa.Column("required", sa.Boolean(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"], name=op.f("fk_output_schema_fields_run_id_runs"),
                                ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_output_schema_fields")),
        sa.UniqueConstraint("run_id", "field_path", name=op.f("uq_output_schema_fields_run_id_field_path")),
    )
    op.create_table(
        "input_rows",
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("row_index", sa.Integer(), nullable=False),
        sa.CheckConstraint("row_index >= 0", name=op.f("ck_input_rows_row_index_not_negative")),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"], name=op.f("fk_input_rows_run_id_runs"),
                                ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_input_rows")),
        sa.UniqueConstraint("run_id", "row_index", name=op.f("uq_input_rows_run_id_row_index")),
    )
    op.create_table(
        "input_row_values",
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("row_id", sa.BigInteger(), nullable=False),
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("value", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["row_id"], ["input_rows.id"], name=op.f("fk_input_row_values_row_id_input_rows"),
                                ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_input_row_values")),
        sa.UniqueConstraint("row_id", "key", name=op.f("uq_input_row_values_row_id_key")),
    )


def downgrade() -> None:
    op.drop_table("input_row_values")
    op.drop_table("input_rows")
    op.drop_table("output_schema_fields")
    FIELD_TYPE.drop(op.get_bind(), checkfirst=False)
