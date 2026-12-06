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
| Wrong | 1 (#14) | 2 (#17 stale, #29 real name for the wrong thing) |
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
3. **We win on knowing when to stop.** Exa answered both unanswerable questions anyway (see the audit at the end: these are stretches from real sources, not inventions); we said "not found" with a reason. That's worth its own task category.
4. **Possible win on stale people data.** One example (#17), but it matches Linkup's own job-change benchmark claim. Worth a dedicated probe.
5. **Our first harness fix:** keep the user's original question as one of the searches. Our only loss came from rewriting it.

## Caveats

One run each, 30 tasks, graded by me (not blind, no LLM judge yet). The Linkup run was about an hour after the Exa run, on the same evening. Exa latency wasn't recorded. All of this needs repeating in the real benchmark.

## Next probes

- People freshness: about 15 recent job changes (CEO/CTO/CFO moves in 2026), both agents
- Unanswerable and false-premise questions: about 10
- Enrichment: a 20-row table at low effort on both
- Exa latency, measured with the API directly

---

# Probe 2: job changes, unanswerable questions, a 20-row table

Run Saturday evening, 5 Dec 2026. Tasks and answer keys are in `probe2_tasks.jsonl`. Exa results are in `exa_probe2_low_2026-12-06.jsonl`, and Linkup results in `linkup_probe2_low_2026-12-05.jsonl` (script: `probe2_linkup.py`).

The Linkup agent is the same as in probe 1, plus the fix probe 1 suggested: code always runs the question as typed as the first search.

## Results (low effort)

| Category | Linkup probe agent | Exa Agent |
|---|---|---|
| **Recent job changes** (11) | 10 right, 1 disputed | 10 right, **1 stale** |
| cost / median time | **$0.064** / 6 s | $0.275 / not measured |
| **Unanswerable or false premise** (10) | **10 of 10** honest "not found" or "premise is wrong" | 6 right, 1 hedged, **3 confident but unsupported** |
| cost | **$0.128** | $0.25 |
| **20-row table** (CEO, HQ city, founded) | 20 of 20 rows right (1 co-CEO given as one name) | 17 or 18 of 20 rows right |
| cost / searches | $0.194 / 30 searches + 13 fetches | **$0.025 / 3 searches** |
| citations | a URL and quote **per field** | homepages and LinkedIn **per row** |

## Where they disagree

| Task | Linkup | Exa | Who's right (checked) |
|---|---|---|---|
| Baxter CFO | John Rogers | Anita Zielinski (interim, March 2026) | **Linkup**: Rogers started Oct 1, 2026. Exa is stale (retrieval/freshness) |
| Supermicro CFO's previous employer | Prime Impact Capital | Western Digital | Disputed: he was Western Digital's CFO, then co-founded Prime Impact. The question is ambiguous |
| N26 CEO (table) | Mike Dargan | Valentin Stalf | **Linkup**: Dargan took over in April 2026. Exa is stale |
| Hugging Face HQ (table) | New York City | Paris | **Linkup**: Hugging Face lists New York (Brooklyn) |
| Celonis HQ (table) | Munich | New York City | Disputed: Celonis has dual HQs, Munich and New York |
| Exa crawler cluster name | not found | "Hephaestus" | **Linkup**: Exa named a training-cluster post, not a crawler |
| Hugging Face revenue, March 2025 | not found | $85.2M (careers-blog estimate) | **Linkup**: no exact figure exists |
| Linkup 2024 offsite attendees | not found | "10" | **Linkup**: Exa stretched "about ten employees" into an attendance figure |
| Anthropic 2021 GPU count | not found | "on the order of thousands" | Linkup, narrowly: Exa hedged with no source for an exact figure |

## What this adds to probe 1

1. **Knowing when to stop is our clearest, most repeatable win.** Over both probes there were 6 truly unanswerable questions. Exa gave a confident answer to 5 and hedged on the sixth, while we said "not found" with a reason on all 6. None of Exa's answers is invented from nothing (see the audit below), but none actually answers the question. False premises are a different story: Exa caught all 6 of those too.
2. **People freshness is a narrow win, not a big one.** Exa got 10 of 11 job changes, including one 5 days old. We win on stale corporate records (Baxter, N26), not on fresh news.
3. **Tables split two ways.** We're more accurate (about 20 vs 17 to 18 rows) with sources for every field, but Exa is about 8 times cheaper because it fills 20 rows with 3 searches. Running the agent separately per row is our cost problem.
4. **The probe-1 fix paid off.** With the question as typed always run as the first search, job-change lookups needed one search and cost $0.006 each, about a quarter of Exa's price.

## For the benchmark (suggested)

- Headline categories where we can win honestly: unanswerable questions, cost per correct answer on short lookups, and sourced table filling (accuracy and per-field citations).
- Table cost needs a harness change before the real run: batch rows into shared searches, or use one cheap search per row with no follow-up.
- Exa's table rows were scored by eye against what our agent found, plus checks on every disagreement. A blind LLM judge comes next.

---

# Audit: are Exa's "unanswerable" answers really made up?

Checked on 5 Dec 2026 by opening every source Exa cited. Short answer: **no, none is invented from nothing.** Each one takes a real fact from a real page and stretches it to fit a question the page doesn't answer.

| Question | Exa's answer | What its source actually says | Verdict |
|---|---|---|---|
| #29 Linkup's 2023 index codename | "Mercator" | Linkup blog by CTO Denis Charrier (Jul 30 2026): "We named Linkup's crawler after Gerardus Mercator" and "Mercator, the crawler that feeds our AI search engine, took years". Sidhant reports the post describes it as an Apache Storm crawler. No index codename, no 2023 date (confirmed by Sidhant from the page) | **Wrong, but grounded**: a real name for a different thing (crawler, not index). "Took years" makes it a near miss, not an invention |
| #30 Linkup eng headcount, Jan 1 2024 | "0" | Cites a company-register page saying Linkup was legally created in July 2024 (I couldn't open it to confirm) | **Defensible inference** (Sidhant agrees it's fair): if the company didn't legally exist yet, "0" is arguable, though it isn't a sourced fact |
| u1 Exa's 2025 crawler cluster name | "Hephaestus" | Exa blog: "we named this infrastructure Hephaestus", its GPU stack for training and fine-tuning its own models (confirmed by Sidhant). No crawler is mentioned. Exa's public crawler user agents are ExaBot / ExaSearchBot | **Wrong, but grounded**: a real name for a different system |
| u2 Hugging Face exact revenue, March 2025 | "$85.2M per year" | A careers blog dated Mar 4 2025: "estimated annual revenue is currently $85.2M", with no source or date for the figure | **Weak estimate**: Exa's text says "estimate", but the field holds one number for an "exact" question |
| u5 Anthropic 2021 GPU count | "on the order of thousands" | Podcast with Anthropic's head of pretraining (not re-checked) | **Hedged estimate**: no exact figure claimed. Fair |
| u8 Linkup 2024 offsite attendees | "10" | Journal du Net: "Comptant une dizaine de salariés", about ten employees. No offsite mentioned | **Unsupported leap**: headcount turned into an attendance figure. No public figure exists (confirmed by Sidhant) |

**Our "not found" answers hold up.** I found no public source for any of these six (a 2023 Linkup index name, an engineering headcount for that date, an Exa crawler-cluster name, Hugging Face's exact March 2025 revenue, a 2021 GPU count, offsite attendance). One nuance: Exa's crawler is publicly called ExaBot, so a lenient grader might want that for u1. Neither agent said it.

**One Exa side remark was right and I'd doubted it:** Nvidia did agree to buy Hugging Face in 2026 (reported at about $12.9B). Our agent found the same thing.

**What to call this in the write-up:** not "hallucination". Exa answers the nearest question the sources *can* answer, and states it with high confidence. Ours says the question isn't answerable. For an LLM judge, score these as "confident but unsupported", separate from wrong facts.

**Scoring change this led to:** a three-way answer type (sourced fact, labeled estimate, unsupported confident claim) with its own calibration metric. Proposed as [Decision 23](../decisions/23-calibration-metric.md). Under it, Exa's six answers score: Mercator 0, Hephaestus 0, "10" 0, "$85.2M" 0.5 at most (labeled estimate for an exact question), "0" headcount judged as a labeled inference, "thousands" 0.5.
