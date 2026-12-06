# Handoff: M0 in progress on build/m0-m2

Written 2026-12-06 at the end of the session that started M0 to M2. The next session picks up from here.

**Why the session stopped:** two Sonnet subagents (`reader.trim` and `verify.py`) were stopped by Anthropic's safeguards (`reasoning_extraction`). Request IDs: `req_011Chk4Z8MUpxbyjsp2VQK5h` and `req_011Chk4ZNNbPSo6epXarQhPB`. Neither brief asked for internal reasoning. The likely trigger is wording such as "report back … with the reason", or the mention of session transcripts. In new briefs, ask only for the code, the test output and a list of changes to the spec.

## State of each piece

| Piece | State |
|---|---|
| Branch `build/m0-m2`, `pyproject.toml`, `uv.lock`, `.python-version` (3.12), `README.md` stub, `.gitignore` (`traces/tmp/`) | Done |
| `src/lagent/types.py` (shared types), `src/lagent/pages.py` (PageStore) | Written by Opus; not tested yet |
| `src/lagent/trace.py`, `src/lagent/recorder.py`, `tests/test_trace.py` | Written by a Sonnet subagent; 10 tests pass. **Not reviewed yet**: the subagent sent no report |
| `src/lagent/linkup.py` (async Linkup client) | Not written: the subagent finished without producing it |
| `src/lagent/reader.py` (`trim`), `src/lagent/verify.py` | Not written: stopped by the safeguards |
| `config`, `ledger`, `llm`, `prompts`, `tools`, `gate`, `agent`, `cli` | Not started |

Nothing in PLAN.md is ticked for M0 yet. The M0 "done when" (`uv run lagent ping`) needs `linkup.py` and `cli.py`.

## Decisions made in this session

1. **Python is pinned to 3.12,** as BUILD.md says, though 3.14 is installed. The Docker image will be 3.12. uv installed 3.12.15. The anthropic SDK is 2.17 and uses `httpx2`; our Linkup client uses `httpx` separately.
2. **Linkup's search filters were checked live:** `maxResults`, `fromDate` and `includeDomains` work, and results carry `publishedAt`. The T4 dated-search check can rely on them.
3. **New citation status `value_not_in_quote`,** added to decision 24's four values in `types.CitationStatus`. A quote that is on the page but doesn't contain the number is a different failure from a quote that isn't there. No migrations exist yet, so it costs nothing.
4. **Quotes may cite search snippets, not only fetched pages.** `PageStore.text_for(url)` returns the fetched page, else the stored snippet. At low effort there are only 2 fetches, and most probe answers came straight from search results.

## Planned, not built yet

1. **Search snippets shown at 1,200 characters,** not BUILD.md's 400, because 1,200 is what scored 28 of 30 in the probe.
2. **Low effort gets 4 model turns,** not 3, so the not-found push-back (decision 27, T7) has a turn to use.

## Next steps

1. Review `trace.py` and `recorder.py` against the spec in this handoff's sibling docs (`docs/diagrams/agent-loop.md`, BUILD.md M1).
2. Build `linkup.py`, `reader.trim` and `verify.py`, then the core loop and the CLI, following `docs/diagrams/agent-loop.md`.
3. Finish M0 (`lagent ping`), M1 (tasks 1, 13, 29) and M2 (verifier tests plus the 10 unanswerable tasks). Tick PLAN.md as each lands.
