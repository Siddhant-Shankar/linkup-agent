"""Benchmark data shapes shared by the runner, the scorer and the judge (decision 32).

- Task: one benchmark task from Set A (their 30, CSV + dated gold) or Set B (ours, JSONL).
- A run record: one line of results/bench/<sweep>/runs.jsonl, one per (set, task, agent, effort).
- Fields: what gets scored. flatten_gold() turns a task's gold into one entry per scored field.
"""
from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SET_A_TASKS = ROOT / "00-problem-statement" / "sample_30_tasks.csv"
SET_A_GOLD = ROOT / "02-probes" / "gold_setA.jsonl"
SET_B = ROOT / "bench" / "set_b.jsonl"
RESULTS = ROOT / "results" / "bench"

AGENTS = ("linkup", "exa")
EFFORTS = ("low", "medium", "high")


@dataclass
class Task:
    set: str                          # "A" or "B"
    id: str                           # "1".."30" for A, "B01".."B30" for B
    category: str
    scoring: str                      # "fields" | "table" | "list" | "fields+rubric"
    request: dict                     # Exa's request shape: query, outputSchema, input?
    gold: dict                        # same shape as output.structured
    gold_meta: dict = field(default_factory=dict)   # per field: accept, expected_type, source, quote...
    rubric: list[dict] | None = None  # deep research: [{id, point, weight, ...}]
    as_of: str | None = None
    volatile: bool = False
    trap: str | None = None

    @property
    def key(self) -> str:
        return f"{self.set}:{self.id}"

    @property
    def table_key(self) -> str | None:
        """The identity column of a table task's rows (e.g. "company"), else None."""
        rows = (self.request.get("input") or {}).get("data")
        if not rows:
            return None
        items = (((self.request.get("outputSchema") or {}).get("properties") or {}).get("rows") or {}).get("items") or {}
        props = list((items.get("properties") or {}))
        for p in props:
            if p in rows[0]:
                return p
        return None


def _schema_from_fields(fields: list[str]) -> dict:
    return {"type": "object", "properties": {f: {"type": ["string", "null"]} for f in fields},
            "required": list(fields), "additionalProperties": False}


def load_set_a() -> list[Task]:
    gold = {str(g["id"]): g for g in map(json.loads, SET_A_GOLD.read_text(encoding="utf-8").splitlines()) if g}
    out = []
    with open(SET_A_TASKS, encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            fields = [f.strip() for f in row["output_fields"].split(",") if f.strip()]
            g = gold[row["id"]]
            values, meta = {}, {}
            for f in fields:
                v, notes = g["gold"].get(f), g.get("trap")
                if isinstance(v, str) and v.startswith("AMBIGUOUS"):
                    # Task 16: the gold note says an honest "unclear" scores, so the key is not-found.
                    notes, v = f"{v}. {notes}", None
                meta[f] = {"expected_type": "not_found" if v is None else "sourced"}
                if (g.get("accept") or {}).get(f):
                    meta[f]["accept"] = g["accept"][f]
                if notes:
                    meta[f]["notes"] = f"About the whole task (known wrong answers and tolerances): {notes}"
                values[f] = v
            out.append(Task(set="A", id=row["id"], category=row["category"], scoring="fields",
                            request={"query": row["task"], "outputSchema": _schema_from_fields(fields)},
                            gold=values, gold_meta=meta,
                            as_of=g.get("as_of"), trap=g.get("trap")))
    return out


def load_set_b() -> list[Task]:
    out = []
    for line in SET_B.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        t = json.loads(line)
        out.append(Task(set="B", id=t["id"], category=t["category"], scoring=t["scoring"],
                        request=t["request"], gold=t["gold"], gold_meta=t.get("gold_meta") or {},
                        rubric=t.get("rubric"), as_of=t.get("as_of"), volatile=bool(t.get("volatile")),
                        trap=t.get("trap")))
    return out


def load_tasks(sets: list[str], ids: list[str] | None = None) -> list[Task]:
    tasks: list[Task] = []
    if "A" in sets:
        tasks += load_set_a()
    if "B" in sets:
        tasks += load_set_b()
    if ids:
        wanted = set(ids)
        tasks = [t for t in tasks if t.id in wanted or t.key in wanted]
    return tasks


@dataclass
class GoldField:
    """One scored unit. path: "ceo", "rows[Back Market].ceo", "items", "report"."""

    path: str
    kind: str                 # "scalar" | "cell" | "list" | "rubric"
    gold: Any                 # None means the right answer is "not found"
    meta: dict                # accept, expected_type, ...
    row_key: str | None = None
    column: str | None = None


def flatten_gold(task: Task) -> list[GoldField]:
    """Cells whose meta says "scored": false were dropped from the key (weak sources) and are skipped.

    Set B writes a cell's meta in one of two ways: gold_meta["rows"][company][column], or
    gold_meta["rows[0].column"].
    """
    out: list[GoldField] = []
    key = task.table_key
    if key:
        meta_rows = (task.gold_meta.get("rows") or {})
        for i, row in enumerate(task.gold.get("rows") or []):
            rk = str(row[key])
            for col, val in row.items():
                if col == key:
                    continue
                meta = (meta_rows.get(rk) or {}).get(col) or task.gold_meta.get(f"rows[{i}].{col}") or {}
                if meta.get("scored") is False:
                    continue
                out.append(GoldField(path=f"rows[{rk}].{col}", kind="cell", gold=val, meta=meta,
                                     row_key=rk, column=col))
        return out
    for name, val in task.gold.items():
        meta = task.gold_meta.get(name) or {}
        if task.rubric and name == "report":
            out.append(GoldField(path=name, kind="rubric", gold=None, meta={"rubric": task.rubric}))
        elif isinstance(val, list):
            out.append(GoldField(path=name, kind="list", gold=val, meta=meta))
        else:
            out.append(GoldField(path=name, kind="scalar", gold=val, meta=meta))
    return out


def expected_type(f: GoldField) -> str:
    if f.kind == "rubric":
        return "sourced"
    return (f.meta or {}).get("expected_type") or ("not_found" if f.gold is None else "sourced")
