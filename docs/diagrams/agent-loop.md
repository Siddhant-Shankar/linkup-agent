# The agent loop, as code: one run from request to answer

Status: **decided 2026-12-06** ([decision 27](../../decisions/27-agent-loop.md)). Tags T1 to T9 point at the trade-offs in that decision. This page is the build's map: module names, function names and the order calls happen in. Names may shift slightly during the build; if one does, this page is updated in the same commit.

Related: what each step writes to storage is in [request-flow.md](request-flow.md). Tier numbers are in `BUILD.md` and CLAUDE.md section 2.

## 1. Modules and their main functions

Package `src/lagent/`. Arrows read "calls". Every Claude call goes through `llm.LLM.turn` and every Linkup call through `tools.execute_all`, so both are charged to the `Ledger` and traced (CLAUDE.md section 5).

```mermaid
classDiagram
    direction LR
    class agent {
        +run(params, on_event) RunResult
        +answer_question(ctx) Submission
        -loop(ctx, messages) Submission
    }
    class table {
        +fill_table(ctx) Submission
        +chunk_rows(rows, size=5) list~Chunk~
        +batch_chunk(chunk, ctx) list~Cell~
        +gap_list(cells) list~RowGap~
        +fill_row_gaps(gap, ctx) list~Cell~
    }
    class config {
        +Tier frozen dataclass
        +TIERS dict
        +tier_for(effort) Tier
        +table_cap(effort) Decimal
    }
    class ledger {
        +Ledger(cap, tier)
        +admit(call) Admit or Refuse
        +charge_llm(model, usage) Decimal
        +charge_linkup(kind, depth, render_js) Decimal
        +left() Left
        +near_limit() bool
        +must_stop() bool
        +reserve Decimal
    }
    class tools {
        +SEARCH, FETCH, SUBMIT tool schemas
        +execute_all(tool_uses, ctx) list~ToolResult~
        -guard(tool_use, ctx) Decision
        -is_near_duplicate(query, tried) bool
    }
    class linkup {
        +LinkupClient
        +search(query, depth, from_date, domains) list~Hit~
        +fetch(url, render_js) str
    }
    class pages {
        +PageStore
        +put(url, text) Page
        +get(url) Page or None
        +mark_seen(urls)
        +was_seen(url) bool
    }
    class reader {
        +trim(page, fields) Trimmed
        +condense(page, fields, llm) list~Quote~
        +keep_verbatim(quotes, page) list~Quote~
    }
    class llm {
        +LLM(client, ledger, tracer)
        +turn(model, effort, system, tools, messages) Message
    }
    class prompts {
        +system_prompt(tier) str
        +first_message(params, seed_hits, today) str
        +budget_line(left) str
        +pushback(reasons) str
        +repair(report) str
        +NUDGE, WRAP_UP, FINAL_TURN
    }
    class gate {
        +check_submission(sub, state, tier) list~PushBack~
        -below_min_search(field, state, tier) bool
        -needs_dated_search(field, state) bool
        -weak_source(field, store) bool
    }
    class verify {
        +normalize(text) str
        +quote_on_page(quote, text) bool
        +digits_in_quote(value, quote) bool
        +verify_field(answer, store) CitationStatus
        +verify_submission(sub, store) Report
    }
    class shape {
        +build_result(sub, ctx) RunResult
        +validate_structured(output, schema)
    }
    class trace {
        +Tracer(on_event)
        +emit(kind, fields)
    }

    agent --> config
    agent --> ledger
    agent --> tools
    agent --> llm
    agent --> prompts
    agent --> gate
    agent --> verify
    agent --> shape
    agent --> table
    table --> tools
    table --> llm
    table --> verify
    tools --> ledger
    tools --> linkup
    tools --> pages
    tools --> reader
    reader --> llm
    reader --> verify
    gate --> pages
    verify --> pages
    llm --> ledger
    llm --> trace
    tools --> trace
```

`RunContext` (in `agent`) carries one run's state: `params`, `tier`, `ledger`, `store` (PageStore), `tracer`, `llm`, `linkup`, and the loop flags `queries_tried`, `dated_search_done`, `pushbacks_used`, `nudged`, `repaired`. The table path makes one `RunContext` per table, so rows share the ledger and the page store.

Trace event kinds: `llm_call`, `tool_call`, `budget`, `trim`, `reader`, `gate`, `verify`. The `trim` event (T2) records what `reader.trim` cut from a page at low effort, so a fact lost in the cut shows up as a reading error in the disagreement labels (decision 15).

## 2. One run at medium effort, call by call

```mermaid
sequenceDiagram
    autonumber
    participant C as cli / bench
    participant A as agent.run
    participant L as Ledger
    participant T as tools.execute_all
    participant K as LinkupClient
    participant R as reader
    participant M as llm.turn
    participant G as gate
    participant V as verify
    participant S as shape

    C->>A: run(params, on_event)
    A->>A: tier_for(effort), RunContext(...)
    A->>L: Ledger(cap, tier), reserve set (T8)
    Note over A,T: seed search: the query exactly as typed
    A->>T: execute_all([search(query)])
    T->>L: admit(search)
    T->>K: search(query, standard)
    K-->>T: hits
    T->>L: charge_linkup(search)
    T-->>A: numbered hits, URLs marked seen
    A->>A: prompts.first_message(params, hits, today)

    loop until submit_answer or must_stop()
        A->>M: turn(model, effort, system, tools, messages)
        M->>L: charge_llm(model, usage)
        M-->>A: tool_use blocks
        A->>T: execute_all(tool_uses)
        par each call
            T->>T: guard: duplicate, cached, refused or allowed
            T->>K: search(...) or fetch(url)
            T->>L: charge_linkup(...)
            T->>R: condense(page, fields) [Haiku]
            R->>L: charge_llm(haiku, usage)
            R->>R: keep_verbatim(quotes, page) (T3)
        end
        T-->>A: all tool_results in one message
        A->>A: append prompts.budget_line(ledger.left())
        opt ledger.near_limit()
            A->>A: append WRAP_UP system message
        end
    end

    A->>M: turn(...) returns submit_answer
    A->>G: check_submission(sub, state, tier)
    alt push-back (T4, T7), at most once each
        G-->>A: reasons
        A->>M: turn(... prompts.pushback(reasons))
    end
    A->>V: verify_submission(sub, store)
    alt fields fail, medium or high, first time, budget left
        A->>M: turn(... prompts.repair(report))
        A->>V: verify_submission(new_sub, store)
    end
    A->>S: build_result(sub, ctx)
    S->>S: validate_structured(output, schema)
    S-->>C: RunResult: output.structured, grounding, costDollars, usage, timing, trace_id
```

## 3. `agent.loop`: the decisions

```mermaid
flowchart TD
    START(["answer_question(ctx)"]) --> SEED["tools.execute_all([search(query as typed)])"]
    SEED --> FIRST["messages = [prompts.first_message(...)]"]
    FIRST --> TURN["msg = await llm.turn(...)"]
    TURN --> SR{"msg.stop_reason"}

    SR -->|"tool_use: search / fetch"| EXEC["results = await tools.execute_all(tool_uses, ctx)<br/>see diagram 4"]
    EXEC --> APPEND["append results + prompts.budget_line(ledger.left())"]
    APPEND --> STOPQ{"ledger.must_stop()?<br/>turn cap, 85% of clock,<br/>$ left at reserve (T8)"}
    STOPQ -->|"yes"| FINAL["append FINAL_TURN:<br/>every tool refused except submit_answer"] --> TURN
    STOPQ -->|"no"| NEARQ{"ledger.near_limit()?<br/>80% of any cap"}
    NEARQ -->|"yes"| WRAP["append WRAP_UP"] --> TURN
    NEARQ -->|"no"| TURN

    SR -->|"end_turn, no submit"| NUDGEQ{"ctx.nudged?"}
    NUDGEQ -->|"no"| NUDGE["append NUDGE, ctx.nudged = True"] --> TURN
    NUDGEQ -->|"yes"| ALLNULL["Submission.all_null(reason='no answer submitted')"]
    SR -->|"max_tokens or refusal"| ALLNULL

    SR -->|"tool_use: submit_answer"| GATE["pushbacks = gate.check_submission(sub, ctx.state, tier)<br/>(T4, T7)"]
    GATE --> GQ{"pushbacks not yet used<br/>and budget left?"}
    GQ -->|"yes"| PB["append prompts.pushback(reasons)<br/>mark each used"] --> TURN
    GQ -->|"no"| VER["report = verify.verify_submission(sub, store)"]

    VER --> VQ{"report.failed?"}
    VQ -->|"no"| DONE
    VQ -->|"yes, tier.repair_turn,<br/>not ctx.repaired, budget left"| REP["append prompts.repair(report)<br/>ctx.repaired = True"] --> TURN
    VQ -->|"yes, otherwise"| NULLIFY["failed fields: value null,<br/>field_type not_found, reason 'unverified'"] --> DONE
    ALLNULL --> DONE
    DONE(["return sub, then agent.run calls shape.build_result"])
```

`gate.check_submission` pushes back, once per reason, when:

- **T7:** a field is `not_found` but the minimum wasn't tried. At low that means the seed search plus one rewrite, in the task's language when it isn't English. At medium and high it also means one primary-source query (a company register, the official site, a filing).
- **T4:** a "current" or "latest" field has no search with `from_date` 12 months back.
- **T4, high only:** a field rests on one source, an undated page, or a non-primary source.

## 4. `tools.execute_all`: guard, Linkup, reader

```mermaid
flowchart TD
    IN(["execute_all(tool_uses, ctx)<br/>asyncio.gather, one task per call"]) --> G{"guard(tool_use, ctx)"}

    G -->|"is_near_duplicate(query, ctx.queries_tried)"| DUP["return the earlier hits<br/>no Linkup call"]
    G -->|"store.get(url) is not None"| HIT["serve the page from the store"]
    G -->|"ledger.admit(call) is Refuse:<br/>count cap, clock, $ below reserve"| REF["ToolResult(is_error=True,<br/>text = budget_line(left))"]
    G -->|"deep at low, or deep before a<br/>standard search missed at medium (T6)"| REF
    G -->|"Admit"| KIND{"tool name"}

    KIND -->|"search"| SRCH["hits = await linkup.search(...)<br/>ledger.charge_linkup('search', depth)<br/>store.mark_seen(hit urls)"]
    SRCH --> FMT["numbered hits: title, url, date,<br/>~400-char snippet"]

    KIND -->|"fetch"| FET["text = await linkup.fetch(url, render_js=False)<br/>near-empty: retry once with render_js=True<br/>page = store.put(url, text)"]
    FET --> RD
    HIT --> RD{"tier.reader? (T2)"}
    RD -->|"low: no"| TRIM["t = reader.trim(page, fields)<br/>~6k tokens around the field terms<br/>tracer.emit('trim', page_id, removed spans)"]
    RD -->|"medium, high: yes"| COND["quotes = await reader.condense(page, fields, llm)<br/>Haiku: up to 8 verbatim quotes, or none"]
    COND --> KEEP["quotes = reader.keep_verbatim(quotes, page)<br/>verify.quote_on_page on each, drop failures (T3)"]

    FMT --> OUT
    DUP --> OUT
    REF --> OUT
    TRIM --> OUT
    KEEP --> OUT
    OUT(["list of ToolResult, in call order<br/>each call traced as tool_call"])
```

## 5. `table.fill_table`: batched rows (T5)

```mermaid
flowchart TD
    IN(["fill_table(ctx)<br/>ctx.ledger cap = config.table_cap(effort)<br/>2x Exa's price: low 0.05, medium 0.20, high 1.00"]) --> CH["chunks = chunk_rows(rows, size=5)"]
    CH --> BATCH["cells = gather(batch_chunk(c, ctx) for c in chunks)"]

    subgraph BC["batch_chunk(chunk, ctx)"]
        B1["tools.execute_all([search(5 entities + the columns)])"] --> B2["llm.turn(haiku, ...): fill every cell<br/>it can quote from the hits"]
        B2 --> B3["reader.keep_verbatim on each cell's quote"]
    end
    BATCH --> BC
    BC --> V1["verify.verify_field on every cell"]

    V1 --> GAPS["gaps = gap_list(cells)<br/>empty or failed cells,<br/>rows with the most gaps first"]
    GAPS --> GQ{"gaps left and budget left?"}
    GQ -->|"yes"| FILL["gather a few fill_row_gaps(gap, ctx):<br/>seed search 'entity + missing columns',<br/>then agent.loop with small caps<br/>(low: 1 search, no fetch)"]
    FILL --> V2["verify.verify_field on the new cells"] --> GQ
    GQ -->|"no"| NULLS["remaining cells: null,<br/>reason 'not found' or 'budget'"]
    NULLS --> OUT(["Submission with one row per input row<br/>shape.build_result reports real cost vs Exa"])
```

- All rows share one `RunContext`, so one ledger, one page store and one seen-set. A page fetched for one row can serve another.
- `batch_chunk` uses Haiku at every tier, because it only extracts from text already in hand. `fill_row_gaps` uses the tier's own model through `agent.loop`.
- Real cost is always reported against Exa's price for the same table, under or over.

## 6. What ends a run

| Stop | Where in code | What comes back |
|---|---|---|
| Every field sourced, or `not_found` after the minimum searches | `submit_answer`, then `gate.check_submission` | the answer, after `verify.verify_submission` |
| 80% of any cap | `ledger.near_limit()` adds `WRAP_UP` | the answer, usually one turn later |
| Turn cap, 85% of the clock, or $ left at the reserve | `ledger.must_stop()` adds `FINAL_TURN` | one last turn where only `submit_answer` is allowed |
| No `submit_answer` after one nudge, `max_tokens`, `refusal` | `agent.loop` | `Submission.all_null(reason)` |
| A field fails the verifier | `verify.verify_submission` | one repair turn at medium and high, else null with reason `unverified` |

The $ cap is never crossed. `ledger.admit` runs before every Linkup call, `llm.turn` checks the reserve before every Claude call, and the reserve (about 1.5 times the last turn's cost) pays for the final turn.

### The not_found path

1. The model calls `submit_answer` with a field as `not_found` and a reason.
2. `gate.check_submission` checks that the minimum was tried (T7). If not, it pushes back once with the queries to try.
3. On the second submit, or when the budget is gone, `not_found` stands.
4. `verify.verify_submission` also turns a sourced field that fails its check into `not_found` with reason `unverified`.
5. `shape.build_result` writes the field as `null` in `output.structured`, and its `grounding` entry carries `field_type: not_found` and the reason.
