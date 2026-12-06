# Decision 9: Probe their 30 tasks before building, and accept what it shows

Decided 2026-12-06.

Before writing the agent we wrote dated gold answers for their 30 sample tasks (`02-probes/gold_setA.jsonl`) and ran Exa Agent at low effort on all of them (`02-probes/exa_agent_low_setA_2026-12-06.jsonl`, $0.75 total). Exa got roughly 26 of 30 right, using primary sources and always exactly three searches. Its misses were a stale person (Meta's chief scientist), an invented answer and a "0" on the two unanswerable tasks, and a disputed headcount.

So their sample set is close to unwinnable on raw accuracy. Our openings there are honest nulls on unanswerable tasks, catching role changes Exa's index has missed, and cost and latency. The bigger story has to come from our own tasks (decision 11). `02-probes/probe_linkup.py` is a throwaway script that runs the same tasks on Linkup alone and with a minimal Haiku loop, to see the gap early.
