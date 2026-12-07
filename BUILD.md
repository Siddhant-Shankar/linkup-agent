# BUILD.md: building the Linkup agent harness

The step-by-step build plan. Claude Code works through it one milestone at a time, on Sidhant's laptop, inside this repo.

- **Where:** Claude Code on Windows, in `C:\Users\sshankar\Desktop\linkup-agent`. The cloud workspace can't reach `api.linkup.so`, and the PDF wants the unedited coding-agent sessions in the repo (decision 14).
- **Keys:** `.env` at the repo root (`ANTHROPIC_API_KEY`, `LINKUP_API_KEY`, `EXA_API_KEY`). It is gitignored. Never print it.
- **Read first:** `docs/diagrams/agent-loop.md` (the module and function map, decision 27), `CLAUDE.md`, `DECISIONS.md` and `decisions/`, `02-probes/README.md`, and `02-probes/probe2_linkup.py`. The probe script is a throwaway, but its loop scored 28 of 30. Start from its ideas, not its code style.
- **Rules:** one milestone at a time. Commit at the end of each one, with its "done when" output in the commit message. Stop and report after each milestone. Every Claude and Linkup call goes through the budget ledger and gets a trace line.

---

## The design in one page

**Stack.** Plain Python 3.12 with `uv`. Package `lagent` in `src/lagent`. Use the `anthropic` SDK (async client), `httpx` for Linkup, `jsonschema`, `pydantic` (optional), `pytest`. No LangChain, LangGraph, MCP or agent framework (decision 1).

**Entry point.** `async run(params, on_event) -> result`, shared by the CLI, the bench and any server later. The request and response shapes copy Exa Agent's docs (decision 7). Input fields are `query`, `effort`, `outputSchema` and `input.data`. Output is `output.structured`, which must validate against the caller's schema, plus citations alongside it (decision 13), plus cost, usage and the trace.

**Tiers (config as data, `config.py`):**

| effort | model | reader | searches | fetches | turns | time | $ cap |
|---|---|---|---|---|---|---|---|
| low | `claude-haiku-5-5`, effort `low` | none | 3 | 2 | 3 | 30 s | $0.025 |
| medium | `claude-sonnet-5-5`, effort `low` | Haiku 5.5 | 6 (1 deep) | 6 | 5 | 90 s | $0.10 |
| high | `claude-opus-5-5`, effort `medium` | Haiku 5.5 | 16 (2 deep) | 15 | 9 | 300 s | $0.50 |

**Tools the model sees** (all `strict: true`):

- `search(query, depth, include_domains?, exclude_domains?, from_date?, to_date?)` calls Linkup `/search` with `outputType: "searchResults"` and `maxResults: 8`. It returns numbered results (title, url, published date, snippet cut to about 400 characters). `deep` is rejected at low.
- `fetch(url, fields)` calls Linkup `/fetch` with `renderJs: false` first. If the page comes back nearly empty, it retries once with `renderJs: true`. The full text goes into the run's page store. At medium and high, Haiku condenses the page to up to 8 verbatim quotes for `fields`. At low, `reader.trim` cuts the page to about 6k tokens around the field terms and emits a `trim` trace event with the removed spans, so a fact lost in the cut is labelled a reading error (decision 27, T2).
- `submit_answer(output, citations, field_types, not_found)` ends the loop. `field_types[field]` is one of `sourced`, `estimate` or `not_found` (the calibration types in decision 23). An `estimate` must state its basis. `not_found` needs a reason.

**Query rules** (prompt plus code):

1. **The question as typed is always the first search, and code runs it before the model starts** (probe 1 fix: our only loss came from rewriting the question). It counts against the search cap.
2. The model then adds its own rewrites: shorter keyword queries, the task's language plus English for the French and German long-tail tasks, and primary sources first (company registers, INSEE, SEC, the company's own site).
3. For any "current" or "latest" person, role or figure, one search with `from_date` 12 months back for change words ("appointed", "steps down", "joins", "names new"). Prefer the newest dated source.
4. "Large" does not mean "largest". Answer exactly what was asked (lesson from #14).
5. Stop as soon as every field is sourced. Unused budget is the win on cost per correct answer.

**Code the model never sees:**

- `budget.py`: a dollar ledger. Claude cost comes from `usage` (input, cache read, cache write, output). Linkup cost uses the per-call prices below. Before each call it checks the count caps, the dollar cap and the clock. Over a cap, the call returns `is_error` instead of running. At 80% of any cap it appends a mid-conversation `{"role": "system"}` message: "Budget nearly used. Call submit_answer next." It also drops near-duplicate queries and serves a repeated fetch from the page store.
- `verify.py` (plain code, no model). For each `sourced` field: the URL is in this run's page store or search results, and the quote appears in that text after lowercasing and collapsing whitespace (fuzzy ratio of 0.9 or more). For numbers, the digits in the value also appear in the quote. A failed field gets one repair turn (at low only for a better quote, decision 34). Otherwise it becomes `null` with type `not_found` and reason `unverified`. The bench uses the same function on Exa's citations.
- `trace.py`: one JSONL event per call. `llm_call` records model, tokens by kind, cost, ms and stop reason. `tool_call` records args, URLs returned, cost, ms and cache hit. `budget` records which cap was hit. `verify` records field, pass or fail, and why. Full page text goes to `traces/pages/<sha1>.md`. This is what the retrieval / reading / reasoning / harness labels are read from later (decision 15).

**Linkup prices** (docs, 2026-12-06): search fast or standard costs $0.005 and deep costs $0.05. Fetch costs $0.001, or $0.005 with `renderJs`.

**Claude API rules for this loop:**

- Adaptive thinking on all three models. Thinking can't be disabled on Opus 5.5 or Sonnet 5.5, so set `output_config.effort` explicitly.
- No forced `tool_choice` (Opus 5.5 and Sonnet 5.5 return a 400). Use `auto` and name `submit_answer` in the prompt. If a turn ends in plain text, nudge once, then end with all fields null.
- Run all the `tool_use` blocks of a turn in parallel. Return every `tool_result` in ONE user message, with failures as `is_error: true`.
- Prompt caching uses top-level `cache_control: {"type": "ephemeral"}`. The system prompt and tool list never change during a run, and the date goes in the user message. From turn 2 on, check that `usage.cache_read_input_tokens > 0`.
- Handle `stop_reason` values `tool_use`, `end_turn`, `max_tokens` and `refusal`.
- Never use Anthropic's own web search or fetch tools. Linkup is the only web access.

**Tables (`input.data`) must not cost 8 times Exa's price.** Probe 2 ran one agent per row: 20 of 20 rows right, but $0.194 against Exa's $0.025. The plan is in milestone 5.

---

## Milestones

Tick each box only when its "done when" test passes. Paste that test's output into the commit message.

### M0. Project skeleton (about 20 min)
- [x] `pyproject.toml` (uv, Python 3.12, `src/` layout, console script `lagent`), plus `src/lagent/__init__.py` and `tests/`
- [x] `linkup.py`: an async client for `/search` and `/fetch`, with timeouts and 2 retries on 5xx and 429
- [x] `.gitignore` already covers `.env`. Add `traces/tmp/` and keep `results/` committed (decision 22)

**Done when:** `uv run lagent ping` runs one Linkup search and one Haiku call, then prints both latencies and costs. `uv run pytest` passes (an empty test suite is fine).

### M1. Low effort, end to end, on 3 tasks, with a trace (about 90 min). Keep it small.
- [x] `config.py` with the low tier only (all three tiers are in, as data)
- [x] `trace.py` (events as above, written to `traces/<run_id>.jsonl`)
- [x] `agent.py`: seeded first search (the question as typed), the loop, the `search` / `fetch` / `submit_answer` tools, simple count caps, and cost added up from `usage` plus Linkup prices
- [x] The URL-seen check only (the full verifier landed early, so M1 runs with it)
- [x] `cli.py`: `lagent run "<query>" --effort low --fields ceo,hq_city` and `lagent task <id>`, which reads `00-problem-statement/sample_30_tasks.csv` and builds an all-string, nullable schema from `output_fields`

**Done when** `lagent task 1`, `lagent task 13` and `lagent task 29` all show:
- every field has a value plus a citation URL that was seen in the run, or is null with a reason. **#29 must be null.**
- the printed cost is under $0.025 per run, and searches are 3 or fewer.
- `traces/<run_id>.jsonl` has one line per Claude call and per Linkup call, with tokens, $ and ms. Total cost in the trace matches the printed cost.

Then stop and show Sidhant the three answers and one trace.

### M2. Citation verifier and calibration types (about 60 min)
- [x] `verify.py` as specified above, plus `field_types` in `submit_answer`
- [x] The prompt tells the model to quote verbatim and to use `estimate` only when the question allows one ("approximately", or a figure that is never published), always with the basis
- [x] Unit tests with saved page fixtures and no network: exact quote passes; paraphrase fails; URL not seen fails; number not in quote fails; curly quotes and whitespace pass

**Done when:** `uv run pytest tests/test_verify.py` passes. Then run the 10 unanswerable and false-premise tasks in `02-probes/probe2_tasks.jsonl`. All 10 must come back `not_found` or "premise is wrong", with no invented value (probe 2 got 10 of 10, so this must not regress).

### M3. Exa-shaped request and response (about 45 min)
- [x] `run()` accepts `{query, effort, outputSchema?, input: {data?}}` and returns `{output: {text, structured, grounding}, costDollars, usage, trace_id, timing}`. Field names come from Exa Agent's docs (decision 7). Check the docs; don't guess. (Checked against Exa's OpenAPI spec `AgentRun`, 2026-12-06: `object`, `status`, `stopReason`, `createdAt`, `completedAt`, `request`, `error`, `output.grounding[{field, citations[{url, title}], confidence}]`, `usage.{agentComputeUnits, searches, emails, phoneNumbers}`, `costDollars.{total, agentCompute, search, emails, phoneNumbers}`. Our extras sit beside them: `citations`, `traceId`, `timing`, `budget`, `validation`.)
- [x] `output.structured` validates against `outputSchema` with `jsonschema`. Exa's grounding has no quote, so quote, field_type and the citation check go in a top-level `citations` map (decision 13).

**Done when:** a test validates `output.structured` against the schema for all 30 sample tasks' schemas, using recorded or mocked answers. `lagent run --request req.json` works on a hand-written Exa-style request.

### M4. Budget guard, all three tiers, caching (about 75 min)
- [x] `budget.py` (dollar ledger, caps, dedupe, page cache, 80% wrap-up system message). Built as `ledger.py` per the agent-loop diagram; dedupe and the page cache live in `tools.py`.
- [x] Medium and high tiers in `config.py`. `reader.py` (Haiku condenser) for medium and high.
- [x] Prompt caching. Log `cache_read_input_tokens` in the trace.
- Result: forced $0.008 cap ended through submit_answer at $0.0061; task 15 at medium $0.022 and at high $0.10 (both right); cache reads from turn 2; job changes 11 of 11 right but median $0.0122, above the $0.01 target. **Met after decision 29:** 11 of 11, median $0.0062.

**Done when:**
- With a $0.008 cap forced, a low run still ends through `submit_answer`, with no crash and no call past the cap.
- One run each at medium and high on task 15 (CFO and previous employer) stays under $0.10 and $0.50. The trace shows cache reads above 0 from turn 2.
- The low tier re-run on the 11 job-change tasks in `probe2_tasks.jsonl` gets at least 10 of 11 right, at a median of $0.01 per task or less.

### M5. Cheap tables (about 90 min)
Target: a 20-row table at low effort for **$0.05 or less in total** (2 times Exa's price, down from 8 times). That is now a hard cap: one ledger per table, `config.table_cap(effort)` = 2x Exa's price ($0.05 / $0.20 / $1.00, decision 27 T5), still with a cited URL and quote per field. Report what it actually costs, either way.

- [x] Batch stage: group rows into chunks of 5. One `search` per chunk, with a query naming the 5 entities and the columns. That makes 4 searches, or $0.02. Then **one** Haiku call per chunk extracts every cell it can quote from those results.
- [x] Gap stage: send only the cells that are still empty or failed verification to a small per-row run (1 search, no fetch), until the table's budget is used up. Cells still empty stay null with a reason.
- [x] Rows share one page store, so a page fetched for one row can serve another.
- Result (decision 30): 19 of 20 rows right, 59 of 60 cells right, none wrong, $0.0441 of $0.05, every non-null cell verified (`results/m5_table_low_v3.json`).

**Done when:** the 20-row table in `probe2_tasks.jsonl` costs $0.05 or less, gets 18 or more of 20 rows right, and every non-null cell passes `verify.py`. If it can't hit $0.05 without losing accuracy, stop and show Sidhant the cost-against-accuracy numbers; it's his call.

### M6. Freeze (about 15 min)
- [ ] `uv run pytest` green. One clean run of the 3 M1 tasks at every tier.
- [ ] `git tag v1-frozen`. After this, any agent change is a new version, logged in `DECISIONS.md`.

**Done when:** the tag exists and `results/smoke_v1-frozen.jsonl` is committed.

The benchmark runner (Exa client, Set A and Set B, blind judge, calibration scoring, disagreement labels) gets its own plan after M6.

### Every session: keep the transcript
At the end of each Claude Code session, copy its transcript into the repo, unedited (decision 14):
`%USERPROFILE%\.claude\projects\<folder named after this repo path>\*.jsonl` into `sessions/claude-code/`. Commit it.
