# Linkup Agent

> **Live demo:** <https://linkup-agent.onrender.com>. The demo key comes with my submission email. It runs on Render, with past chats in Neon.

Exa's Agent is more accurate. On our blind 30-task set it got 335 of 371 fields right at low effort against our 306, and 350 against 312 at medium. At low we give fewer wrong answers (25 against 31) but leave more blank (40 against 3); at medium we give more wrong answers (28 against 19). At high, on 6 tasks, we cost $0.25 per fully right task against $0.75.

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

About 2 minutes from clone to first result once you have uv and your Linkup and Anthropic keys. Or skip setup: the [live demo](https://linkup-agent.onrender.com) needs only the demo key from my submission email.

Measured on a fresh clone on Windows with an empty uv cache: clone 8 s, `uv sync` 26 s (including Python 3.12), first start 14 s. The request itself took 12 s in an earlier recorded run. The rest is pasting the keys.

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
# a 20-row table, $0.05 cap
uv run lagent run --request examples/table_probe2_20.json
# offline tests
uv run pytest -q
# our agent on Set A, 30 runs with a $0.025 cap each
uv run python -m bench.run --sweep my-run --sets A --agents linkup --efforts low
# score it
uv run python -m bench.score --sweep my-run
```

Running Exa needs `EXA_API_KEY`. Set `DATABASE_URL` to also store runs in Postgres (Alembic migrations in `migrations/`).

## Web demo

A chat page that shows each run live, every answer with its source and quote, the trace, and the benchmark tables. `server/` is the FastAPI app, `web/` the React page. It calls the agent unchanged.

```bash
npm ci --prefix web
npm run build --prefix web
# replays recorded runs, no API keys, demo key "replay": http://localhost:7860
uv run python -m tests.replay_agent
```

For real runs, set `DEMO_KEY` (any password you choose) and the two API keys, then `uv run uvicorn server.app:create_app --factory --port 7860`, or build the `Dockerfile`. Limits: two runs at a time, $0.50 per run, $5 per day. Details: [decision 35](decisions/35-web-demo.md).

## Architecture

Plain Python, our own tool loop on the Claude Messages API, no agent framework.

A run: search the question as typed; the model searches and fetches in parallel, then submits; code pushes back once if a "latest" answer has no recent source or "not found" came too early; code checks every citation; one repair turn; failures become null.

Tables: one search and one Haiku extraction per 5 rows, then a small run per row with gaps until the budget ends.

- **Start here, 8 simple drawings:** [docs/draw-the-architecture.md](docs/draw-the-architecture.md)
- **How it is deployed, and the options we compared:** [DEPLOYMENT.md](DEPLOYMENT.md)
- Loop and modules: [docs/diagrams/agent-loop.md](docs/diagrams/agent-loop.md)
- Storage: [docs/architecture.md](docs/architecture.md)
- Decisions and reasons: [DECISIONS.md](DECISIONS.md)
- Scaling, not built: [docs/scaling.md](docs/scaling.md)
- Coding-agent sessions, unedited: [sessions/](sessions/README.md). The claude.ai planning threads can't be exported, so they are summarised in [decisions/](decisions/).

## Benchmark design

Set A: Linkup's 30 sample tasks, unchanged. Set B: 30 tasks we wrote from what earlier probes showed: 12 enrichment tables, 6 executive changes, 6 unanswerable or false-premise questions, 2 multi-step, 2 lists, 2 deep research. Tables are 321 of its 371 fields, so we also report accuracy with each category weighted equally.

Both agents get the same request. Exact rules score what they can; a blind Claude Opus 5.5 judge scores the rest. The same code checks both agents' citations. Set B's gold answers came from research without Exa or Linkup.

Git tags:

- `v1-frozen`: the agent that ran Set A.
- `v2-frozen`: the agent after Set A's results (looser number and date matching in the citation check, plus a repair turn at low).
- `set-b-frozen`: Set B's tasks and answers, tagged before either agent ran them.

Set A: low on 30 tasks, medium on 10, high on 3. Set B: low and medium on 30, high on 6. We kept high small to limit Exa spend: all of Set B at all three efforts costs $18.75, we had about $15.50 of credit left, and we did not buy more. One run per task.

After Set A's runs, we widened one gold answer: task 2 accepts either of two Mistral funding rounds, moving both agents from 3 to 5 of 5 fields at high. After Set B's runs started and before scoring, we added the written "one month either way" rule for funding rounds to the scorer.

Runs and scores: `results/bench/`. Traces: `traces/`. Notes per sweep: [Set A](results/bench/setA-v1/NOTES.md), [Set A post-hoc](results/bench/setA-v2/NOTES.md), [Set B](results/bench/setB-v2/NOTES.md) (its cause counts are replaced by the table below).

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
| p90 time | 12.6 s | 20.6 s | 33.1 s | 19.3 s | 37.4 s | 24.7 s |
<!-- /table -->

Post-hoc, not a headline: the same 30 tasks at low after we changed the agent in response to the results above. Both columns use the newer citation check, which takes the first from 46 to 47. Answers also changed between runs by more than the gain.

<!-- table:set-a-post-hoc -->
| | Ours low, `v1-frozen` runs | Ours low, `v2-frozen` runs |
|---|---|---|
| Fields right | 47 of 55 | 48 of 55 |
| Wrong | 1 | 2 |
| Blank | 7 | 5 |
| Tasks fully right | 23 of 30 | 25 of 30 |
| Total cost | $0.30 | $0.31 |
| Cost per fully right task | $0.013 | $0.012 |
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
| p90 time | 20.7 s | 36.2 s | 49.6 s | 30.3 s | 94.9 s | 65.3 s |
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

Exa is faster at medium on Set B, despite the table: a 21.7 s median by its own timestamps against our 23.1 s. We polled Exa every 4 seconds, so its times in both sets' tables are up to 4.6 s too high. No other median or p90 comparison changes winner.

Citation precision is partly circular. It asks whether the cited page contains the value, with the same code our agent uses to drop answers before returning them. Ours is high by construction, so it does not show that our sources are better.

Our tables cost about 1.5 times Exa's.

Three Set B gold answers turned out wrong or too narrow after scoring: Starling and bunq had newer funding rounds (B08), and Glean's site gives a San Francisco address where we accepted only Palo Alto (B07). The frozen scores stay the headline. With the corrected answers, scored the same way for both agents ([each answer](results/analysis/setB_corrected.csv)):

<!-- table:set-b-corrected -->
| | Fields right, frozen | Fields right, corrected | Wrong, frozen | Wrong, corrected |
|---|---|---|---|---|
| Exa low | 335 of 371 | 338 of 371 | 31 | 28 |
| Ours low | 306 of 371 | 307 of 371 | 25 | 24 |
| Exa medium | 350 of 371 | 353 of 371 | 19 | 16 |
| Ours medium | 312 of 371 | 312 of 371 | 28 | 28 |
<!-- /table -->

## Where we win

We weighted Set B toward what we expected to win, and Exa still won it. Within it:

- Cost outside tables: on the other 18 tasks we cost $0.24 against $0.45 at low and $0.86 against $1.80 at medium, with 3 fewer fields of 50 right at each.
- High effort: both agents get 21 of 23 fields and 4 of 6 tasks fully right, for $1.01 against $3.00. The other 2 fields are reports: Exa's scored 0.78 and 0.57, ours 0.
- Unanswerable questions at medium: 8 of 9 fields against 6. At low both get 7.
- Fewer wrong answers at low: 25 against 31, with more left blank.
- Recent changes in table cells at low: the current CFOs of FIS and FactSet (B02), Monzo's CEO (B08) and Kenvue's new owner (B09), where Exa gave the previous ones.

## Why we lost Set B

Every field we lost at low and medium, from [results/analysis/setB_losses.csv](results/analysis/setB_losses.csv), built by `uv run python -m bench.analysis.lost` on the frozen scores. The searches behind the labels are in [setB_searches.csv](results/analysis/setB_searches.csv). Code labelled 63 of them from the traces; we labelled 61 by hand, each with its evidence.

<!-- table:set-b-causes -->
| | Cause | Low | Medium | Total | Label | Next change |
|---|---|---|---|---|---|---|
| 1 | Our citation check rejected a right answer | 27 | 21 | 48 | harness | Accept category words and ordinals by meaning ("third quarter" = Q3), and check each part of a combined value separately |
| 2 | Stale latest period or funding round | 15 | 17 | 32 | retrieval 17, harness 12, reading 3 | Search each company's latest release by name and date, and let a newer period replace the batch search's older cells |
| 3 | The table budget ran out before the row was researched | 6 | 8 | 14 | harness | Fill a column missing in many rows with one more batch search before running rows one by one |
| 4 | The page we used had another value or less detail than the key | 7 | 5 | 12 | retrieval 7, reading 5 | None planned |
| 5 | Wrong person, definition or premise | 5 | 4 | 9 | reasoning | None planned |
| 6 | Our key is wrong or in doubt | 3 | 2 | 5 | key | See corrected keys above and B21 below |
| 7 | Written report scored 0 | 2 | 2 | 4 | harness | Write reports in a separate step and check their claims one by one |
| | All lost fields | 65 | 59 | 124 | harness 78, retrieval 24, reasoning 9, reading 8, key 5 | |
<!-- /table -->

Change 1 is the most valuable. 17 of its 48 values were found by the first batch search, rejected, then never researched again because the budget ran out. Recovering all 48 would give 333 fields at both low and medium, against Exa's 335 and 350. That is a ceiling: the check also kept out 6 wrong values, and a looser check would let some through.

## Linkup's index against Exa's

Our traces show Linkup's results but not Exa's, so this compares answers, not indexes.

Ahead on recent changes in table cells, at low only: Exa named the former CFOs of FIS and FactSet and the former CEO of Monzo, and listed Kenvue as public after its takeover closed on 2026-11-02. We named the current CFOs, CEO and owner. At medium Exa did too. On the 6 single executive-change questions Exa leads, 18 of 18 fields to our 16 at low and 15 at medium.

Behind on "latest quarter" in a wide query: a search for five companies' latest quarters returned Dell's February 2026 release. Searching the November release by title returned it first.

## What Linkup should build next

- A newest-first option for search, so "latest" questions don't need the date or title in the query.
- A batch search that takes many entities and returns results grouped by entity. Our five-company queries returned unrelated LinkedIn profiles, and only old pages for some companies.

## Known issues

- B22 at low: we gave $34.10 as the price Albertsons shareholders received. The merger never closed, so the right answer is not found.
- B21 (Vinted's Berlin headcount): both agents answered 305 from a company-data site, at both efforts. Our gold answer says the figure is not published, so both score wrong.
- The citation precision check can also fail a right answer worded differently, and pass a page that mentions the value in another context. Hand-check it before quoting it.
- Not done: 30 hand-graded answers. Losses are labelled for Set B at low and medium only. Traces keep the URLs a search returned, not its excerpts, so "the page came back" is judged by URL.
- The judge is a Claude model grading a Claude-based agent.

### Bugs to fix in the next version

Found in a code review after the runs. Fixing them changes how the agent or the runner behaves, so `v2-frozen` keeps them.

Seen in our runs:

- **Failed searches:** 16 of our Set B searches failed, 14 at medium. The model sent `""` with the quote marks as an empty date, and Linkup rejected it. Fix: treat an invalid date as none.
- **The dollar cap can be crossed:** B08 at medium cost $0.2014 against its $0.20 table cap. Claude calls are admitted on an estimate that is often too low, and parallel table rows don't count each other's reserve. Fix: estimate from the real prompt size, and hold back every active row's reserve.
- **Exa's times include our polling delay** (see Set B above). Fix: use Exa's own timestamps.

Possibly seen:

- **Dropped excerpts:** when two searches return different excerpts of one page, we keep only the longer, so a correct quote from the other is rejected. In Set B, 10 of 17 "quote not on page" rejections cite a page that came back more than once. Fix: keep every excerpt.

Not seen in our runs:

- **Wrong-size numbers pass the citation check:** it accepts 2000 from "20 employees", 1.5% from "15%" and -3.2% from "growth of 3.2%". None of our checked answers passed this way. We did not measure the effect on citation precision. Fix: compare values, signs included.
- **A submitted answer can be lost:** if the turn after a push-back or repair request fails or runs out of budget, every field comes back null. Fix: keep the last submission and return what passes the check.
- **Yes/no fields come back null:** the check looks for the word "true" or "false" in the quote. Fix: skip that test for booleans.
- **Uneven retries:** resuming a sweep reruns all our failed runs, but not Exa's failed runs that may have been billed. Fix: one rule for both.

## License

[MIT](LICENSE)
