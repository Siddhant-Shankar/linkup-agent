# Architecture: storage and the request path

Status: **decided 2026-12-05**. The decision records are [decisions/24-storage.md](../decisions/24-storage.md) for storage and [decisions/26-judging.md](../decisions/26-judging.md) for scoring. This page covers the design and the reasons for it.

Two diagrams:

1. what we store, as an ER diagram;
2. how one request moves through the harness, as a flow diagram.

---

## 1. Storage in one paragraph

**Postgres is the working store everywhere it runs:**

- hosted, behind the web demo;
- locally, under `docker compose up`;
- for benchmark sweeps.

**With no `DATABASE_URL`, the CLI uses JSONL files instead.** The 5-minute quickstart therefore needs no database.

Both backends implement one `Store` interface. Their records are identical, with the same table names, column names and JSON shapes. Exporting and importing between them is a plain copy with no translation.

**Benchmark results always end up as JSONL in the repo** (`results/<bench_id>/<table>.jsonl`). That committed JSONL is the source of truth for the README tables (CLAUDE.md section 5). Postgres is where the data is worked on; it is never the only copy.

## 2. Entity-relationship diagram

```mermaid
erDiagram
    tasks ||--o{ runs : "is run as"
    bench_runs ||--o{ runs : "groups"
    runs ||--o{ steps : "trace"
    runs ||--o{ run_rows : "table rows"
    runs ||--o{ citations : "one per output field"
    runs ||--o{ field_scores : "scored by"
    steps ||--o{ search_hits : "returned"
    steps |o--o| page_fetches : "fetch step"
    page_fetches }o--|| pages : "content"
    citations }o--o| page_fetches : "checked against"
    tasks ||--o{ pair_judgments : "blind A/B"
    tasks ||--o{ disagreements : "labelled"
    runs ||--o{ disagreements : "evidence"

    tasks {
        text id PK "A01, B07, T03"
        text set "A | B | tuning"
        text category
        text subcategory
        jsonb request "query, input.data, outputSchema"
        jsonb gold "same shape as output.structured"
        jsonb gold_meta "per field: source, quote, confidence, expected_type"
        date as_of
        bool volatile "re-check gold on run day"
        text scoring "fields | list | rubric"
        text content_sha256 "freeze proof"
    }
    bench_runs {
        text id PK "bench_setB_v1-frozen_2026-12-06"
        text agent_version "git tag, e.g. v1-frozen"
        text git_sha
        text task_set_sha256
        text judge_model
        timestamptz started_at
        text notes
    }
    runs {
        text id PK "lrun_ulid or Exa agent_run_ id"
        text agent "linkup | exa"
        text agent_version
        text config_sha256
        text task_id FK "null for ad hoc runs"
        text task_sha256 "task as it was when run"
        text bench_id FK "null outside a sweep"
        text effort "low | medium | high"
        text origin "cli | bench | api"
        jsonb request "exactly what was sent"
        text status "queued | running | completed | failed | cancelled"
        text stop_reason
        text output_text
        jsonb output_structured
        jsonb grounding "as returned"
        bool schema_valid
        numeric cost_total
        numeric cost_llm
        numeric cost_search
        numeric cost_fetch
        jsonb usage "tokens by kind and model"
        int n_searches
        int n_fetches
        int wall_ms
        timestamptz created_at
        timestamptz completed_at
        jsonb error
        jsonb raw_response "Exa only, full fidelity"
    }
    steps {
        text run_id PK, FK
        int seq PK
        text kind "llm_call | search | fetch | reader | verify | budget | submit"
        int row_index "enrichment row, else null"
        int turn
        timestamptz started_at
        int ms
        text model
        int input_tokens
        int output_tokens
        int cache_read_tokens
        int cache_write_tokens
        numeric cost_usd
        bool cache_hit "served from run page cache or dedupe"
        jsonb args
        jsonb result "trimmed; full text lives in pages"
        bigint page_fetch_id FK
        text error
    }
    search_hits {
        text run_id PK, FK
        int seq PK, FK
        int rank PK
        text url
        text title
        date published
        text snippet
    }
    pages {
        text sha256 PK "of normalised text"
        text text
        int char_len
        timestamptz first_seen
    }
    page_fetches {
        bigint id PK
        text url
        text final_url
        timestamptz fetched_at
        text fetcher "linkup | linkup_js | direct"
        text purpose "agent | verify"
        int http_status
        text page_sha256 FK
        text run_id FK
    }
    run_rows {
        text run_id PK, FK
        int row_index PK
        jsonb input "the input.data row"
        jsonb output "the matching output row"
        text matched_by "order | identity key"
        numeric cost_usd "per-row budget"
        text stage "batch | gap"
        text status "filled | partial | empty"
    }
    citations {
        text run_id PK, FK
        text field_path PK "ceo, rows[3].ceo"
        jsonb value
        text claimed_type "sourced | estimate | not_found"
        text url
        text quote "null for Exa"
        text basis "estimates"
        text reason "not_found"
        text confidence "Exa grounding confidence"
        text verify_status "pass | url_unseen | quote_missing | number_mismatch | page_unreachable | unchecked"
        real verify_ratio
        bigint page_fetch_id FK
    }
    field_scores {
        text run_id PK, FK
        text field_path PK
        text judge PK "rule | llm:model-id | human"
        jsonb gold
        jsonb answer
        text correctness "correct | wrong | blank | partial | disputed"
        text answer_type "sourced_fact | labeled_estimate | unsupported_claim | not_found"
        numeric score "0, 0.5 or 1 (decision 23)"
        bool citation_ok
        text reason
        timestamptz scored_at
    }
    pair_judgments {
        bigint id PK
        text task_id FK
        text bench_id FK
        text effort
        text run_a FK "relabelled, blind"
        text run_b FK
        jsonb label_map "which run was A"
        text winner "A | B | tie"
        text reason
        text judge
    }
    disagreements {
        bigint id PK
        text task_id FK
        text effort
        text field_path
        text linkup_run FK
        text exa_run FK
        text wrong_side "linkup | exa | both | gold"
        text cause "retrieval | reading | reasoning | harness | gold_dispute"
        jsonb evidence "step seqs, hit ranks, page ids"
        text labelled_by "llm:model-id | human"
        bool confirmed "hand-checked"
    }
```

Mermaid can't express every constraint, so here is what the diagram leaves out:

- check constraints on every enum-like `text` column;
- `numeric(12,6)` for every dollar amount;
- `timestamptz` everywhere;
- a `schema_migrations` table.

## 3. What each table is for, and why it looks this way

**`tasks`** stores frozen benchmark tasks: Set A, Set B and the tuning set.

- The JSONL files under `bench/` are the master copy. Loading them into Postgres stores `content_sha256`, the hash of the task's canonical JSON.
- Each run copies that hash into `runs.task_sha256`, so editing a task after the freeze shows up in the data. This enforces the CLAUDE.md fairness gate without anyone having to remember it.
- `gold_meta` holds the source, quote, confidence and expected answer type of each gold value. The judge needs `expected_type` to score a correct "not found" as a win (decision 17).

**`runs`** has one row per agent run, for both agents.

- Exa runs are stored in the same table with `agent = 'exa'`, so every comparison is a plain `GROUP BY agent`. Their untouched API response goes in `raw_response`, so nothing Exa returned is lost to normalisation.
- `request` is the exact body sent. Decision 7 says both agents receive identical input, and this column is how we prove it.
- `cost_*` is split into LLM, search and fetch, matching Exa's `costDollars`.
- `agent_version` and `config_sha256` tie each run to the `v1-frozen` config.
- `origin` keeps demo and CLI runs out of the benchmark views.

**`steps`** is the trace, one row per event: the same events BUILD.md specifies for `trace.py`.

- Hot fields have typed columns (kind, model, tokens, cost, ms), because they feed sums and percentiles for cost per correct answer, the token split and latency.
- Payloads that vary by kind go in `jsonb`.
- `row_index` attributes enrichment work to a row, so per-row cost (decision 2) comes from a `GROUP BY`.
- `(run_id, seq)` is the key. Within a run, steps are written in order by one writer.

**`search_hits`** stores every result each Linkup search returned, with its rank.

- It could have stayed inside `steps.result`. It is a separate table because the two most important analyses ask exactly this question:
  - **The retrieval label (decision 15):** "did the gold source ever come back, and at what rank?"
  - **"Where Linkup's index beats or trails Exa's" (decision 16).**
- As a table this is one join against `tasks.gold_meta`, not a JSON scan.

**`pages` and `page_fetches`** form the fetched-page store, kept for citation checks.

- Page text is stored once per distinct content (`sha256`). Each fetch is a separate row with its time, fetcher and purpose.
- A page that changes between fetches therefore gets two `pages` rows, and the verifier checks a quote against the exact text the agent read.
- Full page text lives only in Postgres or the local page store. The repo gets **excerpts**: about 1,000 characters around each cited quote and each gold value, keyed by the page's `sha256` (decision 24).
- `purpose = 'verify'` marks fetches made by the scorer to check Exa's citations (and re-check ours). The scorer uses the same `direct` fetcher for both agents, and records which one it used. That way Exa is not penalised for a page Linkup's `/fetch` can't render, and we are not flattered by it.
- The agent's own page cache is scoped to its run: a page fetched in one run is never served to another. A cross-run cache would leak answers between tasks, and would let a later run skip spending that the earlier run paid for.

**`run_rows`** stores enrichment tables (`input.data`).

- One table request is one run, the same as at Exa, where one request is one priced run.
- Each input row gets a child record with its own input, its output, how the output was matched back to it, the stage that filled it (batch or gap, BUILD.md M5) and its share of the cost.
- `matched_by` exists because Exa does not promise row order. We match its output rows back to inputs by the identity key we put in every row schema (`company`).

**`citations`** has one record per output field path.

- Ours carry `claimed_type`, `url`, `quote`, and `basis` or `reason`.
- Exa's are normalised from `output.grounding`, which gives a field name, URLs and a confidence but no quote.
- `verify_status` is filled by the same verifier for both agents. That gives the citation-precision metric (decision 4) one definition.
- `field_path` uses one notation everywhere (`rows[3].ceo`), the same one `tasks.gold_meta` uses, so scoring is a join on `(task, field_path)`.

**`field_scores`** has one record per field, per run, per judge.

- **The judge is part of the key.** The rule-based scorer, the blind LLM judge and Sidhant's 30 hand grades all live side by side. Agreement between judges is then a query, not a separate file.
- **`correctness` keeps wrong and blank apart,** which decision 4 asks for.
- **`answer_type` and `score` hold decision 23's calibration labels:** sourced fact, labeled estimate, unsupported claim, not found. Calibration and the count of unsupported claims are views over this table. The columns cost nothing if decision 23 is rejected.

**`pair_judgments`** stores the blind A/B verdict per task.

- `label_map` records which run was shown as A, so the blinding can be audited afterwards.

**`disagreements`** stores the retrieval, reading, reasoning or harness label (decision 15) for every field where the agents differ or one is wrong.

- `evidence` points at the exact step numbers, hit ranks and page fetches the label was read from, so a reviewer can follow every label back to the trace.
- `confirmed` marks the hand-checked ones.

**`bench_runs`** has one record per sweep, for example "Set B, v1-frozen, 2026-12-06". It pins the git SHA, the task-set hash and the judge model. Exports are named after it.

**Derived numbers are views, not tables.** These all come from views over the tables above:

- cost per correct answer, field accuracy, citation precision, calibration, latency median and p90, freshness, and failure rate (decision 18).

A stored rollup could drift from the rows it summarises; a view can't. The README generator runs the same logic over the committed JSONL, so it doesn't need Postgres.

## 4. Two backends, one interface

```
Store (protocol)
├── PgStore      psycopg 3, async pool, plain SQL; chosen when DATABASE_URL is set
└── JsonlStore   append-only, one file per table; chosen otherwise
```

- **The agent core never touches storage.** `run(params, on_event)` only emits events. A `Recorder` subscribed to `on_event` writes them to whichever store is configured. The CLI, the benchmark and the API server all wire up the same recorder, so a trace looks the same wherever it came from.
- **JsonlStore layout:**
  - CLI runs go to `.lagent/<table>.jsonl`, which is gitignored: ad hoc runs are not evidence.
  - Page text goes to `.lagent/pages/<sha256>.txt.gz`.
  - A benchmark sweep writes straight into `results/<bench_id>/`.
- **Export and import:**
  - `lagent export <bench_id>` writes `results/<bench_id>/<table>.jsonl`. Records are sorted by key and use stable key order, so a re-export gives a clean `git diff`.
  - `pages` is the one table that is not exported whole. The export writes `results/<bench_id>/pages/<sha256>.excerpts.jsonl` instead (the excerpt windows described above).
  - `lagent import results/<bench_id>` loads a committed sweep into Postgres. This is how the hosted demo shows benchmark results, and how a reviewer can query them with SQL.
- **Migrations:**
  - Plain numbered `.sql` files in `src/lagent/store/migrations/`, applied by `lagent db migrate` and when the server starts.
  - No ORM. The schema is small, the queries are aggregates, and an ORM would add a second way to say the same thing.
- **Compose:**
  - A `postgres:17` service with a healthcheck and a named volume, plus the app service with `DATABASE_URL=postgresql://lagent:lagent@db:5432/lagent`.
  - `docker compose up db` alone gives a local database for CLI and benchmark work.

## 5. Request flow through the harness

```mermaid
flowchart TD
    IN["Request<br/>query, effort, outputSchema?, input.data?"] --> ENTRY{"Entry point"}
    ENTRY -->|"lagent run / task"| CORE
    ENTRY -->|"bench runner"| CORE
    ENTRY -->|"POST /agent/runs"| AUTH["Spend guards<br/>bearer key, 2 concurrent,<br/>$1 clamp, daily kill switch"] --> CORE

    CORE["run(params, on_event)"] --> VAL["Validate request<br/>schema compiles, row cap"]
    VAL --> REC0[("Recorder: insert run<br/>status = running")]
    REC0 --> LEDGER["Budget ledger opened<br/>$ cap, search/fetch/turn caps, clock"]
    LEDGER --> ROWS{"input.data?"}

    ROWS -->|"no"| SEED["Seed search: the query as typed<br/>(probe 1 fix)"]
    ROWS -->|"yes"| BATCH["Batch stage: 1 search per 5 rows,<br/>1 Haiku extraction per chunk"]
    BATCH --> GAP["Gap stage: per-row mini-runs<br/>for empty or failed cells"]
    GAP --> VERIFY

    SEED --> TURN["Claude turn<br/>model per effort tier"]
    TURN --> STOP{"stop_reason"}
    STOP -->|"tool_use"| GUARD["Budget guard per call<br/>caps, $ left, near-duplicate query,<br/>run page cache"]
    GUARD -->|"refused"| ERR["tool_result is_error<br/>+ budget left"] --> TURN
    GUARD -->|"allowed"| LINKUP["Linkup /search, /fetch<br/>(parallel within a turn)"]
    LINKUP --> READER["Reader: Haiku condenses page<br/>to quotes (medium, high)"]
    READER --> TRACE[("Recorder: steps, search_hits,<br/>pages, page_fetches")]
    TRACE --> TURN
    GUARD -.->|"80% of a cap"| WRAP["System note: submit next"] -.-> TURN
    STOP -->|"submit_answer"| VERIFY["Verifier (plain code)<br/>URL seen, quote on page, digits in quote"]
    STOP -->|"end_turn without submit"| NUDGE["Nudge once, then all null"] --> VERIFY

    VERIFY --> REPAIR{"Failed fields?"}
    REPAIR -->|"medium/high, once"| TURN
    REPAIR -->|"none, or low"| NULLIFY["Unverified field becomes null<br/>type not_found, reason unverified"]
    NULLIFY --> SCHEMA["Validate output.structured<br/>against the caller's schema"]
    SCHEMA --> SHAPE["Build Exa-shaped response<br/>output.text, structured, grounding,<br/>costDollars, usage, stopReason"]
    SHAPE --> REC1[("Recorder: citations, run_rows,<br/>run completed")]
    REC1 --> OUT["Response / SSE terminal event"]

    REC0 & TRACE & REC1 --> STORE{"DATABASE_URL set?"}
    STORE -->|"yes"| PG[("Postgres")]
    STORE -->|"no"| JL[("JSONL files")]
    PG -->|"lagent export"| RES[("results/bench_id/*.jsonl<br/>committed")]
    JL -->|"bench sweep"| RES
```

**What happens after the run** (not drawn above):

1. **The scorer** reads runs and tasks. It re-fetches cited pages with the neutral `direct` fetcher (`purpose = verify`) and writes `citations.verify_status` for Exa. Then it fills `field_scores` in three passes (decision 26):
   - `judge = rule`: exact matching, wherever a field can be checked directly.
   - `judge = llm:<model>`: the blind Claude judge, for every other field. It sees only normalised answer values, relabelled A and B.
   - `judge = human`: about 30 hand-checked answers.
2. **The labelling pass** writes `disagreements`.
3. **The README generator** reads only the committed JSONL.

## 6. What Postgres buys the hosted demo

The deployment plan had a `RunStore` that was SQLite or in-memory, and it had to pin Cloud Run to one instance because "a poll lands on another instance and 404s". With Postgres:

- **Shared run state.** Run status and traces live outside the container. A poll or an SSE reconnect can land on any instance. A restart no longer loses run history; the start-up hook only marks unfinished runs as `failed: interrupted`.
- **Live events across instances.** Each step insert also sends a `NOTIFY run_events`. The SSE endpoint `LISTEN`s, so any instance can stream any run.
- **A queue without Redis, later.** The Kubernetes write-up can use `runs` itself as the work queue: workers claim `status = 'queued'` rows with `FOR UPDATE SKIP LOCKED`. One fewer moving part than Redis plus a worker library.
- **The daily spend kill switch is one query:** `SELECT sum(cost_total) FROM runs WHERE origin = 'api' AND created_at > now() - interval '1 day'`.

We keep `max-instances=1` for the demo anyway: it is the cheapest spend guard. The point is that the limit is now a cost choice, not a correctness requirement.
