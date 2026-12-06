# Decision 24: Postgres everywhere, JSONL fallback, committed JSONL as the source of truth

Decided 2026-12-05 (Sidhant accepted the design and settled its open questions, below). The full design and both diagrams are in [docs/architecture.md](../docs/architecture.md).

## The call

**Postgres is the one working store.** The same schema is used in three places:

- hosted behind the web demo;
- started locally by `docker compose up`;
- used by benchmark sweeps.

**With no `DATABASE_URL`, the CLI writes JSONL files instead.** These have the same tables and the same record shapes, so the 5-minute quickstart needs no database.

**Every benchmark sweep ends up as JSONL in `results/<bench_id>/`, committed.** The README tables are generated from those files, never from a live database (CLAUDE.md section 5, decision 22).

**The agent core never touches storage.** `run(params, on_event)` emits events, and a `Recorder` writes them through a `Store` interface with two backends: `PgStore` (psycopg 3, plain SQL, numbered migrations, no ORM) and `JsonlStore`.

**There are 12 tables:**

- tasks and their gold answers: `tasks`
- one record per agent run: `runs`
- the trace: `steps`, `search_hits`
- fetched pages: `pages`, `page_fetches`
- enrichment rows: `run_rows`
- per-field citations: `citations`
- benchmark sweeps: `bench_runs`
- per-field scores with decision 23's calibration labels: `field_scores`
- blind A/B verdicts: `pair_judgments`
- labelled disagreements: `disagreements`

Metrics are views, not stored rollups.

## Why

- **Postgres, not SQLite.** Cloud Run's disk is ephemeral and per instance, which is why the deployment plan had to pin one instance and accept losing run history on restart. Postgres keeps run state outside the container. `LISTEN/NOTIFY` lets any instance stream any run's events, and the `runs` table can act as a `SKIP LOCKED` work queue for the Kubernetes write-up, with no Redis. It is one SQL dialect from laptop to hosted demo.
- **JSONL fallback, not "Postgres required".** The PDF's clone-to-first-result in 5 minutes rules out a required database. Making JSONL records identical to table records keeps export and import a plain copy.
- **Committed JSONL as the source of truth.** Reviewers can rebuild every number from the repo without our database. `git diff` shows exactly what changed between sweeps.
- **Exa runs live in the same tables as ours.** Every comparison becomes a `GROUP BY agent`. Exa's raw response is kept whole in `runs.raw_response`, so nothing is lost to our normalisation.
- **Fairness is enforced by the data, not by memory:**
  - `runs.task_sha256` exposes any task edited after the freeze.
  - `runs.request` proves both agents got identical input.
  - The verifier fetches cited pages for both agents with the same neutral fetcher and records which fetcher it used.
  - The agent's page cache is scoped to one run, so nothing leaks between tasks.
- **`search_hits` and `field_scores` are first-class tables.** "Did the gold source come back, and at what rank?" decides the retrieval label (decision 15) and the index comparison (decision 16). Keeping several judges per field (rule, LLM, human) makes agreement between judges a query.

## Why not pgvector

Nothing in this system needs similarity search. Adding it would hurt the benchmark:

1. **Linkup is the only retriever.** The PDF and decision 1 say the agent's only web tools are Linkup `/search` and `/fetch`. A vector index over pages fetched earlier would be a second retrieval source, and it would leak evidence between runs and tasks. Its results would no longer measure Linkup.
2. **Citation checks must be exact.** The verifier asks whether this quote is on this page and whether these digits are in this quote. Embedding similarity would pass a paraphrase, which is exactly the "unsupported confident claim" that decision 23 exists to catch.
3. **The remaining "fuzzy" needs are tiny.** Spotting a near-duplicate query among at most 16 per run is a normalised-string or token-overlap check in Python. Finding pages is a hash or URL lookup. Analysis queries filter by task, field and rank.
4. **It costs money and adds parts.** Embeddings mean another model call per page. That spend would either sit outside the per-run budget, breaking the "every call is budgeted and traced" rule, or eat into it. It also needs an extension the hosted database has to support.

We'd revisit pgvector for semantic search over traces during analysis, or for a cross-run cache in a product setting. Neither belongs in the benchmark.

## Settled by Sidhant on 2026-12-05

1. **Hosted Postgres: Neon free tier.** `DATABASE_URL` lives in Secret Manager for Cloud Run and in `.env` locally. Cloud SQL is not used.
2. **Fetched pages:**
   - **The repo gets excerpts only.** `results/<bench_id>/pages/` holds a window of about 1,000 characters around each cited quote and each gold value found on the page. Each excerpt keeps the page's `sha256`, URL and fetch time, so it can be matched to the full text.
   - **The full text stays out of git:** it lives in Postgres, or in the local page store (`.lagent/pages/`, gitignored).
   - Reviewers can re-check every citation from the excerpts. Re-checking a disagreement label that needs the whole page needs the database.
3. **Decision 23 (calibration) is accepted.** `field_scores.answer_type` and `score` are used as designed.
4. **The demo shows benchmark results.** `lagent import` loads the committed sweeps into the hosted database, and the UI shows them next to live runs.
5. **Exa's `grounding[].field` format** (still undocumented) is stored raw plus a normalised `field_path`. We confirm the format on the first real Exa table run.
