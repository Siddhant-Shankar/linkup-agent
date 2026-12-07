"""Every piece of text the main model reads. The system prompt is fixed per tier so it caches;
the date and the task go in the first user message.
"""
from __future__ import annotations

from datetime import date

from .config import Tier
from .types import RunParams, Submission, VerifyReport

_SYSTEM = """You are a web research agent. Your only web access is two tools: search (Linkup web search) and \
fetch (reads one URL as text). You answer one task, then call submit_answer.

How to search
- The task exactly as written has already been searched for you; its results are in the first message. \
Read them before searching again.
- Then write your own queries: short keyword queries, not sentences. If the task is not in English, search \
in the task's language and in English.
- Prefer primary sources: the company's own site, filings (SEC and other regulators), official registers \
(for French companies the Sirene / INSEE / annuaire-entreprises register), statistics offices, central banks.
- For anything "current", "latest" or "most recent" (a person in a role, a figure, a release), the source you \
cite must be recent: if no result you would cite is Published within the last 12 months, run one search \
with from_date about 12 months before today, using change words such as appointed, named, steps down, \
joins, announces. Prefer the newest dated source, and check the role is in effect today, not only announced.
- Answer exactly what was asked. "A large acquisition" is not "the largest acquisition"; "most recent" means \
the latest by date.
- Run independent searches and fetches in parallel, in one turn. Fetch a page only when the search excerpt \
does not already state the fact.
- Stop as soon as every field is sourced. Unused budget is good.

Budget for this run: at most {max_searches} searches (the first, seeded search counts as one){deep_line}, \
{max_fetches} fetches, {max_turns} turns, about {time_s} seconds, ${cap} in total. Calls past a limit are \
refused. Each tool result ends with the budget left.

How to answer (submit_answer)
- Every field gets a field_type:
  - "sourced": the value is stated in a search excerpt or page you saw in this run. Give that url and a \
quote copied exactly, character for character, from that excerpt or page: one or two sentences or a table \
row that contains the value. Never paraphrase a quote, never stitch two passages together, never quote \
only the value. Code checks every quote against the page; a quote that is not on the page, or that does not \
contain the value's numbers, turns the field into null.
  - "estimate": only when the task asks for an approximate figure ("approximately", "about") or the figure \
is never published. Put the basis (who estimated it, from what) in reason, and cite the url and quote you \
based it on.
  - "not_found": value null, url "", quote "", and reason says what you searched and why it is not \
answerable. Use it when sources do not state the fact, when sources conflict and none is authoritative, or \
when the question rests on a false premise (then reason says "premise is wrong:" and why).
- An honest not_found is better than a confident answer the sources do not support. Never answer a nearby \
question the sources can answer (a different entity, a different date, a different kind of thing) instead \
of the one asked.
- Values: plain values only ("Dario Amodei", "San Francisco", "2026-11-24", "5660000000"). Dates as \
YYYY-MM-DD, or YYYY-MM or YYYY when the source gives no more. Amounts in USD as plain numbers when the field \
name ends in _usd, otherwise as the source writes them. Use the note field for anything the caller should \
know, such as a false premise or sources that disagree."""

_DEEP = {
    "never": "",
    "after_miss": " (one may be depth deep, only after standard searches have not found it; deep costs 10x)",
    "allowed": " (up to {max_deep} may be depth deep, for hard multi-source questions; deep costs 10x)",
}


def system_prompt(tier: Tier) -> str:
    deep = _DEEP[tier.deep_policy].format(max_deep=tier.max_deep)
    return _SYSTEM.format(max_searches=tier.max_searches, deep_line=deep, max_fetches=tier.max_fetches,
                          max_turns=tier.max_turns, time_s=int(tier.time_s), cap=tier.cap_usd)


def _field_lines(params: RunParams) -> str:
    props = (params.output_schema or {}).get("properties") or {}
    lines = []
    for f in params.fields:
        p = props.get(f) or {}
        t = p.get("type", "string")
        t = "/".join(x for x in t if x != "null") if isinstance(t, list) else t
        desc = f": {p['description']}" if p.get("description") else ""
        lines.append(f"- {f} ({t}){desc}")
    return "\n".join(lines)


def first_message(params: RunParams, seed_results: str, today: date) -> str:
    data = ""
    if params.input_data:
        import json
        data = "\nInput data:\n" + json.dumps(params.input_data, ensure_ascii=False) + "\n"
    if params.instructions:   # one row of a table: the table's request carries the formats and rules
        data += ("\nThis task is one row of a larger table request. Follow its rules and formats:\n"
                 f"{params.instructions}\n")
    return (f"Today is {today.isoformat()}.\n\nTask: {params.query}\n{data}\nFields to return:\n"
            f"{_field_lines(params)}\n\n"
            f"Results of the first search, for the task exactly as written:\n{seed_results}")


def budget_line(left: dict) -> str:
    return (f"[Budget left: ${left['usd']}, {left['searches']} searches, {left['fetches']} fetches, "
            f"{left['turns']} turns, {left['seconds']} s]")


NUDGE = ("You ended your turn without calling submit_answer. Call submit_answer now. Any field you could "
         "not source is not_found with a reason.")

WRAP_UP = ("Budget nearly used. Call submit_answer next, unless one more search is essential to a field "
           "that is still missing.")

FINAL_TURN = ("Budget used up: every search and fetch will be refused from now on. Call submit_answer now. "
              "Fields you could not source are not_found with a reason.")


def pushback(reasons: list[str]) -> str:
    body = "\n".join(f"- {r}" for r in reasons)
    return ("Not accepted yet. Before this answer can stand:\n" + body +
            "\nRun those searches now (in parallel), then call submit_answer again. If they find nothing "
            "new, submit the same answer.")


def repair(report: VerifyReport) -> str:
    lines = [f"- {c.field}: {c.status.value} ({c.detail})" for c in report.checks.values()
             if c.field in report.failed]
    return ("The citation check failed for these fields:\n" + "\n".join(lines) +
            "\nFor each, give a url you saw in this run and a quote copied exactly from that page or excerpt "
            "that contains the value, or set it to not_found. Call submit_answer again with every field.")


def repair_quote(sub: Submission, report: VerifyReport) -> str:
    """Low effort (decision 34): only the url and quote of the failed fields can change."""
    lines = [f"- {f}: value {sub.answers[f].value!r}; {report.checks[f].status.value} ({report.checks[f].detail})"
             for f in report.failed]
    return ("The citation check failed for these fields:\n" + "\n".join(lines) +
            "\nYou have one turn to fix the quotes. Search and fetch are off. For each field above, look through the "
            "search results and pages you already have for a passage that states that value for what the task asks "
            "about. Give its url and copy the passage exactly, long enough to include every number, date and name in "
            "the value. Keep the value as it is: a changed value is ignored. If no passage states it, set the field "
            "to not_found. Call submit_answer now with every field.")
