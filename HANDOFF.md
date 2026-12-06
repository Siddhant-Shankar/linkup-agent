# Handoff: M0 to M4 done on build/m0-m2

Written 2026-12-06 at the end of the session that built M0 to M4. The next session picks up from here.

## Where things stand

- M0 to M4 pass their "done when" tests; each milestone's commit message has the output. PLAN.md and BUILD.md are ticked.
- `uv run pytest -q`: 127 passed, no network.
- API spend in this session: $0.59 (sum of every trace in `traces/`).
- Decision 28 records the four details from the last handoff.
- Not started, by instruction: M5 (cheap tables), Alembic migrations, tag `v1-frozen`.

## Open items for Sidhant

1. **M4 cost target missed.** Job changes at low are 11 of 11 right but cost a median $0.0122 against $0.01: the T4 dated search (decision 27) adds a second search to every "current" task. One option is in PLAN.md; it changes decision 27, so it's your call.
2. **Offline tests for `agent.py` are missing.** The builder subagent that was writing them was stopped by Anthropic's safeguards (`reasoning_extraction`, request `req_011Chk6NhRFUKttqnAsuiw4C`), the third such stop across sessions. The loop is covered by the live runs only. Briefs so far asked only for code, test output and changes from spec; the trigger is still unclear.
3. **`.claude/builder.md` is not registered as an agent type.** Claude Code reads agent definitions from `.claude/agents/`. Builders ran as `general-purpose` on Sonnet with its instructions in each brief. Moving the file to `.claude/agents/builder.md` would make `builder` launchable by name.

## Things found while building (worth knowing)

- Anthropic's strict tool schemas allow at most 16 nullable parameters per request, across all tools. Only answer values are nullable now; other optional inputs use "" or []. `submit_answer` drops `strict` above 16 fields. A test guards every Set A and probe task.
- Exa's response shape was taken from its OpenAPI spec (`AgentRun`), not guessed. Exa's grounding carries no quotes, so ours sit in a top-level `citations` map beside it.
- The verifier now also rejects quotes that are too short for fuzzy matching, fuzzy matches that change a number, and quotes that don't contain the value's words.

## Next steps

1. Sidhant's calls on the open items above.
2. M5: batched tables under the table cap (`config.table_cap`), per BUILD.md and decision 27 T5. `Ledger.child()` for row contexts is not built yet.
3. Then M6: freeze and tag `v1-frozen`.
