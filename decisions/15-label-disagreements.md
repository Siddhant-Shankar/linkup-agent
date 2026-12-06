# Decision 15: Label every disagreement by its cause

Decided 2026-12-06 (recommended option).

Where the two agents disagree, the PDF wants to know why: retrieval (the right page never came back), reading (it came back but the fact was missed), reasoning (the fact was read but the answer was wrong), or harness (our loop, budget or parsing got in the way). Traces therefore log each query, every URL returned, the fetched text, and the quotes used. After scoring, an LLM-assisted pass labels each disagreement and we hand-check the labels.
