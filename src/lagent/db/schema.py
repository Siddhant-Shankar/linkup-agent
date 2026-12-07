"""The run store's schema as SQLAlchemy 2 tables (decision 24; docs/diagrams/er-diagram.md).

Alembic owns the database: these tables are what the migrations in migrations/versions build,
declared here so autogenerate can check that the two agree (`alembic check`). Change one, change
the other, in a new migration.
"""
from __future__ import annotations

from sqlalchemy import (
    BigInteger, Boolean, CheckConstraint, Column, DateTime, Enum, ForeignKey, Identity, Index,
    Integer, MetaData, Numeric, PrimaryKeyConstraint, SmallInteger, Table, Text, UniqueConstraint,
    Uuid, text,
)
from sqlalchemy.dialects.postgresql import JSONB

# Decision 24, Alembic rule 5: one naming convention, so every constraint can be dropped by name.
NAMING = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}
metadata = MetaData(naming_convention=NAMING)

# ---------------------------------------------------------------- enums (values as of head)

EFFORT_LEVEL = ("low", "medium", "high")
AGENT_KIND = ("linkup", "exa")
RUN_STATUS = ("queued", "running", "succeeded", "failed", "cancelled", "budget_exceeded", "timed_out")
RUN_ORIGIN = ("cli", "web", "bench")
FIELD_TYPE = ("string", "number", "integer", "boolean", "date")
STEP_KIND_0003 = ("search", "fetch", "llm_call", "verify", "agent_call")
STEP_KIND_ADDED_0005 = ("trim", "reader", "gate", "budget", "table", "run_start", "run_end")
STEP_KIND = STEP_KIND_0003 + STEP_KIND_ADDED_0005
ANSWER_TYPE = ("sourced_fact", "labeled_estimate", "unsupported", "not_found")
# Decision 28: value_not_in_quote is the fifth value, present from the first migration.
CITATION_STATUS = ("verified", "url_not_seen", "quote_not_on_page", "value_not_in_quote", "not_checked")


def _enum(name: str, values: tuple[str, ...]) -> Enum:
    return Enum(*values, name=name, native_enum=True, create_constraint=False,
                validate_strings=True)


effort_level = _enum("effort_level", EFFORT_LEVEL)
agent_kind = _enum("agent_kind", AGENT_KIND)
run_status = _enum("run_status", RUN_STATUS)
run_origin = _enum("run_origin", RUN_ORIGIN)
field_type = _enum("field_type", FIELD_TYPE)
step_kind = _enum("step_kind", STEP_KIND)
answer_type = _enum("answer_type", ANSWER_TYPE)
citation_status = _enum("citation_status", CITATION_STATUS)

MONEY = Numeric(10, 6)
TS = DateTime(timezone=True)

# ---------------------------------------------------------------- 0001: models, runs

models = Table(
    "models", metadata,
    Column("id", SmallInteger, Identity(), primary_key=True),
    Column("name", Text, nullable=False),
    UniqueConstraint("name"),
)

runs = Table(
    "runs", metadata,
    Column("id", Uuid, primary_key=True),
    Column("query", Text, nullable=False),
    Column("effort", effort_level, nullable=False),
    Column("agent", agent_kind, nullable=False),
    Column("origin", run_origin, nullable=False),
    Column("model_id", SmallInteger, ForeignKey("models.id"), nullable=False),
    Column("agent_version", Text),
    Column("status", run_status, nullable=False),
    Column("total_cost_usd", MONEY, nullable=False, server_default=text("0")),
    Column("input_tokens", Integer, nullable=False, server_default=text("0")),
    Column("output_tokens", Integer, nullable=False, server_default=text("0")),
    Column("wall_ms", Integer),
    Column("created_at", TS, nullable=False),
    Column("finished_at", TS),
    CheckConstraint("total_cost_usd >= 0", name="cost_not_negative"),
    CheckConstraint("input_tokens >= 0 AND output_tokens >= 0", name="tokens_not_negative"),
    CheckConstraint("wall_ms IS NULL OR wall_ms >= 0", name="wall_ms_not_negative"),
)
Index(None, runs.c.origin, runs.c.created_at)

# ---------------------------------------------------------------- 0002: the request's shape

output_schema_fields = Table(
    "output_schema_fields", metadata,
    Column("id", BigInteger, Identity(), primary_key=True),
    Column("run_id", Uuid, ForeignKey("runs.id", ondelete="CASCADE"), nullable=False),
    Column("field_path", Text, nullable=False),
    Column("field_type", field_type, nullable=False),
    Column("required", Boolean, nullable=False),
    Column("description", Text),
    UniqueConstraint("run_id", "field_path"),
)

input_rows = Table(
    "input_rows", metadata,
    Column("id", BigInteger, Identity(), primary_key=True),
    Column("run_id", Uuid, ForeignKey("runs.id", ondelete="CASCADE"), nullable=False),
    Column("row_index", Integer, nullable=False),
    UniqueConstraint("run_id", "row_index"),
    CheckConstraint("row_index >= 0", name="row_index_not_negative"),
)

input_row_values = Table(
    "input_row_values", metadata,
    Column("id", BigInteger, Identity(), primary_key=True),
    Column("row_id", BigInteger, ForeignKey("input_rows.id", ondelete="CASCADE"), nullable=False),
    Column("key", Text, nullable=False),
    Column("value", Text),
    UniqueConstraint("row_id", "key"),
)

# ---------------------------------------------------------------- 0003: the trace and the pages read

trace_steps = Table(
    "trace_steps", metadata,
    Column("id", BigInteger, Identity(), primary_key=True),
    Column("run_id", Uuid, ForeignKey("runs.id", ondelete="CASCADE"), nullable=False),
    Column("seq", Integer, nullable=False),
    Column("kind", step_kind, nullable=False),
    Column("model_id", SmallInteger, ForeignKey("models.id")),
    Column("started_at", TS, nullable=False),
    Column("duration_ms", Integer),
    Column("cost_usd", MONEY),
    Column("input_tokens", Integer),
    Column("output_tokens", Integer),
    Column("payload", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    UniqueConstraint("run_id", "seq"),
    CheckConstraint("cost_usd IS NULL OR cost_usd >= 0", name="cost_not_negative"),
    CheckConstraint("duration_ms IS NULL OR duration_ms >= 0", name="duration_not_negative"),
    CheckConstraint("(input_tokens IS NULL OR input_tokens >= 0) AND "
                    "(output_tokens IS NULL OR output_tokens >= 0)", name="tokens_not_negative"),
)

pages = Table(
    "pages", metadata,
    Column("id", BigInteger, Identity(), primary_key=True),
    Column("url", Text, nullable=False),
    Column("content_hash", Text, nullable=False),
    Column("fetched_at", TS, nullable=False),
    Column("text", Text, nullable=False),
    UniqueConstraint("url", "content_hash"),
    CheckConstraint("content_hash ~ '^[0-9a-f]{64}$'", name="content_hash_is_sha256"),
)

step_pages = Table(
    "step_pages", metadata,
    Column("step_id", BigInteger, ForeignKey("trace_steps.id", ondelete="CASCADE"), nullable=False),
    Column("page_id", BigInteger, ForeignKey("pages.id"), nullable=False),
    PrimaryKeyConstraint("step_id", "page_id"),
)

# ---------------------------------------------------------------- 0004: answers (+ 0006: url, reason)

field_answers = Table(
    "field_answers", metadata,
    Column("id", BigInteger, Identity(), primary_key=True),
    Column("run_id", Uuid, ForeignKey("runs.id", ondelete="CASCADE"), nullable=False),
    Column("row_id", BigInteger, ForeignKey("input_rows.id", ondelete="CASCADE")),
    Column("field_path", Text, nullable=False),
    Column("value", Text),
    Column("answer_type", answer_type, nullable=False),
    Column("citation_status", citation_status, nullable=False),
    Column("page_id", BigInteger, ForeignKey("pages.id")),
    Column("quote", Text),
    Column("url", Text),        # 0006: the cited URL, also when the quote came from a search snippet
    Column("reason", Text),     # 0006: why not_found, or an estimate's basis
)
Index(None, field_answers.c.run_id)
