# Decision 32: The benchmark runner, scorer and judge as built

Built 2026-12-06 at Sidhant's request. Implements decisions 4, 11, 15 (partly), 18, 20, 22, 23 and 26. Code: `bench/` (`model.py`, `run.py`, `exa.py`, `score.py`, `judge.py`).

## Running

- `uv run python -m bench.run --sweep NAME --sets A,B --agents linkup,exa --efforts low,medium,high [--ids ...]`
  - It sends the identical request (query, `outputSchema`, `input.data`) to both agents at the same effort.
  - It appends one record per run to `results/bench/<sweep>/runs.jsonl` as each run finishes. Our trace goes to `traces/<run_id>.jsonl`; Exa's final `AgentRun` is kept whole in the record's `raw`.
  - **Resumable:** a run already recorded as `completed` is skipped. Failed, timed-out and errored runs run again, and the scorer reads the last record for each key.
  - **Spend guard:** before anything runs, it prints the worst case for the runs still to do. That is Exa's flat price per run ($0.025 / $0.10 / $0.50), plus our cap per run (the table cap for tables). If that is above `--max-usd` (default $2), it stops without running anything.
  - **Exa client:** `POST https://api.exa.ai/agent/runs`, poll `GET /agent/runs/{id}` every 4 s, cancel on timeout (180 s / 600 s / 1,800 s by effort). Shapes are from Exa's docs, read 2026-12-06. Wall time for both agents is measured by the runner the same way: from submit to final result.
- `uv run python -m bench.score --sweep NAME` writes `scores.jsonl` (one row per task, agent, effort and field), `judgments.jsonl`, `summary.json` and `summary.md`. The README tables are generated from these.

## Scoring (decision 26, as built)

1. **Rule scorer first.** It normalises case, accents, punctuation and company-form words, and parses numbers and dates. The `accept` alternatives in Set B's gold notes count as matches.
   - It decides **right** on an exact normalised match, and also when both the key and the answer are null.
   - It decides **wrong** only for a blank, or when a year, integer or date differs and the notes allow no tolerance.
   - Everything else goes to the judge.
2. **Blind judge:** Claude Opus 5.5 at effort low, pinned for the sweep. The prompt was written by Opus and sits in `bench/judge.py`, for the README.
   - There is one call per task and effort, covering both agents' answers as A and B. Their order comes from a fixed seed, and the label map is stored with every judgment.
   - The judge sees the question, the key, the gold notes and the bare values: no URLs, quotes or agent names.
   - It returns a score (1, 0.5 or 0) and an answer type for scalar fields, matched and extra counts for lists, and the rubric points a report states.
   - Items it leaves out are counted as judge errors, never guessed.
3. **Hand checks** (decision 26, step 3) are not built. The 30-answer sample is drawn later, with a fixed seed, before scores are read.

## Citation precision: the same check for both agents

- For every non-null field, the scorer fetches each cited URL through Linkup ($0.001 a page, cached outside git) and asks whether that page states the value: its numbers, and its words by the verifier's rule.
- Our cited URL comes from our citations map; Exa's from its grounding entry for that field, falling back to the row's entry for a table cell.
- The result is `supported`, `unsupported`, `no_citation` or `unreachable`. An excerpt of up to 300 characters around the match is stored, not the page.
- **Why not our own verifier status?** It checks our quotes, and Exa gives no quotes. Checking both agents' pages with one method is what makes the comparison fair. Our verifier status is still in our run records.

## Answer types and calibration (decision 23)

- **Deviation from decision 26:** answer types are assigned in plain code, with the judge's help, not by the judge alone. The judge never sees citations, so on its own it cannot tell a sourced fact from an unsupported claim.
  - null → `not_found`;
  - marked as an estimate (our `field_type`, or the judge's type) → `labeled_estimate`;
  - otherwise, cited page supports it → `sourced_fact`;
  - otherwise → `unsupported`.
- **Calibration** is the share of fields where the type fits the evidence: a sourced fact that is right, a labelled estimate scoring at least 0.5, or not found when the key is not found. It is reported with the count of unsupported claims that were not right.

## Metrics

Per set, agent and effort, and per category:

- field accuracy, with right, partial, wrong and blank counts kept apart;
- task accuracy, and cell accuracy for tables;
- total cost, cost per correct task and cost per correct field;
- citation precision and coverage, and calibration;
- latency (median and p90) and failure rate;
- the unweighted total (mean of category accuracies, decision 20) beside the weighted one;
- what scoring itself cost (judge and page fetches).

## Dry run, 2026-12-06 (`results/bench/dryrun-2026-12-06/`)

Set A tasks 1, 2 and 29 at low effort for both agents, plus task 1 at medium. Set B was left out because it is not frozen, and running it now would break the rule that tasks are frozen before either agent runs them. High effort was left out to keep Exa's $0.50 runs inside the session's $2.

| | Exa low | Ours low | Exa medium (task 1) | Ours medium (task 1) |
|---|---|---|---|---|
| Fields right | 5 of 5 | 4 of 5 (task 2's date left blank) | 2 of 2 | 2 of 2 |
| Cost | $0.075 ($0.025 each, flat) | $0.046 | $0.10 | $0.041 |
| Median time | 12.8 s | 18.8 s | 12.6 s | 14.3 s |
| Citation precision | 1.0 | 1.0 | 1.0 | 1.0 |

- Every stage worked end to end: runs, records, resume, rule scorer, one judge call (task 2's amounts, labels A = ours, B = Exa, both scored right), the citation check on both agents' pages, and the summary.
- **First Exa latency measured through the API:** about 13 s at low and medium on these short lookups. Ours was slower at low.
- **Exa names grounding fields `structured.ceo`**, not `ceo`. The scorer already strips that prefix.
- Scoring cost: judge $0.007, page fetches $0.011.
- Total dry-run spend: ours $0.087, Exa $0.175, scoring $0.018.

## Not built yet

- The disagreement labels (retrieval, reading, reasoning or harness; decision 15).
- The hand-check sample (decision 26, step 3).
- Writing Exa runs and scores to Postgres. The JSONL files are the record (decision 22), and benchmark tables come under decision 24's rules when they are built.
