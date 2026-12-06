"""Throwaway probe, not the real agent.

Runs their 30 sample tasks two ways on Linkup:
  1. index:  one raw Linkup /search (standard, searchResults) per task, top results saved.
  2. agent:  a minimal Claude Haiku 5.5 tool loop (low effort) whose only web tools are
             Linkup /search and /fetch. Caps: 3 searches, 2 fetches, 5 model turns.
Writes JSONL next to this file. Keys come from ../.env (LINKUP_API_KEY, ANTHROPIC_API_KEY).

Usage:  uv run --with anthropic --with httpx --with python-dotenv python 02-probes/probe_linkup.py [--only index|agent] [--ids 1,2,3]
"""
import argparse, csv, json, os, time, concurrent.futures as cf
from datetime import date
from pathlib import Path

import httpx
from anthropic import Anthropic
from dotenv import load_dotenv

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
load_dotenv(ROOT / ".env")
LINKUP = "https://api.linkup.so/v1"
LK = {"Authorization": f"Bearer {os.environ['LINKUP_API_KEY']}", "Content-Type": "application/json"}
MODEL = "claude-haiku-5-5"
PRICE_IN, PRICE_OUT = 0.10 / 1e6, 0.50 / 1e6          # Haiku 5.5, prompts < 100K tokens
PRICE_SEARCH, PRICE_FETCH = 0.005, 0.001               # Linkup standard searchResults / fetch no-JS
MAX_SEARCH, MAX_FETCH, MAX_TURNS = 3, 2, 5
TODAY = date.today().isoformat()
http = httpx.Client(timeout=60)
claude = Anthropic()


def linkup_search(q: str, n: int = 8):
    r = http.post(f"{LINKUP}/search", headers=LK,
                  json={"q": q, "depth": "standard", "outputType": "searchResults"})
    r.raise_for_status()
    res = r.json().get("results", [])[:n]
    return [{"name": x.get("name"), "url": x.get("url"), "content": (x.get("content") or "")[:1200]} for x in res]


def linkup_fetch(url: str):
    r = http.post(f"{LINKUP}/fetch", headers=LK, json={"url": url, "renderJs": False})
    r.raise_for_status()
    return (r.json().get("markdown") or "")[:12000]


def load_tasks():
    with open(ROOT / "00-problem-statement" / "sample_30_tasks.csv", encoding="utf-8") as f:
        return [dict(r, id=int(r["id"])) for r in csv.DictReader(f)]


# ---------- probe 1: raw index ----------
def index_probe(t):
    t0 = time.time()
    try:
        res = linkup_search(t["task"], n=10)
        err = None
    except Exception as e:  # noqa: BLE001
        res, err = [], repr(e)
    return {"id": t["id"], "query": t["task"], "results": res, "error": err,
            "latency_s": round(time.time() - t0, 2), "cost_usd": PRICE_SEARCH}


# ---------- probe 3: minimal agent ----------
def tools_for(fields):
    props = {f: {"type": ["string", "null"]} for f in fields}
    cites = {f: {"type": "object", "properties": {"url": {"type": ["string", "null"]}, "quote": {"type": ["string", "null"]}},
                 "required": ["url", "quote"], "additionalProperties": False} for f in fields}
    return [
        {"name": "linkup_search", "description": "Web search via Linkup. Returns top results with url and text snippet. Write the query in the task's language.",
         "input_schema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}},
        {"name": "linkup_fetch", "description": "Fetch a URL already seen in search results and return its page text (markdown).",
         "input_schema": {"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]}},
        {"name": "submit_answer", "strict": True,
         "description": "Submit the final answer. Every field gets a value or null; every non-null value gets the URL it came from and a short verbatim quote from that page.",
         "input_schema": {"type": "object", "additionalProperties": False, "required": ["output", "citations", "not_found_reason"],
                          "properties": {
                              "output": {"type": "object", "properties": props, "required": list(fields), "additionalProperties": False},
                              "citations": {"type": "object", "properties": cites, "required": list(fields), "additionalProperties": False},
                              "not_found_reason": {"type": ["string", "null"]}}}},
    ]


SYSTEM = f"""You are a research agent. Today is {TODAY}. Your only web access is linkup_search and linkup_fetch.
Budget: at most {MAX_SEARCH} searches and {MAX_FETCH} fetches. Issue independent searches in parallel.
Prefer primary sources (company sites, filings, registries, official stats). For "current/latest" questions make sure the source is recent.
Never guess. If the sources do not establish a field, set it to null and say why in not_found_reason.
Finish by calling submit_answer exactly once."""


def agent_probe(t):
    fields = [f.strip() for f in t["output_fields"].split(",")]
    tools = tools_for(fields)
    msgs = [{"role": "user", "content": f"Task: {t['task']}\nReturn fields: {', '.join(fields)}"}]
    trace, n_s, n_f, tin, tout, seen = [], 0, 0, 0, 0, set()
    t0, answer = time.time(), None
    for turn in range(MAX_TURNS):
        last = turn == MAX_TURNS - 1
        resp = claude.messages.create(model=MODEL, max_tokens=4000, system=SYSTEM, tools=tools, messages=msgs,
                                      output_config={"effort": "low"})
        tin += resp.usage.input_tokens; tout += resp.usage.output_tokens
        msgs.append({"role": "assistant", "content": resp.content})
        calls = [b for b in resp.content if b.type == "tool_use"]
        if not calls:
            msgs.append({"role": "user", "content": "Call submit_answer now."})
            continue
        results = []
        for c in calls:
            out, err = None, False
            try:
                if c.name == "submit_answer":
                    answer = c.input; out = "ok"
                elif c.name == "linkup_search":
                    if n_s >= MAX_SEARCH or last:
                        out, err = "Search budget exhausted. Call submit_answer.", True
                    else:
                        n_s += 1; res = linkup_search(c.input["query"]); seen.update(r["url"] for r in res)
                        out = json.dumps(res, ensure_ascii=False)
                elif c.name == "linkup_fetch":
                    if n_f >= MAX_FETCH or last:
                        out, err = "Fetch budget exhausted. Call submit_answer.", True
                    else:
                        n_f += 1; out = linkup_fetch(c.input["url"]); seen.add(c.input["url"])
            except Exception as e:  # noqa: BLE001
                out, err = f"error: {e!r}", True
            trace.append({"turn": turn, "tool": c.name, "input": c.input, "error": err,
                          "result_preview": (out or "")[:300]})
            results.append({"type": "tool_result", "tool_use_id": c.id, "content": out, "is_error": err})
        if answer:
            break
        msgs.append({"role": "user", "content": results})
    cost = tin * PRICE_IN + tout * PRICE_OUT + n_s * PRICE_SEARCH + n_f * PRICE_FETCH
    unverified = []
    if answer:
        for f, c in (answer.get("citations") or {}).items():
            if c and c.get("url") and c["url"] not in seen:
                unverified.append(f)
    return {"id": t["id"], "answer": answer, "searches": n_s, "fetches": n_f, "input_tokens": tin, "output_tokens": tout,
            "cost_usd": round(cost, 5), "latency_s": round(time.time() - t0, 2),
            "citations_with_unseen_url": unverified, "trace": trace}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", choices=["index", "agent"])
    ap.add_argument("--ids")
    a = ap.parse_args()
    tasks = load_tasks()
    if a.ids:
        keep = {int(x) for x in a.ids.split(",")}
        tasks = [t for t in tasks if t["id"] in keep]
    stamp = TODAY
    for name, fn in [("index", index_probe), ("agent", agent_probe)]:
        if a.only and a.only != name:
            continue
        with cf.ThreadPoolExecutor(6) as ex:
            rows = list(ex.map(lambda t: _safe(fn, t), tasks))
        out = HERE / f"linkup_{name}_low_setA_{stamp}.jsonl"
        with open(out, "w", encoding="utf-8") as f:
            for r in sorted(rows, key=lambda r: r["id"]):
                f.write(json.dumps(r, ensure_ascii=False, default=str) + "\n")
        tot = sum(r.get("cost_usd", 0) for r in rows)
        print(f"{name}: {len(rows)} tasks, ${tot:.3f} total, wrote {out.name}")


def _safe(fn, t):
    try:
        return fn(t)
    except Exception as e:  # noqa: BLE001
        return {"id": t["id"], "fatal_error": repr(e)}


if __name__ == "__main__":
    main()
