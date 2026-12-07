# Scaling and deploying the Linkup Agent in production

Status: **design notes, 2026-12-06. Not built.** What the take-home ships is in section 12. The rest is how we would grow the same code into a multi-tenant service. Nothing here has been tested.

Related: [architecture.md](architecture.md) (storage), [diagrams/around-the-agent.md](diagrams/around-the-agent.md), [diagrams/agent-loop.md](diagrams/agent-loop.md), [decision 19](../decisions/19-deployment-plan.md) (deployment), [decision 24](../decisions/24-storage.md) (Postgres rules), [decision 27](../decisions/27-agent-loop.md) (loop, table cap).

## Context

This is part of a take-home for Linkup, a web search API. The task: build a research agent whose only web tools are Linkup's `/search` and `/fetch`, with three effort levels (low, medium, high) that trade cost for depth. Every returned JSON field cites a source URL and quote, and the agent is benchmarked against Exa's Agent on the same tasks. It is plain Python with its own tool-use loop on the Claude API (Haiku, Sonnet or Opus by effort) and a hard dollar cap per run equal to Exa's price for that level. The take-home only asks for a repo a reviewer can run in five minutes. This page sketches the same code as a multi-tenant service.

## 0. The one idea

A research run is **slow (10 s to 5 min), bursty and paid per call to two upstreams** (Linkup and Anthropic). Our CPU is almost idle while a run waits on I/O, so scaling is not about compute. It is about three things:

1. never holding an HTTP request open for a run (queue it),
2. sharing the upstream rate limits and dollars fairly between tenants (admission control),
3. not paying twice for the same page or prompt (caches).

The agent core does not change. `run(params, on_event)` takes its budget, clients and recorder from a `RunContext` (decision 27, T5), so a worker builds it the same way the CLI does.

## 1. The picture

```mermaid
flowchart TB
    C["Clients<br/>API callers, web UI"]
    API["API tier: stateless, N replicas<br/>auth, validate, tenant quota<br/>POST /agent/runs: insert queued run, return 202<br/>GET .../events: SSE via LISTEN + replay"]
    PG[("Postgres behind PgBouncer<br/>runs table is the queue<br/>trace_steps partitioned by month<br/>read replica for dashboards")]
    W["Worker tier: autoscaled on queue depth<br/>claim with FOR UPDATE SKIP LOCKED<br/>agent.run(params, on_event)<br/>big tables split into 25-row child jobs"]
    LIM[("Redis: shared semaphore<br/>token buckets per upstream,<br/>model and tenant; fetch locks")]
    BLOB[("Object store<br/>page text by content hash<br/>old trace partitions")]
    UP[("Upstreams, paid and rate-limited<br/>Linkup /search /fetch<br/>Anthropic Messages")]
    OBS["OpenTelemetry<br/>traces, metrics, cost per tenant"]

    C --> API
    API -->|"insert run, NOTIFY/LISTEN"| PG
    PG -->|"claim queued run"| W
    W -->|"trace_steps, field_answers"| PG
    W -->|"admit(): token + dollars"| LIM
    W -->|"allowed calls"| UP
    W <-->|"page cache"| BLOB
    W -.-> OBS
    API -.-> OBS
```

## 2. Stateless API plus a job queue

- **The API never runs an agent.** `POST /agent/runs` checks the key and the tenant's quota, validates the request, inserts a `runs` row with `status = queued`, and returns `202` with the id. This is Exa's Agent API shape (decision 7).
- **The queue is the `runs` table.** Workers claim work with `SELECT ... WHERE status = 'queued' ORDER BY priority, created_at FOR UPDATE SKIP LOCKED LIMIT 1`, then set `running`, `worker_id` and a `lease_until`. No Redis queue and no Celery. (architecture.md section 6 proposes this.)
- **Live events cross instances through Postgres.** Each `trace_steps` insert also sends `NOTIFY run_<id>`; any replica can `LISTEN` and stream it. A reconnecting client sends `Last-Event-ID` = the last `seq` it saw, and the API replays missing steps from `trace_steps` first.
- **Workers scale on queue depth,** not CPU: target "queued runs older than 5 s = 0". A worker mostly waits on HTTP, so one asyncio process runs many runs (start at 20 per worker and measure).
- **When to move off Postgres-as-queue:** past a few hundred claims a second (a rough guess, not measured), or when we need delayed retries and priorities across regions. Then a broker (SQS, Pub/Sub or Redis Streams) carries run ids and Postgres stays the record.

## 3. Per-tenant budgets and rate limits against Linkup and Anthropic

**What Redis is for here: coordination, not caching.** Workers share the same Linkup and Anthropic keys, so they need one counter they can check and decrement atomically, in one network round trip, before each paid call. That is a distributed semaphore and token bucket: one Lua script per `admit()`. Page text and the fact cache (section 4) live in Postgres and the object store, not Redis. Redis holds three small things:

| Key | Type | Purpose |
|---|---|---|
| `rl:{upstream}:{model}` | token bucket | the provider's per-key rate limit, shared by every worker |
| `rl:tenant:{id}` | token bucket + concurrency count | one tenant's fair share of the above |
| `lock:fetch:{url_hash}` | lock with a 30 s TTL | only one worker fetches and cleans a given URL at a time; the others wait for its result (section 4) |

If Redis is down, workers fall back to a fixed per-worker limit and log it. This slows us down but does not break the dollar caps, which live in the run ledger and Postgres.

**Dollars** (already in the design). Every run has a ledger with a hard $ cap; `admit()` deducts *before* the call (decision 27, T5). Linkup calls deduct their exact price. Claude calls deduct an estimate, which can be too low, so the cap can be crossed slightly: one benchmark table cost $0.2014 against $0.20. That needs fixing before the layers below can rely on it. At scale we add two layers:

| Layer | Limit | Enforced where |
|---|---|---|
| run | effort cap ($0.025 / $0.10 / $0.50; tables 2x) | in-process ledger (exists) |
| tenant | daily and monthly $ budget, max concurrent runs | API at admission + ledger charges a tenant counter |
| platform | global daily $ kill switch | one query over `runs.total_cost_usd` (not built) |

**Upstream rate limits** (new). Both Linkup and Anthropic limit each API key. Anthropic limits requests, input tokens and output tokens per minute per model tier, and answers `429` with `retry-after`. Workers backing off alone cause thundering herds. So:

- **One token bucket per upstream key**, plus per-model buckets for Anthropic (Haiku, Sonnet and Opus have separate limits). `admit()` takes a token as well as dollars. No token means the call waits, up to the run's remaining clock.
- **Fair share per tenant:** a second bucket per tenant, sized as a share of the global one, so one tenant's 500-row table cannot starve everyone's single-question runs. Low and medium runs get priority over table and high-effort jobs.
- **Bucket sizes are config:** the provider's published limits for our account tier, tuned from the observed `429` rate. We have not load-tested either provider's limits.
- **Prompt caching lowers token pressure:** the system prompt and tool definitions are cached, and per Anthropic's docs, cached input reads cost a tenth of normal input and on most current models don't count toward the input-token rate limit (check this per model). The trace records cache reads per call.

## 4. Caching, the way crawlers do it

Crawlers solved "don't fetch the same page twice, but don't serve it stale". We copy four of their habits, then add a cache of verified facts.

**Layer 1: raw pages (crawler habits).**

- **Normalise the URL:** lowercase the host, drop tracking parameters (`utm_*`, `gclid`) and fragments, follow the canonical link. Otherwise one page is cached under ten keys.
- **Dedupe by content hash.** Page text is stored once in the object store under its SHA-256. `pages` keeps one row per (`url`, `content_hash`) (decision 24), so URLs serving the same text share one copy.
- **Detect near-duplicates** with a SimHash of the cleaned text (the technique Google described for its crawler in 2007). Mirrors, syndicated press releases and pages differing only in a date or ad slot collapse to one entry, and the verifier can point a quote on a near-duplicate at the primary source.
- **Recrawl by observed change rate, not a fixed TTL.** Each URL keeps its fetch times and hashes. A page unchanged in five fetches (a company register entry) gets a long refresh interval; one that changes every fetch (a newsroom, a stock page) gets a short one. The field's own freshness rule still overrides: a "current" or "latest" field (decision 27, T4) needs a copy fetched in the last 24 h.
- **Revalidate cheaply when possible.** Crawlers send `If-None-Match` / `If-Modified-Since` and get a `304 Not Modified` almost free. Linkup `/fetch`, our only fetch tool, doesn't expose these headers, so revalidating means a full refetch ($0.001). Linkup could add this; it is a candidate for the README's "what Linkup should build next".
- **Single-flight fetches.** When ten table rows ask for the same URL at once, the first worker takes `lock:fetch:{url_hash}` in Redis and fetches; the others wait for its result instead of paying ten times (the semaphore role from section 3).

**Layer 2: cleaned text.** Raw HTML-to-text is full of navigation, cookie banners and footers. Code strips boilerplate (a readability-style extractor) and keeps the cleaned text next to the raw text, both keyed by content hash. No model runs here. The verifier checks quotes against the **raw** text, so cleaning can never create a quote that wasn't on the page.

**Layer 3: verified facts (semantic cache).** The expensive part of a run is the model turns that find and extract a fact, not the fetch. So we cache what the agent proved:

- **Entry:** entity (normalised name plus a canonical id where one exists: domain, SIREN, ticker), field description, value, `page_id`, `quote`, `observed_at`. Written only for fields whose `citation_status` is `verified`.
- **Lookup:** exact match on (entity id, field) first; otherwise nearest neighbour on an embedding of "entity + field description" (pgvector in production; not in the take-home) above a high similarity threshold, so "CEO of Mistral AI" can reuse an answer stored for "Mistral AI chief executive".
- **A hit is a lead, not an answer.** The agent gets the cached fact as a candidate with its URL and quote. Before it goes in an output, code re-runs the verifier on the stored page version (quote still on the page) and checks the field's freshness rule. A stale hit becomes a fetch of that one URL, much cheaper than searching again.
- **Payoff:** enrichment tables. The same companies and people recur across tenants and runs; a verified hit turns a per-row mini-run into a lookup plus a code check.
- **Risk:** a wrong fact that passed verification (the quote is on the page, but the page is wrong) gets reused. Entries expire on the change-rate schedule, and the judge's sampled quality checks (section 7) report how often a cache hit was later judged wrong.

**What we don't cache:**

- Linkup search results: they cost $0.005, and caching them would hide index freshness, which is part of what we measure.
- Anything during benchmark runs. Cross-run caches are off for `origin = bench`, so the comparison with Exa stays fair. The within-run page store (which exists) stays on.

## 5. Postgres at scale

- **Pooling.** PgBouncer in transaction mode in front, a per-process SQLAlchemy pool of 5 to 10, and step inserts batched per turn. `LISTEN` needs a session connection, so the SSE endpoint uses one dedicated connection per API replica and fans out in memory.
- **`trace_steps` is the big table** (about 10 to 60 rows per run, more for tables, and `payload` carries search results). Range-partition it by `started_at`, one partition a month, created ahead by a scheduled job. Old partitions are detached and archived to the object store as Parquet; dropping a month is instant. Alembic owns the parent table; the partition job is the one thing that creates tables outside a migration, and the README says so.
- **`pages` text moves to the object store**, so the table stays small and the hot index (`url`, `content_hash`) fits in memory.
- **Reads go to a replica:** dashboards, exports and cost views (decision 24 keeps metrics as views). Run status and SSE replay stay on the primary.
- **Indexes:** `runs (status, priority, created_at) WHERE status = 'queued'` for claiming, `runs (tenant_id, created_at)` for quotas, `trace_steps (run_id, seq)` (already unique).
- **Schema change:** `runs` needs `tenant_id`, `priority`, `worker_id`, `lease_until`, `attempt`. One Alembic migration under the decision 24 rules; not done for the take-home, which has one tenant.

## 6. Table fan-out concurrency

- **Today (decision 27, T5):** batch stage of 5 rows per search plus one Haiku extraction, with every batch started at once, then a gap stage of per-row mini-runs in waves of up to 4. All share one table ledger in one process.
- **At scale:** a table over about 50 rows is split into **child jobs of 25 rows** in the same queue. Each child ledger is charged to the parent's table cap through an atomic `UPDATE ... SET spent = spent + x WHERE spent + x <= cap` on the parent row. The batch and gap logic does not change; only where the chunks run.
- **Bounded by the tenant bucket,** not the wave size: a big table runs as fast as its tenant's share allows.
- **Partial results are normal.** Each child writes its `field_answers` as it finishes, so the client can stream rows, and a failed child leaves its cells null with a reason instead of failing the table.

## 7. Observability and cost tracking

- **The trace is already the cost ledger:** every call is a `trace_steps` row with `cost_usd`, tokens, `model_id` and duration (CLAUDE.md section 5: no untraced calls). Production adds `tenant_id` and exports the same events as OpenTelemetry spans (run → turn → tool call) to Grafana Tempo, Honeycomb or similar.
- **Metrics to alert on:** queue wait p95; run wall time p50/p90 by effort; cost per run vs its cap (regularly hitting it means under-budgeted or looping); `429` rate per upstream and model; cache hit rate; share of fields returned `unverified`; `budget_exceeded` and `timed_out` rates.
- **Cost reconciliation:** our ledger prices calls from a price table. Once a day, compare its total against Linkup's and Anthropic's usage reports and alert on drift over 2%. Prices live in config with a date.
- **Quality in production:** sample a small share of runs through the benchmark's verifier and blind judge, so "citation precision" is a live metric.

## 8. Failures and retries

| Failure | What happens |
|---|---|
| Upstream `429` or `5xx` | Retry with exponential backoff and jitter, honouring `retry-after`, at most 3 tries, inside the run's clock. Each retry is a trace step and any cost is charged. |
| Upstream down for minutes | Circuit breaker per upstream: new runs stay queued; running ones submit what they have (decision 27, T8 reserve). |
| Fetch returns empty | Already handled: one retry with `renderJs` (harness design), then the field can go null. |
| Worker dies mid-run | Its lease expires; a sweeper sets the run back to `queued` with `attempt + 1`, or `failed` after 2 attempts. A run restarts from scratch (simpler than resuming a model conversation); dollars already spent stay on the run, so the cap holds across attempts. |
| Client disconnects | The run continues; the client polls or reconnects to SSE with `Last-Event-ID`. |
| Cancel | `POST /cancel` sets a flag the ledger checks in `admit()`; the next call is refused and the run ends `cancelled` with partial results. |
| Duplicate submit | `Idempotency-Key` header, unique per tenant, returns the existing run. |

## 9. Deploying it on Kubernetes

Stateful pieces stay managed outside the cluster, so it runs only stateless containers that can be killed and rescheduled.

```mermaid
flowchart TB
    U["Users and API callers"] --> ING["Ingress + TLS<br/>long read timeout for SSE"]

    subgraph K8S["Kubernetes cluster"]
        API["Deployment: api<br/>FastAPI, 2+ replicas<br/>HPA on CPU or requests"]
        WRK["Deployment: worker<br/>about 20 runs per pod<br/>KEDA: scale on queued runs"]
        JOBS["Job: alembic upgrade<br/>CronJobs: partitions,<br/>lease sweeper, cost check"]
        BOUNCE["PgBouncer"]
    end

    subgraph MANAGED["Managed services"]
        PG[("Postgres<br/>primary + replica")]
        REDIS[("Redis<br/>rate limits, fetch locks")]
        OBJ[("Object store<br/>page text")]
    end

    UP[("Linkup and<br/>Anthropic APIs")]

    ING --> API
    API --> BOUNCE
    WRK --> BOUNCE
    JOBS --> BOUNCE
    BOUNCE --> PG
    WRK --> REDIS
    WRK --> OBJ
    WRK --> UP
```

Not drawn: Secrets (synced from the cloud secret manager by External Secrets into every pod, so no keys in manifests or images) and an OpenTelemetry Collector that every pod sends traces to.

- **Two Deployments, one image.** `api` and `worker` differ only in command, so they ship the same agent version.
- **Autoscaling.** The API scales on CPU or request rate (a normal HPA). Workers scale on queued runs through KEDA's Postgres scaler, because their CPU stays low while runs wait on Linkup and Claude.
- **Graceful shutdown.** `terminationGracePeriodSeconds` is about 330 s, just over the 300 s high-effort clock. On `SIGTERM` workers stop claiming runs and finish the ones they hold. A run still going when the pod dies is picked up by the lease sweeper (section 8).
- **Migrations run as a Job** before each rollout (a Helm pre-upgrade hook or an Argo CD sync wave). Each migration keeps old code working, so old and new pods can run side by side.
- **Spend safety:** `maxReplicaCount` on the worker scaler and a `ResourceQuota` cap the cloud bill. The real limit is the dollar ledger plus the tenant and global caps (section 3), since more pods just means more paid calls.
- **Not built.** Neither is the hosted demo, which decision 19 plans for Cloud Run with one instance.

## 10. Alternative: serverless workers (Lambda, Cloud Run jobs)

We rejected Lambda for the **demo API** (decision 19) because the demo starts a run in the background after returning `202`, and Lambda freezes the process once the response is sent. That objection goes away if runs come off a queue: one invocation per run, or per 25-row chunk for a table (section 6), each well inside Lambda's 15-minute limit.

```mermaid
flowchart LR
    API["API Gateway + Lambda<br/>validate, insert run,<br/>return 202"] -->|"insert run"| PG[("Postgres<br/>via RDS Proxy")]
    API -->|"run id"| Q[["SQS queue"]]
    Q -->|"1 message = 1 run<br/>or one 25-row chunk"| L["Lambda worker<br/>agent.run(...)<br/>timeout 330 s"]
    L -->|"admit()"| DDB[("DynamoDB counters<br/>or Redis in the VPC")]
    L --> UP[("Linkup, Anthropic")]
    L -->|"trace_steps"| PG
    Q -->|"after 2 failures"| DLQ[["Dead-letter queue"]]
```

| | Containers (sections 2 and 9) | Lambda workers |
|---|---|---|
| Scaling | KEDA on queue depth, takes tens of seconds | per message, almost instant, scales to zero |
| Idle cost | at least one pod always on | none |
| Paying for waiting | one pod holds about 20 runs while they wait on I/O | each run is billed for its whole wall time, mostly waiting. At 512 MB a 60 s run is about $0.0005 of compute, small next to a $0.025 to $0.50 run cap |
| Time limit | none | 15 minutes, enough for a 300 s high run. Large tables need child jobs (section 6), planned anyway |
| Postgres connections | a small pool per pod behind PgBouncer | one connection per concurrent invocation, so RDS Proxy is required, or bursts exhaust Postgres |
| Shared limiter | Redis | DynamoDB conditional updates as counters (no VPC needed), or ElastiCache Redis inside a VPC |
| Live events | `LISTEN/NOTIFY` on a pod | no `LISTEN` connection, so the API polls `trace_steps` or uses a push service |
| Retries | lease sweeper | SQS visibility timeout and a dead-letter queue |

**Our pick:** containers while load is steady. Lambda fits spiky, low-volume use (a demo, a nightly batch of tables), since nothing runs between bursts. Only the claim step (`SKIP LOCKED` or an SQS message) and the limiter backend differ.

## 11. Rough numbers

Order of magnitude only, from probe costs, not a load test. At 100,000 runs a day, mostly low and medium: about $1,500 to $5,000 a day in upstream spend, depending on the mix (our probe's low runs cost about $0.012; medium runs are capped at $0.10), roughly 1.2 runs a second on average, maybe 10 at peak, with 30 to 60 s average runs, so 300 to 600 runs in flight. That is 15 to 30 workers at 20 runs each and a single Postgres primary with a replica. Upstream rate limits and the bill hit long before our machines do, which is why sections 3 and 4 matter most.

## 12. What we actually ship vs what is described only

| Piece | Take-home | Described here only |
|---|---|---|
| Agent core, `run(params, on_event)` | yes | |
| Per-run $ ledger, caps, reserve, admit-before-call | yes | |
| Table batching + gap stage, table cap | yes, in one process | child jobs across workers |
| Page cache | within a run | crawler-style page cache across runs, cleaned text, verified-fact cache with embeddings |
| Storage | Postgres + Alembic, or JSONL with no `DATABASE_URL` | partitioned `trace_steps`, replica, PgBouncer |
| API | not built (planned in decision 19) | FastAPI `/agent/runs`, SSE, cancel, multi-replica, `NOTIFY` fan-out, idempotency keys |
| Execution | CLI and benchmark runner, one process | `runs` as queue, autoscaled workers, leases |
| Limits | per-run $ cap; the benchmark runner's `--max-usd` | bearer key, daily kill switch, per-tenant quotas, Redis token buckets per upstream and model |
| Hosting | none (Cloud Run planned in decision 19) | Kubernetes (section 9) or Lambda workers off SQS (section 10) |
| Observability | JSONL/Postgres trace, cost per run | OpenTelemetry, dashboards, cost reconciliation |
| Retries | Linkup client: timeouts, 2 retries on 5xx and 429; Anthropic SDK's own retries | shared token buckets, circuit breakers, lease sweeper |

The rule from CLAUDE.md section 4 stands: none of the right-hand column is built before the benchmark and README are done.

## 13. Open questions: where I'm not sure

- **Postgres as the queue.** `SKIP LOCKED` is simple and keeps one source of truth, but I haven't measured where it stops being enough. "A few hundred claims a second" is a guess.
- **Upstream limits.** I couldn't read Linkup's rate-limit page from the environment I wrote this in, and I haven't load-tested either provider. Bucket sizes are placeholders until someone does.
- **Is the semantic fact cache worth it?** It saves the most on enrichment tables, but it adds embeddings, a similarity threshold to tune and a risk of reusing a wrong fact. A plain exact-match cache on (entity id, field) might deliver most of the gain. I'd measure the exact-match hit rate before building the embedding lookup.
- **Near-duplicate threshold.** SimHash distance has to be tuned. Too loose and two filings that differ only in a number get merged, which is exactly the wrong thing for citations.
- **Lambda vs containers break-even.** The compute numbers say Lambda is cheap per run. The real costs are RDS Proxy, losing `LISTEN/NOTIFY` for live events, and cold starts. I haven't priced RDS Proxy at our volume.
- **Restart vs resume after a crash.** Restarting a run from scratch is simple, but a half-done high-effort run can lose up to $0.50 of work. Resuming would mean saving the model conversation at every turn.
- **Cost estimates in section 11** come from probe runs on 30 short tasks, not from a real traffic mix.

## 14. What to review

If you're reviewing this, these are the places where a second opinion helps most:

1. **Sections 2 and 8: the queue and failure model.** Is Postgres `SKIP LOCKED` with leases and a sweeper sound, or would you go straight to SQS or Pub/Sub? Any gaps in the failure table?
2. **Section 3: shared rate limiting.** Is a Redis token bucket per upstream key, per model and per tenant the right way to share one provider key across many workers? Should a run wait for a token or fail fast?
3. **Section 4: caching.** Do the crawler habits (canonical URLs, content hash, SimHash, recrawl by change rate) fit a service that never crawls and only fetches on demand? Is the verified-fact cache a good idea or too clever?
4. **Section 5: Postgres.** Monthly partitions of `trace_steps`, PgBouncer in transaction mode next to `LISTEN/NOTIFY`, and when a read replica is really needed.
5. **Sections 9 and 10: Kubernetes vs Lambda.** Is KEDA on a Postgres query a sensible scaling signal? For a spiky workload that waits on paid APIs, would you pick Lambda and SQS?
6. **Section 12: scope.** Is anything on the "described only" side something you'd expect to see built in a take-home?
