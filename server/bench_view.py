"""GET /bench: numbers from results/bench/*/summary*.json, words from README.md. No figure is typed here."""
from __future__ import annotations

import re
from functools import lru_cache

from bench.readme_tables import README, groups

# The same files the README's headline tables are built from (bench/readme_tables.py).
SETS = (
    {"id": "A", "file": "setA-v1/summary.json", "agentVersion": "v1-frozen",
     "about": "Linkup’s 30 sample tasks, unchanged."},
    {"id": "B", "file": "setB-v2/summary_v2.json", "agentVersion": "v2-frozen",
     "about": "30 tasks we wrote, mostly tables. Neither agent had seen them."},
)
_KEYS = {"agent": "agent", "effort": "effort", "tasks": "tasks", "fields": "fields", "right": "right",
         "partial": "partial", "wrong": "wrong", "blank": "blank", "tasks_right": "tasksRight",
         "cost_usd": "costUsd", "cost_per_correct_task": "costPerCorrect",
         "latency_median_ms": "medianMs", "latency_p90_ms": "p90Ms"}


def _plain(md: str) -> str:
    md = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", md)
    return md.replace("`", "").replace("**", "").strip()


def _group(g: dict) -> dict:
    """One agent at one effort, with its score on the questions that have no answer."""
    none = g["categories"]["unanswerable"]
    return {**{new: g[old] for old, new in _KEYS.items()},
            "unanswerable": {"right": none["right"], "fields": none["fields"]}}


def _section(text: str, heading: str) -> str:
    m = re.search(rf"^## {re.escape(heading)}\n(.*?)(?=^## |\Z)", text, re.S | re.M)
    if not m:
        raise ValueError(f"README.md has no section {heading!r}")
    return m[1]


def _losses(section: str) -> list[dict]:
    """The numbered rows of the causes table: | 1 | cause | low | medium | total | label | next change |"""
    out = []
    for line in section.splitlines():
        c = [x.strip() for x in line.strip().strip("|").split("|")]
        if len(c) == 7 and c[0].isdigit():
            out.append({"cause": _plain(c[1]), "low": int(c[2]), "medium": int(c[3]), "fields": int(c[4])})
    return out


@lru_cache(maxsize=1)
def bench_view() -> dict:
    text = README.read_text(encoding="utf-8")
    sets = []
    for s in SETS:
        gs = groups(s["file"], s["id"])
        sets.append({"id": s["id"], "about": s["about"], "agentVersion": s["agentVersion"], "source": f"results/bench/{s['file']}",
                     "groups": [_group(gs[(a, e)])
                                for e in ("low", "medium", "high") for a in ("exa", "linkup") if (a, e) in gs]})
    intro = re.search(r"^# [^\n]+\n+(?:> [^\n]*\n+)*([^\n#][^\n]+)", text, re.M)
    win = _section(text, "Where we win")
    times = re.search(r"^Exa is faster at medium on Set B.*$", text, re.M)   # the tables' times include our polling
    return {"headline": _plain(intro[1]) if intro else "",
            "timeNote": _plain(times[0]) if times else "",
            "sets": sets,
            "win": {"intro": _plain(win.strip().split("\n\n")[0]),
                    "points": [_plain(ln[2:]) for ln in win.splitlines() if ln.startswith("- ")]},
            "lose": _losses(_section(text, "Why we lost Set B"))}
