# CLAUDE.md: Linkup Agent take-home

Guidance for any coding agent (and human) working on this project. Read this first.

- Task source of truth: `00-problem-statement/Linkup_Agent_Take-Home.pdf`
- Their 30 sample tasks: `00-problem-statement/sample_30_tasks.csv` (columns: id, category, task, output_fields)
- Plain-language summary: `01-understanding/task-explained.md`
- Diagrams: `01-understanding/system-diagrams.md`
- Scope check (PDF ask vs our plan): `01-understanding/scope-vs-pdf.md`
- Implementation plan (Claude Doc): https://claude.ai/artifact/F2LP1mNKuERo9PGJphdKXt
- Deployment plan: https://claude.ai/artifact/L8RA7kJxrVLE5umm87Jg64
- Explainer page: `how-it-works.html`

**Status (2026-12-06): built and benchmarked.** Results are in `README.md`. The agent is frozen at `v2-frozen`: changes to `src/lagent` wait for the next version.

**Deadline: Sunday 2026-12-06, night** (the hiring manager extended the PDF's 72 hours to Sunday night; confirmed by Sidhant 2026-12-05).

> Legend: ⚠️ **CONFLICT** = the PDF says something different from a decision below. ❓ **OPEN** = needs Sidhant's call.

---

## 1. What we are building

1. **Linkup Agent**: a research agent whose only web tools are Linkup `/search` and `/fetch`.
   Inputs: `query`, `effort` (low | medium | high), optional `outputSchema`, optional `input.data` rows.
   Every run returns a trace: tool calls, tokens, $ cost, wall time.
2. **Benchmark** of Linkup Agent vs Exa Agent on the same tasks at matched effort, LLM-judged, with a written interpretation.
3. **Deliverables**: GitHub repo (harness, eval runner, raw results + traces, README with 5-minute quickstart, results table + interpretation). Session logs are exported by Sidhant at the end; agents don't need to do anything about them.

## 2. Decisions so far (from project memory and the plan, 2026-12-02)

### Stack
- Plain Python. Package `lagent` under `src/lagent`, benchmark under `bench/`.
- **Own tool-use loop on the Claude Messages API.** No MCP, no managed agent framework, no Temporal.
- Tools are plain Claude tool definitions: `linkup_search`, `linkup_fetch`. Our Python executes them, which lets us enforce budgets and log every step.
- Exa Agent is only the opponent, called through its API with identical inputs.
- Agent core is `async run(params, on_event)`, shared by CLI, bench and the optional server.
- CLI first. Small UI optional (static results dashboard Sunday; live UI only if time allows).

### Effort levels
Hard $ cap per run = Exa Agent's flat price for that level (covers Linkup + Claude tokens together).

| Effort | $ cap | Main model | Page reader | Searches | Fetches | Rounds | Time cap | Checks |
|---|---|---|---|---|---|---|---|---|
| low | $0.025 | Claude Haiku 5.5 | (same) | ≤3 | ≤2 | 2 | 30 s | URL was seen |
| medium | $0.10 | Claude Sonnet 5.5 (thinking effort low) | Haiku 5.5 | ≤6 (1 deep) | ≤6 | 4 | 90 s | URL + quote on page |
| high | $0.50 | Claude Opus 5.5 (thinking effort medium) | Haiku 5.5 | ≤16 (2 deep) | ≤15 | 8 | 300 s | + one re-search for weak fields |

- Model mapping confirmed by Sidhant 2026-12-02.
- Enrichment tables have **one cap per table: 2x Exa's price at that effort** ($0.05 / $0.20 / $1.00), replacing the old per-row budget (decision 27, T5). Real cost is always reported against Exa's.
- The agent loop, as modules and functions: `docs/diagrams/agent-loop.md` (decision 27).
- ✅ **RESOLVED (DECISIONS.md #10)**: Exa Agent prices ($0.025 / $0.10 / $0.50) were taken from Exa's pricing on 2026-12-02. Re-check https://exa.ai/docs/reference/pricing before freezing caps.

### Loop behaviour
- Claude plans sub-questions and issues several searches/fetches per round, run in parallel.
- Budget guard: skips near-duplicate queries, reuses fetched pages, refuses calls past the cap, reports "budget left" back to the model.
- Long pages condensed to quotes by the page reader.
- Output: every field has `value`, source `url`, `quote`, or is `null` with a reason. We verify each URL was actually seen in this run and each quote is on the page. An honest null beats a confident wrong answer.

### Benchmark
- ~~60 frozen test tasks with an enrichment-heavy mix~~ (2026-12-02 plan; superseded by the proposal below now that we have their 30 tasks).
- ✅ **RESOLVED (DECISIONS.md #11), proposed 2026-12-05:** two test sets, reported in two separate tables.
  - **Set A: their 30 sample tasks, run unchanged** (company 8 · fresh 6 · people 5 · finance 5 · longtail 4 · unanswerable 2). Nobody tunes on them. This is the "we didn't rig it" table.
  - **Set B: ~30 of our own tasks**, which is where we show our tricks and why (PDF: "show me your tricks"): enrichment tables with `input.data` 15 · long lists 5 · multi-step 5 · deep research at high 3 · unanswerable 2. Weighting disclosed and scored per category.
  - **Tuning set:** ~20 tasks we write in the same six categories as theirs, never reused in A or B.
  - Gold answers: write them for Set A (as of the run date) and for Set B's tables and lookups before any test run.
- Blind LLM judge (answers relabelled A/B); tables scored field by field against known answers; 30 answers also hand-graded.
- Headline metrics, in order: (1) cost per correct answer at low/medium, (2) field accuracy on tables, wrong and blank counted separately, (3) citation precision (does the page really say it; Exa checked the same way), (4) latency, median and p90.
- Strategy: the most reliable honest win. Lead on enrichment, cost per correct, citation accuracy. **Concede high-effort deep research openly.**
- Fairness gates: tasks frozen before either agent runs them; agent config tagged `v1-frozen` before test runs; identical inputs to both agents.

### Deployment (accepted, DECISIONS.md #19)
- Reviewer path: `uv run` primary; `docker compose up` as tested option B; CI pushes an image to GHCR.
- Hosted demo on Cloud Run (max-instances=1, no CPU throttling, timeout 900, Secret Manager). Fallback Fly.io. Needs a GCP billing account from Sidhant.
- API mirrors Exa: `POST/GET /agent/runs`, `/events` SSE, `/cancel`. Spend guards: bearer key, 2 concurrent, ~$1 per run cap, daily kill switch.
- Kubernetes: README section only.
- Cut line: skip the hosted API if the benchmark isn't done by Saturday afternoon.

### Storage (standing rule, decision 24, set by Sidhant 2026-12-05)
- **Postgres + Alembic.** Every schema change is an Alembic migration; nothing changes the schema any other way. With no `DATABASE_URL`, the CLI writes the same tables as JSONL (5-minute quickstart).
- **Typed columns and Postgres enums.** Money is `numeric(10,6)`, times are `timestamptz`. Fixed value sets are enums: `effort_level`, `agent_kind`, `run_origin`, `run_status`, `step_kind`, `answer_type`, `citation_status`, `field_type`.
- **Separate normalised tables.** Lists and maps become child rows (`input_rows` + `input_row_values`, `output_schema_fields`, `field_answers`, `step_pages`).
- **No JSON blobs, except `trace_steps.payload` (`jsonb`).** Anything that gets summed or filtered is a typed column. Exa's raw responses go in that payload, one `agent_call` step per Exa call.
- **Alembic rules:** one migration per change; autogenerate is hand-reviewed; enums are created and dropped explicitly; every migration has a working downgrade; one constraint naming convention on the `MetaData`; upgrade, downgrade, upgrade tested on a clean database before merging.
- Benchmark tables (`tasks`, `gold_values`, `scores`) follow the same rules when they are built.
- Tables and enums: `decisions/24-storage.md`. Diagrams: `docs/diagrams/`.

## 3. Where the PDF conflicts with or adds to these decisions

1. ✅ **RESOLVED: deadline.** PDF says 72 hours; the hiring manager gave Sidhant until Sunday night.
2. ✅ **RESOLVED: schedule.** The old Thu/Fri freeze gates have passed; replaced by the weekend schedule in section 4.
3. ✅ **RESOLVED (DECISIONS.md #12): Exa budget.** Plan assumes ~$9 Exa credit left (60 low, 30 medium, 6 high, 3 smoke). PDF: $20 free per account, ~500 tasks, multiple accounts are fine, and the hiring manager will help with credits. We can afford all tasks at all three efforts, and more tasks. Under-sampling medium/high may look like a weakness.
4. ✅ **RESOLVED (DECISIONS.md #13): output shape.** PDF: "return valid JSON with a source URL for every field" for `outputSchema`. Our plan wraps each field as `{value, url, quote}`, which is **not** valid against the caller's own schema. Proposed fix: return `output` that validates against the caller's schema exactly, plus a parallel `citations` object (field path → url, quote). Mirror Exa Agent's response shape where possible.
5. ✅ **RESOLVED (DECISIONS.md #14): session logs.** Deliverable #3. Session logs are exported by Sidhant at the end; agents don't need to do anything about them.
6. ✅ **RESOLVED (DECISIONS.md #15): disagreement attribution.** PDF wants each disagreement labelled retrieval / reading / reasoning / harness from the traces. Plan has scoring but no attribution step. Traces must log enough (queries, returned URLs, fetched text, quotes used) to tell these apart; add a labelling pass (LLM-assisted, hand-checked).
7. ✅ **RESOLVED (DECISIONS.md #16): three required conclusions.** Where Linkup's index beats/trails Exa's; the single most valuable harness change; what Linkup should build next. Plan has wins/losses but not these as explicit README sections.
8. ✅ **RESOLVED (DECISIONS.md #17): their task mix is not our planned mix.** The 30 samples (now in the CSV) have **no** enrichment (`input.data`) tasks, no long lists and no deep research. They are short factual lookups with named output fields: company 8, fresh 6, people 5, finance 5, longtail 4, unanswerable 2. Implications:
   - Our strongest planned category (enrichment) isn't in their sample, so we must bring it ourselves in Set B and explain why it matters.
   - **Longtail** tasks are multilingual (French, German) and niche (French company register, INSEE, a Paris bakery). Linkup's European focus may help here; the agent must search in the task's language.
   - **Unanswerable** tasks reward an honest null. Our "null beats a wrong guess" design fits; the judge must score a correct "not found" as a win.
   - **Fresh** tasks ("latest", "most recent") need the run date recorded and gold answers dated, or the judge will disagree with itself.
   - Every task lists `output_fields`, so each can run as an `outputSchema` task (all fields string unless obviously numeric), which exercises the citation-per-field rule on every task.
9. ✅ **RESOLVED (DECISIONS.md #18): "Metrics that matter in the search industry".** PDF wants quality, latency "& more". Our four metrics fit; consider also freshness (dated facts) and failure/timeout rate, which are cheap to report.
10. ✅ **RESOLVED (DECISIONS.md #19): Deployment is not asked for.** PDF asks for clone-to-first-result in 5 minutes, nothing hosted. Cloud Run, the HTTP API and k8s are extras; they should never delay the benchmark or the write-up.
11. ✅ **RESOLVED (DECISIONS.md #20): Benchmark weighting vs "don't rig in an obvious way".** Our enrichment-heavy mix is acceptable only because it is disclosed and scored per category. Keep an unweighted (equal per category) total alongside.
12. ✅ **RESOLVED (DECISIONS.md #21): "Try to make your research agent win" vs conceding high effort.** Consistent: PDF asks for honesty. Still try at high; just don't bend the bench to hide the loss.

## 4. Weekend schedule (times US Central, Sidhant's zone)

| When | Work | Gate |
|---|---|---|
| Sat 9-10 AM | Sidhant reviews these docs and confirms the Set A / Set B proposal | Go-ahead to build |
| Sat 10 AM-1 PM | Core: tool loop, `linkup_search`/`linkup_fetch`, budget guard, trace, CLI. Low effort working on 3 sample tasks | First traced run |
| Sat 10 AM-1 PM (in parallel) | Exa Agent client; bench runner skeleton; draft Set B and tuning tasks | |
| Sat 1-4 PM | `outputSchema` + citations map, `input.data` enrichment, medium/high configs, citation verifier | |
| Sat 4 PM | **Freeze Set A golds + Set B tasks and golds** | Tasks frozen |
| Sat 4-8 PM | Tune on the tuning set only; scoring: blind judge, field scorer, citation checker | |
| Sat 8-9 PM | **Tag `v1-frozen`**; smoke test both agents; start full runs (A + B, both agents, low/medium/high) | Config frozen |
| Overnight | Runs finish | |
| Sun 8-11 AM | Score; hand-grade 30 answers; label disagreements (retrieval / reading / reasoning / harness) | |
| Sun 11 AM-1 PM | README: results tables (A, B, weighted + unweighted), interpretation, the three required conclusions | |
| Sun 1-3:30 PM | **Web UI**: one page to run a query at an effort level, live trace (searches, fetches, cost meter), answer with clickable citations, Exa side by side | UI demo works |
| Sun 3:30-5:30 PM | **Deployment**: Docker + compose, hosted demo (Cloud Run per deployment plan), spend guards, k8s notes in README | Hosted URL works |
| Sun 5:30-7 PM | Clean-clone 5-minute test; Sidhant adds the session logs | |
| Sun 7-9 PM | Buffer, final read, share repo | Send |

Order rule: benchmark + agent structure come first. UI and deployment start only after the README results are in; if those slip, UI and deployment shrink, never the benchmark.

## 5. Working rules for coding agents
- Don't start coding until Sidhant gives the go-ahead.
- Never change frozen tasks or the frozen agent config after test runs start; log any change as a new version.
- Every LLM and tool call goes through the budget guard and gets a trace line. No untraced calls.
- Keep secrets in `.env` (gitignored): `ANTHROPIC_API_KEY`, `LINKUP_API_KEY`, `EXA_API_KEY`.
- Save raw results and traces as committed JSONL; the README table is generated from them, never typed by hand.
- Report losses as plainly as wins.

## 6. How coding agents split the work: Opus orchestrates, Sonnet executes

Set by Sidhant on 2026-12-05. It applies to every build session in this repo from here on.

- **Opus is the orchestrator.** The main Claude Code session runs on Opus. It reads the docs, makes and records design decisions, breaks work into bounded pieces, writes the briefs, reviews what comes back, integrates it, and owns every commit and every `decisions/` entry.
- **Sonnet subagents do the constrained output work.** Spawn them with `model: sonnet` for bounded tasks that have a clear spec and a checkable result:
  - drafting a file from a written spec
  - gold-answer research and other fact lookups
  - writing tests for a defined interface
  - mechanical edits across files
  - running and summarising a probe
- **Every brief is self-contained.** It states the goal, the input files, the exact output format and path, what is off-limits, and how the result will be checked. Subagents write to the scratchpad or to the one file they were given, never to `decisions/`, `CLAUDE.md` or git.
- **Briefs ask only for the code, the test output, and a list of changes from the spec.** Never ask a subagent to explain its reasoning, show its thinking, or report a transcript.
- **Opus checks before anything lands.** It checks schema and format on everything a subagent returns and spot-checks facts. It re-asks or fixes by hand rather than committing unchecked subagent output.
- Run independent subagents in parallel. Don't delegate a task that takes only a handful of tool calls.
- **Don't confuse this with the agent's runtime models.** This rule is about how the repo gets built. The runtime models (Haiku, Sonnet and Opus per effort level, section 2) are a separate decision and stay unchanged.
