# System diagrams: Linkup Agent take-home

Status: design for review, before any code (2026-12-05). Rendered version: [system-diagrams.html](system-diagrams.html).

## 1. Components

How the pieces fit. One agent core is shared by the CLI, the benchmark runner and the optional HTTP API. Exa is only called by the benchmark, as the opponent.

```mermaid
flowchart LR
  subgraph Entry["Ways in"]
    CLI["CLI<br/>lagent run"]
    BENCH["Bench runner<br/>bench/"]
    API["HTTP API (optional)<br/>/agent/runs + SSE"]
  end
  subgraph Core["lagent core: async run(params, on_event)"]
    PARSE["Input validation<br/>query, effort, outputSchema, input.data"]
    CFG["Effort config<br/>model, caps, rounds"]
    LOOP["Agent loop<br/>Claude Messages API"]
    GUARD["Budget guard<br/>$ / calls / time, dedupe, page cache"]
    TOOLS["Tools<br/>linkup_search, linkup_fetch"]
    READER["Page reader<br/>Haiku: page to quotes"]
    VERIFY["Citation verifier<br/>URL seen, quote on page"]
    TRACE["Trace recorder<br/>calls, tokens, $, time"]
  end
  subgraph Ext["External services"]
    CLAUDE[("Anthropic API<br/>Haiku / Sonnet / Opus 5.5")]
    LINKUP[("Linkup<br/>/search, /fetch")]
    EXA[("Exa Agent API<br/>opponent only")]
  end
  STORE[("results/*.jsonl<br/>answers + traces")]
  CLI --> PARSE
  BENCH --> PARSE
  API --> PARSE
  PARSE --> CFG --> LOOP
  LOOP <--> CLAUDE
  LOOP --> GUARD --> TOOLS --> LINKUP
  TOOLS --> READER --> CLAUDE
  LOOP --> VERIFY
  LOOP -.events.-> TRACE --> STORE
  BENCH --> EXA
  EXA --> STORE
```

## 2. The agent loop (one run)

What happens inside a single run. The budget guard sits between Claude and Linkup on every call, which is what makes effort levels real and keeps cost under Exa's price.

```mermaid
flowchart TD
  IN["Task in<br/>query + effort + schema? + rows?"] --> MODE{"input.data<br/>rows?"}
  MODE -- yes --> FAN["Split per row<br/>each row gets its own budget"]
  MODE -- no --> PLAN
  FAN --> PLAN
  PLAN["Claude plans sub-questions<br/>and requests several tool calls"] --> G{"Budget guard<br/>under $ / call / round / time cap?<br/>duplicate query? page cached?"}
  G -- "refuse / skip" --> NOTE["Return 'skipped' + budget left"]
  G -- allow --> EXEC["Run linkup_search / linkup_fetch<br/>in parallel"]
  EXEC --> CONDENSE["Long pages condensed to quotes<br/>(Haiku reader, medium/high)"]
  CONDENSE --> RES["Tool results + 'budget left'<br/>sent back to Claude"]
  NOTE --> RES
  RES --> DONE{"Enough to answer?<br/>or caps hit?"}
  DONE -- "no, rounds left" --> PLAN
  DONE -- yes --> ANS["Draft answer<br/>fields + url + quote"]
  ANS --> VER["Verify every citation<br/>URL seen in this run? quote on page?"]
  VER -- "weak field, high effort only" --> RE["One targeted re-search"] --> ANS
  VER --> OUT["Output: schema-valid JSON<br/>+ citations map, unsupported fields null"]
  OUT --> TR["Trace: every step with tokens, $ and time"]
```

## 3. The benchmark pipeline

From tasks to the README. Freezing happens before any test run, scoring is blind, and each disagreement is traced back to a cause.

```mermaid
flowchart LR
  subgraph Prep["1. Prepare, before any test run"]
    SAMP["Their 30 sample tasks<br/>(CSV, unchanged)"]
    OWN["Our own tasks<br/>enrichment, lists, multi-step"]
    GOLD["Gold answers<br/>dated, for both sets"]
    TUNEW["Our tuning tasks (~20)<br/>same 6 categories"] --> TUNE["Tuning set"]
    SAMP --> SETA["Set A (30)<br/>FROZEN, never tuned on"]
    OWN --> SETB["Set B (~30)<br/>FROZEN, weighting disclosed"]
    SETA --> TEST["Test sets A + B"]
    SETB --> TEST
    GOLD --> TEST
    TUNE --> CFGF["Agent config<br/>tagged v1-frozen"]
  end
  subgraph Run["2. Run at matched effort"]
    TEST --> LA["Linkup Agent<br/>low / medium / high"]
    TEST --> EA["Exa Agent<br/>low / medium / high"]
    CFGF --> LA
    LA --> RAW[("raw results + traces<br/>JSONL")]
    EA --> RAW
  end
  subgraph Score["3. Score"]
    RAW --> BLIND["Blind relabel A / B"]
    BLIND --> JUDGE["LLM judge: quality"]
    RAW --> FIELD["Field by field vs gold<br/>correct / wrong / blank"]
    RAW --> CITE["Citation check<br/>fetch URL, find quote"]
    RAW --> COST["Cost + latency<br/>from traces"]
    JUDGE --> HAND["30 hand-graded<br/>judge sanity check"]
  end
  subgraph Explain["4. Explain"]
    JUDGE --> DIS["Disagreements"]
    FIELD --> DIS
    DIS --> CAUSE["Label cause from traces:<br/>retrieval / reading /<br/>reasoning / harness"]
    COST --> TABLE["Results table<br/>per category + per effort<br/>weighted AND unweighted"]
    CITE --> TABLE
    HAND --> TABLE
    CAUSE --> README["README write-up:<br/>index beats/trails, top harness change,<br/>what Linkup should build"]
    TABLE --> README
  end
```

## Notes

- The output is schema-valid JSON plus a separate citations map (CLAUDE.md, conflict 4). The loop diagram shows that proposed fix.
- The HTTP API and SSE events are optional extras from the deployment plan.
- Proposed: their 30 tasks run unchanged as Set A; our own tasks are Set B (CLAUDE.md, Benchmark).
