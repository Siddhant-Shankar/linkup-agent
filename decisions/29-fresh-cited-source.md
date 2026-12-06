# Decision 29: A recent cited source meets the "current or latest" check

Decided 2026-12-06 (Sidhant). Amends [decision 27](27-agent-loop.md), T4 rule 1.

## The problem

- Decision 27, T4 rule 1: a "current" or "latest" task needs one search with `from_date` 12 months back before its answer is accepted.
- At low effort that check pushed every job-change task into a second search ($0.005) and a third turn. M4's re-run of the 11 job-change tasks was 11 of 11 right at a median of **$0.0122**, against a target of $0.01.
- In most of those runs the seed search had already returned the appointment press release, dated weeks earlier. The extra search confirmed what the cited page already showed.

## The rule

- **The check counts as met when a source the answer already cites is dated within the last 12 months.**
  - "Cited" means the URL of a field that is not `not_found`.
  - "Dated" means a Linkup search result gave that URL a `publishedAt` between today minus 365 days and today. Fetched pages carry no date, so a URL counts only if a search returned it with one.
  - One such source is enough, across all fields.
- Otherwise the old rule stands: one push-back asking for a search with `from_date` 12 months back.
- When the rule is met this way, the trace has a `gate` event with `t4_met_by: "cited_source_dated"`, the URL and its date, so an audit can see why no dated search ran.
- The system prompt says the same: run the dated search only when no result you would cite is published within the last 12 months. It still asks the model to check the role is in effect today, not only announced (the Chevron trap).
- High effort's confirm check (T4 rule 2) is unchanged.

## Result

Re-run of the 11 job-change tasks at low effort (`results/d29_job_changes_low.jsonl`, 2026-12-06):

| | M4 (decision 27 as written) | Decision 29 |
|---|---|---|
| Right | 11 of 11 | 11 of 11 |
| Median cost | $0.0122 | **$0.0062** |
| Total for 11 | $0.1344 | $0.0798 |
| Median time | 15.9 s | 7.2 s |

- 9 of 11 met the check through a dated cited source and ended after one search and one turn.
- Apple (p1) and Adobe (p3) cited their own newsrooms, which Linkup returned without a date, so the dated search still ran ($0.012 each). Both were right.
- Chevron (p4) still answered Eimear Bonner, not her successor named for 2027.

## Risk

- A page dated recently can still describe an older state of affairs (an article about a past CEO). The prompt's "in effect today" line and the verifier's quote check are the guards; the 12-month window is the same one the dated search uses.
- A wrong `publishedAt` from Linkup would let a stale page through. The trace records the date used, so such a case is labelled a retrieval error, not a reasoning one.
