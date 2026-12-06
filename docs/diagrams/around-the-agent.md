# Around the agent: what calls it, what runs next to it, what happens after

Status: **decided 2026-12-06** ([decision 27](../../decisions/27-agent-loop.md)). The agent's own insides are in [agent-loop.md](agent-loop.md); here it is one box, `agent.run`. What gets stored is in [request-flow.md](request-flow.md) and [decision 24](../../decisions/24-storage.md). How answers are scored is in [decision 26](../../decisions/26-judging.md).

Each box is one file, labelled the same way as in agent-loop.md: the file, then whether it holds a class or functions, then the main functions. **Exa is not part of our agent.** It is the opponent: `exa_client.py` sends it the same request, and its answer is turned into the same `RunResult` shape and checked by the same verifier.

## 1. The pieces and who calls whom

```mermaid
flowchart LR
    subgraph ENTRY["Entry points"]
        CLI["src/lagent/cli.py : functions<br/>lagent run 'query' --effort<br/>lagent task id<br/>lagent ping, lagent export"]
        BENCH["bench/runner.py : functions<br/>run_bench(task_set, efforts)<br/>same request to both agents,<br/>origin = bench"]
        WEB["web/index.html : static page<br/>query + effort form<br/>live trace and cost meter<br/>Linkup and Exa side by side"]
        SERVER["src/lagent/server.py : FastAPI<br/>POST /agent/runs, GET /agent/runs/id<br/>GET .../events (SSE), POST .../cancel<br/>guards: bearer key, 2 concurrent,<br/>1 dollar clamp, daily kill switch"]
    end

    AGENT["src/lagent/agent.py<br/>run(params, on_event) RunResult<br/>(insides: agent-loop.md)"]
    EXA["src/lagent/exa_client.py : class ExaAgentClient<br/>run(request): create run, poll to done<br/>to_run_result(response) RunResult<br/>not part of our agent"]
    EXAAPI[("Exa Agent API")]
    LINKUPAPI[("Linkup API<br/>/search, /fetch")]
    CLAUDEAPI[("Claude API")]

    REC["src/lagent/recorder.py : class Recorder<br/>on_event(event)<br/>PostgresSink when DATABASE_URL,<br/>else JsonlSink"]
    PG[("Postgres<br/>runs, trace_steps, pages,<br/>field_answers, ...")]
    JSONL[("results/ *.jsonl<br/>committed")]

    WEB -->|"fetch + EventSource"| SERVER
    CLI -->|"run(params, on_event)"| AGENT
    BENCH -->|"run(params, on_event)"| AGENT
    SERVER -->|"run(params, on_event)"| AGENT
    BENCH -->|"run(request)"| EXA
    SERVER -->|"run(request), when compare is on"| EXA
    EXA -->|"HTTPS"| EXAAPI
    AGENT -->|"search, fetch"| LINKUPAPI
    AGENT -->|"messages"| CLAUDEAPI

    AGENT -->|"events: llm_call, tool_call,<br/>trim, reader, gate, verify"| REC
    EXA -->|"events: agent_call,<br/>raw body in payload"| REC
    SERVER -.->|"same events, streamed as SSE"| WEB
    REC --> PG
    REC --> JSONL
    PG -->|"lagent export"| JSONL
```

- The CLI, the bench runner and the server all pass the same `Recorder.on_event` into `agent.run`, so a trace looks the same wherever it came from.
- The server subscribes a second listener to the same events and streams them to the page as SSE. That is how the live trace and the cost meter work.
- With compare on, the server starts our run and the Exa run at the same time, with the same request. The Exa side spends Exa credit, so the daily kill switch counts both.

## 2. After the runs: checking, scoring, labelling, reporting

```mermaid
flowchart TD
    RUNS[("results/ JSONL<br/>both agents' runs, traces, field answers")] --> CITE

    CITE["bench/citecheck.py : functions<br/>check_exa_citations(run)<br/>fetch each Exa-cited URL once with LinkupClient.fetch,<br/>then verify.verify_submission, the same verifier our agent uses<br/>(paid by the bench, not by Exa's run)"]
    CITE --> RULE

    GOLD[("gold answers<br/>02-probes/gold_setA.jsonl<br/>bench/set_b.jsonl")] --> RULE
    RULE["bench/score.py : functions<br/>rule_match(value, gold, accept)<br/>normalise case, accents, numbers, dates<br/>judge = rule"]
    RULE -->|"fields the rule can't settle"| JUDGE
    JUDGE["bench/judge.py : functions<br/>judge_pair(task, answer_a, answer_b)<br/>blind: A and B in random order,<br/>URLs and quotes stripped<br/>Claude Opus 5.5, pinned<br/>assigns answer type (decision 23)"]
    RULE --> SCORES
    JUDGE --> SCORES
    HAND["bench/hand_check.py : functions<br/>draw_sample(seed) about 30 fields, before scores are seen<br/>import_grades(csv), judge = human"] --> SCORES
    SCORES[("field_scores<br/>one row per field and judge")]

    SCORES --> LABEL
    LABEL["bench/label.py : functions<br/>label_disagreement(task, both traces)<br/>retrieval, reading, reasoning or harness<br/>reads queries, URLs returned, trim spans, quotes<br/>LLM-assisted, hand-checked"]
    SCORES --> REPORT
    LABEL --> REPORT
    REPORT["bench/report.py : functions<br/>build_tables() from committed JSONL<br/>Set A, Set B, weighted and unweighted,<br/>cost per correct, citation precision, latency p50 and p90"]
    REPORT --> README[("README.md results tables<br/>generated, never typed by hand")]
```

- **One verifier for both agents.** Our agent's pages are already in its page store. Exa's cited pages are fetched once by the bench, then checked by the same `verify` functions, so citation precision means the same thing on both sides.
- **The judge is not `llm.py`'s job.** `llm.py` serves the agent's own turns. The judge runs only here, after all runs finish, and its cost is never charged to an agent run.
- **Disagreement labels read the traces.** The `trim` events (decision 27, T2) let a fact lost in a low-effort trim be labelled a reading error.

## 3. When each piece is built

| Piece | Built in |
|---|---|
| `cli.py`, `recorder.py` (JSONL sink first) | M0 to M1 |
| `agent.py` and everything in agent-loop.md | M1 to M5 |
| `exa_client.py`, `bench/runner.py`, `citecheck.py`, `score.py`, `judge.py`, `hand_check.py`, `label.py`, `report.py` | the bench plan, after M6 (`v1-frozen`) |
| `recorder.py` Postgres sink and Alembic migrations | when the bench needs the database (decision 24) |
| `server.py`, `web/index.html` | after the README results (CLAUDE.md section 4) |
