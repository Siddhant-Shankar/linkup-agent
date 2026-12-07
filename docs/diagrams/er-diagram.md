# What we store: entity-relationship diagram

The rule behind this schema is [decision 24](../../decisions/24-storage.md): Postgres with Alembic, typed columns, Postgres enums, separate normalised tables, and no JSON except `trace_steps.payload`. The prose explanation is in [docs/architecture.md](../architecture.md).

This covers the agent's run storage. The benchmark tables (`tasks`, `gold_values`, `scores`) come later, under the same rules.

```mermaid
erDiagram
    models ||--o{ runs : "main model"
    runs ||--o{ output_schema_fields : "declares"
    runs ||--o{ input_rows : "table rows"
    input_rows ||--o{ input_row_values : "cells"
    runs ||--o{ trace_steps : "trace"
    models |o--o{ trace_steps : "llm_call model"
    trace_steps ||--o{ step_pages : "read"
    pages ||--o{ step_pages : "read by"
    runs ||--o{ field_answers : "answers"
    input_rows |o--o{ field_answers : "row, tables only"
    pages |o--o{ field_answers : "cited page"

    models {
        smallint id PK
        text name UK "claude-haiku-5-5, exa-agent"
    }
    runs {
        uuid id PK
        text query
        effort_level effort "enum"
        agent_kind agent "enum"
        run_origin origin "enum: cli, web, bench"
        smallint model_id FK
        text agent_version "git tag, e.g. v1-frozen"
        run_status status "enum"
        numeric total_cost_usd "numeric(10,6)"
        integer input_tokens
        integer output_tokens
        integer wall_ms
        timestamptz created_at
        timestamptz finished_at "null until the run ends"
    }
    output_schema_fields {
        bigint id PK
        uuid run_id FK "unique with field_path"
        text field_path "ceo, rows[].ceo"
        field_type field_type "enum"
        boolean required
        text description
    }
    input_rows {
        bigint id PK
        uuid run_id FK "unique with row_index"
        integer row_index
    }
    input_row_values {
        bigint id PK
        bigint row_id FK
        text key "company, domain"
        text value
    }
    trace_steps {
        bigint id PK
        uuid run_id FK "unique with seq"
        integer seq
        step_kind kind "enum, incl. agent_call for Exa"
        smallint model_id FK "llm_call steps only"
        timestamptz started_at
        integer duration_ms
        numeric cost_usd "numeric(10,6)"
        integer input_tokens
        integer output_tokens
        jsonb payload "the only JSON column; raw Exa body"
    }
    pages {
        bigint id PK
        text url UK "unique with content_hash"
        text content_hash UK "sha256 of the text"
        timestamptz fetched_at
        text text
    }
    step_pages {
        bigint step_id PK, FK
        bigint page_id PK, FK
    }
    field_answers {
        bigint id PK
        uuid run_id FK
        bigint row_id FK "null outside tables"
        text field_path "same notation as output_schema_fields"
        text value "null when not found"
        answer_type answer_type "enum"
        citation_status citation_status "enum"
        bigint page_id FK "null when uncited"
        text quote
        text url "cited URL, also for snippet quotes (0006)"
        text reason "why not_found, or an estimate's basis (0006)"
    }
```

## Enums

| Enum | Values |
|---|---|
| `effort_level` | `low`, `medium`, `high` |
| `agent_kind` | `linkup`, `exa` |
| `run_status` | `queued`, `running`, `succeeded`, `failed`, `cancelled`, `budget_exceeded`, `timed_out` |
| `run_origin` | `cli`, `web`, `bench` |
| `step_kind` | `search`, `fetch`, `llm_call`, `verify`, `agent_call`, `trim`, `reader`, `gate`, `budget`, `table`, `run_start`, `run_end` |
| `answer_type` | `sourced_fact`, `labeled_estimate`, `unsupported`, `not_found` |
| `citation_status` | `verified`, `url_not_seen`, `quote_not_on_page`, `value_not_in_quote`, `not_checked` |
| `field_type` | `string`, `number`, `integer`, `boolean`, `date` |

## What the diagram can't show

- **Unique constraints:** `models.name`; (`pages.url`, `content_hash`), so each version of a page is its own row; (`output_schema_fields.run_id`, `field_path`); (`input_rows.run_id`, `row_index`); (`trace_steps.run_id`, `seq`).
- **How a field answer finds its type.** `field_answers.field_path` uses the schema's notation (`rows[].ceo`), and the row is `row_id`. So a field answer joins to its declared type on (`run_id`, `field_path`), and to its input row on `row_id`.
- **Values are stored as text** in `input_row_values.value` and `field_answers.value`, and read using the `field_type` declared for that field.
- **Pages are shared between runs.** A page row belongs to no single run; runs reach it through `step_pages` and `field_answers`. `step_pages` points at the exact version a run saw.
- **Exa runs use the same tables** with `agent = exa`. Each Exa API call is one `trace_steps` row with `kind = agent_call` and the raw response body in `payload`.
- **With no `DATABASE_URL`,** the CLI writes these same tables as JSONL files, with the same columns and enum values.
- **Constraint names** follow the naming convention in decision 24.
