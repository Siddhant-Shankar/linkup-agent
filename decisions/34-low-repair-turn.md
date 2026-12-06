# Decision 34: One repair turn at low, for a better quote only

Decided 2026-12-06 (Sidhant), after the Set A sweep. Amends decision 27 (T3), where only medium and high had a repair turn.

## Why

On Set A at low, the verifier removed 8 values. 6 were right, and 5 of those are still removed under check v2 (decision 33) because the agent quoted a sentence that doesn't contain the value.

## The rule

When a value fails the citation check at low, the agent gets one turn to give a better quote.

- **Only the URL and the quote can change.** The value and its type stay as submitted, so the turn can't swap in an easier answer or relabel a fact as an estimate, which is checked less strictly.
- **The quote must come from text the run already has:** a fetched page or a search result. The request said "a page it already fetched". Search results count because 5 of the 6 right answers came from runs that fetched nothing, and the verifier already accepts them (decision 28). Search and fetch are off.
- **The same check runs again (v2).** A field that still fails is null. Fields that passed the first time are not touched.
- **It stays inside the low budget:** the 4-turn limit, no start after 85% of the 30 s clock, and no start unless its worst case fits under the $0.025 cap.
- **Table rows at low get it too,** inside their 2-turn limit and the table's cap. A row's repair must also leave the reserve for the other rows.
- Medium and high are unchanged.

Code: `_repair_quotes` in `src/lagent/agent.py`. This is the version tagged `v2-frozen`.

## Result on Set A at low (post-hoc)

48 of 55 fields right for $0.307, against 46 of 55 for $0.303 with `v1-frozen`. 6 repair turns fixed 2 values, both right, for $0.0037. Other answers also moved between runs, by as much as the gain. Details: `results/bench/setA-v2/NOTES.md`.

## Limits

- It was built after seeing Set A, so any Set A result with it is post-hoc. Set B is its first fair test.
- A wrong value can also pass, if a page states it. The check asks whether the source says it, not whether it is true.
- The gate's freshness check (decision 29) is not run again on the new URL.
