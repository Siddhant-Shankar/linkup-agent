# Plan

The main steps, whether each is done, and notes. Sessions tick items off here as they finish them.

## 1. Understand the task
- [x] Problem statement, sample tasks and plain-language explanation saved
- [x] Benchmark design: what other search-agent benchmarks measure
- Notes: the deadline is Sunday night. Their 30 sample tasks have no enrichment, so we bring our own (Set B).

## 2. Find where we win (probes)
- [x] Their 30 tasks: Linkup quick agent 28/30 vs Exa 26/30, at about half the cost per right answer
- [x] Job changes, unanswerable questions, 20-company table
- [x] Audited Exa's "wrong" answers against its own sources
- Notes: our clearest win is honesty ("not found" instead of a confident but unsupported answer). Tables are accurate and fully cited but cost 8x Exa's, which needs fixing. Always run the question as typed as the first search.

## 3. Decisions
- [x] Decisions 1-23 committed on master
- [x] Decisions 24-26 (storage, Set B mix, judging) on design/storage-and-set-b
- [x ] Section 6 (Opus/Sonnet orchestration) in the main CLAUDE.md
- [x] Decisions 24-26 added to DECISIONS.md; 23 marked accepted
- Notes: no backdated commits. Commits go under the personal account, with Claude co-author trailers removed (attribution off in .claude/settings.json).

## 4. Storage design
- [x] Postgres + Alembic, typed columns and enums, normalized tables, jsonb only in trace_steps.payload
- [x] ER and request-flow diagrams (Mermaid, docs/diagrams/)
- [x] Alembic migrations 0001-0006, one commit each, upgrade/downgrade/upgrade tested on local Postgres 17 (decision 31; 0005 and 0006 accepted, decision 24 amended)
- Notes: JSONL fallback when there's no DATABASE_URL. Neon for hosting. No pgvector.

## 5. Test sets
- [x] Set A: their 30 tasks with dated gold answers
- [x] Set B: 30 tasks drafted, quote check run
- [x] Commit Set B and the quote fixes
- [x] Re-check the run-day values (Starling, CRED, FIS, UBS, Euronext, HBX, Herbalife, Infosys, General Dynamics, Dimon, Novakovic) and the sec.gov quotes: none changed, sources swapped to readable copies (bench/set-b-gold-review.md)
- [x] Freeze: tag set-b-frozen (30 tasks, 371 scored fields, 3 weak cells dropped)

## 6. Repo housekeeping
- [x] Rename master to main
- [x] Install gh, create a private GitHub repo, open the PR for the design branch, merge it
- [x] Delete commit-decisions.ps1

## 7. Build the agent (BUILD.md milestones)
- [x] Agent loop designed as modules and functions (decision 27, docs/diagrams/agent-loop.md)
- [x] M0: skeleton, Linkup client, config and prices, ledger, LLM gateway, `lagent ping` (trace.py and recorder.py reviewed: sound)
- [x] M1: loop, Linkup tools, budget guard, citation check, trace, CLI; low effort on tasks 1, 13, 29 (all right; $0.012, $0.012, $0.016)
- Build split (CLAUDE.md section 6, from 2026-12-06): Opus wrote verify, reader.trim, context, prompts, agent; the builder subagent (Sonnet) wrote gate, tools, cli and the ledger tests, each reviewed before commit. `.claude/builder.md` is not under `.claude/agents/`, so it isn't registered as an agent type; builders run as general-purpose on Sonnet with its instructions in the brief.
- [x] M2: citation verifier and calibration types; 10 of 10 unanswerable and false-premise tasks come back not_found, no invented value ($0.144 for 10, median 17 s; results/m2_unanswerable_low.jsonl)
- [x] Offline tests for agent.py: tests/test_agent.py, 25 tests with a scripted fake Claude client and a fake Linkup (seed search, parallel results in one message, nudge, max_tokens and refusal, gate push-backs incl. decision 29, verifier and the medium repair turn, final turn at the turn cap, budget refusal, cost invariant, failures). Written by Opus by hand (Sidhant, 2026-12-06); four deliberate breaks in agent.py each fail a test
- [x] M3: Exa's response shape (from its OpenAPI spec) plus our citations map; all 30 Set A schemas validate; `lagent run --request examples/request_datadog.json` right on all 3 fields for $0.006. Found live: strict tools allow only 16 nullable parameters per request, so only answer values are nullable now
- [x] M4: budget guard, three tiers, caching, the high-only confirm check. Forced $0.008 cap ends through submit_answer ($0.0061); task 15 right at medium ($0.022) and high ($0.10, cites the 10-K); task 14 right at medium ($0.064: Cresta, the probe's one loss); cache reads from turn 2; job changes 11 of 11 right
- [x] **M4 cost target met by decision 29** (Sidhant's call): T4 counts as met when a cited source is dated within 12 months. Job changes re-run at low: 11 of 11 right, median $0.0062 (was $0.0122), total $0.0798; 9 of 11 ended after one search (results/d29_job_changes_low.jsonl)
- Verifier hardening from reading M4's citations: a sourced value's words must appear in its quote (all words for 1-2 word values, else at least 2 or a quarter). Re-checked against every committed result: no change.
- [ ] Medium and high effort tiers
- [x] Batched table filling (target: 20 rows for $0.05 or less): 19 of 20 rows right, none wrong, $0.0441 (decision 30, results/m5_table_low_v3.json). Builder subagents wrote the row ledgers, table results and table stages from Opus briefs; Opus wrote the table spec, the batch prompt, the waves fix and the scorer
- [x] Postgres storage per decision 24: `lagent run/task/batch` also write each run to Postgres when DATABASE_URL is set (lagent/db/store.py); without it, JSONL traces only (the JSONL copy of the tables is not built)
- [x] Tag v1-frozen, on 51e6517, the commit the Set A sweep ran on (tagged after the sweep)
- Notes: build in Claude Code on the laptop (the cloud can't reach Linkup). Opus orchestrates, Sonnet subagents do bounded work.

## 8. Benchmark runs
- [x] Two Exa API keys in .env, about $19 of credit before the Set A sweep; the runner switches keys when one runs out
- [x] Benchmark runner, Exa client, scorer and blind judge (decision 32); dry run on Set A tasks 1, 2, 29 at low (+ task 1 at medium), all stages working (results/bench/dryrun-2026-12-06)
- [x] Set A, both agents: low on 30 tasks, medium on 10, high on 3; 86 of 86 runs completed, Exa $3.25, ours $0.86. At low Exa got 53 of 55 fields, ours 46, at about half the cost per correct task (results/bench/setA-v1, read NOTES.md first)
- [x] Citation check v2 (decision 33): numbers and dates compared by value, in the agent and the scorer. Same Set A runs re-scored beside v1: ours 47 of 55 at low (was 46) and 16 of 17 at medium (was 15), Exa unchanged; our citation precision lead at low and medium is gone (summary_v2.md)
- [x] One repair turn at low, for a better quote only (decision 34), tagged v2-frozen
- [x] Set A at low with v2-frozen, ours only, **post-hoc**: 48 of 55 fields for $0.307 (v1-frozen: 46 for $0.303). The repair fixed 2 values; run-to-run changes are as large (results/bench/setA-v2/NOTES.md)
- [ ] Hand-check citations before quoting citation precision or calibration (the page check is still loose)
- [x] Set B, both agents: low and medium on all 30, high on B25-B30; 132 of 132 runs completed, Exa $6.75, ours $4.37. **Exa wins on accuracy:** 335 to 306 of 371 fields at low, 350 to 312 at medium (results/bench/setB-v2, read NOTES.md first)
- [x] Measure Exa latency through the API (the connector hid it): about 13 s at low and medium on short lookups (dry run)

## 9. Scoring and analysis
- [x] Exact match, blind judge, calibration score (bench/score.py)
- [ ] About 30 hand checks (decision 26 step 3)
- [ ] Label each disagreement: retrieval, reading, reasoning or harness

## 10. Write-up
- [x] README: quickstart, results tables (A, B, weighted and unweighted), interpretation; awaiting Sidhant's read-through
- [x] The three required conclusions: where Linkup's index wins or trails, the most valuable harness change, what Linkup should build next

## 11. Web UI and deployment
- [ ] One page: query, effort, live trace with a cost meter, cited answers, Exa side by side
- [ ] Docker, Neon Postgres, Cloud Run demo with spend guards
- Notes: comes after the benchmark and README. Shrinks if time runs short; the benchmark never does.

## 12. Hand-in
- [ ] Export the Claude Code sessions into sessions/: first copy done, scanned for key patterns. Copy again after the last session closes, then run `sessions/export.py --check`
- [ ] Clean-clone 5-minute test
- [ ] Send the repo
