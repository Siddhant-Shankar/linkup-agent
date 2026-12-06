"""M5 done-when: run the 20-row probe-2 table once and score it against the reference answers.

    uv run python bench/table_m5.py [--effort low] [--out results/m5_table_low.json]
    uv run python bench/table_m5.py --score-only results/m5_table_low.json

A cell is right when it contains an accepted value (case and accents ignored); co-CEO cells
("A+B" in the reference) need both surnames. A row is right when all three cells are right.
Null cells are counted apart from wrong ones.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REQ = ROOT / "examples" / "table_probe2_20.json"
REF = ROOT / "examples" / "table_probe2_20_reference.json"


def fold(s) -> str:
    s = unicodedata.normalize("NFKD", str(s)).lower()
    return "".join(c for c in s if not unicodedata.combining(c))


def cell_right(value, accepted: list) -> bool:
    if value is None:
        return False
    v = fold(value)
    for a in accepted:
        if isinstance(a, int):
            if str(a) == v.strip():
                return True
        elif all(fold(part) in v for part in a.split("+")):
            return True
    return False


def score(result: dict) -> dict:
    ref = json.loads(REF.read_text(encoding="utf-8"))["rows"]
    rows = result["output"]["structured"]["rows"]
    cites = result["citations"]
    out = {"rows": len(rows), "rows_right": 0, "cells": 0, "right": 0, "wrong": 0, "null": 0,
           "unverified_non_null": 0, "misses": []}
    for i, row in enumerate(rows):
        acc = ref[row["company"]]
        ok_row = True
        for col, accepted in acc.items():
            out["cells"] += 1
            v = row.get(col)
            c = cites.get(f"rows[{i}].{col}") or {}
            if v is not None and c.get("citation_status") != "verified":
                out["unverified_non_null"] += 1
            if v is None:
                out["null"] += 1
                ok_row = False
                out["misses"].append(f"{row['company']}.{col}: null ({c.get('reason')})")
            elif cell_right(v, accepted):
                out["right"] += 1
            else:
                out["wrong"] += 1
                ok_row = False
                out["misses"].append(f"{row['company']}.{col}: {v!r} (accepted {accepted})")
        out["rows_right"] += ok_row
    t = result.get("table") or {}
    out["cost"] = result["costDollars"]["total"]
    out["cap"] = t.get("capDollars")
    out["exa_price"] = t.get("exaPriceDollars")
    out["stats"] = {k: t.get(k) for k in ("batchFilled", "gapRows", "gapFilled", "skippedRows",
                                          "batchUsd", "gapUsd")}
    out["seconds"] = result["timing"]["ms"] / 1000
    return out


async def run(effort: str) -> dict:
    sys.path.insert(0, str(ROOT / "src"))
    from dotenv import load_dotenv

    from lagent import agent
    from lagent.recorder import JsonlRecorder

    load_dotenv(ROOT / ".env")
    req = json.loads(REQ.read_text(encoding="utf-8"))
    req["effort"] = effort
    with JsonlRecorder(ROOT / "traces") as rec:
        return await agent.run(req, on_event=rec)


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--effort", default="low")
    ap.add_argument("--out")
    ap.add_argument("--score-only")
    a = ap.parse_args()
    if a.score_only:
        result = json.loads(Path(a.score_only).read_text(encoding="utf-8"))
    else:
        result = asyncio.run(run(a.effort))
        out = Path(a.out or ROOT / "results" / f"m5_table_{a.effort}.json")
        out.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"result: {out}  trace: traces/{result['traceId']}.jsonl  "
              f"status {result['status']}  stop {result['stopReason']}")
    s = score(result)
    print(json.dumps({k: v for k, v in s.items() if k != "misses"}, indent=1))
    for m in s["misses"]:
        print("  miss:", m)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
