"""Every search and fetch our agent made on Set B at low and medium, with the URLs that came back.

    uv run python -m bench.analysis.urls     writes results/analysis/setB_searches.csv

This is the evidence behind the retrieval and reading labels in setB_losses.csv. An empty row means a call for the
whole task or table batch; otherwise it is the table row the call was for.
"""
from __future__ import annotations

import csv
import json

from bench.model import RESULTS, ROOT, load_set_b

OUT = ROOT / "results" / "analysis" / "setB_searches.csv"
COLUMNS = ["effort", "task", "row", "tool", "query", "from_date", "to_date", "refused", "error", "urls"]


def main() -> None:
    rows_of = {t.id: t.gold.get("rows") for t in load_set_b()}
    out = []
    for line in (RESULTS / "setB-v2" / "runs.jsonl").read_text(encoding="utf-8").splitlines():
        run = json.loads(line)
        if run["agent"] != "linkup" or run["effort"] not in ("low", "medium"):
            continue
        for x in (ROOT / "traces" / f"{run['run_id']}.jsonl").read_text(encoding="utf-8").splitlines():
            e = json.loads(x)
            if e["kind"] == "tool_call":
                i, a = e.get("row_index"), e["args"]
                out.append([run["effort"], run["task_id"], "" if i is None else rows_of[run["task_id"]][i]["company"],
                            e["tool"], a.get("query") or a.get("url"), a.get("from_date"), a.get("to_date"),
                            e["refused"], e["error"], " ".join(e["urls"])])
    out.sort(key=lambda r: (r[0], r[1]))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(COLUMNS)
        w.writerows(out)
    bad = [r for r in out if "Invalid ISO date" in (r[8] or "")]
    print(f"{len(out)} calls -> {OUT.relative_to(ROOT).as_posix()}; refused {sum(bool(r[7]) for r in out)}; "
          f"failed on an invalid date {len(bad)} ({sum(r[0] == 'medium' for r in bad)} at medium)")


if __name__ == "__main__":
    main()
