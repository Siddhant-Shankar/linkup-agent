"""Command line: `lagent ping`, `lagent run`, `lagent task`."""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import os
import statistics
import sys
from pathlib import Path

from dotenv import load_dotenv

from .types import Effort, RunParams, schema_from_fields

ROOT = Path(__file__).resolve().parents[2]

TASK_SETS = {"A": ROOT / "00-problem-statement" / "sample_30_tasks.csv",
             "probe2": ROOT / "02-probes" / "probe2_tasks.jsonl"}


def load_tasks(set_name: str) -> list[dict]:
    if set_name not in TASK_SETS:
        raise KeyError(f"unknown task set {set_name!r}; choose from {sorted(TASK_SETS)}")
    path = TASK_SETS[set_name]
    if path.suffix == ".csv":
        with open(path, encoding="utf-8-sig", newline="") as fh:
            return [{k: (v or "") for k, v in row.items()} for row in csv.DictReader(fh)]
    with open(path, encoding="utf-8-sig") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def load_task(set_name: str, task_id: str) -> dict:
    for t in load_tasks(set_name):
        if str(t["id"]) == str(task_id):
            return t
    raise KeyError(f"task {task_id!r} not found in set {set_name!r}")


def fields_of(task: dict) -> list[str]:
    return [f.strip() for f in str(task.get("output_fields", "")).split(",") if f.strip()]


def params_for_task(task: dict, effort: str) -> RunParams:
    fields = fields_of(task)
    return RunParams(query=task["task"], effort=Effort(effort),
                     output_schema=schema_from_fields(fields) if fields else None)


def _short(text: str, n: int) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= n else text[:n] + "..."


def format_result(result: dict) -> str:
    out = result.get("output") or {}
    cites = result.get("citations") or {}
    lines = [f"run {result.get('id')}  status {result.get('status')}  stop {result.get('stopReason')}"]
    rows = [{"field": f, **c} for f, c in cites.items()]
    width = max([len(r["field"]) for r in rows] + [8])
    pad = " " * (2 + width + 2)
    for r in rows:
        value = r.get("value")
        shown = "null" if value is None else str(value)
        ftype = r.get("field_type")
        if ftype == "not_found":
            tag = f"[not_found] reason: {r.get('reason')}"
        else:
            tag = f"[{ftype}, {r.get('citation_status')}]"
        lines.append(f"  {r['field']:<{width}}  {shown}   {tag}")
        if r.get("url"):
            lines.append(f"{pad}{r['url']}")
        if r.get("quote"):
            lines.append(f'{pad}"{_short(r["quote"], 160)}"')
    for tl in (out.get("text") or "").splitlines():
        if tl.startswith("Note:"):
            lines.append("  note: " + tl[len("Note:"):].strip())
    c = result.get("costDollars") or {}
    u = result.get("usage") or {}
    b = result.get("budget") or {}
    secs = (result.get("timing") or {}).get("ms", 0) / 1000
    lines.append(f"cost ${c.get('total', 0):.4f} of ${b.get('capDollars', 0):g} cap "
                 f"(llm ${c.get('agentCompute', 0):.4f}, linkup ${c.get('search', 0):.4f}) | "
                 f"searches {u.get('searches', 0)}, fetches {b.get('fetches', 0)}, "
                 f"turns {b.get('turns', 0)} | {secs:.1f} s")
    lines.append(f"trace traces/{result.get('traceId')}.jsonl")
    return "\n".join(lines)


async def run_one(params: RunParams, out_dir: Path, cap: str | None = None, db=None) -> dict:
    from decimal import Decimal

    from . import agent
    from .recorder import JsonlRecorder, MultiSink

    with JsonlRecorder(out_dir) as rec:
        sink = MultiSink(rec, db) if db is not None else rec
        if cap is None:
            result = await agent.run(params, on_event=sink)
        else:
            result = await agent.run(params, on_event=sink, cap=Decimal(cap))
    if db is not None:
        run_uuid = db.record(result)
        if run_uuid is not None:
            print(f"db: recorded run {run_uuid}")
    return result


def _db_recorder():
    """A DbRecorder when DATABASE_URL is set (environment or .env), else None."""
    url = os.environ.get("DATABASE_URL")
    if not url:
        return None
    from .db.store import DbRecorder, agent_version
    return DbRecorder(url, origin="cli", agent_version=agent_version())


def _load_env() -> None:
    load_dotenv(ROOT / ".env")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")


async def _ping() -> int:
    from .config import TIERS, linkup_cost
    from .ledger import Ledger
    from .linkup import LinkupClient
    from .llm import LLM
    from .recorder import JsonlRecorder
    from .trace import Tracer, new_run_id
    from .types import Effort

    with JsonlRecorder(ROOT / "traces" / "tmp") as rec:
        tracer = Tracer(new_run_id(), rec, keep=True)
        ledger = Ledger(TIERS[Effort.LOW], tracer=tracer)
        llm = LLM(ledger, tracer)
        async with LinkupClient() as lk:
            assert ledger.admit_linkup("search") is None
            res = await lk.search("Anthropic headquarters city", max_results=3)
            tracer.emit("tool_call", tool="search", args={"query": "Anthropic headquarters city"},
                        urls=[h.url for h in res.hits], cost_usd=linkup_cost("search"), ms=res.ms)
        print(f"linkup search: {res.ms} ms, ${linkup_cost('search')}, {len(res.hits)} hits, top: {res.hits[0].url if res.hits else '-'}")
        resp = await llm.turn(model="claude-haiku-5-5", effort="low", max_tokens=200, purpose="ping",
                              messages=[{"role": "user", "content": "Reply with the single word: pong"}])
        ev = tracer.events[-1]  # the llm_call event
        text = " ".join(b.text for b in resp.content if b.type == "text")
        print(f"claude haiku: {text.strip()!r}, {ev['ms']} ms, ${ledger.llm_usd:.6f}, "
              f"{resp.usage.input_tokens} in / {resp.usage.output_tokens} out")
        print(f"total ${ledger.spent:.6f}; trace traces/tmp/{tracer.run_id}.jsonl")
    return 0


async def _batch(a, tasks: list[dict]) -> int:
    db = _db_recorder()
    try:
        return await _batch_run(a, tasks, db)
    finally:
        if db is not None:
            db.close()


async def _batch_run(a, tasks: list[dict], db) -> int:
    sem = asyncio.Semaphore(a.concurrency)
    out_path = Path(a.out) if a.out else None
    if out_path:
        out_path.parent.mkdir(parents=True, exist_ok=True)
    results: list[dict] = []

    async def one(t: dict) -> None:
        async with sem:
            try:
                res = await run_one(params_for_task(t, a.effort), Path(a.out_dir), db=db)
            except Exception as exc:  # keep the batch going
                print(f"task {t['id']} failed: {type(exc).__name__}: {exc}")
                return
        results.append(res)
        print(f"== task {t['id']} ({t.get('category', '')})")
        print(format_result(res))
        if out_path:
            row = {"task_id": t["id"], "set": a.set, "category": t.get("category"), "task": t["task"],
                   "effort": a.effort, "gold": t.get("gold"), "trap": t.get("trap"), "result": res}
            with open(out_path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    await asyncio.gather(*(one(t) for t in tasks))
    costs = [r["costDollars"]["total"] for r in results]
    secs = [r["timing"]["ms"] / 1000 for r in results]
    if results:
        print(f"summary: {len(results)}/{len(tasks)} tasks, total ${sum(costs):.4f}, "
              f"median ${statistics.median(costs):.4f}, max ${max(costs):.4f}, "
              f"median {statistics.median(secs):.1f} s")
    else:
        print(f"summary: 0/{len(tasks)} tasks finished")
    ok = len(results) == len(tasks) and all(r.get("status") == "completed" for r in results)
    return 0 if ok else 1


def _finish(result: dict, as_json: bool) -> int:
    print(format_result(result))
    if as_json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("status") == "completed" else 1


def _run_single(params: RunParams, a) -> int:
    db = _db_recorder()
    try:
        result = asyncio.run(run_one(params, Path(a.out_dir), a.cap, db=db))
    finally:
        if db is not None:
            db.close()
    return _finish(result, a.json)


def main(argv: list[str] | None = None) -> int:
    _load_env()
    ap = argparse.ArgumentParser(prog="lagent")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("ping", help="one Linkup search and one Haiku call, with latency and cost")
    efforts = [e.value for e in Effort]

    def common(p, effort_default):
        p.add_argument("--effort", choices=efforts, default=effort_default)
        p.add_argument("--out-dir", default=str(ROOT / "traces"), help="where traces are written")
        p.add_argument("--cap", help="lower $ cap for this run (testing); never above the tier's")

    p = sub.add_parser("run", help="run one query")
    p.add_argument("query", nargs="?")
    p.add_argument("--fields", help="comma-separated output fields")
    p.add_argument("--request", help="Exa-style request JSON file")
    p.add_argument("--json", action="store_true")
    common(p, None)
    p = sub.add_parser("task", help="run one benchmark task")
    p.add_argument("id")
    p.add_argument("--set", default="A", choices=sorted(TASK_SETS))
    p.add_argument("--json", action="store_true")
    common(p, "low")
    p = sub.add_parser("batch", help="run several tasks concurrently")
    p.add_argument("--set", default="A", choices=sorted(TASK_SETS))
    p.add_argument("--ids")
    p.add_argument("--concurrency", type=int, default=4)
    p.add_argument("--out")
    common(p, "low")
    a = ap.parse_args(argv)

    if a.cmd == "ping":
        return asyncio.run(_ping())
    if a.cmd == "run":
        if bool(a.query) == bool(a.request):
            ap.error("give exactly one of a query or --request")
        if a.request:
            req = json.loads(Path(a.request).read_text(encoding="utf-8"))
            params = RunParams.from_request(req)
            if a.effort:
                params.effort = Effort(a.effort)
        else:
            fields = [f.strip() for f in (a.fields or "").split(",") if f.strip()]
            params = RunParams(a.query, Effort(a.effort or "low"),
                               schema_from_fields(fields) if fields else None)
        return _run_single(params, a)
    if a.cmd == "task":
        try:
            task = load_task(a.set, a.id)
        except KeyError as exc:
            ap.error(str(exc.args[0]))
        return _run_single(params_for_task(task, a.effort), a)
    if a.cmd == "batch":
        tasks = load_tasks(a.set)
        if a.ids:
            wanted = [i.strip() for i in a.ids.split(",") if i.strip()]
            by_id = {str(t["id"]): t for t in tasks}
            missing = [i for i in wanted if i not in by_id]
            if missing:
                ap.error(f"unknown task ids in set {a.set}: {', '.join(missing)}")
            tasks = [by_id[i] for i in wanted]
        return asyncio.run(_batch(a, tasks))
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
