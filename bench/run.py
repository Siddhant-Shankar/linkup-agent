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

from bench.exa import EXA_TIMEOUT_S, ExaKeys, redact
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


def load_held(path: Path) -> set[tuple]:
    """Exa runs whose last record may already have been billed: not started again without --retry-unknown."""
    last: dict[tuple, dict] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                last[run_key(rec)] = rec
    return {k for k, r in last.items() if r.get("billing") in ("billed", "unknown") and r["status"] != "completed"}


def load_open(started: Path, runs: Path) -> dict[tuple, dict]:
    """Exa runs that were started but have no record yet (the sweep was interrupted): pick them up again."""
    if not started.exists():
        return {}
    recorded = {json.loads(x).get("run_id") for x in runs.read_text(encoding="utf-8").splitlines() if x.strip()} \
        if runs.exists() else set()
    rows = [json.loads(x) for x in started.read_text(encoding="utf-8").splitlines() if x.strip()]
    return {run_key(r): r for r in rows if r["run_id"] not in recorded}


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
            "request": request, "agent_version": version, "raw": None,
            "exa_key": None, "billing": None}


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


def _exa_ms(run: dict) -> int | None:
    """Exa's own created-to-completed time, for a run picked up after an interruption."""
    try:
        a, b = (datetime.fromisoformat(run[k].replace("Z", "+00:00")) for k in ("createdAt", "completedAt"))
        return int((b - a).total_seconds() * 1000)
    except (KeyError, AttributeError, TypeError, ValueError):
        return None


async def run_exa(rec: dict, request: dict, effort: str, client, on_created=None, attach_id: str | None = None) -> None:
    """Fills rec. rec["billing"]: billed, not_billed or unknown, so a retry never pays twice unnoticed."""
    res = await client.run(request, effort, timeout_s=EXA_TIMEOUT_S[effort], on_created=on_created,
                           attach_id=attach_id)
    run, why = res.get("run"), res.get("why")
    rec["ms"] = _exa_ms(run or {}) if attach_id else res.get("ms")
    if run is None:
        rec.update(status=why or "error", error=res.get("error"),
                   billing="unknown" if why == "create_unknown" else "not_billed",
                   cost_usd=None if why == "create_unknown" else 0.0)
        return
    out = run.get("output") or {}
    status = "timed_out" if res.get("timed_out") else run.get("status")
    rec.update(status=status, stop_reason=run.get("stopReason"),
               cost_usd=(run.get("costDollars") or {}).get("total"),
               structured=out.get("structured"), text=out.get("text"), grounding=out.get("grounding"),
               run_id=run.get("id"), error=run.get("error") or res.get("error"), raw=run)
    cost = rec["cost_usd"]
    rec["billing"] = "unknown" if cost is None else "billed" if cost > 0 else "not_billed"
    if why == "out_of_credit":
        rec["status"] = "out_of_credit"


def print_plan(todo: list[tuple[Task, str, str]], skipped: int, total: Decimal, held: int = 0) -> None:
    print(f"plan: {len(todo)} runs to do, {skipped} already completed")
    if held:
        print(f"  {held} Exa runs held back: an earlier attempt may have been billed (--retry-unknown reruns them)")
    counts: dict[tuple, int] = {}
    for _, agent, effort in todo:
        counts[(agent, effort)] = counts.get((agent, effort), 0) + 1
    for (agent, effort), n in sorted(counts.items()):
        print(f"  {agent:7s} {effort:7s} {n}")
    exa = sum((worst_case(*c) for c in todo if c[1] == "exa"), Decimal(0))
    print(f"worst-case cost: ${total:.3f} (exa ${exa:.3f}, ours at most ${total - exa:.3f})")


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
                plan_only: bool = False, retry_unknown: bool = False) -> int:
    path = out_dir / "runs.jsonl"
    done = load_done(path)
    combos = [(t, a, e) for t in tasks for a in agents for e in efforts]
    def key(c) -> tuple:
        return (c[0].set, c[0].id, c[1], c[2])

    started_path = out_dir / "exa_started.jsonl"
    open_runs = load_open(started_path, path)
    held = set() if retry_unknown else load_held(path) - done - set(open_runs)
    todo = [c for c in combos if key(c) not in done and key(c) not in held]
    total = sum((worst_case(*c) for c in todo), Decimal(0))
    print_plan(todo, sum(key(c) in done for c in combos), total, sum(key(c) in held for c in combos))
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
    keys = ExaKeys() if any(a == "exa" for _, a, _ in todo) else None
    stopped = False   # every Exa key is out of credit: start nothing more, for either agent
    sem = asyncio.Semaphore(max(1, concurrency))
    records: list[dict] = []
    fh = open(path, "a", encoding="utf-8")

    def save(rec: dict) -> None:
        fh.write(redact(json.dumps(rec, ensure_ascii=False, default=str)) + "\n")
        fh.flush()
        records.append(rec)
        print(f"  {rec['set']}:{rec['task_id']:4s} {rec['agent']:7s} {rec['effort']:7s} {rec['status']}")

    async def exa_with_keys(task: Task, effort: str, request: dict) -> None:
        """One Exa task: switch key and retry only when the empty key's attempt was not billed."""
        nonlocal stopped
        while True:
            rec = _base(name, task, "exa", effort, request, version)
            was_open = open_runs.pop(run_key(rec), None)
            key_name = was_open["exa_key"] if was_open else keys.current()
            if key_name is None:
                stopped = True
                return
            rec["exa_key"] = key_name

            def on_created(run_id: str) -> None:
                with open(started_path, "a", encoding="utf-8") as sh:
                    sh.write(json.dumps({k: rec[k] for k in ("set", "task_id", "agent", "effort", "exa_key")}
                                        | {"run_id": run_id}) + "\n")

            t0 = time.perf_counter()
            try:
                await run_exa(rec, request, effort, keys.clients[key_name], on_created,
                              was_open["run_id"] if was_open else None)
            except Exception as e:
                rec.update(status="error", error=redact(f"{type(e).__name__}: {e}")[:500], billing="unknown",
                           ms=int((time.perf_counter() - t0) * 1000))
            save(rec)
            if rec["status"] != "out_of_credit":
                return
            if key_name not in keys.empty:
                keys.mark_empty(key_name)
                print(f"  {key_name} is out of credit; next runs use {keys.current() or 'no key: all are empty'}")
            stopped = keys.current() is None
            if stopped or rec["billing"] != "not_billed":
                return

    async def one(task: Task, agent: str, effort: str) -> None:
        request = {**task.request, "effort": effort}
        if agent == "exa":
            async with sem:
                if not stopped:
                    await exa_with_keys(task, effort, request)
            return
        async with sem:
            if stopped:
                return
            rec = _base(name, task, agent, effort, request, version)
            t0 = time.perf_counter()
            try:
                await run_linkup(rec, request, recorder, db)
            except Exception as e:
                rec.update(status="error", error=f"{type(e).__name__}: {e}"[:500])
                if rec["ms"] is None:
                    rec["ms"] = int((time.perf_counter() - t0) * 1000)
        save(rec)

    try:
        await asyncio.gather(*(one(*c) for c in todo))
    finally:
        fh.close()
        if recorder:
            recorder.close()
        if db:
            db.close()
        if keys:
            await keys.aclose()
    print_summary(records)
    if stopped:
        print("stopped: every Exa key is out of credit; rerun the same command to continue")
        return 3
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
    ap.add_argument("--retry-unknown", action="store_true",
                    help="also rerun Exa runs whose failed attempt was, or may have been, billed")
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
                             plan_only=a.plan_only, retry_unknown=a.retry_unknown))


if __name__ == "__main__":
    sys.exit(main())
