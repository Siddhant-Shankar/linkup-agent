# Decision 31: The run store as built (Alembic 0001-0006)

Built 2026-12-06 from [decision 24](24-storage.md) at Sidhant's request. Migrations 0005 and 0006 added things decision 24 did not have; Sidhant accepted both the same day and decision 24 was amended to include them.

## Migrations

| Revision | Creates | Enums created |
|---|---|---|
| `0001_models_and_runs` | `models`, `runs` | `effort_level`, `agent_kind`, `run_status`, `run_origin` |
| `0002_request_shape` | `output_schema_fields`, `input_rows`, `input_row_values` | `field_type` |
| `0003_trace_and_pages` | `trace_steps`, `pages`, `step_pages` | `step_kind` (decision 24's five values) |
| `0004_field_answers` | `field_answers` | `answer_type`, `citation_status` (five values, decision 28) |
| `0005_step_kind_harness_events` | `step_kind` + `trim`, `reader`, `gate`, `budget`, `table`, `run_start`, `run_end` | |
| `0006_field_answers_url_reason` | `field_answers.url`, `field_answers.reason` | |

- Each follows decision 24's Alembic rules: enums created before and dropped after the tables that use them, a working downgrade, constraint names from the one naming convention, and `upgrade head`, `downgrade base`, `upgrade head` on a clean Postgres 17 before commit. `alembic check` finds no difference between the migrations and `lagent/db/schema.py`.
- `tests/test_migrations.py` repeats that cycle one revision at a time, with a row in every table during the downgrades. It runs when `TEST_DATABASE_URL` names a disposable database.

## Additions beyond decision 24's tables

**Accepted by Sidhant 2026-12-06 (decision 24 amended):**

1. **0005: seven more step kinds.** Decision 24's `step_kind` covers web and model calls only. The trace also records page trims (decision 27 T2's trim log, which decision 15's reading-error label depends on), reader results, gate push-backs, budget refusals, table stages and the run's start and end. Without these kinds, those events would have to be dropped or squeezed into another kind's payload.
2. **0006: `field_answers.url` and `field_answers.reason`.** `page_id` links only fetched pages. Most low-effort citations quote a search result's snippet (decision 28), which has no page row, so without `url` the cited source is lost. `reason` keeps why a field is `not_found`, or an estimate's basis (decision 23).

**Small, inside the rule's spirit:**

- CHECK constraints: costs, tokens, durations and `row_index` can't be negative; `pages.content_hash` must be sha256 hex.
- A unique (`row_id`, `key`) on `input_row_values`.
- Indexes on `runs (origin, created_at)` (the web kill switch and the bench views) and `field_answers (run_id)`.
- Identity columns for the `bigint` and `smallint` ids. `runs.id` is a `uuid`, derived from the trace's run id (uuid5), so recording a run twice replaces it.

## How the harness maps onto the tables

- **Run status:** `completed` with stop reason `budget_reached` becomes `budget_exceeded`; `time_limit_reached` becomes `timed_out`; other completed runs become `succeeded`; `failed` stays `failed`. `iteration_limit_reached` is not distinguishable from `succeeded` in the table (it stays in the `run_end` step's payload).
- **Answer type:** `sourced` becomes `sourced_fact`, `estimate` becomes `labeled_estimate`, and `not_found` becomes `not_found`. The exception is a field the verifier rejected (reason `unverified (...)`), which becomes `unsupported`.
- **Tokens:** `input_tokens` counts every input token processed: uncached plus cache read plus cache write. The split stays in each `llm_call` step's payload.
- **Table cells:** `field_path` uses the schema's notation (`rows[].ceo`) and `row_id` names the input row, as decision 24 describes.

## Not built yet

- The JSONL fallback that writes these same tables when `DATABASE_URL` is unset (decision 24, settled point 1). Without a database the CLI still writes the JSONL trace files it always has.
- Exa runs (`agent = exa`, `agent_call` steps) are written by the Exa client, which comes with the benchmark runner.
