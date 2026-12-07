"""Fill the README's result tables from results/bench/*/summary*.json, and its causes table from
results/analysis/setB_losses.csv (bench.analysis.lost), so no number is typed by hand.

    uv run python -m bench.readme_tables          rewrite the blocks between <!-- table:NAME --> and <!-- /table -->
    uv run python -m bench.readme_tables --check  exit 1 if the README is out of date
"""
from __future__ import annotations

import csv
import json
import re
import sys
from collections import Counter

from bench.model import RESULTS, ROOT

README = ROOT / "README.md"
NAMES = {"exa": "Exa", "linkup": "Ours"}


def groups(path: str, set_name: str) -> dict[tuple[str, str], dict]:
    s = json.loads((RESULTS / path).read_text(encoding="utf-8"))
    return {(g["agent"], g["effort"]): g for g in s["sets"][set_name]}


def _usd(v: float, n: int = 3) -> str:
    return f"${v:.{n}f}"


ROWS = {
    "Tasks": lambda g: str(g["tasks"]),
    "Fields right": lambda g: f"{g['right']} of {g['fields']}" + (f" (+{g['partial']} partial)" if g["partial"] else ""),
    "Wrong": lambda g: str(g["wrong"]),
    "Blank": lambda g: str(g["blank"]),
    "Tasks fully right": lambda g: f"{g['tasks_right']} of {g['tasks']}",
    "Accuracy, categories weighted equally": lambda g: f"{g['unweighted_accuracy']:.3f}",
    "Total cost": lambda g: _usd(g["cost_usd"], 2),
    "Cost per fully right task": lambda g: _usd(g["cost_per_correct_task"]),
    "Citation precision": lambda g: f"{g['citation_precision']:.3f}",
    "Median time": lambda g: f"{g['latency_median_ms'] / 1000:.1f} s",
    "p90 time": lambda g: f"{g['latency_p90_ms'] / 1000:.1f} s",
}


def table(cols: list[tuple[str, dict]], rows: list[str]) -> str:
    out = ["| | " + " | ".join(h for h, _ in cols) + " |", "|---" * (len(cols) + 1) + "|"]
    return "\n".join(out + [f"| {r} | " + " | ".join(ROWS[r](g) for _, g in cols) + " |" for r in rows])


def by_effort(gs: dict, rows: list[str]) -> str:
    return table([(f"{NAMES[a]} {e}", gs[(a, e)]) for e in ("low", "medium", "high") for a in ("exa", "linkup")], rows)


def by_category(gs: dict) -> str:
    cols = [(a, e) for e in ("low", "medium") for a in ("exa", "linkup")]
    out = ["| Fields right | " + " | ".join(f"{NAMES[a]} {e}" for a, e in cols) + " |", "|---" * (len(cols) + 1) + "|"]
    for c in gs[cols[0]]["categories"]:
        cells = [gs[k]["categories"][c] for k in cols]
        out.append(f"| {c.replace('_', ' ')} ({cells[0]['tasks']} tasks) | " +
                   " | ".join(f"{x['right']} of {x['fields']}" for x in cells) + " |")
    return "\n".join(out)


# cause in setB_losses.csv -> (what the README calls it, the change it suggests)
CAUSES = {
    "check": ("Our citation check rejected a right answer",
              'Accept category words and ordinals by meaning ("third quarter" = Q3), and check each part of a combined value separately'),
    "stale": ("Stale latest period or funding round",
              "Search each company's latest release by name and date, and let a newer period replace the batch search's older cells"),
    "budget": ("The table budget ran out before the row was researched",
               "Fill a column missing in many rows with one more batch search before running rows one by one"),
    "source": ("The page we used had another value or less detail than the key", "None planned"),
    "meaning": ("Wrong person, definition or premise", "None planned"),
    "key": ("Our key is wrong or in doubt", "See corrected keys above and B21 below"),
    "report": ("Written report scored 0", "Write reports in a separate step and check their claims one by one"),
}


def causes() -> str:
    with open(ROOT / "results" / "analysis" / "setB_losses.csv", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    out = ["| | Cause | Low | Medium | Total | Label | Next change |", "|---" * 7 + "|"]
    for i, (c, n) in enumerate(Counter(r["cause"] for r in rows).most_common(), 1):
        mine = [r for r in rows if r["cause"] == c]
        effort, label = Counter(r["effort"] for r in mine), Counter(r["label"] for r in mine).most_common()
        labels = label[0][0] if len(label) == 1 else ", ".join(f"{k} {v}" for k, v in label)
        out.append(f"| {i} | {CAUSES[c][0]} | {effort['low']} | {effort['medium']} | {n} | {labels} | {CAUSES[c][1]} |")
    effort, label = Counter(r["effort"] for r in rows), Counter(r["label"] for r in rows).most_common()
    out.append(f"| | All lost fields | {effort['low']} | {effort['medium']} | {len(rows)} | "
               + ", ".join(f"{k} {v}" for k, v in label) + " | |")
    return "\n".join(out)


def corrected() -> str:
    g = json.loads((ROOT / "results" / "analysis" / "setB_corrected.json").read_text(encoding="utf-8"))
    out = ["| | Fields right, frozen | Fields right, corrected | Wrong, frozen | Wrong, corrected |", "|---" * 5 + "|"]
    for e in ("low", "medium"):
        for a in ("exa", "linkup"):
            f, c = g[f"{a} {e}"]["frozen"], g[f"{a} {e}"]["corrected"]
            out.append(f"| {NAMES[a]} {e} | {f['right']} of {f['fields']} | {c['right']} of {c['fields']} | {f['wrong']} | {c['wrong']} |")
    return "\n".join(out)


def tables() -> dict[str, str]:
    a1 = groups("setA-v1/summary.json", "A")
    like1, like2 = groups("setA-v1/summary_v2.json", "A"), groups("setA-v2/summary_v2.json", "A")   # both with check v2
    b = groups("setB-v2/summary_v2.json", "B")
    base = ["Tasks", "Fields right", "Wrong", "Blank", "Tasks fully right", "Total cost", "Cost per fully right task"]
    return {
        "set-a": by_effort(a1, base + ["Median time", "p90 time"]),
        "set-a-post-hoc": table([("Ours low, `v1-frozen` runs", like1[("linkup", "low")]),
                                 ("Ours low, `v2-frozen` runs", like2[("linkup", "low")])], base[1:]),
        "set-b": by_effort(b, base + ["Accuracy, categories weighted equally", "Citation precision", "Median time", "p90 time"]),
        "set-b-categories": by_category(b),
        "set-b-corrected": corrected(),
        "set-b-causes": causes(),
    }


def fill(text: str) -> str:
    for name, body in tables().items():
        pat = re.compile(rf"(<!-- table:{re.escape(name)} -->\n).*?(<!-- /table -->)", re.S)
        text, n = pat.subn(lambda m: f"{m[1]}{body}\n{m[2]}", text)
        if n != 1:
            raise SystemExit(f"README.md needs exactly one table:{name} block, found {n}")
    return text


def main() -> int:
    old = README.read_text(encoding="utf-8")
    new = fill(old)
    if "--check" in sys.argv:
        print("up to date" if new == old else "README tables are out of date")
        return int(new != old)
    README.write_text(new, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
