# 02-probes: first look at where Linkup wins and loses

Exploration run on Saturday evening, 5 Dec 2026 (US Central). These are probes, not the benchmark: one run each, graded by hand against our own answer key, on their 30 sample tasks only.

## What we ran

| File | What it is |
|---|---|
| `gold_setA.jsonl` | Our answer key for their 30 tasks, dated 2026-12-06, with sources and the trap in each task |
| `exa_agent_low_setA_2026-12-06.jsonl` | Exa Agent at `low` effort, all 30 tasks, with nullable output schemas, via the Exa connector |
| `probe_linkup.py` | Throwaway probe script (not the real agent) |
| `linkup_index_low_setA_2026-12-05.jsonl` | One raw Linkup `/search` (standard, searchResults) per task, top 10 results |
| `linkup_agent_low_setA_2026-12-05.jsonl` | Minimal agent: Claude Haiku 5.5 at low effort, Linkup only, max 3 searches + 2 fetches, full trace |

The probe agent has a generic prompt (search, prefer primary sources, never guess, null with a reason). It was not tuned on these tasks, but I did write it after reading them.

## Results (their 30 tasks, low effort)

| | Linkup probe agent | Exa Agent |
|---|---|---|
| Right | **28** | 26 |
| Wrong | 1 (#14) | 2 (#17 stale, #29 invented) |
| Disputed | 1 (#6, matches Revelio) | 2 (#6 ~1,200 staff, #30 "0") |
| Honest "not found" on unanswerable (#29, #30) | **2 of 2** | 0 of 2 |
| Cost, 30 tasks | **$0.37** ($0.012/task) | $0.75 ($0.025/task) |
| Cost per right answer | **$0.013** | $0.029 |
| Searches per task | 2 to 3 | 3 (always) |
| Latency | median 11.4 s, p90 13.3 s | not measured (connector hides timing) |

## The disagreements and their causes

| Task | Linkup | Exa | Cause |
|---|---|---|---|
| #14 Salesforce latest acquisition | Braze, $5.66B (Oct 20) | **Cresta, $2.7B (Nov 2)** | Linkup **harness**: the raw index had Cresta at rank 5 for the original question, but the agent rewrote it into two broader queries and lost it. The agent also equated "large" with "largest". |
| #17 Meta chief scientist | **Shengjia Zhao** | Zhao + "LeCun still FAIR chief" | Exa **retrieval/freshness**: it cited an old ai.meta.com profile; LeCun left in late 2025 |
| #29 Linkup 2023 index codename | **null, with reason** | "Mercator" | Exa **reasoning**: it turned Linkup's crawler name into an answer, though its own sources said 2024 |
| #30 Linkup eng headcount Jan 2024 | **null, with reason** | "0" (company not yet founded) | Exa **reasoning**: arguable, but not a sourced fact |
| #6 Hugging Face headcount | ~393 (Revelio) and says sources vary | ~1,200 | Sources disagree; no clear winner |

## Raw index (Linkup /search, the question as typed)

By a rough keyword check, the answer showed up in Linkup's top 10 for every answerable question, and at rank 1 for 22 of 30. #29 has no answer. #2 and #9 had the right fact lower down (rank 7), and #14 had Cresta at rank 5. Each search took 1.5 to 3 s.

## What this means

1. **On their 30 tasks, accuracy is roughly tied.** Both get about 27 of 30. We can't claim a clear quality win here.
2. **We clearly win on cost.** About half the price per task and per right answer, at matched low effort.
3. **We win on honesty.** Exa invented answers to both unanswerable questions; we said "not found" with a reason. That's worth its own task category.
4. **Possible win on stale people data.** One example (#17), but it matches Linkup's own job-change benchmark claim. Worth a dedicated probe.
5. **Our first harness fix:** keep the user's original question as one of the searches. Our only loss came from rewriting it.

## Caveats

One run each, 30 tasks, graded by me (not blind, no LLM judge yet). The Linkup run was about an hour after the Exa run, on the same evening. Exa latency wasn't recorded. All of this needs repeating in the real benchmark.

## Next probes

- People freshness: about 15 recent job changes (CEO/CTO/CFO moves in 2026), both agents
- Unanswerable and false-premise questions: about 10
- Enrichment: a 20-row table at low effort on both
- Exa latency, measured with the API directly
