# What the PDF asks vs what we can build

For Sidhant to compare with their own reading. Status key: **Yes** = in the plan and doable this weekend. **Add** = the PDF asks for it but the plan doesn't cover it yet; doable. **Risk** = doable but at risk on time. **Ask** = needs Sidhant or the hiring manager.

## Part 1: the agent

| PDF asks | Status | How we'd do it |
|---|---|---|
| Only web tools are Linkup `/search` and `/fetch` | Yes | `linkup_search`, `linkup_fetch` as Claude tools, executed by our Python |
| Any LLM | Yes | Claude: Haiku 5.5 (low), Sonnet 5.5 (medium), Opus 5.5 (high) |
| `query` | Yes | |
| `effort` changes depth **and** cost | Yes | Different model, caps on searches, fetches, rounds, time and $ per level |
| `outputSchema` returns **valid JSON** with a source URL for every field | **Add** | Plan wrapped fields as `{value, url, quote}`, which breaks the caller's schema. Return schema-valid `output` plus a separate `citations` map |
| `input.data` rows to enrich | Yes | Per-row budget, one cheap search per row, verified fields |
| Trace: tool calls, tokens, $ cost, time | Yes | Trace recorder on every call, saved as JSONL |

## Part 2: the benchmark

| PDF asks | Status | How we'd do it |
|---|---|---|
| Same tasks, both agents, matched effort | Yes | Identical inputs; caps set to Exa's per-level price |
| Create our own tasks (30 samples given) | Yes | Samples now in `00-problem-statement/sample_30_tasks.csv`. Run them unchanged as Set A; our own tasks as Set B (see CLAUDE.md) |
| Measure what matters: quality, latency, more | Yes | Quality (LLM judge), field accuracy, citation precision, cost per correct, latency p50/p90. Could add freshness and failure rate cheaply |
| LLM-scored quality | Yes | Blind A/B judge, 30 hand-checked |
| Disagreements, each labelled retrieval / reading / reasoning / harness from traces | **Add** | Not in the plan. Traces must keep queries, URLs and quotes; then a labelling pass |
| Where Linkup's index beats or trails Exa's | **Add** | Per-category results split by "found the right source or not" |
| The one harness change worth the most | **Add** | Pick from the disagreement labels; ideally test it on the tuning set |
| What Linkup should build next | **Add** | Write-up section, backed by the cause counts |
| Try to win, don't rig obviously, show tricks | Yes | Enrichment-heavy mix, disclosed; unweighted total shown too; high effort conceded honestly |
| Enough Exa runs | Yes, better than planned | Plan budgeted ~$9. PDF says $20 per account, multiple accounts OK, they'll help. We can run every task at every effort |

## Deliverables

| PDF asks | Status | Notes |
|---|---|---|
| Repo shared with them: harness, eval runner, raw results with traces | Yes | |
| README: clone to first result in 5 minutes | Yes | `uv run` path; test it on a clean clone |
| Results table and interpretation in README | Yes | Table generated from the JSONL, not typed |
| Full **unedited** coding-agent sessions, dead ends included | **Add** | Not in the plan. Export every Claude Code session, including this project's threads |
| Within 72 hours | Yes | Extended to Sunday night |

## Things we planned that the PDF does not ask for

| Planned extra | Recommendation |
|---|---|
| Hosted demo on Cloud Run, HTTP API with SSE | Optional. Only after the benchmark and write-up are done |
| Docker + GHCR image | Nice for the 5-minute README; cheap if `uv` works first |
| Kubernetes section | README paragraph at most |
| Results dashboard / live UI | Optional; a static table in the README covers the ask |

## What we will probably lose on, and say so

- Deep research at high effort (Exa runs far more searches per $0.50).
- Long "find 50 companies like X" lists, where Exa's similarity search is strong.
