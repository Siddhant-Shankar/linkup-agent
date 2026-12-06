# Decision 23: Score how answers are made, not just whether they're right (a calibration metric)

Proposed 2026-12-05 after probe 2. **Accepted by Sidhant on 2026-12-05.** The judge assigns these labels as described in [decision 26](26-judging.md), and they are stored per field in `field_scores` (see [decision 24](24-storage.md)).

The probes showed Exa rarely says "not found". On unanswerable questions it takes a real fact from a nearby page and answers anyway, with high confidence (see `02-probes/README.md`, audit section). Plain right/wrong scoring hides this, and it also treats a careful estimate the same as a stretch. So the judge labels every answer field as one of three types before scoring it:

| Type | What it is | Score |
|---|---|---|
| **Sourced fact** | The value is stated on the cited page | 1 if it matches the answer key, 0 if not |
| **Labeled estimate** | Marked as an estimate or approximation, with the basis given (who estimated it, from what) | 0.5 if the key falls inside the stated range or basis, 0 if not. Also 0.5 on questions with no exact answer, when the estimate is reasonable |
| **Unsupported confident claim** | Stated as fact, but the cited page doesn't say it (wrong entity, wrong date, a leap) | 0, and counted separately |
| **Not found, with reason** | Null plus a reason | 1 on unanswerable or false-premise questions, 0 on answerable ones |

Reported as its own **calibration** metric per agent and effort level: the share of fields where the answer type fits the evidence (sourced facts that are right, estimates that are labeled, nulls only when nothing exists), plus the raw count of unsupported confident claims. Accuracy stays the headline. Calibration sits next to it, the way SimpleQA reports "not attempted" apart from "incorrect".

Estimates count only when the question allows one ("approximately", or a figure that is never published). An estimate given for an exact question ("exact revenue") is scored as an estimate, not as a fact, so it can earn at most 0.5.
