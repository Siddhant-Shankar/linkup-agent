# Decision 15: Label every disagreement by its cause

Decided 2026-12-06 (recommended option).

Where the two agents disagree, the PDF wants to know why: retrieval (the right page never came back), reading (it came back but the fact was missed), reasoning (the fact was read but the answer was wrong), or harness (our loop, budget or parsing got in the way). Traces therefore log each query, every URL returned, the fetched text, and the quotes used. After scoring, an LLM-assisted pass labels each disagreement and we hand-check the labels.

## Log

### 2026-12-06: Set A task 2, the answer key was too narrow (not an agent error)

- **Question:** "What was the size and date of Mistral AI's most recent funding round?"
- **Key:** the EUR 3B Series D of 2026-09-08.
- **What happened:** at high effort, both agents answered Deutsche Telekom's EUR 100M (about $110M) add-on to that round, dated 2026-11-19. Both were marked wrong on both fields. At low and medium, both gave the September round.
- **Cause:** the agents agreed with each other and disagreed with the key, so none of the four labels fits. It is logged as **key**.
- **Ruling (Sidhant, after seeing the results):** either round counts. The alternatives are in the `accept` field of task 2 in `02-probes/gold_setA.jsonl`.
- **Effect:** at high, both agents go from 3 to 5 of 5 fields. Low and medium are unchanged. Only task 2 was judged again; every other judgment was reused.
- **Limit:** amount and date are accepted separately, so a mix of the two rounds would pass. No answer in the sweep mixes them.
