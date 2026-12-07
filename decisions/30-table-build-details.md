# Decision 30: How tables were built (M5 details under decision 27, T5)

Decided 2026-12-06 while building M5. Decision 27, T5 set the plan (batch first, then fill the gaps, one table cap of 2x Exa's price). These are the details it left open, or that changed when built.

## 1. What a table request looks like

- A request is a table when it has `input.data` rows. If its `outputSchema` has an array property whose items are objects (Set B's `rows`), that array is the table.
- An item property named like an input key (`company`) is a **key column**: echoed from the input row, never researched. The others are **answer columns**: one cell per row, each with its own URL, quote and citation check.
- Without such a schema, a `rows` schema is synthesized from the input keys plus the schema's own properties (or one `answer` column), and `output.structured` is checked against it.
- Cells are addressed as `rows[2].ceo` in `citations` and `grounding`.

## 2. Budgets

- **Table ledger:** the table cap (2x Exa's price) and a clock of 4x the tier's per-run time (low 120 s). No count caps at table level.
- **Row ledgers** (`Ledger.child`): each gap-stage row has its own count limits, turn count, clock and reserve, and every dollar is charged to and checked against the table ledger.

  | Row limits | low | medium | high |
  |---|---|---|---|
  | searches | 1 | 2 | 4 |
  | fetches | 0 | 1 | 3 |
  | turns | 2 | 3 | 4 |
  | time | 30 s | 60 s | 120 s |

- **Claude calls hold their estimate** from admission until the real cost is charged (`Ledger.held`). Rows run 4 at a time, so without the hold two rows could both pass the check for the last few cents. Linkup calls were already deducted at admission.
- **Gap rows run in waves** of up to 4, most gaps first. A wave takes only as many rows as the money left covers at $0.007 / $0.03 / $0.08 a row (low / medium / high), so a row never starts without the money to finish; what a wave doesn't use goes to the next. Rows left when the money runs out get null cells with the reason "table budget used up before this row was researched", and the stop reason is `budget_reached`.
  - The first version started 4 rows at once on a per-row check. On the 20-row table they all passed it, then one ran out mid-row and the rest were skipped with $0.012 still unspent.

## 3. Changes from the diagram

- **Each row gets its own `LLM` object.** `LLM.turn` charges the ledger it was built with and counts turns there, so a shared `LLM` would charge every row's turns to the table. The Anthropic client itself is shared.
- **Batch searches ask Linkup for 20 results**, not 8. The price is the same $0.005, and 5 entities need more than 8 results between them.
- **A row run sees the whole table request** (`RunParams.instructions`) in its first message, so formats and rules ("as 'Series X, amount, YYYY-MM'") reach it. Its seed search is only `entity: missing columns`.
- **The "current or latest" check (T4, decision 29) reads the table request too**, since a row's own query is only `entity: columns`.

## 4. The batch extraction prompt

Written by Opus (`table.BATCH_SYSTEM`, `table.batch_prompt`). Haiku fills a cell only when a search result states the value for that row's entity, with a verbatim quote. It is told that a skipped cell is researched afterwards while a wrong one costs a lot, to prefer the newest dated result for current values, and to skip announced-but-not-effective changes. Every cell then goes through the same verifier as single answers; a failed cell becomes a gap.

- **Haiku runs this call with thinking off** (`thinking: disabled`, allowed on Haiku 5.5 at effort high or below) **and no cache write.** It copies evidence, it doesn't reason, and the prompt is never re-sent. In the first run, thinking took 3,300 to 4,000 output tokens per chunk (one chunk hit the 4,000 cap and lost its cells) and the cache write was never read. `max_tokens` is 8,000.

## 5. Result: the M5 done-when

The 20-row table from probe 2 (`examples/table_probe2_20.json`, CEO, HQ city and founding year of 20 European AI and fintech companies) at low effort, scored by `bench/table_m5.py` against `examples/table_probe2_20_reference.json`:

| Run | Rows right | Cells right / wrong / null | Cost (cap $0.05, Exa $0.025) | Batch filled | Gap rows run / skipped |
|---|---|---|---|---|---|
| v1: as first built | 14 of 20 | 47 / 0 / 13 | $0.0483 | 41 of 60 | 3 / 5 |
| v2: batch thinking off, rows reserve money for running rows | 17 of 20 | 57 / 0 / 3 | $0.0382 | 55 of 60 | 2 / 3 |
| **v3: gap rows in waves** | **19 of 20** | **59 / 0 / 1** | **$0.0441** | 55 of 60 | 3 / 1 |

- **Done-when met with v3:** 19 of 20 rows right (target 18), $0.0441 (target $0.05), every non-null cell verified, no wrong cell.
- Probe 2's one-agent-per-row run got 20 of 20 for $0.194. v3 is 23% of that cost. It is still 1.8x Exa's flat $0.025, and that is how it will be reported.
- The one miss is N26's CEO, which was left null when the money ran out. That is the stale trap Exa fell into (it answered Valentin Stalf).
- At low effort the batch stage cites whatever the search returns, often aggregator and wiki pages, not company sites. The verifier confirms the quote is on the page, not that the page is right.
