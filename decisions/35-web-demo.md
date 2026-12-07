# Decision 35: The web demo: one FastAPI process on a Hugging Face Space

Decided 2026-12-06 (Sidhant). Amends decision 19: a Hugging Face Docker Space instead of Cloud Run.

## What it is

- `server/` (FastAPI) starts `agent.run` from `v2-frozen` as a background task. No agent code changed.
- `web/` (React, Vite, TypeScript, plain CSS) is served by the same process on port 7860.
- `POST /agent/runs` returns 202 with an id and an events URL. `GET /agent/runs/{id}`, `GET /agent/runs/{id}/events` (SSE), `GET /runs`, `GET /bench`.

## Choices

- **One process, one worker.** The run limit, the daily budget and the live events are in its memory.
- **The events URL carries a random token for that run.** The browser's `EventSource` can't send the demo key header.
- **The daily budget counts each running run at its full cap.** Two runs started together can't pass the limit. After a restart, today's spend is read from Postgres; if it can't be read, runs are refused.
- **The browser gets a short form of the trace.** Page text, model messages and raw error text stay on the server.
- **`GET /bench` reads the summary JSON files and the README.** No figure is typed into the page.
- **The Space gets a slim copy** (`server/make_space.py`): only listed, tracked files. No traces, session logs or task PDF.
- **Colours come from linkup.so, fonts don't.** Their typefaces are commercial, so two open ones stand in. The page has its own name and mark and says it isn't a Linkup product.

## Limits

- Everyone with the demo key sees everyone's past chats.
- Each question is its own chat; the agent has no memory of earlier ones.
- Hugging Face Spaces only allow outbound ports 80, 443 and 8080, so Neon (5432) can't be reached from one. The container then starts without it. Docker Spaces also need a paid plan (both from their docs, 2026-12-06).
- Without a database, a restart clears the past chats and the day's spend.
- A run cut off by a restart is lost, and its cost isn't counted.
- A past chat loaded from Postgres has no closing note: the store doesn't keep it.
