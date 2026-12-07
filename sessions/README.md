# Coding-agent sessions

The Claude Code transcripts behind this repo, unedited, dead ends included (decision 14). Each `.jsonl` in `claude-code/` is one session. The folder with the same name holds its subagents' transcripts and long tool outputs. Downloaded PDFs are left out.

| Session | Work |
|---|---|
| `9592feef` | Storage and Set B design |
| `77d809f0` | Set B task drafts |
| `189fb2d1` | Postgres storage, decisions 24 to 26 |
| `003e70d8` | Agent loop design |
| `e4e64c43` | Build, M0 to M2 |
| `d6c13cfa` | Build from M3, benchmark, both sweeps, README |
| `5af5627b` | README review notes, stopped early and moved to `d6c13cfa` |
| `f385a679` | Docs fixes |
| `102b52f0` | Code review before hand-in |
| `45b25af4` | Correctness bugs in the agent and benchmark code |
| `205cd61c` | Web demo, Render deploy, final merge |

`uv run python sessions/export.py` copies them again; `--check` looks for `.env` values in the copies.
