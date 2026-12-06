# Linkup Agent

Exa's Agent is more accurate. On our blind 30-task set it got 335 of 371 fields right at low effort against our 306, and 350 against 312 at medium. At low we give fewer wrong answers (25 against 31) but leave more blank (40 against 3); at medium we give more wrong answers (28 against 19). Our citations are more precise (0.987 against 0.793 at low, 0.967 against 0.853 at medium) by an automatic check that still needs a hand check. At high, on 6 tasks, we cost $0.25 per fully right task against $0.75.

## What it is

A research agent whose only web tools are Linkup `/search` and `/fetch`. Inputs: `query`, `effort`, optional `outputSchema` and `input.data` rows, in the shape of Exa Agent's API.

Every field has a value with a URL and a quote, or null with a reason. Code checks that the URL was seen in the run, the quote is on the page, and the quote states the value. A failing value becomes null.

Every run writes a trace of each search, fetch and model call, with tokens, dollars and time.

| Effort | Model | Cap | Searches | Fetches |
|---|---|---|---|---|
| low | Claude Haiku 5.5 | $0.025 | up to 3 | up to 2 |
| medium | Claude Sonnet 5.5 | $0.10 | up to 6 | up to 6 |
| high | Claude Opus 5.5 | $0.50 | up to 16 | up to 15 |

The cap is Exa Agent's price for that effort and covers Linkup and Claude together. Tables (`input.data`) have twice the cap.

## Run it

Needs Python 3.12, [uv](https://docs.astral.sh/uv/), and Anthropic and Linkup API credentials. No database.

```bash
git clone https://github.com/Siddhant-Shankar/linkup-agent.git
cd linkup-agent
uv sync
cp .env.example .env   # fill in LINKUP_API_KEY and ANTHROPIC_API_KEY
uv run lagent run --request examples/request_datadog.json
```

That request costs about $0.006 and prints each field with its source, the cost and the trace path.

```bash
# your own question
uv run lagent run "Who is the CEO of Doctolib?" --fields ceo --effort medium
# a 20-row table, at most $0.05
uv run lagent run --request examples/table_probe2_20.json
# offline tests
uv run pytest -q
# our agent on Set A, at most $0.75
uv run python -m bench.run --sweep my-run --sets A --agents linkup --efforts low
# score it
uv run python -m bench.score --sweep my-run
```

Running Exa needs `EXA_API_KEY`. Set `DATABASE_URL` to also store runs in Postgres (Alembic migrations in `migrations/`).

## Architecture

Plain Python, our own tool loop on the Claude Messages API, no agent framework.

A run: search the question as typed; the model searches and fetches in parallel, then submits; code pushes back once if a "latest" answer has no recent source or "not found" came too early; code checks every citation; one repair turn; failures become null.

Tables: one search and one Haiku extraction per 5 rows, then a small run per row with gaps until the budget ends.

- Loop and modules: [docs/diagrams/agent-loop.md](docs/diagrams/agent-loop.md)
- Storage: [docs/architecture.md](docs/architecture.md)
- Decisions and reasons: [DECISIONS.md](DECISIONS.md)
- Scaling, not built: [docs/scaling.md](docs/scaling.md)

## Benchmark design

Set A: Linkup's 30 sample tasks, unchanged. Set B: 30 tasks we wrote from what earlier probes showed: 12 enrichment tables, 6 executive changes, 6 unanswerable or false-premise questions, 2 multi-step, 2 lists, 2 deep research. Tables are 321 of its 371 fields, so we also report accuracy with each category weighted equally.

Both agents get the same request. Exact rules score what they can; a blind Claude Opus 5.5 judge scores the rest. The same code checks both agents' citations. Set B's gold answers came from research without Exa or Linkup.

Git tags:

- `v1-frozen`: the agent that ran Set A.
- `v2-frozen`: the agent after Set A's results (looser number and date matching in the citation check, plus a repair turn at low).
- `set-b-frozen`: Set B's tasks and answers, tagged before either agent ran them.

Set A: low on 30 tasks, medium on 10, high on 3. Set B: low and medium on 30, high on 6. Exa credit limited high. One run per task.

After Set A's runs, we widened one gold answer: task 2 accepts either of two Mistral funding rounds, moving both agents from 3 to 5 of 5 fields at high. After Set B's runs started and before scoring, we added the written "one month either way" rule for funding rounds to the scorer.

Runs and scores: `results/bench/`. Traces: `traces/`.

## Results: Set A

Headline, `v1-frozen`.

<!-- table:set-a -->
| | Exa low | Ours low | Exa medium | Ours medium | Exa high | Ours high |
|---|---|---|---|---|---|---|
| Tasks | 30 | 30 | 10 | 10 | 3 | 3 |
| Fields right | 53 of 55 | 46 of 55 | 15 of 17 | 15 of 17 | 5 of 5 | 5 of 5 |
| Wrong | 2 | 1 | 2 | 0 | 0 | 0 |
| Blank | 0 | 8 | 0 | 2 | 0 | 0 |
| Tasks fully right | 28 of 30 | 22 of 30 | 8 of 10 | 8 of 10 | 3 of 3 | 3 of 3 |
| Total cost | $0.75 | $0.30 | $1.00 | $0.32 | $1.50 | $0.24 |
| Cost per fully right task | $0.027 | $0.014 | $0.125 | $0.040 | $0.500 | $0.079 |
| Median time | 8.4 s | 12.9 s | 12.5 s | 8.5 s | 33.3 s | 22.8 s |
<!-- /table -->

Post-hoc, not a headline: the same 30 tasks at low after we changed the agent in response to the results above. Answers also changed between runs by as much as the gain.

<!-- table:set-a-post-hoc -->
| | Ours low, v1-frozen (headline) | Ours low, v2-frozen (post-hoc) |
|---|---|---|
| Fields right | 46 of 55 | 48 of 55 |
| Wrong | 1 | 2 |
| Blank | 8 | 5 |
| Tasks fully right | 22 of 30 | 25 of 30 |
| Total cost | $0.30 | $0.31 |
| Cost per fully right task | $0.014 | $0.012 |
<!-- /table -->

Citation precision on Set A is level: 0.917 for Exa and 0.911 for ours at low, with the same check as Set B.

## Results: Set B

Agent `v2-frozen`, blind: neither agent had seen these tasks.

<!-- table:set-b -->
| | Exa low | Ours low | Exa medium | Ours medium | Exa high | Ours high |
|---|---|---|---|---|---|---|
| Tasks | 30 | 30 | 30 | 30 | 6 | 6 |
| Fields right | 335 of 371 (+2 partial) | 306 of 371 | 350 of 371 (+2 partial) | 312 of 371 | 21 of 23 (+2 partial) | 21 of 23 |
| Wrong | 31 | 25 | 19 | 28 | 0 | 2 |
| Blank | 3 | 40 | 0 | 31 | 0 | 0 |
| Tasks fully right | 19 of 30 | 13 of 30 | 20 of 30 | 15 of 30 | 4 of 6 | 4 of 6 |
| Total cost | $0.75 | $0.71 | $3.00 | $2.65 | $3.00 | $1.01 |
| Cost per fully right task | $0.039 | $0.055 | $0.150 | $0.177 | $0.750 | $0.252 |
| Accuracy, categories weighted equally | 0.934 | 0.873 | 0.927 | 0.872 | 0.982 | 0.944 |
| Citation precision | 0.793 | 0.987 | 0.853 | 0.967 | 1.000 | 1.000 |
| Median time | 12.6 s | 19.7 s | 24.9 s | 23.1 s | 10.5 s | 31.0 s |
<!-- /table -->

<!-- table:set-b-categories -->
| Fields right | Exa low | Ours low | Exa medium | Ours medium |
|---|---|---|---|---|
| deep research (2 tasks) | 10 of 12 | 9 of 12 | 10 of 12 | 8 of 12 |
| enrichment (12 tasks) | 289 of 321 | 263 of 321 | 305 of 321 | 270 of 321 |
| exec change (6 tasks) | 18 of 18 | 16 of 18 | 18 of 18 | 15 of 18 |
| long list (2 tasks) | 4 of 4 | 4 of 4 | 4 of 4 | 4 of 4 |
| multi step (2 tasks) | 7 of 7 | 7 of 7 | 7 of 7 | 7 of 7 |
| unanswerable (6 tasks) | 7 of 9 | 7 of 9 | 6 of 9 | 8 of 9 |
<!-- /table -->

Our tables cost about 1.5 times Exa's. On the other 18 tasks we cost about half as much and get 3 fewer fields of 50 right at both low and medium.

## Why we lost Set B, ranked as the next harness changes

| Rank | Cause | Fields lost (low + medium) | Type | Next change |
|---|---|---|---|---|
| 1 | The citation check rejects right answers | about 47 (27 + 20) | harness | Accept category words and ordinals by meaning ("third quarter" = Q3, "listed on Nasdaq" = public), and check each part of a combined value separately. |
| 2 | Old earnings releases used as the latest quarter (B10) | 21 (8 + 13) | retrieval and query | Search each company's latest release by name and date, and reject a period older than the newest one seen. |
| 3 | The table budget runs out | 17 (8 + 9) | harness | Fill a column that is missing in many rows with one more batch search before running rows one by one. |
| 4 | Written reports score 0 (B29, B30) | 4 (2 + 2), and 2 more at high | harness | Write reports in a separate step and check their claims one by one, not as one quote. |

Change 1 is the most valuable. 16 of the 47 were found by the first batch search, rejected, then never researched again because the budget ran out. Recovering all 47 gives about 333 fields at low and 332 at medium, still behind Exa's 335 and 350.

## Linkup's index against Exa's

Our traces show Linkup's results but not Exa's, so this compares answers, not indexes.

Ahead at low effort on recent changes: Exa named the former CFOs of FIS and FactSet and the former CEO of Monzo, and listed Kenvue as public after its takeover closed on 2026-11-02. We named the current CFOs, CEO and owner. At medium Exa did too.

Behind on "latest quarter" in a wide query: a search for five companies' latest quarters returned Dell's February 2026 release. Searching the November release by title returned it first.

## What Linkup should build next

- A newest-first option for search, so "latest" questions don't need the date or title in the query.
- A batch search that takes many entities and returns results grouped by entity. Our five-company queries returned unrelated LinkedIn profiles, and only old pages for some companies.

## Known issues

- B08 at medium crossed its table cap: $0.2014 against $0.20.
- B21 (Vinted's Berlin headcount): both agents answered 305 from a company-data site, at both efforts. Our gold answer says the figure is not published, so both score wrong. The gap is unchanged.
- Citation precision is an automatic check for the value's words and numbers on the cited page. It can fail a right answer worded differently and pass a page that mentions the value in another context. Hand-check it before quoting it.
- Not done: 30 hand-graded answers, and labelling each disagreement one by one. The causes above are grouped from the traces.
- The judge is a Claude model grading a Claude-based agent.
- Not built: web UI, hosted demo.
