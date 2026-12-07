# Decision 24: Storage is Postgres with Alembic, typed columns and normalised tables

Decided 2026-12-05 by Sidhant. **Amended 2026-12-06** (Sidhant) to cover migrations 0005 and 0006 and decision 28's fifth citation status; what was built is in [decision 31](31-storage-as-built.md).

**This is a standing rule:** it applies to every table we add later, the benchmark tables included. It replaces the earlier version of this decision (Postgres with a JSONL fallback, 12 tables with `jsonb` columns, plain SQL migrations); git history keeps that version.

Diagrams:

- what we store: [docs/diagrams/er-diagram.md](../docs/diagrams/er-diagram.md)
- how one request moves through the harness: [docs/diagrams/request-flow.md](../docs/diagrams/request-flow.md)
- the design in prose: [docs/architecture.md](../docs/architecture.md)

## The rule

1. **Postgres is the store. Alembic owns the schema.** No table, column, type or constraint changes except through a migration. With no `DATABASE_URL`, the CLI writes the same tables as JSONL instead (settled point 1 below).
2. **Typed columns.** Money is `numeric(10,6)`, times are `timestamptz`, counts are `integer`, ids are `uuid` or `bigint`.
3. **Fixed value sets are Postgres enums,** not `text` with a check constraint.
4. **Separate normalised tables.** A list or a map becomes child rows, never an array or an object in a column.
5. **No JSON blobs, with one exception:** `trace_steps.payload` (`jsonb`), the details of a trace step that differ by kind.

## Enums

| Enum | Values |
|---|---|
| `effort_level` | `low`, `medium`, `high` |
| `agent_kind` | `linkup`, `exa` |
| `run_status` | `queued`, `running`, `succeeded`, `failed`, `cancelled`, `budget_exceeded`, `timed_out` |
| `run_origin` | `cli`, `web`, `bench` |
| `step_kind` | `search`, `fetch`, `llm_call`, `verify`, `agent_call`, and the harness events `trim`, `reader`, `gate`, `budget`, `table`, `run_start`, `run_end` (migration 0005) |
| `answer_type` | `sourced_fact`, `labeled_estimate`, `unsupported`, `not_found` |
| `citation_status` | `verified`, `url_not_seen`, `quote_not_on_page`, `value_not_in_quote` (decision 28), `not_checked` |
| `field_type` | `string`, `number`, `integer`, `boolean`, `date` |

## Tables

| Table | Columns | Keys and constraints |
|---|---|---|
| `models` | lookup of model names | `name` unique |
| `runs` | `id`, `query`, `effort`, `agent`, `origin`, `model_id`, `agent_version`, `status`, `total_cost_usd numeric(10,6)`, `input_tokens`, `output_tokens`, `wall_ms`, `created_at`, `finished_at` | `id uuid` primary key; `model_id` → `models` |
| `output_schema_fields` | `run_id`, `field_path`, `field_type`, `required`, `description` | unique (`run_id`, `field_path`) |
| `input_rows` | `run_id`, `row_index` | unique (`run_id`, `row_index`) |
| `input_row_values` | `row_id`, `key`, `value` | `row_id` → `input_rows` |
| `trace_steps` | `run_id`, `seq`, `kind`, `model_id` (nullable), `started_at`, `duration_ms`, `cost_usd`, `input_tokens`, `output_tokens`, `payload jsonb` | unique (`run_id`, `seq`); `model_id` → `models` |
| `pages` | `url`, `content_hash`, `fetched_at`, `text` | unique (`url`, `content_hash`): one row per version of a page |
| `step_pages` | `step_id`, `page_id` | links a fetch or verify step to the exact page version it read |
| `field_answers` | `run_id`, `row_id` (nullable), `field_path`, `value`, `answer_type`, `citation_status`, `page_id` (nullable), `quote`, `url` (nullable), `reason` (nullable) | `row_id` → `input_rows`, `page_id` → `pages` |

**Benchmark tables come later, under the same rules:** `tasks`, `gold_values`, `scores`. Decisions 25 and 26 name things like `field_scores`, `pair_judgments.label_map` and `bench_runs.judge_model`. Those get redesigned under this rule when we build them; a label map, for example, becomes columns or rows, not `jsonb`.

## Alembic rules

1. **One migration per change.** Each schema change is its own revision, with a message that says what it does. A merged migration is never edited; mistakes are fixed with a new one.
2. **Autogenerate, then review by hand.** Autogenerate is a first draft. A person reads every operation before it is committed, because autogenerate gets enum changes, renames (it sees a drop plus an add) and server defaults wrong.
3. **Enums are created and dropped explicitly.** Columns use the enum with `create_type=False`. `upgrade()` creates the type before the first table that uses it. `downgrade()` drops it after the last table that uses it is gone. Adding a value is its own migration (`ALTER TYPE ... ADD VALUE`), and its downgrade rebuilds the type without that value.
4. **Every migration has a working downgrade.** No `pass`, no `NotImplementedError`.
5. **One naming convention for constraints,** set once on the SQLAlchemy `MetaData`, so every constraint has a predictable name that a later migration can drop:

   | Kind | Pattern |
   |---|---|
   | index | `ix_%(column_0_label)s` |
   | unique | `uq_%(table_name)s_%(column_0_N_name)s` |
   | check | `ck_%(table_name)s_%(constraint_name)s` |
   | foreign key | `fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s` |
   | primary key | `pk_%(table_name)s` |

6. **Tested before merging:** `alembic upgrade head`, then `alembic downgrade base`, then `alembic upgrade head` again, on a clean database.

**Migrations 0001 to 0006 exist** (decision 31): the eight tables above in four migrations, then two additions.

## Amendment, 2026-12-06: migrations 0005 and 0006

1. **`step_kind` also covers the harness's own events** (0005): `trim`, `reader`, `gate`, `budget`, `table`, `run_start`, `run_end`. The trace records them, and decision 15's reading-error label needs the trim events. Like every step, their details live in `payload`; any cost or duration they carry is a typed column.
2. **`field_answers.url` and `field_answers.reason`** (0006). `page_id` links only fetched pages, but a citation may quote a search snippet (decision 28), which has no page row, so `url` keeps the cited source. `reason` keeps why a field is `not_found`, or an estimate's basis (decision 23).
3. **`citation_status` has five values from the first migration,** with `value_not_in_quote` (decision 28).

## Why

- **The database checks the data for us.** A typed column rejects a negative token count or a cost stored as text. An enum rejects a misspelt status or effort level. That matters most in a benchmark, where one silently wrong row moves a published number.
- **Every metric is a join or a `GROUP BY`.** Cost per correct answer, field accuracy, citation precision and latency come from typed columns and child rows. None of them needs a JSON scan.
- **One `jsonb` exception, kept on purpose.** A search step, a fetch step, an LLM call and an Exa call carry different details (query and results, URL and status, messages and stop reason, Exa's raw response). Those details are read one step at a time when tracing a run, not summed. Everything that is summed (cost, tokens, duration) is a typed column on the same row.
- **Alembic gives a reviewable, reversible schema history,** which suits a repo whose git history is part of the deliverable.

## What still holds, and what changed

- **Still holds:**
  - Benchmark results and traces are exported to committed JSONL files, one per table, with the same column names (CLAUDE.md section 5, decision 22). The README tables are generated from those files, never from a live database.
  - Hosted Postgres is Neon's free tier, with `DATABASE_URL` in Secret Manager for Cloud Run and in `.env` locally.
  - The repo gets page excerpts (about 1,000 characters around each cited quote and each gold value), not full page text.
- **Changed from the earlier version:**
  - Search results are no longer their own table (`search_hits`). They live in the search step's `payload`.
  - Exa's raw response is no longer a column (`runs.raw_response`). It is the payload of an `agent_call` step (below).
  - Migrations are Alembic revisions, not plain numbered `.sql` files. Autogenerate needs SQLAlchemy table metadata, so the schema is declared as SQLAlchemy 2 tables. Queries can still be plain SQL.

## Settled by Sidhant on 2026-12-05

The first draft of this rule left five points open. Sidhant settled them:

1. **The JSONL fallback stays.** When `DATABASE_URL` is unset, the CLI writes the same tables as JSONL files, with the same column names and enum values. The 5-minute quickstart therefore needs no database.
2. **`runs.origin` is a new enum column, `run_origin` (`cli`, `web`, `bench`).** The demo's daily spend kill switch sums `total_cost_usd` over `origin = 'web'` runs, and benchmark views filter on `origin = 'bench'`, so demo and CLI runs never leak into benchmark numbers.
3. **`trace_steps.model_id` is a new nullable foreign key to `models`.** It is set on `llm_call` steps, so cost by model (the main model against the Haiku page reader at medium and high) is a `GROUP BY`. It is null on search, fetch and verify steps.
4. **`pages` is unique on (`url`, `content_hash`), not on `url`.** A page that changes gets a second row instead of overwriting the first. `step_pages` points at the exact version a run saw, so the verifier checks each quote against the text the agent actually read.
5. **Exa calls are trace steps of a new kind, `agent_call`.** Each call to Exa's API (create, poll, final result) is one `trace_steps` row, with the raw response body in `payload` and, when the call reports one, its cost in `cost_usd`. Exa runs use the same `runs` and `field_answers` tables as ours, with `agent = 'exa'`. Nothing Exa returns is lost, and it stays inside the one `jsonb` exception.
