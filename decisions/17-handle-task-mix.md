# Decision 17: Handling their task mix

Decided 2026-12-06 (recommended option).

Their sample is short factual lookups across company, fresh, people, finance, longtail and unanswerable. So the agent searches in the task's own language (several longtail tasks are French or German and need sources like INSEE or the French company register). The judge scores a correct "not found" as a win on unanswerable tasks. Fresh tasks record the run date, and their gold answers are dated, so the judge isn't comparing against a moving target.
