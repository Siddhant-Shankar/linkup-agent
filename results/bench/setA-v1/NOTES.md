# Set A sweep `setA-v1`: what to know before quoting the numbers

Run 2026-12-06 on commit `51e6517`. The metrics are in `summary.md`, which is generated. These notes are by hand, from `runs.jsonl` and `scores.jsonl`. All 86 runs completed. The agent was not tuned after the results were seen. One answer key was widened (task 2, below).

## Result

| | Exa low | Ours low | Exa medium | Ours medium | Exa high | Ours high |
|---|---|---|---|---|---|---|
| Tasks | 30 | 30 | 10 | 10 | 3 | 3 |
| Fields right | **53 of 55** | 46 of 55 | 15 of 17 | 15 of 17 | 5 of 5 | 5 of 5 |
| Wrong / blank | 2 / 0 | 1 / 8 | 2 / 0 | 0 / 2 | 0 / 0 | 0 / 0 |
| Cost | $0.750 | **$0.303** | $1.000 | **$0.324** | $1.500 | **$0.236** |
| Cost per correct task | $0.0268 | **$0.0138** | $0.1250 | **$0.0404** | $0.5000 | **$0.0786** |
| Median time | **8.4 s** | 12.9 s | 12.5 s | **8.5 s** | 33.3 s | **22.8 s** |

- **Exa is more accurate at low effort,** and faster. We cost about half as much per correct task.
- Medium is level on accuracy at a third of the cost. Ten tasks are few, and three at high are too few to conclude anything.

## Our blanks are our own citation check, not missing answers

All 10 blanks (8 at low, 2 at medium) are values the agent gave and our verifier removed.

- **8 of the 10 were right:** low 4 (Aidan Gomez), 10 (quarter), 11 (season), 21 (fiscal year), 23 (quarter), 28 (population); medium 9 (Python 3.15.2) and 12 (Fed decision date).
- **2 were wrong, so the check did its job:** low 9 (2025-10-25 instead of 2026) and low 13 (the date for the wrong model).
- Task 28 is a plain bug: the quote says "132 117" and the value is "132117". The others quote a sentence that lacks part of the value ("Gomez is the company's CEO").
- Keeping the 6 right values at low would have given 52 of 55 against Exa's 53. This is a harness error under decision 15. The agent is frozen, so a fix is a new version.

**Update, check v2 (decision 33):** the same runs scored with numbers and dates compared by value are in `summary_v2.md`. Ours goes to 47 of 55 at low and 16 of 17 at medium; Exa is unchanged. v2 was built after seeing Set A, so v1 above stays the headline.

## Don't quote citation precision or calibration from v1

v2 fixes most of what follows, and with it our lead on citation precision at low and medium disappears (0.911 against Exa's 0.917 at low). Both versions still need hand checks.

The v1 cited-page check looks for the value's words and numbers, so it depends on how an answer is written. It marks "Approximately $2.7 billion", "3.75% to 4.00%" and "$478,834 million" unsupported even though they were judged right. Exa writes values like that more often than we do, so the check favours us. Calibration uses the same check. 
## Other caveats

- **Task 2's key was widened after the results were seen** (Sidhant, 2026-12-06; logged in decision 15). At high, both agents answered Deutsche Telekom's EUR 100M add-on of 2026-11-19 instead of the EUR 3B round of 2026-09-08. Either now counts, which moved both from 3 to 5 of 5.
- **Task 6 (Hugging Face headcount):** the key is low confidence (about 390-400, accept 300-700). Exa said 700-800 at low and about 1,200 at medium.
- **Task 16 (Stripe's CTO):** an ambiguous key, treated as not-found since before the sweep. It counts as one of Exa's two misses at low.
- **Exa's times are rounded up by polling every 4 s.** By Exa's own timestamps the medians are 6.6 s, 10.3 s and 28.9 s.
- The judge is Claude, grading a Claude-based agent. Answers were blinded, and the 30 hand checks are still to do.
- Scoring cost $0.149 for the judge (25 calls, no errors) and $0.094 for page fetches.
