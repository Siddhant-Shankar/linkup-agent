# Decision 33: Citation check v2 compares numbers and dates by value

Decided 2026-12-06 (Sidhant), after the Set A sweep. Amends the verifier in decision 27 (T3) and decision 28.

## Why

On Set A, the verifier removed 10 values the agent had found, and 8 of them were right. The same code checks cited pages when scoring, where it marked answers such as "Approximately $2.7 billion" unsupported because the page says "$2.7 billion" without "approximately". Exa writes that way more often, so the check favoured us.

## The rule

A value is kept when its quote is on the page and the quote states the value, after normalising:

- **Numbers:** 132 117 = 132,117 = 132117; approximately $2.7 billion = $2.7B = 2,700 million = 2.7e9; 478,834 million = 478,834 in a table given in millions.
- **Dates:** November 2, 2026 = 2 Nov 2026 = 2026-11-02 = 02/11/2026. The request named numbers only. Dates were added because they caused the same misses.
- **Versions:** 3.15.2 must appear whole. A quote's link address counts; links on a whole page don't.
- Approximation and currency words don't have to appear. Every other word still does, by v1's rule.
- **v2 only adds to v1,** so it never removes a value v1 kept.

Code: `src/lagent/valuecheck.py`. The agent uses v2 from now on, so it is a new version after `v1-frozen`.

## Set A, the same runs scored with both checks

No agent was run again. Our removed values were re-checked from the traces, so costs and times are v1's.

| | Exa low | Ours low | Exa medium | Ours medium | Exa high | Ours high |
|---|---|---|---|---|---|---|
| Fields right, v1 | 53 of 55 | 46 of 55 | 15 of 17 | 15 of 17 | 5 of 5 | 5 of 5 |
| **Fields right, v2** | 53 of 55 | **47 of 55** | 15 of 17 | **16 of 17** | 5 of 5 | 5 of 5 |
| Citation precision, v1 | 0.854 | 0.932 | 0.812 | 0.929 | 0.800 | 1.000 |
| **Citation precision, v2** | **0.917** | 0.911 | **0.938** | 0.933 | 0.800 | 1.000 |
| Calibration, v1 | 0.836 | 0.800 | 0.765 | 0.882 | 1.000 | 1.000 |
| **Calibration, v2** | **0.873** | 0.800 | **0.882** | 0.941 | 1.000 | 1.000 |

- **v2 restores 2 of the 10 values:** Annecy's population (low 28) and Python 3.15.2 (medium 9). Both are right.
- **The other 8 stay removed, because their quotes don't contain the value.** Six were right: "Gomez is the company's CEO" for Aidan Gomez, a margin sentence with no year for the fiscal year, and so on. Two were wrong. Number formats were not the main cause; the agent picking too short a quote was.
- **Our citation precision lead at low and medium is gone.** Most of it came from how Exa writes its answers.

## Limits

- **Set A shaped v2, so v2's Set A numbers are not a blind result.** v1 stays the headline. Set B would be v2's first fair test.
- The page check is still loose. It asks whether the value's numbers and words are somewhere on the page, not in one sentence. Exa's "3.75% to 4.00%" (low 12) now passes on a page that uses the two figures for other Fed rates. Hand checks are still needed.

## Not done: a looser rule

Keeping any value whose quote is on the page, whether or not the quote states it, would give 52 of 55 at low and 17 of 17 at medium. It would also let through one wrong date (low 9), and it would drop the protection against quotes about someone else. Giving low effort one repair turn to pick a better quote keeps the rule strict and targets the same blanks.
