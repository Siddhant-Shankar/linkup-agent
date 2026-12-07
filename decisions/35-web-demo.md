# Decision 35: The web demo: one FastAPI process on Render's free plan, runs in Neon

Decided 2026-12-06 (Sidhant). Amends decision 19: Render instead of Cloud Run. A Hugging Face Space came first and was dropped: Docker Spaces need a paid plan, and they block port 5432, so Neon can't be reached.

## What it is

- `server/` (FastAPI) starts `agent.run` from `v2-frozen` as a background task. No agent code changed.
- `web/` (React, Vite, TypeScript, plain CSS) is served by the same process. The port comes from `$PORT`, 7860 if unset.
- `POST /agent/runs` returns 202 with an id and an events URL. `GET /agent/runs/{id}`, `GET /agent/runs/{id}/events` (SSE), `GET /runs`, `GET /bench`.
- Render builds the `Dockerfile` from the `demo` branch. `.dockerignore` lists what goes in: no `.env`, traces, session logs or task PDF.

## Choices

- **One process, one worker.** The run limit, the daily budget and the live events are in its memory.
- **The events URL carries a random token for that run.** The browser's `EventSource` can't send the demo key header.
- **The daily budget counts each running run at its full cap.** Two runs started together can't pass the limit.
- **No database answer, no run.** After a restart, today's spend is read from Postgres. Free Render services restart often, so a database that can't be read must not reset the limit. The page and the benchmark still load.
- **The browser gets a short form of the trace.** Page text, model messages and raw error text stay on the server.
- **`GET /bench` reads the summary JSON files and the README.** No figure is typed into the page.
- **Colours come from linkup.so; its Season fonts don't.** They are commercial, so two open ones stand in. The page has its own name and mark and says it isn't a Linkup product.

## Limits

- Render free (checked 2026-12-06): 0.1 CPU, 512 MB, 750 hours a month, sleeps after 15 minutes without traffic. The image starts in 24 s at that size.
- Everyone with the demo key sees everyone's past chats.
- Each question is its own chat; the agent has no memory of earlier ones.
- Without `DATABASE_URL`, runs are kept in memory, and a restart clears them and the day's spend.
- A run cut off by a restart is lost, and its cost isn't counted.
- A past chat loaded from Postgres has no closing note: the store doesn't keep it.
