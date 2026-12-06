# Decision 26: How answers are judged: exact match first, a blind Claude judge for the rest, 30 checked by hand

Decided 2026-12-05 (Sidhant).

Every answer field is scored by the first method that applies:

1. **Exact match, when the field can be checked directly.** This covers names, dates, years, tickers, numbers and list items, and needs no model at all.
   - Values are normalised before comparing: case, accents, whitespace, number formats, and the date forms the task's `accept` allows.
   - The rule scorer reads the `accept` notes in `gold_meta` (alternatives and tolerances).
   - It is recorded as `judge = rule`.
2. **A blind Claude judge for every other field:** free-text roles, summaries, deep-research rubric points, and anything the rule scorer can't settle.
   - **The judge never knows which agent wrote which answer.** Answers are relabelled A and B in random order, and the label map is stored in `pair_judgments.label_map` so the blinding can be audited.
   - **It sees only the normalised answer values next to the gold answer.** URLs, quotes and formatting are stripped, so neither agent's citation style gives it away. Citations are scored separately by the verifier (decision 3), which is plain code and treats both agents the same.
   - It also assigns decision 23's answer type: sourced fact, labeled estimate, unsupported claim, or not found.
   - The judge model is pinned for the whole sweep: Claude Opus 5.5 by default, recorded in `bench_runs.judge_model`.
3. **About 30 answers checked by hand by Sidhant**, recorded as `judge = human`.
   - The sample is stratified across Set A and Set B, both agents and every category.
   - It is drawn with a fixed seed **before** looking at any scores.
   - Every field where the rule scorer and the LLM judge disagree is also hand-checked. These are counted separately from the 30.

**Everything is disclosed in the README:**

- which fields were scored by rule and which by the judge;
- the judge model and its prompt;
- how blinding works;
- the hand-check sample;
- agreement rates between rule, judge and human.

## Why

A Claude judge scoring a Claude-based agent against Exa could look biased. Three things handle that:

- exact matching takes the judge out of every field it isn't needed for;
- blinding takes away what the judge would need in order to favour one side;
- the hand-checked sample measures how far the judge can be trusted, and that number is published.

All three methods live side by side in `field_scores` (one row per field and judge), so agreement is a query, not a separate analysis.
