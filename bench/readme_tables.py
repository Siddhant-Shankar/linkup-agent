"""Fill the README's result tables from results/bench/*/summary*.json, so no number is typed by hand.

    uv run python -m bench.readme_tables          rewrite the blocks between <!-- table:NAME --> and <!-- /table -->
    uv run python -m bench.readme_tables --check  exit 1 if the README is out of date
"""
from __future__ import annotations

import json
import re
import sys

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


def tables() -> dict[str, str]:
    a1, a2 = groups("setA-v1/summary.json", "A"), groups("setA-v2/summary.json", "A")
    b = groups("setB-v2/summary_v2.json", "B")
    base = ["Tasks", "Fields right", "Wrong", "Blank", "Tasks fully right", "Total cost", "Cost per fully right task"]
    return {
        "set-a": by_effort(a1, base + ["Median time"]),
        "set-a-post-hoc": table([("Ours low, v1-frozen (headline)", a1[("linkup", "low")]),
                                 ("Ours low, v2-frozen (post-hoc)", a2[("linkup", "low")])], base[1:]),
        "set-b": by_effort(b, base + ["Accuracy, categories weighted equally", "Citation precision", "Median time"]),
        "set-b-categories": by_category(b),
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
