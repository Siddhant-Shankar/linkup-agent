# Decision 8: A usable UI and a real deployment, but after the core

Decided 2026-12-05.

We want people to actually enjoy using this, not just read a CLI dump. So we're building a small web app: type a query, pick an effort level, watch the searches and fetches happen with a running cost meter, and get the answer with clickable citations, ideally side by side with Exa. We're also planning the deployment properly (Docker, a hosted demo, notes on scaling it out), because a scalable architecture is part of what we want to show.

But the benchmark and the agent structure come first. Both the UI and the deployment are time-blocked for Sunday afternoon (UI 1-3:30 PM, deployment 3:30-5:30 PM Central), after the results are written up. If the core runs late, these shrink; the benchmark doesn't.
