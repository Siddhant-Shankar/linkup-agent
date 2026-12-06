# Set A at low, `setA-v2`: POST-HOC, not a headline result

Run 2026-12-06 on tag `v2-frozen`: our agent only, low effort, all 30 tasks. Check v2 (decision 33) and the repair turn (decision 34) were both built after seeing Set A's results. **The headline for Set A stays `setA-v1`.** Set B is the first fair test of this version.

| Low effort, 30 tasks | Exa (`setA-v1`) | Ours, `v1-frozen` | Ours, `v2-frozen`, post-hoc |
|---|---|---|---|
| Fields right | 53 of 55 | 46 of 55 | 48 of 55 |
| Wrong / blank | 2 / 0 | 1 / 8 | 2 / 5 |
| Tasks fully right | 28 | 22 | 25 |
| Cost | $0.750 | $0.303 | $0.307 |
| Cost per correct task | $0.0268 | $0.0138 | $0.0123 |
| Median time | 8.4 s | 12.9 s | 11.3 s |

## What the repair turn did

7 values failed the citation check. 6 got a repair turn and 2 were fixed, both right: Aidan Gomez (task 4) and FY2026 (task 21). Without it these runs would score 46. The 6 turns cost $0.0037 in total and took 2 to 6 s each. The dearest run cost $0.0179, under the $0.025 cap.

The 5 that stayed blank:

- **Task 2, date (right):** the date is only in the search result's "Published" line, which is not page text.
- **Task 10, quarter (right):** the value says "fiscal 2027" and the quoted sentence doesn't.
- **Task 23, quarter (right):** the new quote does state it, but the check doesn't read "third-quarter" as "Q3".
- **Task 12, decision date (right):** no repair, because all 4 turns were used.
- **Task 14, announcement date (wrong):** correctly kept out.

## Run-to-run changes are as large as the gain

These are new runs, so other answers moved too. Tasks 9, 11 and 13 went from blank or wrong to right (4 fields) without a repair. Task 14 went from right to wrong (3 fields): it stopped at Salesforce's Braze deal of 2026-10-20 and missed Cresta in November. The Braze page was recent enough to meet the freshness check (decision 29), so no second search was asked for. One run per task can't separate a 2-field gain from noise.

Citation precision and calibration still need hand checks (see `setA-v1/NOTES.md`).
