"""Set B scored again with three corrected gold answers, for both agents. The frozen tasks and scores are not changed.

    uv run python -m bench.analysis.corrected     writes results/analysis/setB_corrected.csv and setB_corrected.json

Only these three cells are scored again, by code, with the same rule for both agents. Found after the results were
seen, so the frozen scores stay the headline. The facts were checked with plain web search on 2026-12-06.
"""
from __future__ import annotations

import csv
import json

from bench.model import RESULTS, ROOT
from bench.score import _group_metrics, _round_parts, latest_records, norm

SWEEP = RESULTS / "setB-v2"
OUT = ROOT / "results" / "analysis"
KEPT = ["tasks", "fields", "right", "partial", "wrong", "blank", "tasks_right", "cost_usd", "cost_per_correct_task"]

# (task, field) -> (corrected key: cities that count, or the round; why; source)
CORRECTIONS = {
    ("B07", "rows[Glean].hq_city"): (
        ["Palo Alto", "San Francisco"],
        "Glean's website gives 634 2nd Street, San Francisco; its June 2025 release is datelined Palo Alto. Both count.",
        "https://www.glean.com/"),
    ("B08", "rows[Starling Bank].latest_round"): (
        "Internal fundraise, £130.5M, 2022-04",
        "Newer than the frozen key's March 2021 round.",
        "https://www.starlingbank.com/news/starling-announces-internal-fundraising/"),
    ("B08", "rows[bunq].latest_round"): (
        "Capital injection, €29M, 2024-03",
        "Newer than the frozen key's July 2023 round. Signed in March 2024, reported in April.",
        "https://www.eu-startups.com/2024/04/amsterdam-based-neobank-bunq-raises-e29-million-to-expand-in-the-uk-and-the-us/"),
}


def is_right(value, key) -> bool:
    if value is None:
        return False
    if isinstance(key, list):
        return norm(value).removesuffix(" city") in {norm(k) for k in key}
    # A round: the same amount, a month either way (decision 25). These raises have no series letter, so labels don't count.
    (vm, vd, _), (km, kd, _) = _round_parts(value), _round_parts(key)
    return bool(vm and vd) and vm <= km and all(abs(d - kd[0]) <= 1 for d in vd)


def _jsonl(path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def rescore() -> tuple[list[dict], dict]:
    """(one line per re-scored answer, {"exa low": {"frozen": metrics, "corrected": metrics}, ...})."""
    frozen = [s for s in _jsonl(SWEEP / "scores_v2.jsonl") if s["effort"] in ("low", "medium") and s["method"] != "no_run"]
    runs = latest_records(_jsonl(SWEEP / "runs.jsonl"))
    new, lines = [], []
    for s in frozen:
        fix = CORRECTIONS.get((s["task_id"], s["path"]))
        if fix:
            ok = is_right(s["value"], fix[0])
            status = "right" if ok else "blank" if s["value"] is None else "wrong"
            lines.append({"task": s["task_id"], "field": s["path"], "agent": s["agent"], "effort": s["effort"],
                          "answer": s["value"], "frozen_key": s["gold"],
                          "corrected_key": " or ".join(fix[0]) if isinstance(fix[0], list) else fix[0],
                          "frozen_status": s["status"], "corrected_status": status, "why": fix[1], "source": fix[2]})
            s = {**s, "score": float(ok), "status": status}
        new.append(s)
    out = {}
    for agent in ("exa", "linkup"):
        for effort in ("low", "medium"):
            recs = [r for k, r in runs.items() if (k[2], k[3]) == (agent, effort)]
            pick = lambda rows: {k: v for k, v in _group_metrics(  # noqa: E731
                [r for r in rows if (r["agent"], r["effort"]) == (agent, effort)], recs).items() if k in KEPT}
            out[f"{agent} {effort}"] = {"frozen": pick(frozen), "corrected": pick(new)}
    return lines, out


def main() -> None:
    lines, groups = rescore()
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / "setB_corrected.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, list(lines[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(lines)
    (OUT / "setB_corrected.json").write_text(json.dumps(groups, indent=2) + "\n", encoding="utf-8", newline="\n")
    for x in lines:
        print(f"{x['task']} {x['field']:36} {x['agent']:7} {x['effort']:7} {x['frozen_status']:6} -> {x['corrected_status']:6} {x['answer']}")
    for name, g in groups.items():
        a, b = g["frozen"], g["corrected"]
        print(f"{name:14} right {a['right']} -> {b['right']} of {a['fields']}; wrong {a['wrong']} -> {b['wrong']}; "
              f"blank {a['blank']} -> {b['blank']}; tasks {a['tasks_right']} -> {b['tasks_right']}")


if __name__ == "__main__":
    main()
