# Set B sweep `setB-v2`: Exa is more accurate at every level

Run 2026-12-06 on tag `set-b-frozen`, with the agent from `v2-frozen`. Both agents ran every task blind: the tasks and the agent were frozen first. All 132 runs completed. Metrics are in `summary_v2.md` (citation check v2, which this agent uses); `summary.md` has check v1. Fields right are the same in both.

| | Exa low | Ours low | Exa medium | Ours medium | Exa high | Ours high |
|---|---|---|---|---|---|---|
| Tasks | 30 | 30 | 30 | 30 | 6 | 6 |
| Fields right | **335 of 371** | 306 | **350 of 371** | 312 | 21 of 23, 2 partial | 21 of 23 |
| Wrong / blank | 31 / 3 | 25 / 40 | 19 / 0 | 28 / 31 | 0 / 0 | 2 / 0 |
| Accuracy, categories weighted equally | **0.934** | 0.873 | **0.927** | 0.872 | **0.982** | 0.944 |
| Cost | $0.750 | $0.712 | $3.000 | $2.648 | $3.000 | **$1.007** |
| Cost per correct task | **$0.0395** | $0.0548 | **$0.1500** | $0.1765 | $0.7500 | **$0.2518** |
| Citation precision (v2) | 0.793 | **0.987** | 0.853 | **0.967** | 1.000 | 1.000 |
| Median time | **12.6 s** | 19.7 s | 24.9 s | 23.1 s | **10.5 s** | 31.0 s |

- **Tables decide it.** 321 of the 371 fields are table cells. Exa got 289 at low and 305 at medium; we got 263 and 270, at about 1.5 times Exa's price.
- **On the 18 tasks that are not tables** Exa still leads, 46 to 43 of 50 fields at low and 45 to 42 at medium. We cost about half as much ($0.235 against $0.450, and $0.856 against $1.800).
- **Unanswerable questions, our expected win:** 8 to 6 of 9 fields at medium, level at 7 of 9 at low.

## Where our misses come from

Ranked by fields lost at low + medium. A cell is counted once.

1. **Our citation check rejects right answers: about 47 (27 + 20).** About 16 values at low and 15 at medium were removed at the end. Another 11 and 5 were found by the batch search, rejected, and never researched again because the budget ran out. Category words ("acquired"), quarters ("third quarter" against Q3) and rounds written as "Series D, $750M, 2026-10" rarely appear in one quote. Recovering all 47 would give about 333 and 332 fields, still behind Exa.
2. **Old quarters in B10: 21 (8 + 13).** The batch step took an earlier earnings release. Linkup does return the new one when searched by title.
3. **The table budget runs out: 17 (8 + 9).** These cells were never found by the batch step and never researched. The check's 16 above also ended this way, so the budget message appears on 19 blank cells at low and 14 at medium.
4. **Reports score 0 in all 6 runs (B29, B30).** The agent put a source title or a sentence or two in the report field, and the check removed 5 of the 6. Exa's reports scored 0.50 to 0.83. This is a harness gap, not a retrieval one.

The repair turn at low (decision 34) fixed 11 of 19 values for $0.007, all of them right.

## Caveats

- **The $ cap was crossed once:** B08 at medium cost $0.2014 against $0.20. The docs say it is never crossed, which is not true for tables.
- **B21 (Vinted's Berlin headcount):** both agents answered 305 at both levels, from a company-data site's figure for Vinted GmbH. The key says not found and treats such figures as wrong. It doesn't affect the gap.
- **Strict dates:** "2026-02" for 2026-02-01 and "2018-01" for 2018-01-02 were judged wrong, as the key asks. Both were ours.
- **Citation precision** needs hand checks before it is quoted. It tests whether the value's words and numbers are on the cited page, so "acquired" can fail on a page that says "bought". Our agent drops such values before answering; Exa's count against it.
- One run per task, and 6 tasks at high are too few to conclude much. The judge is Claude, grading a Claude-based agent blind; the 30 hand checks are still to do.
- Exa's times are rounded up by polling every 4 s.
- Scoring cost $0.57 for the judge (45 calls, no errors) and $0.60 for page fetches.
