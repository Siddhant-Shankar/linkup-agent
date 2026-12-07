# Decision 27: The agent loop: one model loop, a Haiku reader above low, a submit gate in code, batched tables

Decided 2026-12-06 (Sidhant: the recommended option on every trade-off, plus a table cap and a trim log).

The loop is drawn as code, module by module and function by function, in [docs/diagrams/agent-loop.md](../docs/diagrams/agent-loop.md). The tags T1 to T9 there match the sections below.

Already settled before this decision, and unchanged: code runs the question exactly as typed as the first search (probe 1); the tool calls of a turn run in parallel and come back in one message; the verifier is plain code; prompt caching is on; no forced `tool_choice`.

Prices used in the reasoning (2026-12-06): Haiku 5.5 $0.10 per million input tokens; Sonnet 5.5 $2 ($0.10 cached); Opus 5.5 $4 ($0.20 cached). Linkup standard search $0.005, deep search $0.05, fetch $0.001.

## T1. One model loop, not a planner plus workers

- **Options:** (a) one loop, where the model plans in its own thinking and fans out through parallel tool calls; (b) a planner call plus a worker agent per sub-question.
- **Picked:** (a).
- **Why:**
  - The probe's single loop scored 28 of 30 at $0.012 a task.
  - Each worker pays again to read the context, and the $0.025 low cap only covers about 3 searches anyway.
  - The only fan-out we need is tables, and code does it (T5).
- **Cost:** deep research at high may be weaker. We already concede it there (decision 21).

## T2. A Haiku reader at medium and high; a logged trim at low

- **Options:** (a) the main model reads raw pages; (b) a Haiku reader condenses every page.
- **Picked:** neither everywhere.
  - **Low** has no reader. The main model is already Haiku, so a second Haiku call adds cost and saves nothing. `reader.trim` cuts the page to about 6k tokens around the field terms.
  - **Medium and high** use a Haiku reader, `reader.condense`, which returns up to 8 verbatim quotes for the fields, or none.
- **Trim log (Sidhant):** every trim emits a `trim` trace event with the page id and the spans it removed. When a gold value sat in a removed span, the disagreement label (decision 15) is a reading error, not a retrieval error.
- **Why:**
  - A 6k-token page read by Sonnet costs about $0.012, then sits in context for every later turn. Six raw fetches would use about $0.07 of the $0.10 medium cap.
  - Haiku reads the same page for about $0.001, and Sonnet then sees about 500 tokens of quotes.
- **Risk:** the reader misses the fact. The full page stays in the page store, so the trace shows the miss, and the model can ask for the page again with other fields. That is served from the store and costs only the Haiku call.

## T3. Check quotes after every fetch and again at submit

- **Picked:** both.
  - After each fetch, `reader.keep_verbatim` drops any reader quote that is not on the page, so the model only ever sees real quotes.
  - At submit, `verify.verify_submission` checks every sourced field: the URL was seen in this run, the quote is on that page, and the value's digits are inside the quote.
  - One repair turn at medium and high. Anything still failing becomes null with reason `unverified`. **Amended by [decision 34](34-low-repair-turn.md):** low also gets one turn, for a better quote only.
- **Why:** the checks are plain code and cost nothing. The repair turn is the costly part, so there is only one, at the end.

## T4. Stop at the first sourced answer, with two checks

- **Picked:** stop as soon as every field is sourced. Two exceptions, enforced by `gate.check_submission`, each pushing back at most once:
  1. **Every tier:** a "current" or "latest" field needs one search with `from_date` 12 months back. **Amended by [decision 29](29-fresh-cited-source.md):** a cited source that search results date within the last 12 months meets this check.
  2. **High only:** a field resting on one source, an undated page or a non-primary source gets one more search.
- Budget is never spent just because it is left.
- **Why:** cost per correct answer is the headline. Stale answers were Exa's main losses in the probes (Baxter, N26, #17), so freshness is where confirming pays.

## T5. Tables are batched, with a table cap of 2x Exa's price

- **Options:** (a) one agent per row (probe 2: 20 of 20 rows for $0.194, 8 times Exa's price); (b) batched only (about $0.02, more blank cells); (c) batch first, then fill the gaps.
- **Picked:** (c).
  - Rows are grouped in chunks of 5. Each chunk gets one search naming its entities and the columns, then one Haiku call that fills every cell it can quote.
  - Empty or failed cells go to small per-row runs, rows with the most gaps first, until the table budget is used.
  - All rows share one ledger, one page store and one seen-set.
- **Table cap (Sidhant):** one cap for the whole table, **2 times Exa's price at the same effort: low $0.05, medium $0.20, high $1.00.** This replaces decision 2's per-row budget. If Exa turns out to charge tables by row count, the cap scales the same way.
- **Real cost is always reported** against Exa's price for the same table, under the cap or not.
- **Batch extraction uses Haiku at every effort (Sidhant).** It only extracts from search results already in hand. The gap stage uses the tier's own model, so the stronger model is spent where the batch stage missed.
- **Contexts:** one `RunContext` per table holds the table ledger, the page store, the tracer and the clients. Each gap-stage row gets a copy (`dataclasses.replace`) with its own params, its own `LoopState` and a child ledger that applies the row's caps but charges every dollar to the table ledger. Every trace event carries `row_index`.
- **Limiting overspend when rows run in parallel:** `admit()` deducts before the call. Linkup calls deduct their exact price; Claude calls deduct an estimate that is settled when the real usage comes back, so a low estimate can still cross the cap (see T8).

## T6. Effort changes the model, the limits and a few switches, all as config

- **Options:** (a) the model only; (b) the model plus limits; (c) the model, limits and logic switches.
- **Picked:** (c). The switches are fields on `config.Tier`, read by one loop: reader on or off, deep search allowed, repair turn, high-only confirm check. No separate code path per tier.
- **Deep search:** refused at low. At medium it is a fallback, allowed only after a standard search has missed, because one deep search ($0.05) is half the medium cap. At high it is allowed as the tier table says.
- **Why:** with the model alone, the bigger budget goes unused. Three code paths would mean three agents to debug in a day.

## T7. A minimum search effort before "not found"

- **Options:** (a) the model says "not found" whenever it likes; (b) code requires a minimum first.
- **Picked:** (b). `gate.check_submission` pushes back once, then accepts the null.
  - **Low:** the seed search plus one rewrite, in the task's language when it isn't English.
  - **Medium and high:** that, plus one primary-source query (a company register, the official site, a filing).
- **Why:** an honest null is our clearest win (6 of 6 unanswerable questions in the probes). A lazy null on an answerable task scores 0, and the check costs one search, and only on null paths.

## T8. A reserve pays for a final submit turn

- **Options:** (a) hard stop and return whatever exists; (b) keep a reserve for one last turn.
- **Picked:** (b).
  - The ledger holds back about 1.5 times the last turn's cost: roughly $0.001 at low, $0.012 at medium, $0.035 at high.
  - At the turn cap, at 85% of the clock, or when $ left reaches the reserve, every tool is refused and the model gets one turn to call `submit_answer`. If it doesn't, every field comes back null with the reason.
  - The $ cap is meant never to be crossed. **Corrected 2026-12-06:** it can be, because a Claude call is admitted on an estimate. B08 at medium cost $0.2014 against $0.20. The fix waits for the next version (README, known issues).

## T9. Linkup returns raw search results, never its own answer

- **Picked:** `outputType: "searchResults"` always.
- **Why:**
  - Citations need verbatim text we can check.
  - Linkup's sourced-answer mode would put Linkup's own model between its index and our harness, and the benchmark measures the index plus our harness.

## What changes elsewhere

- **Decision 2:** its per-row table budget line now points here.
- **CLAUDE.md section 2:** the same line is updated.
- **BUILD.md:** M1 adds the trim log, and M5 uses the table cap.
- **docs/diagrams/agent-loop.md** is the module and function map for the build.
- **docs/diagrams/around-the-agent.md** shows what calls the agent: the CLI, the bench runner, the Exa client, the scorer and judge, the recorder and the web app.
