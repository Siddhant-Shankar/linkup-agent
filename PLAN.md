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
- [ ] Alembic migrations, written when the build needs the database
- Notes: JSONL fallback when there's no DATABASE_URL. Neon for hosting. No pgvector.

## 5. Test sets
- [x] Set A: their 30 tasks with dated gold answers
- [x] Set B: 30 tasks drafted, quote check run
- [x] Commit Set B and the quote fixes
- [ ] Re-check the run-day values (Starling, CRED, FIS, UBS, Euronext, HBX, Herbalife, Infosys, General Dynamics, Dimon, Novakovic) and the sec.gov quotes by eye
- [ ] Freeze: tag set-b-frozen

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
- [ ] Offline tests for agent.py (scripted fake Claude and Linkup). **Blocked:** the builder subagent was stopped by Anthropic's safeguards (`reasoning_extraction`, request `req_011Chk6NhRFUKttqnAsuiw4C`), the third such stop. Not written by hand, per the safeguard notice; it left no files. The loop is covered by the live M1/M2 runs for now. Needs Sidhant's call on how to brief it again.
- [x] M3: Exa's response shape (from its OpenAPI spec) plus our citations map; all 30 Set A schemas validate; `lagent run --request examples/request_datadog.json` right on all 3 fields for $0.006. Found live: strict tools allow only 16 nullable parameters per request, so only answer values are nullable now
- [x] M4: budget guard, three tiers, caching, the high-only confirm check. Forced $0.008 cap ends through submit_answer ($0.0061); task 15 right at medium ($0.022) and high ($0.10, cites the 10-K); task 14 right at medium ($0.064: Cresta, the probe's one loss); cache reads from turn 2; job changes 11 of 11 right
- [ ] **M4 cost target missed, needs Sidhant's call:** job changes cost a median $0.0122 at low against the $0.01 target. Every task says "current", so the T4 gate (decision 27) forces a dated second search ($0.005) and a third turn; probe 2's one-search runs cost $0.006. Option: count T4 as met when a cited source in hand is dated within the last 12 months (would bring these to about $0.007). Not changed, since it alters decision 27.
- Verifier hardening from reading M4's citations: a sourced value's words must appear in its quote (all words for 1-2 word values, else at least 2 or a quarter). Re-checked against every committed result: no change.
- [ ] Medium and high effort tiers
- [ ] Batched table filling (target: 20 rows for $0.05 or less)
- [ ] Postgres storage per decision 24
- [ ] Tag v1-frozen
- Notes: build in Claude Code on the laptop (the cloud can't reach Linkup). Opus orchestrates, Sonnet subagents do bounded work.

## 8. Benchmark runs
- [ ] Exa API key in .env, plus about $37 of credit (second account or ask the hiring manager)
- [ ] Set A and Set B, both agents, low/medium/high
- [ ] Measure Exa latency through the API (the connector hid it)

## 9. Scoring and analysis
- [ ] Exact match, blind judge, calibration score, about 30 hand checks
- [ ] Label each disagreement: retrieval, reading, reasoning or harness

## 10. Write-up
- [ ] README: quickstart, results tables (A, B, weighted and unweighted), interpretation
- [ ] The three required conclusions: where Linkup's index wins or trails, the most valuable harness change, what Linkup should build next

## 11. Web UI and deployment
- [ ] One page: query, effort, live trace with a cost meter, cited answers, Exa side by side
- [ ] Docker, Neon Postgres, Cloud Run demo with spend guards
- Notes: comes after the benchmark and README. Shrinks if time runs short; the benchmark never does.

## 12. Hand-in
- [ ] Export the Claude Code sessions (raw JSONL plus /export) into sessions/, scanned for keys
- [ ] Clean-clone 5-minute test
- [ ] Send the repo
