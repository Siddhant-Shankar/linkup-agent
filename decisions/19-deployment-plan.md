# Decision 19: Deployment plan accepted, but it never delays the benchmark

Decided 2026-12-06 (recommended option).

The PDF only asks for clone-to-first-result in five minutes. We accept the deployment plan as proposed: `uv run` as the main path, `docker compose up` as a tested second option, a hosted demo on Cloud Run with spend guards, and Kubernetes notes in the README only. It all stays in its Sunday afternoon slot. If the benchmark isn't finished, the hosted demo is the first thing cut.
