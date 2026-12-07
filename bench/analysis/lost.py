"""Every Set B field our agent lost at low and medium, with a cause and a label (decision 15).

    uv run python -m bench.analysis.lost     writes results/analysis/setB_losses.csv; reads the sweep, changes nothing in it

Labels: retrieval (the right page never came back), reading (it came back, the fact was missed), reasoning
(the fact was read, the answer was wrong), harness (our loop, budget or check got in the way), key (our answer
key is in doubt). The traces keep the URLs a search returned, not its snippets, so "came back" is judged by URL
(bench.analysis.urls lists them). corrected_status is the field under the corrected keys (bench.analysis.corrected).

Code labels what the traces settle: values the citation check rejected, cells the budget never reached, reports.
HAND holds the rest, one line each with the evidence.
"""
from __future__ import annotations

import csv
import json
import re
from collections import Counter

from bench.analysis.corrected import CORRECTIONS, is_right
from bench.model import RESULTS, ROOT, flatten_gold, load_set_b
from bench.score import rule_score

SWEEP = RESULTS / "setB-v2"
OUT = ROOT / "results" / "analysis" / "setB_losses.csv"
COLUMNS = ["effort", "task", "field", "gold", "our_value", "status", "corrected_status", "cause", "label", "labelled_by", "rejected_value",
           "never_researched", "our_source", "evidence", "exa_value", "exa_status"]

CHECK, STALE, BUDGET, SOURCE, MEANING, KEY, REPORT = ("check", "stale", "budget", "source", "meaning", "key", "report")

# (efforts, task, field or row, cause, label, evidence). A row name covers every lost cell of that row
# that code did not settle.
L, M, LM = ("low",), ("medium",), ("low", "medium")
HAND = [
    # right values the rule scorer cannot match by itself
    (L, "B08", "rows[TravelPerk].latest_round", CHECK, "harness", "'Series E, 200000000, 2025-01' is the key's round; the quote has no date"),
    (L, "B29", "digital_omnibus_status", CHECK, "harness", "the rejected value says adopted and in force, as the key does"),
    (M, "B10", "rows[Micron Technology].fiscal_quarter", CHECK, "harness", "'FQ4-26' is Q4 fiscal 2026"),
    # an older period or funding round given as the latest
    (L, "B07", "rows[Sierra].latest_round", STALE, "harness", "the model then searched 'Sierra Series F $1.75 billion' and the row's search limit refused it"),
    (M, "B07", "rows[Sierra].latest_round", STALE, "retrieval", "only profiles with the May round were cited"),
    (L, "B07", "rows[Supabase].latest_round", STALE, "retrieval", "no page on the October raise came back"),
    (M, "B08", "rows[Monzo].latest_round", STALE, "retrieval", "no page on the May 2024 top-up came back"),
    (L, "B10", "rows[Dell Technologies]", STALE, "retrieval", "the batch search returned the February 2026 release"),
    (M, "B10", "rows[Dell Technologies]", STALE, "harness", "the row run found Q3 fiscal 2027; the batch cells from the older release were kept"),
    (L, "B10", "rows[Intuit]", STALE, "harness", "the model searched for the first-quarter release and the row's search limit refused it"),
    (M, "B10", "rows[Intuit]", STALE, "harness", "the row run found Q1 fiscal 2027; the batch cell from the older release was kept"),
    (LM, "B10", "rows[Medtronic]", STALE, "retrieval", "only earlier Medtronic releases came back"),
    (L, "B10", "rows[Deere & Company]", STALE, "reading", "an article on the fourth-quarter release came back in the batch search"),
    (L, "B10", "rows[Nike]", STALE, "harness", "the row run found Q1 fiscal 2027; the batch cell from the older release was kept"),
    (M, "B10", "rows[Walmart]", STALE, "harness", "the row run found Q3 fiscal 2027; the batch cell from the older release was kept"),
    (M, "B10", "rows[Target]", STALE, "retrieval", "the third-quarter release did not come back"),
    (M, "B10", "rows[HP Inc.]", STALE, "retrieval", "the fourth-quarter release did not come back"),
    (L, "B12", "rows[Siemens]", STALE, "harness", "the model searched for the fiscal 2026 results and the row's search limit refused it"),
    (M, "B12", "rows[Siemens]", STALE, "harness", "the search for the fiscal 2026 results failed: the model passed an invalid to_date"),
    # the page used gives another value, or less detail than the key
    (L, "B01", "rows[Walmart].ceo_since", SOURCE, "retrieval", "the page gives the month only"),
    (M, "B01", "rows[JPMorgan Chase].ceo_since", SOURCE, "retrieval", "MarketScreener says 2005-12-30; the key accepts 2005-12-31 and 2006"),
    (LM, "B05", "rows[Back Market].date_creation", SOURCE, "reading", "the company's register page came back; the date given is the court registration date"),
    (L, "B05", "rows[Ankorstore].date_creation", SOURCE, "retrieval", "Pappers gives a date one day off the key's register"),
    (L, "B05", "rows[Pennylane].date_creation", SOURCE, "retrieval", "societe.com gives another date than the key's register"),
    (LM, "B06", "rows[Too Good To Go].founded_year", SOURCE, "reading", "its about page says 2016; its history page says 2015"),
    (L, "B08", "rows[TravelPerk].hq_city", SOURCE, "reading", "a January 2025 page was cited; Wikipedia's page under the new name, Perk, came back"),
    (L, "B08", "rows[Monzo].latest_round", SOURCE, "retrieval", "answered not found; no page on the May 2024 top-up came back"),
    (M, "B17", "previous_role", SOURCE, "retrieval", "Infosys's profile page says 'management board'; its 2017 release has the key's title"),
    (M, "B17", "effective_date", SOURCE, "retrieval", "the profile page gives the month only"),
    # wrong person, definition or premise
    (LM, "B03", "rows[Euronext]", MEANING, "reasoning", "took the CEO of Euronext Amsterdam for the group's CEO"),
    (L, "B08", "rows[Feedzai].hq_city", MEANING, "reasoning", "took a press release dateline for the headquarters"),
    (L, "B09", "rows[Darktrace].status", MEANING, "reasoning", "'acquired' where the schema defines private-equity ownership as 'private'"),
    (L, "B22", "price_per_share_usd", MEANING, "reasoning", "gave the announced price of a merger that never closed"),
    (M, "B02", "rows[Fidelity National Information Services (FIS)].cfo_previous_employer", MEANING, "reasoning", "gave the employer before FIS; she was promoted inside FIS"),
    (M, "B08", "rows[Satispay].hq_city", MEANING, "reasoning", "gave a country for a city"),
    (M, "B08", "rows[Satispay].latest_round", MEANING, "reasoning", "found the 2026 capital increase and returned null because its closing was not confirmed"),
    # our key is in doubt
    (L, "B07", "rows[Glean].hq_city", KEY, "key", "Glean's website gives a San Francisco address, its 2025 release Palo Alto; the key accepts only Palo Alto"),
    (L, "B08", "rows[bunq].latest_round", KEY, "key", "answered not found; bunq raised EUR 29M in 2024, newer than the key's 2023 round"),
    (M, "B08", "rows[Starling Bank].latest_round", KEY, "key", "Starling raised GBP 130.5M in 2022, newer than the key's 2021 round; our check had rejected that answer"),
    (LM, "B21", "berlin_employees", KEY, "key", "a company-data site gives 305 for Vinted GmbH; the key says no figure is published"),
]


def _jsonl(path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def _checks(events: list[dict], path: str, rows: list[dict]) -> tuple[str, list[dict]]:
    """(citation key, the citation checks of this field, in order)."""
    m = re.match(r"rows\[(.+)\]\.(\w+)$", path)
    if not m:
        return path, [e for e in events if e["kind"] == "verify" and e["field"] == path]
    i = next(i for i, r in enumerate(rows) if r["company"] == m[1])
    cell = f"rows[{i}].{m[2]}"
    return cell, [e for e in events if e["kind"] == "verify"
                  and (e["field"] == cell or (e["field"] == m[2] and e.get("row_index") == i))]


def losses() -> tuple[list[dict], list[tuple]]:
    """(one dict per lost field, wrong values the check kept out of the answer)."""
    tasks = {t.id: t for t in load_set_b()}
    gold = {(t.id, f.path): f for t in tasks.values() for f in flatten_gold(t)}
    runs = {(r["task_id"], r["effort"]): r for r in _jsonl(SWEEP / "runs.jsonl") if r["agent"] == "linkup"}
    scores = [s for s in _jsonl(SWEEP / "scores_v2.jsonl") if s["effort"] in LM and s["score"] is not None]
    exa = {(s["effort"], s["task_id"], s["path"]): s for s in scores if s["agent"] == "exa"}
    events: dict[str, list[dict]] = {}
    out, blocked, used = [], [], set()
    for s in (s for s in scores if s["agent"] == "linkup"):
        tid, path, run = s["task_id"], s["path"], runs[(s["task_id"], s["effort"])]
        ev = events.setdefault(run["run_id"], _jsonl(ROOT / "traces" / f"{run['run_id']}.jsonl"))
        cell, checks = _checks(ev, path, tasks[tid].gold.get("rows") or [])
        cite = run["citations"].get(cell) or {}
        never = "table budget used up" in (cite.get("reason") or "")
        rejected = [c for c in checks if c["status"] not in ("verified", "not_checked")] if s["value"] is None else []
        right = [c for c in rejected if rule_score(gold[(tid, path)], c["value"])[0] == 1]
        row = None
        if s["score"] < 1:
            hand = [i for i, h in enumerate(HAND) if s["effort"] in h[0] and h[1] == tid
                    and (path == h[2] or path.startswith(h[2] + "."))]
            if s["kind"] == "rubric":
                row = (REPORT, "harness", "code", "the report field held a source title or a sentence or two")
            elif right:
                row = (CHECK, "harness", "code", f"the check rejected the right value: {right[-1]['status']}")
            elif never and not rejected:
                row = (BUDGET, "harness", "code", "not filled by the batch search, and the budget ended before this row")
            else:
                if len(hand) != 1:
                    raise SystemExit(f"{s['effort']} {tid} {path}: needs exactly one HAND line, found {len(hand)}")
                used.add((hand[0], s["effort"]))
                row = (HAND[hand[0]][3], HAND[hand[0]][4], "hand", HAND[hand[0]][5])
            e, fix = exa[(s["effort"], tid, path)], CORRECTIONS.get((tid, path))
            last = (right or rejected or checks or [{}])[-1]
            out.append(dict(zip(COLUMNS, (
                s["effort"], tid, path, s["gold"], s["value"], s["status"],
                "right" if fix and is_right(s["value"], fix[0]) else s["status"], *row[:3], last["value"] if rejected else None,
                never, last.get("url"), row[3], e["value"] if s["kind"] != "rubric" else f"report, score {e['score']:.2f}",
                e["status"]))))
        if rejected and not right and s["kind"] != "rubric" and (row is None or row[0] not in (CHECK, KEY)):
            blocked.append((s["effort"], tid, path, rejected[-1]["value"]))
    unused = [(HAND[i][1:3], e) for i, h in enumerate(HAND) for e in h[0] if (i, e) not in used]
    if unused:
        raise SystemExit(f"HAND lines that match nothing: {unused}")
    return out, blocked


def main() -> None:
    rows, blocked = losses()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} lost fields -> {OUT.relative_to(ROOT).as_posix()}")
    for cause, n in Counter(r["cause"] for r in rows).most_common():
        mine = [r for r in rows if r["cause"] == cause]
        print(f"  {cause:8} {n:3}  {dict(Counter(r['effort'] for r in mine))}  {dict(Counter(r['label'] for r in mine))}")
    print("labels:", dict(Counter(r["label"] for r in rows)), "| labelled by:", dict(Counter(r["labelled_by"] for r in rows)))
    print("right values rejected, then never researched again:", sum(r["cause"] == CHECK and r["never_researched"] for r in rows))
    print(f"wrong values the check kept out: {len(blocked)}")
    for b in blocked:
        print("  ", *b)


if __name__ == "__main__":
    main()
