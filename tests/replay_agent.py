"""A stand-in for lagent.agent.run that replays recorded benchmark runs. No network, no spend.

    uv run python -m tests.replay_agent     serves the demo on port 7860 with demo key "replay"

A query that matches a recorded run gets that run; any other query gets the recorded run of the same
shape (table or fields). Costs and times shown are the recorded ones.
"""
from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

from lagent.trace import new_run_id
from lagent.types import RunParams

ROOT = Path(__file__).resolve().parents[1]
FIELDS, TABLE = ("setA-v2", "1", "low"), ("setB-v2", "B07", "low")


def recorded(sweep: str) -> list[dict]:
    lines = (ROOT / "results" / "bench" / sweep / "runs.jsonl").read_text(encoding="utf-8").splitlines()
    return [r for r in map(json.loads, lines) if r["agent"] == "linkup"]


def pick(params: RunParams) -> dict:
    runs = [(s, r) for s in ("setA-v2", "setB-v2") for r in recorded(s)]
    query = params.query.replace("’", "'")   # the app's examples use typographic quotes
    same = [r for _, r in runs if r["request"]["query"].replace("’", "'") == query]
    if same:
        return next((r for r in same if r["effort"] == params.effort.value), same[0])
    want = TABLE if params.input_data else FIELDS
    return next(r for s, r in runs if (s, str(r["task_id"]), r["effort"]) == want)


def replayer(delay: float = 0.0):
    """delay: seconds between events, so a person can watch the live progress."""

    async def run(params: RunParams, on_event=None, *, cap=None) -> dict:
        rec = pick(params)
        run_id, created = new_run_id(), datetime.now(UTC).isoformat()
        trace = (ROOT / "traces" / f"{rec['run_id']}.jsonl").read_text(encoding="utf-8").splitlines()
        for line in trace:
            if not line.strip():
                continue
            on_event({**json.loads(line), "run_id": run_id, "ts": datetime.now(UTC).isoformat()})
            await asyncio.sleep(delay)
        request = {**rec["request"], "query": params.query, "effort": params.effort.value}
        citations = rec["citations"]
        if params.input_data:   # the recorded rows, as many as were asked for
            params.input_data = rec["request"]["input"]["data"][:len(params.input_data)]
            request["input"] = {"data": params.input_data}
            citations = {k: c for k, c in citations.items() if int(k[k.index("[") + 1:k.index("]")]) < len(params.input_data)}
        return {"id": run_id, "status": rec["status"], "stopReason": rec["stop_reason"], "createdAt": created,
                "completedAt": datetime.now(UTC).isoformat(), "request": request, "error": rec["error"],
                "output": {"text": rec["text"], "structured": rec["structured"], "grounding": rec["grounding"]},
                "costDollars": {"total": rec["cost_usd"]}, "citations": citations,
                "timing": {"ms": rec["ms"]}, "budget": {}}

    return run


if __name__ == "__main__":
    import sys

    import uvicorn

    from server.app import create_app
    from server.settings import Settings

    port = int(sys.argv[1]) if len(sys.argv) > 1 else 7860
    uvicorn.run(create_app(Settings(demo_key="replay"), replayer(delay=0.6)), port=port)
