# Deployment

How the demo is deployed, the other options we looked at, and how it would grow.

**Live:** <https://linkup-agent.onrender.com>. It runs on Render from one Docker image and saves runs in Neon Postgres.

## What is running now

```
 Browser  ───────>  Render: one container  ───────>  Claude API
 (React page)       FastAPI + the agent    ───────>  Linkup API
                             │
                             v
                       Neon Postgres
                       (past runs, today's spend)
```

- **One image:** the [Dockerfile](Dockerfile) builds the React page, then copies it into a Python image. FastAPI serves both the page and the API.
- **One process:** the agent runs as a background task inside the web server. There is no queue and no separate worker.
- **On start:** [server/start.sh](server/start.sh) updates the database tables, then starts the server on `$PORT`.
- **Plan:** Render at $7 a month (0.5 CPU, 512 MB), which doesn't sleep, and Neon's free plan.

## Four ways to run it

| Way | Needs | Use it for |
|---|---|---|
| Command line | uv, Linkup and Anthropic keys | The quickest real answer |
| Web app, replayed runs | uv, Node | Showing the page for free, with no keys |
| Web app, real runs | uv, Node, both keys | Testing before a deploy |
| Docker | Docker, both keys | Running the same image as Render |

**Command line**

```bash
uv run lagent run "Who is the CEO of Doctolib?" --fields ceo
```

**Web app.** Build the page once:

```bash
npm ci --prefix web
npm run build --prefix web
```

Then start one of these and open <http://localhost:7860>:

```bash
# replayed runs: free, demo key is "replay"
uv run python -m tests.replay_agent

# real runs: the demo key is whatever you set here
DEMO_KEY=pick-one uv run --env-file .env uvicorn server.app:create_app --factory --port 7860
```

**Docker**

```bash
docker build -t linkup-agent .
docker run --rm -p 7860:7860 --env-file .env -e DEMO_KEY=pick-one linkup-agent
```

## Deploying to Render

1. **New > Web Service**, pick the repo and the `main` branch.
2. Set the language to **Docker**. Render chose Python the first time, and the page returned 404.
3. Add the environment variables:

   | Variable | Value |
   |---|---|
   | `ANTHROPIC_API_KEY` | Claude key |
   | `LINKUP_API_KEY` | Linkup key |
   | `DEMO_KEY` | a password you choose for visitors |
   | `DATABASE_URL` | Neon's **direct** connection string, not the pooled one, because the app also runs migrations with it |

   Render sets `PORT` itself. The demo never calls Exa, so leave that key out.
4. Set the health check path to `/healthz`.
5. Deploy, then check that the log says `demo: database ready`.
6. Open the site, run one example at low (about $0.01) and refresh. The chat should still be listed.

**Later deploys:** a push to the connected branch redeploys the site and cuts off any run in progress. Put `[skip render]` in the commit message to avoid that.

**When the demo is no longer needed:** suspend or delete the Render service, or the $7 a month continues.

## Hosting options we compared

| Option | Outcome | Why |
|---|---|---|
| **Render, $7 plan** | **In use** | Runs our Dockerfile as one long-lived process, which suits background runs. Can reach Neon |
| Render, free plan | Works, not used | Sleeps after 15 minutes without traffic; the next visitor waits about a minute |
| Hugging Face Space | Built, then dropped | Docker Spaces need a paid plan, and they block port 5432, so they can't reach Neon |
| Google Cloud Run | The original plan, not used | Needs a Google billing account, and CPU throttling turned off, or a run stalls once the request returns |
| Fly.io | Backup, not used | Also one long-lived process, but Render was enough |
| Railway | Not used | About $5 a month, with no advantage here |
| Modal | Not used | Would tie the code to Modal |
| AWS Lambda | Rejected for this design | It freezes after the response, and our runs continue after it. It would work with a queue (stage 3) |

Planned but not built: a `docker compose` file, a prebuilt image on GitHub's registry, and an endpoint to cancel a run.

## What protects our API credit

The site is public, and each run spends real money.

| Guard | Setting | Change it with |
|---|---|---|
| Demo key | Needed to start a run or see past ones | `DEMO_KEY` |
| Runs at once | 2 | `DEMO_MAX_CONCURRENT` |
| Cost per run | $0.50 at most | `DEMO_MAX_RUN_USD` |
| Cost per day (UTC) | $5 | `DEMO_DAILY_USD` |
| Time per run | 15 minutes | `max_run_s` in [server/settings.py](server/settings.py) |

- A run reserves its full cap before it starts, so two runs started together can't pass the daily limit.
- After a restart, today's spend is read back from Postgres. If the database can't be reached, new runs are refused.

## Current limits

- **It has to stay at one copy.** Live events, the two-run limit and the daily budget are in that process's memory. With a second copy, a browser could reach the one that isn't running its question.
- **A restart loses runs in progress,** and their cost isn't counted.
- **Everyone with the demo key sees everyone's past chats.**

## How it would grow

Only stage 1 is built.

| Stage | What changes | When to do it |
|---|---|---|
| **1. One container** (now) | Nothing | A demo with a few users |
| **2. Web server and workers apart** | The web server saves each request in Postgres and workers pick it up. Live events go through Postgres too | Two runs at once isn't enough, or restarts must not lose runs |
| **3. Workers scale with the queue** | More waiting runs start more workers. Redis shares the Linkup and Claude rate limits between them | Many customers, or large tables |

For stage 3 there are two ways to run the workers:

| | Kubernetes | AWS Lambda + SQS |
|---|---|---|
| Best for | Steady traffic | Bursts with quiet periods |
| Idle cost | At least one worker always on | None |
| Our pick | Yes, once load is steady | For occasional batches |

**Why not just add CPU?** A run spends almost all its time waiting for Claude and Linkup. Their rate limits and prices run out long before our CPU does.

The agent code stays the same in every stage: each one calls the same `run(params, on_event)`.

## More detail

- The same system as simple drawings: [docs/draw-the-architecture.md](docs/draw-the-architecture.md)
- Why Render: [decision 35](decisions/35-web-demo.md), which replaced [decision 19](decisions/19-deployment-plan.md)
- Full design for stages 2 and 3: [docs/scaling.md](docs/scaling.md). It was written before the web demo, so where it says the API and hosting aren't built, this page is right.
