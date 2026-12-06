"""Resumable benchmark runner: our agent and Exa's Agent on the same tasks at the same effort.

uv run python -m bench.run --sweep NAME --sets A,B --agents linkup,exa --efforts low,medium,high
Output: results/bench/<sweep>/runs.jsonl, one record per run (the scorer uses the last per key).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import statistics
import subprocess
import sys
import time
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from dotenv import load_dotenv

import lagent.agent as lagent_agent
from lagent.config import EXA_PRICE, TIERS, table_cap
from lagent.recorder import JsonlRecorder, MultiSink
from lagent.types import Effort

from bench.exa import EXA_TIMEOUT_S, ExaClient
from bench.model import AGENTS, EFFORTS, RESULTS, ROOT, Task, load_tasks


def run_key(rec: dict) -> tuple:
    return (rec["set"], rec["task_id"], rec["agent"], rec["effort"])


def load_done(path: Path) -> set[tuple]:
    done: set[tuple] = set()
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                if rec.get("status") == "completed":
                    done.add(run_key(rec))
    return done


def worst_case(task: Task, agent: str, effort: str) -> Decimal:
    if agent == "exa":
        return EXA_PRICE[Effort(effort)]
    if (task.request.get("input") or {}).get("data"):
        return table_cap(effort)
    return TIERS[Effort(effort)].cap_usd


def git_version() -> str | None:
    try:
        out = subprocess.run(["git", "describe", "--tags", "--always", "--dirty"], cwd=ROOT,
                             capture_output=True, text=True, timeout=20)
        return (out.stdout.strip() or None) if out.returncode == 0 else None
    except Exception:
        return None


def _base(sweep: str, task: Task, agent: str, effort: str, request: dict, version: str | None) -> dict:
    return {"sweep": sweep, "set": task.set, "task_id": task.id, "category": task.category,
            "agent": agent, "effort": effort, "started_at": datetime.now(UTC).isoformat(),
            "ms": None, "status": "error", "stop_reason": None, "cost_usd": None, "structured": None,
            "text": None, "grounding": None, "citations": None, "run_id": None, "error": None,
            "request": request, "agent_version": version, "raw": None}


async def run_linkup(rec: dict, request: dict, recorder, db=None) -> None:
    t0 = time.perf_counter()
    try:
        res = await lagent_agent.run(request, on_event=MultiSink(recorder, db) if db else recorder)
    finally:
        rec["ms"] = int((time.perf_counter() - t0) * 1000)
    if db is not None:   # also into Postgres when DATABASE_URL is set (origin bench); never fails the run
        db.record(res)
    out = res.get("output") or {}
    rec.update(status=res.get("status"), stop_reason=res.get("stopReason"),
               cost_usd=(res.get("costDollars") or {}).get("total"),
               structured=out.get("structured"), text=out.get("text"), grounding=out.get("grounding"),
               citations=res.get("citations"), run_id=res.get("traceId"), error=res.get("error"))


async def run_exa(rec: dict, request: dict, effort: str, client) -> None:
    res = await client.run(request, effort, timeout_s=EXA_TIMEOUT_S[effort])
    run = res.get("run")
    rec["ms"] = res.get("ms")
    if run is None:
        rec.update(status="error", error=res.get("error"))
        return
    out = run.get("output") or {}
    status = "timed_out" if res.get("timed_out") else run.get("status")
    rec.update(status=status, stop_reason=run.get("stopReason"),
               cost_usd=(run.get("costDollars") or {}).get("total"),
               structured=out.get("structured"), text=out.get("text"), grounding=out.get("grounding"),
               run_id=run.get("id"), error=run.get("error") or res.get("error"), raw=run)


def print_plan(todo: list[tuple[Task, str, str]], skipped: int, total: Decimal) -> None:
    print(f"plan: {len(todo)} runs to do, {skipped} already completed")
    counts: dict[tuple, int] = {}
    for _, agent, effort in todo:
        counts[(agent, effort)] = counts.get((agent, effort), 0) + 1
    for (agent, effort), n in sorted(counts.items()):
        print(f"  {agent:7s} {effort:7s} {n}")
    print(f"worst-case cost: ${total:.3f}")


def print_summary(records: list[dict]) -> None:
    print("summary (this invocation):")
    groups: dict[tuple, list[dict]] = {}
    for r in records:
        groups.setdefault((r["agent"], r["effort"]), []).append(r)
    for (agent, effort), rs in sorted(groups.items()):
        done = sum(r["status"] == "completed" for r in rs)
        cost = sum(r["cost_usd"] or 0 for r in rs)
        ms = [r["ms"] for r in rs if r["ms"] is not None]
        med = int(statistics.median(ms)) if ms else 0
        print(f"  {agent:7s} {effort:7s} runs={len(rs)} completed={done} failed/timed_out={len(rs) - done} "
              f"cost=${cost:.4f} median_ms={med}")


async def sweep(name: str, tasks: list[Task], agents: list[str], efforts: list[str], *,
                out_dir: Path, traces_dir: Path, concurrency: int = 4, max_usd: float = 2.0,
                plan_only: bool = False) -> int:
    path = out_dir / "runs.jsonl"
    done = load_done(path)
    combos = [(t, a, e) for t in tasks for a in agents for e in efforts]
    todo = [c for c in combos if (c[0].set, c[0].id, c[1], c[2]) not in done]
    total = sum((worst_case(*c) for c in todo), Decimal(0))
    print_plan(todo, len(combos) - len(todo), total)
    if plan_only:
        return 0
    if total > Decimal(str(max_usd)):
        print(f"worst case ${total:.3f} exceeds --max-usd {max_usd}; nothing was run")
        return 2
    if not todo:
        return 0

    out_dir.mkdir(parents=True, exist_ok=True)
    version = git_version()
    recorder = JsonlRecorder(traces_dir) if any(a == "linkup" for _, a, _ in todo) else None
    db = None
    if recorder is not None and os.environ.get("DATABASE_URL"):
        from lagent.db.store import DbRecorder
        db = DbRecorder(os.environ["DATABASE_URL"], origin="bench", agent_version=version)
    client = ExaClient() if any(a == "exa" for _, a, _ in todo) else None
    sem = asyncio.Semaphore(max(1, concurrency))
    records: list[dict] = []
    fh = open(path, "a", encoding="utf-8")

    async def one(task: Task, agent: str, effort: str) -> None:
        request = {**task.request, "effort": effort}
        rec = _base(name, task, agent, effort, request, version)
        async with sem:
            t0 = time.perf_counter()
            try:
                if agent == "linkup":
                    await run_linkup(rec, request, recorder, db)
                else:
                    await run_exa(rec, request, effort, client)
            except Exception as e:
                rec.update(status="error", error=f"{type(e).__name__}: {e}"[:500])
                if rec["ms"] is None:
                    rec["ms"] = int((time.perf_counter() - t0) * 1000)
        fh.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
        fh.flush()
        records.append(rec)
        print(f"  {task.key:6s} {agent:7s} {effort:7s} {rec['status']}")

    try:
        await asyncio.gather(*(one(*c) for c in todo))
    finally:
        fh.close()
        if recorder:
            recorder.close()
        if db:
            db.close()
        if client:
            await client.aclose()
    print_summary(records)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="bench.run")
    ap.add_argument("--sweep", required=True)
    ap.add_argument("--sets", default="A,B")
    ap.add_argument("--agents", default=",".join(AGENTS))
    ap.add_argument("--efforts", default=",".join(EFFORTS))
    ap.add_argument("--ids", default=None)
    ap.add_argument("--concurrency", type=int, default=4)
    ap.add_argument("--max-usd", type=float, default=2.0)
    ap.add_argument("--plan-only", action="store_true")
    ap.add_argument("--out-dir", default=None, help="default results/bench/<sweep>")
    ap.add_argument("--traces-dir", default=None, help="default <repo>/traces")
    a = ap.parse_args(argv)
    load_dotenv(ROOT / ".env")
    split = lambda s: [x.strip() for x in s.split(",") if x.strip()]  # noqa: E731
    tasks = load_tasks(split(a.sets), split(a.ids) if a.ids else None)
    out_dir = Path(a.out_dir) if a.out_dir else RESULTS / a.sweep
    traces_dir = Path(a.traces_dir) if a.traces_dir else ROOT / "traces"
    return asyncio.run(sweep(a.sweep, tasks, split(a.agents), split(a.efforts), out_dir=out_dir,
                             traces_dir=traces_dir, concurrency=a.concurrency, max_usd=a.max_usd,
                             plan_only=a.plan_only))


if __name__ == "__main__":
    sys.exit(main())
