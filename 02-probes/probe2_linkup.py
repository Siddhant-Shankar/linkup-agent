"""Probe 2 (throwaway): job changes, unanswerable/false-premise questions, 20-row table.

Same minimal agent as probe_linkup.py (Haiku 5.5, low effort, Linkup only, max 3 searches + 2 fetches),
with one change, the fix from probe 1: the first search is always the question exactly as typed,
run by code before the model starts. Table rows are run as one agent call per row, 6 at a time.

Usage (from the linkup-agent folder):
  uv run --with anthropic --with httpx --with python-dotenv python 02-probes/probe2_linkup.py
"""
import json, time, concurrent.futures as cf
from pathlib import Path

import probe_linkup as p  # same folder; loads .env and the Linkup/Claude clients

HERE = Path(__file__).resolve().parent


def agent(t):
    fields = [f.strip() for f in t["output_fields"].split(",")]
    tools = p.tools_for(fields)
    t0 = time.time()
    seed = p.linkup_search(t["task"])                      # fix from probe 1: question as typed, always
    seen = {r["url"] for r in seed}
    n_s, n_f, tin, tout, answer = 1, 0, 0, 0, None
    trace = [{"turn": -1, "tool": "linkup_search", "input": {"query": t["task"]}, "error": False,
              "result_preview": json.dumps(seed, ensure_ascii=False)[:300], "seeded": True}]
    msgs = [{"role": "user", "content":
             f"Task: {t['task']}\nReturn fields: {', '.join(fields)}\n\n"
             f"Results of a first search for the task as written (counts as 1 of your {p.MAX_SEARCH} searches):\n"
             + json.dumps(seed, ensure_ascii=False)}]
    for turn in range(p.MAX_TURNS):
        last = turn == p.MAX_TURNS - 1
        resp = p.claude.messages.create(model=p.MODEL, max_tokens=4000, system=p.SYSTEM, tools=tools,
                                        messages=msgs, output_config={"effort": "low"})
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
                    answer, out = c.input, "ok"
                elif c.name == "linkup_search":
                    if n_s >= p.MAX_SEARCH or last:
                        out, err = "Search budget exhausted. Call submit_answer.", True
                    else:
                        n_s += 1; res = p.linkup_search(c.input["query"]); seen.update(r["url"] for r in res)
                        out = json.dumps(res, ensure_ascii=False)
                elif c.name == "linkup_fetch":
                    if n_f >= p.MAX_FETCH or last:
                        out, err = "Fetch budget exhausted. Call submit_answer.", True
                    else:
                        n_f += 1; out = p.linkup_fetch(c.input["url"]); seen.add(c.input["url"])
            except Exception as e:  # noqa: BLE001
                out, err = f"error: {e!r}", True
            trace.append({"turn": turn, "tool": c.name, "input": c.input, "error": err,
                          "result_preview": (out or "")[:300]})
            results.append({"type": "tool_result", "tool_use_id": c.id, "content": out, "is_error": err})
        if answer:
            break
        msgs.append({"role": "user", "content": results})
    cost = tin * p.PRICE_IN + tout * p.PRICE_OUT + n_s * p.PRICE_SEARCH + n_f * p.PRICE_FETCH
    unseen = [f for f, c in ((answer or {}).get("citations") or {}).items()
              if c and c.get("url") and c["url"] not in seen]
    return {"id": t["id"], "category": t["category"], "answer": answer, "searches": n_s, "fetches": n_f,
            "input_tokens": tin, "output_tokens": tout, "cost_usd": round(cost, 5),
            "latency_s": round(time.time() - t0, 2), "citations_with_unseen_url": unseen, "trace": trace}


def safe(t):
    try:
        return agent(t)
    except Exception as e:  # noqa: BLE001
        return {"id": t["id"], "category": t["category"], "fatal_error": repr(e)}


def main():
    tasks = [json.loads(l) for l in open(HERE / "probe2_tasks.jsonl", encoding="utf-8") if l.strip()]
    t0 = time.time()
    with cf.ThreadPoolExecutor(6) as ex:
        rows = list(ex.map(safe, tasks))
    out = HERE / f"linkup_probe2_low_{p.TODAY}.jsonl"
    with open(out, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False, default=str) + "\n")
    for cat in ["people_fresh", "unanswerable", "enrich"]:
        rs = [r for r in rows if r["category"] == cat]
        print(f"{cat}: {len(rs)} tasks, ${sum(r.get('cost_usd', 0) for r in rs):.3f}, "
              f"{sum('fatal_error' in r for r in rs)} errors")
    print(f"total ${sum(r.get('cost_usd', 0) for r in rows):.3f} in {time.time() - t0:.0f}s, wrote {out.name}")


if __name__ == "__main__":
    main()
