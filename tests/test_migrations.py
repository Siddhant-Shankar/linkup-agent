"""Alembic migrations against a real Postgres (decision 24, Alembic rule 6).

Runs only when TEST_DATABASE_URL points at a disposable database: the test drops and recreates
its public schema. Locally:

    docker run -d --name lagent-pg -e POSTGRES_USER=lagent -e POSTGRES_PASSWORD=lagent \
        -e POSTGRES_DB=lagent -p 55432:5432 postgres:17
    TEST_DATABASE_URL=postgresql://lagent:lagent@localhost:55432/lagent uv run pytest tests/test_migrations.py
"""
from __future__ import annotations

import os
import uuid
from pathlib import Path

import pytest

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL not set")

ROOT = Path(__file__).resolve().parents[1]
REVISIONS = ["0001_models_and_runs", "0002_request_shape", "0003_trace_and_pages", "0004_field_answers",
             "0005_step_kind_harness_events", "0006_field_answers_url_reason"]
TABLES_AT = {
    "0001_models_and_runs": {"models", "runs"},
    "0002_request_shape": {"output_schema_fields", "input_rows", "input_row_values"},
    "0003_trace_and_pages": {"trace_steps", "pages", "step_pages"},
    "0004_field_answers": {"field_answers"},
}
ENUMS_AT = {
    "0001_models_and_runs": {"effort_level", "agent_kind", "run_status", "run_origin"},
    "0002_request_shape": {"field_type"},
    "0003_trace_and_pages": {"step_kind"},
    "0004_field_answers": {"answer_type", "citation_status"},
}


@pytest.fixture(scope="module")
def engine():
    from sqlalchemy import create_engine, text

    from lagent.db.url import sqlalchemy_url
    eng = create_engine(sqlalchemy_url(URL))
    with eng.begin() as c:
        c.execute(text("DROP SCHEMA public CASCADE"))
        c.execute(text("CREATE SCHEMA public"))
    yield eng
    eng.dispose()


@pytest.fixture(scope="module")
def cfg():
    from alembic.config import Config
    os.environ["DATABASE_URL"] = URL
    c = Config(str(ROOT / "alembic.ini"))
    c.set_main_option("script_location", str(ROOT / "migrations"))
    return c


def _state(engine):
    from sqlalchemy import inspect, text
    with engine.connect() as c:
        tables = set(inspect(c).get_table_names()) - {"alembic_version"}
        enums = {r[0] for r in c.execute(text("SELECT typname FROM pg_type WHERE typtype = 'e'"))}
        kinds = [r[0] for r in c.execute(text(
            "SELECT e.enumlabel FROM pg_enum e JOIN pg_type t ON t.oid = e.enumtypid "
            "WHERE t.typname = 'step_kind' ORDER BY e.enumsortorder"))]
    return tables, enums, kinds


def _expected(upto: int):
    tables, enums = set(), set()
    for rev in REVISIONS[:upto]:
        tables |= TABLES_AT.get(rev, set())
        enums |= ENUMS_AT.get(rev, set())
    return tables, enums


def _seed(engine):
    """One run with a row of every table, including a step of a kind added in 0005."""
    from sqlalchemy import text
    run = uuid.uuid4()
    with engine.begin() as c:
        mid = c.execute(text("INSERT INTO models (name) VALUES ('claude-haiku-5-5') RETURNING id")).scalar()
        c.execute(text("INSERT INTO runs (id, query, effort, agent, origin, model_id, status, total_cost_usd, "
                       "created_at) VALUES (:id, 'q', 'low', 'linkup', 'cli', :m, 'succeeded', 0.006, now())"),
                  {"id": run, "m": mid})
        c.execute(text("INSERT INTO output_schema_fields (run_id, field_path, field_type, required) "
                       "VALUES (:r, 'rows[].ceo', 'string', true)"), {"r": run})
        row = c.execute(text("INSERT INTO input_rows (run_id, row_index) VALUES (:r, 0) RETURNING id"),
                        {"r": run}).scalar()
        c.execute(text("INSERT INTO input_row_values (row_id, key, value) VALUES (:row, 'company', 'Acme')"),
                  {"row": row})
        step = c.execute(text("INSERT INTO trace_steps (run_id, seq, kind, started_at, payload) VALUES "
                              "(:r, 0, 'fetch', now(), '{\"url\": \"https://a.example\"}') RETURNING id"),
                         {"r": run}).scalar()
        c.execute(text("INSERT INTO trace_steps (run_id, seq, kind, started_at) VALUES (:r, 1, 'trim', now())"),
                  {"r": run})
        page = c.execute(text("INSERT INTO pages (url, content_hash, fetched_at, text) VALUES "
                              "('https://a.example', repeat('a', 64), now(), 'Acme CEO is Jo.') RETURNING id")).scalar()
        c.execute(text("INSERT INTO step_pages (step_id, page_id) VALUES (:s, :p)"), {"s": step, "p": page})
        c.execute(text("INSERT INTO field_answers (run_id, row_id, field_path, value, answer_type, citation_status, "
                       "page_id, quote, url, reason) VALUES (:r, :row, 'rows[].ceo', 'Jo', 'sourced_fact', "
                       "'value_not_in_quote', :p, 'Acme CEO is Jo.', 'https://a.example', NULL)"),
                  {"r": run, "row": row, "p": page})
    return run


def test_upgrade_downgrade_upgrade_on_a_clean_database(engine, cfg):
    from alembic import command

    # 1. upgrade, one revision at a time, checking what each one created
    for i, rev in enumerate(REVISIONS, 1):
        command.upgrade(cfg, rev)
        tables, enums, _ = _state(engine)
        assert (tables, enums) == _expected(i), rev
    assert _state(engine)[2][-7:] == ["trim", "reader", "gate", "budget", "table", "run_start", "run_end"]

    # 2. the models match the migrations
    command.check(cfg)

    # 3. downgrade, one revision at a time, with data in every table
    _seed(engine)
    for i in range(len(REVISIONS) - 1, -1, -1):
        command.downgrade(cfg, REVISIONS[i - 1] if i else "base")
        tables, enums, kinds = _state(engine)
        assert (tables, enums) == _expected(i), REVISIONS[i]
        if i == 4:   # after 0005's downgrade: the type is rebuilt, the 'trim' step is gone, 'fetch' stays
            assert kinds == ["search", "fetch", "llm_call", "verify", "agent_call"]
            from sqlalchemy import text
            with engine.connect() as c:
                assert [r[0] for r in c.execute(text("SELECT kind::text FROM trace_steps"))] == ["fetch"]
    assert _state(engine)[:2] == (set(), set())

    # 4. upgrade again from base
    command.upgrade(cfg, "head")
    assert _state(engine)[:2] == _expected(len(REVISIONS))
    command.check(cfg)


def test_constraints_reject_bad_rows(engine, cfg):
    from alembic import command
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    command.upgrade(cfg, "head")
    _seed(engine)
    bad = [
        "INSERT INTO runs (id, query, effort, agent, origin, model_id, status, created_at) "
        "SELECT gen_random_uuid(), 'q', 'extreme', 'linkup', 'cli', 1, 'succeeded', now()",   # enum
        "INSERT INTO pages (url, content_hash, fetched_at, text) VALUES ('u', 'nothex', now(), 't')",
        "INSERT INTO input_rows (run_id, row_index) SELECT id, -1 FROM runs LIMIT 1",
    ]
    for sql in bad:
        with pytest.raises(DBAPIError):
            with engine.begin() as c:
                c.execute(text(sql))
