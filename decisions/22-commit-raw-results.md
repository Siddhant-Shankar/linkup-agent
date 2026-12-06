# Decision 22: Raw results and traces are committed, not ignored

Decided 2026-12-06 (recommended option).

CLAUDE.md says raw results and traces are committed JSONL and the README tables are generated from them. The first `.gitignore` ignored `runs/`, `outputs/` and `results/raw/`, which contradicted that, so those lines were removed. Only `.env`, virtual environments, caches, build output, logs and scratch folders are ignored.
