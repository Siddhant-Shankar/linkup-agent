# Architecture: storage and the request path

Status: **decided 2026-12-05**. The decision records are [decisions/24-storage.md](../decisions/24-storage.md) for storage and [decisions/26-judging.md](../decisions/26-judging.md) for scoring. This page covers the design and the reasons for it.

Two diagrams live in their own files:

1. [what we store, as an ER diagram](diagrams/er-diagram.md);
2. [how one request moves through the harness](diagrams/request-flow.md).

**What changed from the first version of this page:** search results are no longer their own table (they sit in the search step's payload), Exa's raw response is no longer a column on `runs` (it is the payload of an `agent_call` trace step), and migrations are Alembic revisions instead of plain `.sql` files. Decision 24 has the full list.

---

## 1. Storage in brief

- **Postgres is the store. Alembic owns the schema.** No table, column, type or constraint changes except through a migration.
- **Typed columns, Postgres enums, normalised tables.** Money, times, counts and ids have real types. Fixed value sets are enums. Lists and maps become child rows. The one JSON column is `trace_steps.payload`.
- **Committed JSONL exports are still the source of truth for the README tables.** One file per table, with the same column names as the database. The README generator reads those files, never a live database (CLAUDE.md section 5, decision 22).
- **The repo gets page excerpts, not full page text.** About 1,000 characters around each cited quote and each gold value.
- **Hosted Postgres is Neon's free tier.** `DATABASE_URL` is in Secret Manager for Cloud Run and in `.env` locally.

## 2. What each table is for

The columns are listed in [decision 24](../decisions/24-storage.md). The ER diagram is in [diagrams/er-diagram.md](diagrams/er-diagram.md).

**`models`** is a lookup of model names.

- `runs` points at it, so a model name is stored once and a typo can't create a second spelling.

**`runs`** has one row per agent run, for both agents.

- It holds the query, effort, agent, model, agent version, status, total cost, token counts, wall time and the start and finish times.
- Exa runs go in the same table with `agent = exa`, so every comparison is a plain `GROUP BY agent`.
- `origin` (`cli`, `web`, `bench`) keeps demo and CLI runs out of benchmark numbers.
- Cost, tokens and wall time are typed columns so cost per correct answer and latency are sums and percentiles.

**`output_schema_fields`** has one row per field of the caller's `outputSchema`.

- It holds the `field_path`, the `field_type` (`string`, `number`, `integer`, `boolean`, `date`), whether it is required, and its description.
- It is a table instead of a JSON schema blob, so "which fields did this run have to fill" is a query.
- (`run_id`, `field_path`) is unique.

**`input_rows` and `input_row_values`** hold an enrichment table (`input.data`).

- `input_rows` has one row per input row, keyed by (`run_id`, `row_index`).
- `input_row_values` has one row per cell: `row_id`, `key`, `value`. A row's cells are child rows, not an object in a column.

**`trace_steps`** is the trace, one row per event.

- `kind` is `search`, `fetch`, `llm_call` or `verify`.
- What gets summed (duration, cost, tokens) is a typed column. What differs by kind (query and results, URL and status, messages and stop reason) goes in `payload`, the one `jsonb` exception, because it is read one step at a time.
- (`run_id`, `seq`) is unique. Steps are written in order by one writer.
- `model_id` is set on `llm_call` steps, so cost by model (main model against the Haiku page reader) is a `GROUP BY`.
- **Exa calls are `agent_call` steps.** Each call to Exa's API is one row, with the raw response body in `payload`.
- **Search results now sit in the search step's payload.** The retrieval question from decision 15, "did the gold source come back, and at what rank?", is therefore a `jsonb` query over search steps.

**`pages` and `step_pages`** are the fetched-page store, kept for citation checks.

- `pages` holds the URL, a content hash, the fetch time and the text. `step_pages` links a fetch or verify step to the page it read.
- `pages` is unique on (`url`, `content_hash`), so a page that changes between fetches gets a second row. `step_pages` points at the exact version a run saw, and the verifier checks each quote against that text.

**`field_answers`** has one row per answered field.

- It joins to `output_schema_fields` on (`run_id`, `field_path`) and to `input_rows` on `row_id`. `row_id` is null for a task with no input table.
- `value` is text. It is read using the declared `field_type`, so one column holds strings, numbers and dates.
- `answer_type` is `sourced_fact`, `labeled_estimate`, `unsupported` or `not_found`.
- `citation_status` is `verified`, `url_not_seen`, `quote_not_on_page` or `not_checked`. It comes from one verifier, run the same way for Exa runs and Linkup runs, so citation precision has one definition.
- `page_id` and `quote` point at what the answer was checked against.

**Derived numbers are views, not stored tables.** Cost per correct answer, field accuracy, citation precision, latency p50 and p90, freshness and failure rate are all views over the tables above. A stored rollup could drift from the rows it summarises; a view can't.

**Benchmark tables come later.** `tasks`, `gold_values` and `scores` will be designed under the same rules.

## 3. The recorder

- **The agent core never touches storage.** `run(params, on_event)` only emits events. A recorder subscribed to `on_event` writes them.
- **The CLI, the benchmark runner and the API server all wire up the same recorder,** so a trace looks the same wherever it came from.
- **Quickstart without a database.** When `DATABASE_URL` is unset, the CLI writes the same tables as JSONL files, with the same columns and enum values. The 5-minute quickstart needs no Postgres.
- **Exports:** the committed JSONL files are written from the database, one per table, with stable ordering so a re-export gives a clean `git diff`. `pages` is exported as excerpts only.

## 4. Migrations

The detail is in [decision 24](../decisions/24-storage.md). In short:

- One migration per change, and a merged migration is never edited.
- Autogenerate is a first draft, and a person reads every operation.
- Enums are created and dropped explicitly. Adding an enum value is its own migration.
- Every migration has a working downgrade.
- One naming convention for constraints, set once on the SQLAlchemy `MetaData`.
- Each migration is tested before merging with `upgrade head`, `downgrade base`, `upgrade head` on a clean database.

No migrations are written yet. The first one is written when the build starts.

## 5. Request flow

See [diagrams/request-flow.md](diagrams/request-flow.md). The scorer (decision 26), the disagreement labelling pass (decision 15) and the README generator (CLAUDE.md section 5) run after the request.

## 6. What Postgres buys the hosted demo

The deployment plan had a `RunStore` that was SQLite or in-memory, and it had to pin Cloud Run to one instance because "a poll lands on another instance and 404s". With Postgres:

- **Shared run state.** Run status and traces live outside the container. A poll or an SSE reconnect can land on any instance. A restart no longer loses run history; the start-up hook only marks unfinished runs as `failed`.
- **Live events across instances.** Each step insert can also send a `NOTIFY`, and the SSE endpoint can `LISTEN`, so any instance can stream any run.
- **A queue without Redis, later.** The Kubernetes write-up can use `runs` itself as the work queue: workers claim `status = 'queued'` rows with `FOR UPDATE SKIP LOCKED`. One fewer moving part than Redis plus a worker library.
- **The daily spend kill switch is one query:** the sum of `runs.total_cost_usd` over `origin = 'web'` runs created in the last day.

We keep `max-instances=1` for the demo anyway: it is the cheapest spend guard. The point is that the limit is now a cost choice, not a correctness requirement.
