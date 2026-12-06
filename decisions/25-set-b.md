# Decision 25: Set B is reweighted toward what the probes showed

Decided 2026-12-05 (Sidhant accepted the mix). **Set B freezes by Sunday 2026-12-06, 9 AM Central.** This replaces the Set B mix in decision 11. Set A and the tuning set are unchanged. The tasks are in `bench/set_b.jsonl`. Nothing has been run on them.

## The mix

| Category | Decision 11 | Now | Ids | What it tests |
|---|---|---|---|---|
| Enrichment tables (`input.data`) | 15 | **12** | B01-B12 | 4 executive-change tables (US CEOs, US CFOs, European CEOs, startup CEOs), 5 go-to-market tables (France, DACH and Nordics, US AI and dev tools, UK and southern Europe, ownership status), 3 finance tables (latest quarter, listing facts, European annual revenue). 8 to 10 rows each |
| Recent executive changes (single lookups) | 0 | **6** | B13-B18 | Changes effective June to December 2026. One query in French, one in German. One successor named but not yet in office, one interim |
| Unanswerable and false premise | 2 | **6** | B19-B24 | 3 "near miss" (a tempting related fact is public, but the answer isn't) and 3 false premises (at least one about a deal announced and then abandoned) |
| Multi-step | 5 | **2** | B25-B26 | 2 to 3 dependent hops, with every hop a schema field so we can see which one failed |
| Long lists | 5 | **2** | B27-B28 | Closed lists from one authoritative page. One is stable, one changed in 2025-2026 |
| Deep research | 3 | **2** | B29-B30 | Rubric-scored synthesis: EU AI Act general-purpose AI obligations and the 2025-2026 omnibus changes, and a European startup insolvency |

## Why this weighting

Each change follows a finding in `02-probes/README.md`.

- **Unanswerable and false premise go from 2 to 6.** This was our clearest, most repeatable win: 6 of 6 honest "not found" answers, against 5 of 6 confident stretches by Exa. The probes also showed what kind of question separates the two agents. Exa catches plain false premises (6 of 6), but stretches a nearby real fact on truly unanswerable questions. So half of the new tasks are "near misses" with a tempting related fact on the web, and half are false premises, so we don't only test the case we win.
- **Recent executive changes are new: 6 single lookups, plus 4 of the tables.** Probe 2's freshness win was narrow but real: Exa had stale records for Baxter's CFO and N26's CEO. It did not miss fresh news; it got a change from 5 days earlier. So the tasks mix fresh news with stale-record traps: a successor named but not yet in office, an interim holder, and control rows where nothing changed. A control row stops "always answer with the newest name" from scoring well.
- **Enrichment tables stay the largest category (12),** and four of them are executive-change tables. Probe 2 showed we are more accurate on tables (about 20 against 17 or 18 of 20 rows) and cite each field, where Exa gives one citation per row. It also showed we cost about 8 times more. The tables measure both, so the cost fix in BUILD.md M5 is tested, not assumed. 12 tables of 8 to 10 rows is about 300 graded cells, more than the rest of Set B put together. So table field accuracy is reported as its own metric (decision 4), never folded into task counts.
- **Multi-step, long lists and deep research drop from 13 tasks to 6, but none goes to zero.** These are where we expect to lose, long lists and deep research above all (decision 4). They stay, and they are reported per category.
- **The unweighted total counts each category equally (decision 20).** Our three weakest categories are then half of the unweighted Set B score. The reweighting changes what we can learn from Set B. It cannot hide a loss.

## Rules the tasks follow

- **No overlap with Set A or the probes.** No company, person or question used in their 30 tasks or in probe 1 and 2 appears in Set B. Both agents' answers to those are already known to us, so reusing them would contaminate the set. The probe 2 tasks are the natural core of the tuning set instead.
- **Gold answers are dated 2026-12-05 and sourced per value.** Every gold value has a URL, a verbatim quote, a confidence and an expected answer type (sourced, estimate or not found; decision 23). Tasks marked `volatile` (current officeholders, latest figures) are re-checked on run day, and any change is logged before the runs start.
- **The gold research never used Exa or Linkup.** It used general web search and fetch only. Building the answer key with either system under test would bias it.
- **Requests use Exa's documented shape** (decision 7). Rows go in `input.data` as objects, and the schema wraps results in a `rows` array that repeats the identity key, because Exa does not promise row order. All fields are nullable.
- **Tables are 8 to 10 rows.** That is big enough for per-row cost to matter against Exa's flat per-run price, and small enough to grade every cell by hand when the judges disagree.

## Frozen on 2026-12-06

- All 30 tasks are frozen at tag `set-b-frozen`, with one hash per task in `bench/set_b.sha256`. Neither agent had run any of them.
- The gold review (`bench/set-b-gold-review.md`) re-checked the run-day values: none had changed. It tightened 5 dates, widened accept lists, and dropped 3 weak cells from scoring: Rappi and Razorpay `ceo_since` (B04) and Mollie `ceo` (B08). Both agents still get the same requests.
- 5 low-confidence cells are marked `disputed`, as the freeze rule below requires.
- **Sweep (Sidhant):** low and medium on all 30 tasks, high on B25-B30 only. This departs from decision 12 (every task at every effort), because all three levels would cost $18.75 on Exa and about $15.50 of credit is left.

**Funding rounds allow a month either way (Sidhant, 2026-12-06).** The notes of B07 and B08 say `latest_round` is scored on amount and month, ± 1 month. They were written before the freeze, but the scorer didn't apply them. Now code does, the same way for both agents: the same amount and series letter within one month is right, and the judge gets the same rule for answers the code can't settle. It was added while the sweep was running and before any Set B answer was scored. The frozen tasks didn't change.

## Status on 2026-12-05

**Only 6 of the 30 tasks are drafted: B13-B18.** The other 24 are being finished in a separate session from [bench/SET_B_HANDOFF.md](../bench/SET_B_HANDOFF.md). Seven Sonnet subagents researched the gold answers from one shared brief (CLAUDE.md section 6). Anthropic's safety filter stopped six of them partway through, on a false "reasoning extraction" flag, so B01-B12 and B19-B30 have no gold answers yet. The mix above is the plan for them. The handoff carries a reworded brief.

For the 6 that are done, the orchestrator re-checked B14, B15 and B18 against independent sources, and each task's `review` field records what still needs fixing before the freeze:

- B14 needs verbatim quotes.
- B13 needs a primary source.
- B17 and B18 need a run-day check.

Freeze rule: a task is frozen only when every gold value is at medium confidence or better, or is explicitly marked disputed.

**What the later freeze changes:** Set A can still run as soon as `v1-frozen` is tagged. Set B runs start only after its 9 AM freeze, so Set B results land Sunday midday rather than overnight.
