# How one request moves through the harness

Each database write names the table it touches. The tables are in the [ER diagram](er-diagram.md), and the rules behind them are in [decision 24](../../decisions/24-storage.md). The prose explanation is in [docs/architecture.md](../architecture.md).

```mermaid
flowchart TD
    IN["Request<br/>query, effort, outputSchema?, input.data?"] --> ENTRY{"Entry point"}
    ENTRY -->|"lagent run"| CORE
    ENTRY -->|"bench runner"| CORE
    ENTRY -->|"POST /agent/runs"| AUTH["Spend guards<br/>bearer key, 2 concurrent,<br/>$1 clamp, daily kill switch"] --> CORE

    CORE["run(params, on_event)"] --> VAL["Validate request<br/>schema compiles, row cap"]
    VAL --> REC0[("insert runs: status queued, then running<br/>insert output_schema_fields<br/>insert input_rows + input_row_values")]
    REC0 --> LEDGER["Budget ledger opened<br/>$ cap, search/fetch/turn caps, clock"]
    LEDGER --> ROWS{"input.data?"}

    ROWS -->|"no"| SEED["Seed search: the query as typed"]
    ROWS -->|"yes"| BATCH["Batch stage: 1 search per 5 rows,<br/>1 Haiku extraction per chunk"]
    BATCH --> GAP["Gap stage: per-row mini-runs<br/>for empty or failed cells"]
    GAP --> VERIFY

    SEED --> TURN["Claude turn<br/>model per effort level"]
    TURN --> STEP_LLM[("insert trace_steps<br/>kind llm_call")]
    STEP_LLM --> STOP{"stop_reason"}
    STOP -->|"tool_use"| GUARD["Budget guard per call<br/>caps, $ left, near-duplicate query,<br/>run page cache"]
    GUARD -->|"refused"| ERR["tool_result is_error<br/>+ budget left"] --> TURN
    GUARD -->|"allowed"| LINKUP["Linkup /search, /fetch<br/>(parallel within a turn)"]
    LINKUP --> STEP_TOOL[("insert trace_steps kind search or fetch<br/>upsert pages, insert step_pages")]
    STEP_TOOL --> READER["Reader: Haiku condenses page<br/>to quotes (medium, high)"]
    READER --> TURN
    GUARD -.->|"80% of a cap"| WRAP["System note: submit next"] -.-> TURN
    GUARD -.->|"$ or time cap hit"| CAP["Stop the loop<br/>status budget_exceeded or timed_out"] -.-> VERIFY
    STOP -->|"submit_answer"| VERIFY["Verifier (plain code)<br/>URL seen, quote on page, digits in quote"]
    STOP -->|"end_turn without submit"| NUDGE["Nudge once, then all null"] --> VERIFY

    VERIFY --> STEP_VER[("insert trace_steps kind verify<br/>insert step_pages")]
    STEP_VER --> REPAIR{"Failed fields?"}
    REPAIR -->|"medium/high, once"| TURN
    REPAIR -->|"low, once"| QUOTE["One turn, no tools:<br/>a better quote, checked again"] --> NULLIFY
    REPAIR -->|"none"| NULLIFY["Unverified field becomes null<br/>answer_type not_found"]
    NULLIFY --> SCHEMA["Validate output.structured<br/>against the caller's schema"]
    SCHEMA --> SHAPE["Build Exa-shaped response<br/>output.text, structured, grounding,<br/>costDollars, usage, stopReason"]
    SHAPE --> REC1[("insert field_answers:<br/>value, answer_type, citation_status, page_id, quote<br/>update runs: status, totals, finished_at")]
    REC1 --> OUT["Response / SSE terminal event"]

    REC1 -->|"lagent export"| RES[("results/bench_id/*.jsonl<br/>committed")]

    EXA["Exa Agent run<br/>same request"] --> EXA_STEP[("insert runs: agent exa<br/>insert trace_steps kind agent_call,<br/>raw body in payload")]
    EXA_STEP --> EXA_ANS[("insert field_answers from Exa's output<br/>citation_status set by the same verifier")]
```

## Notes

- **Every write goes to Postgres,** or, when `DATABASE_URL` is unset, to JSONL files with the same tables and columns. The agent core never writes itself: `run(params, on_event)` emits events and a recorder writes them. The CLI, the benchmark and the API server use the same recorder, and each run records its `origin` (`cli`, `web`, `bench`).
- **Run status.** A run starts `queued`, becomes `running`, and ends as `succeeded`, `failed`, `cancelled`, `budget_exceeded` or `timed_out`. A run stopped by a cap still returns whatever passed verification.
- **Exa runs** go into the same `runs` and `field_answers` tables with `agent = exa`. Each Exa API call is one `trace_steps` row with `kind = agent_call` and the raw response body in `payload`. Their citations are checked by the same verifier, so `citation_status` means the same thing for both agents.
- **After the run** (not drawn): the scorer and the disagreement labelling pass read these tables. They write to the benchmark tables, which come later under the same rules.
