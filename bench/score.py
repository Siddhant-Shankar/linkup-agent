"""Score a benchmark sweep (decisions 4, 20, 23, 26).

Order: the rule scorer settles what can be checked exactly; the blind judge settles the rest; a citation
check treats both agents the same way (fetch each cited URL, look for the value on the page); then the
metrics. Everything is written under results/bench/<sweep>/: scores.jsonl, judgments.jsonl, summary.json
and summary.md. The README tables are generated from these files, never typed by hand.

    uv run python -m bench.score --sweep NAME [--seed 7] [--no-judge] [--no-citations]

Each sweep is scored twice from the same runs, once per citation check (decision 33): v1 writes the files
above, v2 writes scores_v2.jsonl and summary_v2.*. No agent is run again.

The judge client and the page fetcher are injected, so tests never touch the network.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import math
import re
import statistics
import unicodedata
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Awaitable, Callable

from bench.judge import JudgeItem, judge as run_judge
from bench.model import RESULTS, ROOT, GoldField, Task, expected_type, flatten_gold, load_tasks
from lagent.config import linkup_cost
from lagent.shape import coerce_value
from lagent.verify import value_supported

# ---------------------------------------------------------------- normalising

_COMPANY_WORDS = {"inc", "corp", "corporation", "ltd", "plc", "llc", "sa", "se", "ag", "gmbh", "co", "group"}


def norm(s: Any) -> str:
    """NFKD without accents, casefold, & to and, punctuation to spaces, whitespace collapsed."""
    t = unicodedata.normalize("NFKD", str(s))
    t = "".join(c for c in t if not unicodedata.combining(c)).casefold().replace("&", " and ")
    t = re.sub(r"['’‘`]", "", t)   # possessives: "Poor's" -> "Poors"
    t = re.sub(r"[^\w\s]|_", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def norm_name(s: Any) -> str:
    """norm() with trailing company-form words dropped, for comparing names."""
    words = norm(s).split()
    while len(words) > 1 and words[-1] in _COMPANY_WORDS:
        words.pop()
    return " ".join(words)


_MULT = {"billion": 10**9, "bn": 10**9, "b": 10**9, "million": 10**6, "mn": 10**6, "m": 10**6,
         "thousand": 10**3, "k": 10**3}
_NUM_RE = re.compile(
    r"^\s*[\$€£]?\s*(-?\d{1,3}(?:[,   ]\d{3})+|-?\d+)(\.\d+)?\s*(billion|bn|b|million|mn|m|thousand|k)?"
    r"\s*(?:usd|eur|dollars|euros)?\s*$", re.I)


def parse_number(s: Any) -> Decimal | None:
    if isinstance(s, bool):
        return None
    if isinstance(s, (int, float)):
        return Decimal(str(s))
    m = _NUM_RE.match(str(s))
    if not m:
        return None
    ip = re.sub(r"[,   ]", "", m.group(1))
    try:
        n = Decimal(ip + (m.group(2) or ""))
    except InvalidOperation:
        return None
    return n * (_MULT[m.group(3).lower()] if m.group(3) else 1)


_MONTHS = {}
for _i, _names in enumerate([
        ("january", "jan", "janvier"), ("february", "feb", "fevrier", "février"), ("march", "mar", "mars"),
        ("april", "apr", "avril"), ("may", "mai"), ("june", "jun", "juin"), ("july", "jul", "juillet"),
        ("august", "aug", "aout", "août"), ("september", "sep", "sept", "septembre"), ("october", "oct", "octobre"),
        ("november", "nov", "novembre"), ("december", "dec", "decembre", "décembre")], start=1):
    for _n in _names:
        _MONTHS[_n] = _i
_ISO = re.compile(r"^\s*(\d{4})(?:-(\d{1,2})(?:-(\d{1,2}))?)?\s*$")
_DMY = re.compile(r"^\s*(\d{1,2})(?:st|nd|rd|th|er)?\s+([^\W\d_]+)\.?,?\s+(\d{4})\s*$")
_MDY = re.compile(r"^\s*([^\W\d_]+)\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\s*$")
_MY = re.compile(r"^\s*([^\W\d_]+)\.?,?\s+(\d{4})\s*$")


def parse_date(s: Any) -> tuple[int, ...] | None:
    """(Y,), (Y, M) or (Y, M, D); None when the string is not a date."""
    if isinstance(s, (int, float, bool)):
        return None
    t = str(s)
    m = _ISO.match(t)
    if m:
        return tuple(int(g) for g in m.groups() if g is not None)
    m = _DMY.match(t)
    if m and m.group(2).lower() in _MONTHS:
        return (int(m.group(3)), _MONTHS[m.group(2).lower()], int(m.group(1)))
    m = _MDY.match(t)
    if m and m.group(1).lower() in _MONTHS:
        return (int(m.group(3)), _MONTHS[m.group(1).lower()], int(m.group(2)))
    m = _MY.match(t)
    if m and m.group(1).lower() in _MONTHS:
        return (int(m.group(2)), _MONTHS[m.group(1).lower()])
    return None


def _blank(v: Any) -> bool:
    return v is None or (isinstance(v, str) and not v.strip()) or (isinstance(v, (list, dict)) and not v)


def accepted_values(gold: Any, accept: str | None) -> list[str]:
    out = [str(gold)]
    for seg in (accept or "").split(";"):
        seg = seg.strip()
        if not seg or "=" in seg or len(seg.split()) > 6:
            continue
        if re.match(r"(?i)(reject|wrong|not|exclude)", seg):
            continue
        out.append(seg)
    return out


def _equal(value: Any, acc: str) -> bool:
    if norm(value) == norm(acc) and norm(acc):
        return True
    if norm_name(value) == norm_name(acc) and norm_name(acc):
        return True
    nv, na = parse_number(value), parse_number(acc)
    if nv is not None and na is not None and nv == na:
        return True
    dv, da = parse_date(value), parse_date(acc)
    return dv is not None and da is not None and dv == da


# Funding rounds (B07, B08): amount and month, a month either way (decision 25). The rule is in those
# tasks' notes, written before any run.
ROUND_COLUMN = "latest_round"
ROUND_NOTE = "The month may differ from the key's by one month either way."
_MONEY = re.compile(r"([$€£])\s*(\d+(?:,\d{3})*(?:\.\d+)?)\s*(billion|bn|b|million|mn|m)\b", re.I)
_ROUND_MONTH = re.compile(r"\b(20\d\d)-(0[1-9]|1[0-2])\b")
_SERIES = re.compile(r"\bseries\s+([a-z])\b", re.I)


def _round_parts(v: Any) -> tuple[set, list[int], set]:
    """({(currency, amount)}, [months counted from year 0], {series letters})."""
    s = str(v)
    money = {(c, Decimal(n.replace(",", "")) * _MULT[u.lower()]) for c, n, u in _MONEY.findall(s)}
    return money, [int(y) * 12 + int(m) for y, m in _ROUND_MONTH.findall(s)], {x.lower() for x in _SERIES.findall(s)}


def same_round(value: Any, gold: Any) -> bool:
    """The same amount and series letter, at most one month apart. Anything less clear goes to the judge."""
    (vm, vd, vs), (gm, gd, gs) = _round_parts(value), _round_parts(gold)
    return bool(vm and vd and gd) and vm <= gm and vs == gs and all(abs(d - gd[0]) <= 1 for d in vd)


def rule_score(field: GoldField, value: Any) -> tuple[float | None, str]:
    """(score, reason). None means: send to the judge."""
    if field.kind == "rubric":
        return (0.0, "blank report") if _blank(value) else (None, "rubric")
    gold = field.gold
    if _blank(value):
        return (1.0, "not found, as expected") if _blank(gold) else (0.0, "blank")
    if _blank(gold):
        return None, "gold is not-found, value given"
    if field.kind == "list":
        vals = value if isinstance(value, list) else [value]
        gl = [norm_name(g) for g in gold]
        vl = [norm_name(v) for v in vals]
        if set(gl) == set(vl) and len(vl) == len(set(vl)):
            return 1.0, "exact set"
        return None, "list"
    accept = (field.meta or {}).get("accept")
    if any(_equal(value, a) for a in accepted_values(gold, accept)):
        return 1.0, "match"
    if field.column == ROUND_COLUMN and same_round(value, gold):
        return 1.0, "same round, within a month"
    if not accept:
        g_date = parse_date(gold) if isinstance(gold, str) and re.match(r"^\s*\d{4}-\d", gold) else None
        g_num = parse_number(gold)
        if g_date:
            vd = parse_date(value)
            if vd and len(vd) >= len(g_date):
                if vd[:len(g_date)] != g_date:
                    return 0.0, f"date differs: {value}"
        elif g_num is not None and g_num == g_num.to_integral_value():
            if 1000 <= g_num <= 2999 and not isinstance(gold, bool):
                vd = parse_date(value)
                if vd and len(vd) > 1:
                    return (0.0, f"year differs: {value}") if vd[0] != int(g_num) else (None, "date in year")
            vn = parse_number(value)
            if vn is not None:
                # 115.782B against a key rounded to 115.8B is the judge's call, not a miss.
                if g_num > 2999 and abs(vn - g_num) <= abs(g_num) * Decimal("0.01"):
                    return None, "within 1%: rounding"
                return 0.0, f"number differs: {value}"
    return None, "needs judge"


# ---------------------------------------------------------------- reading a run

def _completed(record: dict | None) -> bool:
    return bool(record) and record.get("status") == "completed" and isinstance(record.get("structured"), dict)


def _rows_index(task: Task, record: dict | None) -> dict[str, tuple[int, dict]]:
    key = task.table_key
    out: dict[str, tuple[int, dict]] = {}
    if not key or not _completed(record):
        return out
    rows = record["structured"].get("rows")
    for i, r in enumerate(rows if isinstance(rows, list) else []):
        if isinstance(r, dict) and r.get(key) is not None:
            out.setdefault(norm(r[key]), (i, r))
    return out


def values_for(task: Task, record: dict | None) -> dict[str, Any]:
    fields = flatten_gold(task)
    done = _completed(record)
    s = record["structured"] if done else {}
    idx = _rows_index(task, record)
    out: dict[str, Any] = {}
    for f in fields:
        if not done:
            v = None
        elif f.kind == "cell":
            hit = idx.get(norm(f.row_key))
            v = hit[1].get(f.column) if hit else None
        elif f.kind == "rubric":
            v = s.get("report")
        else:
            v = s.get(f.path)
        out[f.path] = None if _blank(v) else v
    return out


_ROW_FIELD = re.compile(r"""rows(?:\[(\d+)\]|\.(\d+))(?:\.(\w+)|\[['"](\w+)['"]\]|\[(\w+)\])?""")


def parse_field(s: str) -> tuple[int | None, str | None]:
    """'rows[0].ceo' | 'rows.0.ceo' | 'rows[0]["ceo"]' -> (0, 'ceo'); 'rows[0]' -> (0, None); 'ceo' -> (None, 'ceo')."""
    s = re.sub(r"^(output|structured)\.", "", str(s).strip())
    m = _ROW_FIELD.fullmatch(s)
    if m:
        return int(m.group(1) or m.group(2)), (m.group(3) or m.group(4) or m.group(5))
    return None, s


def _entries(task: Task, record: dict, path: str, source: list[tuple[str, list[str], dict]]) -> list[tuple[list[str], dict]]:
    """Entries of `source` (field string, urls, extra) that name this gold field, else its row."""
    f = next((g for g in flatten_gold(task) if g.path == path), None)
    if f is None:
        return []
    parsed = [(parse_field(name), urls, extra) for name, urls, extra in source]
    if f.kind != "cell":
        return [(u, e) for (i, c), u, e in parsed if i is None and c == f.path]
    hit = _rows_index(task, record).get(norm(f.row_key))
    if not hit:
        return []
    exact = [(u, e) for (i, c), u, e in parsed if i == hit[0] and c == f.column]
    return exact or [(u, e) for (i, c), u, e in parsed if i == hit[0] and c is None]


def _cites(task: Task, record: dict | None, path: str) -> tuple[list[str], str | None]:
    """(cited urls, our field_type or None)."""
    if not record:
        return [], None
    ours = [(k, [v["url"]] if isinstance(v, dict) and v.get("url") else [], v if isinstance(v, dict) else {})
            for k, v in (record.get("citations") or {}).items()]
    found = _entries(task, record, path, ours)
    urls = [u for us, _ in found for u in us]
    ftype = next((e.get("field_type") for _, e in found if e.get("field_type")), None)
    if not urls:
        grounding = [(g.get("field", ""), [c.get("url") for c in g.get("citations") or [] if c.get("url")], {})
                     for g in record.get("grounding") or [] if isinstance(g, dict)]
        urls = [u for us, _ in _entries(task, record, path, grounding) for u in us]
    return list(dict.fromkeys(urls)), ftype


def cited_urls(task: Task, record: dict | None, path: str) -> list[str]:
    return _cites(task, record, path)[0]


# ---------------------------------------------------------------- judge

def _judge_value(kind: str, v: Any) -> Any:
    if v is None:
        return None
    if kind == "list":
        return [str(x) for x in (v if isinstance(v, list) else [v])]
    return str(v).strip()


def _judge_result(f: GoldField, task: Task, res: dict) -> dict:
    if f.kind == "list":
        n = len(f.gold or [])
        m, e = res["matched"], res["extra"]
        # Items in both lists over items in either, so a wrong extra costs as much as a missing one.
        score = (1.0 if e == 0 else 0.0) if n == 0 else min(m, n) / (n + e)
        return {"score": score, "matched": m, "extra": e}
    if f.kind == "rubric":
        rub = task.rubric or []
        total = sum(float(p.get("weight", 1)) for p in rub) or 1.0
        got = sum(float(p.get("weight", 1)) for p in rub if p["id"] in set(res["points"]))
        return {"score": got / total}
    return {"score": res["score"], "judge_type": res.get("type")}


def _accept_text(f: GoldField) -> str | None:
    """What the judge reads beside the key: accepted alternatives, then Set A's task notes."""
    m = f.meta or {}
    tolerance = ROUND_NOTE if f.column == ROUND_COLUMN else None
    return "\n".join(x for x in (m.get("accept"), m.get("notes"), tolerance) if x) or None


def _item_key(f: GoldField, task: Task) -> str:
    """Changes when the key, its notes or the rubric change, so an old judgment is not reused for a new key."""
    body = [f.gold, _accept_text(f), task.rubric if f.kind == "rubric" else None]
    return hashlib.sha256(json.dumps(body, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()[:16]


def stored_result(stored: list[dict], tkey: str, effort: str, agent: str, f: GoldField, task: Task, value: Any):
    """An earlier judgment of this same answer against this same key, else None. Re-scoring must not
    re-judge answers that did not change: the judge could grade them differently the second time."""
    key = _item_key(f, task)
    for j in reversed(stored):
        it = (j.get("items") or {}).get(f.path)
        if (j["task_key"], j["effort"]) == (tkey, effort) and it and it["key"] == key \
                and agent in it["answers"] and it["answers"][agent] == value:
            res = (j["results"].get(f.path) or {}).get(agent)
            if res:
                return res
    return None


async def judge_sweep(judge_client, tasks_by_key: dict[str, Task], groups: dict[tuple[str, str], dict], seed: int,
                      stored: list[dict] | None = None):
    """groups: (task_key, effort) -> {"agents": {agent: values}, "open": {agent: [path]}}.
    Returns (results {(task_key, effort, agent, path): dict}, new judgments [dict], their cost)."""
    results: dict[tuple, dict | None] = {}
    judgments: list[dict] = []
    cost = Decimal(0)
    sem = asyncio.Semaphore(JUDGE_CONCURRENCY)

    async def one(tkey: str, effort: str, g: dict) -> None:
        nonlocal cost
        task = tasks_by_key[tkey]
        fields = {f.path: f for f in flatten_gold(task)}
        todo: dict[str, list[str]] = {}
        for a, ps in g["open"].items():
            for p in ps:
                old = stored_result(stored or [], tkey, effort, a, fields[p], task,
                                    _judge_value(fields[p].kind, g["agents"][a].get(p)))
                if old:
                    results[(tkey, effort, a, p)] = _judge_result(fields[p], task, old)
                else:
                    todo.setdefault(a, []).append(p)
        if not todo:
            return
        paths = sorted({p for ps in todo.values() for p in ps}, key=list(fields).index)
        items = [JudgeItem(id=p, kind=fields[p].kind, gold=fields[p].gold,
                           accept=_accept_text(fields[p]),
                           answers={a: _judge_value(fields[p].kind, vals.get(p)) for a, vals in g["agents"].items()},
                           rubric=task.rubric if fields[p].kind == "rubric" else None) for p in paths]
        agents = sorted(g["agents"])
        try:
            async with sem:
                j = await run_judge(judge_client, task_key=tkey, effort=effort, question=task.request["query"],
                                    items=items, agents=agents, seed=seed)
        except Exception as exc:  # a failed call is counted, never guessed
            judgments.append({"task_key": tkey, "effort": effort, "label_map": {}, "results": {}, "model": None,
                              "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0, "raw_text": "",
                              "errors": [f"judge call failed: {type(exc).__name__}: {exc}"]})
            for a, ps in todo.items():
                for p in ps:
                    results[(tkey, effort, a, p)] = None
            return
        cost += j.cost_usd
        judgments.append({"task_key": tkey, "effort": effort, "label_map": j.label_map, "results": j.results,
                          "model": j.model, "input_tokens": j.input_tokens, "output_tokens": j.output_tokens,
                          "cost_usd": float(j.cost_usd), "raw_text": j.raw_text, "errors": j.errors,
                          "items": {it.id: {"key": _item_key(fields[it.id], task), "answers": it.answers}
                                    for it in items}})
        for a, ps in todo.items():
            for p in ps:
                res = j.results.get(p, {}).get(a)
                results[(tkey, effort, a, p)] = _judge_result(fields[p], task, res) if res else None

    await asyncio.gather(*(one(tk, ef, g) for (tk, ef), g in groups.items()))
    return results, judgments, cost


JUDGE_CONCURRENCY = 6


# ---------------------------------------------------------------- citations

class PageCache:
    """Async fetcher with an on-disk cache: results/bench/.page_cache/<sha1(url)>.txt, failures cached as None."""

    def __init__(self, inner: Callable[[str], Awaitable[str | None]], cache_dir: Path):
        self.inner, self.dir, self.live_fetches = inner, Path(cache_dir), 0
        self.dir.mkdir(parents=True, exist_ok=True)

    async def __call__(self, url: str) -> str | None:
        p = self.dir / f"{hashlib.sha1(url.encode()).hexdigest()}.txt"
        fail = p.with_suffix(".fail")
        if p.exists():
            return p.read_text(encoding="utf-8")
        if fail.exists():
            return None
        self.live_fetches += 1
        try:
            text = await self.inner(url)
        except Exception:
            text = None
        if text:
            p.write_text(text, encoding="utf-8")
            return text
        fail.write_text("", encoding="utf-8")
        return None


def _excerpt(value: Any, page: str) -> str:
    low = page.lower()
    probes = [str(value)] + re.findall(r"[^\W\d_]{3,}|\d[\d,\.]*", str(value))
    for p in probes:
        i = low.find(p.lower())
        if i >= 0:
            return page[max(0, i - 150): i + 150][:300]
    return page[:300]


def replay_check(records: list[dict], version: int, traces: Path) -> list[dict]:
    """Our records as check `version` would have left them, from the traces. v1 is what ran.

    Only values v1 removed as value_not_in_quote can come back: their quotes were already found on the page.
    Single-question fields only. The run itself is not replayed, so cost and time stay as they were.
    """
    if version == 1:
        return records
    out = []
    for r in records:
        gone = [k for k, c in (r.get("citations") or {}).items()
                if (c.get("reason") or "").startswith("unverified (value_not_in_quote)")]
        path = traces / f"{r.get('run_id')}.jsonl"
        if r["agent"] != "linkup" or not gone or not path.exists():
            out.append(r)
            continue
        events = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
        # A repair quote (decision 34) that failed may not be on the page, so it can never bring a value back.
        last = {e["field"]: e for e in events if e["kind"] == "verify" and e.get("row_index") is None
                and e.get("stage") != "repair"}
        r = json.loads(json.dumps(r))
        props = (r["request"].get("outputSchema") or {}).get("properties") or {}
        for k in gone:
            e = last.get(k)
            if e and k in (r["structured"] or {}) and value_supported(e["value"], e["quote"], version, links=True):
                r["structured"][k] = coerce_value(e["value"], props.get(k))
                r["citations"][k].update(value=e["value"], field_type=e["field_type"], citation_status="verified",
                                         reason=None)
        out.append(r)
    return out


def check_citation(value: Any, texts: list[str | None], urls: list[str],
                   version: int = 1) -> tuple[str, str | None, str | None]:
    """(state, url that passed, excerpt)."""
    if not urls:
        return "no_citation", None, None
    got = [(u, t) for u, t in zip(urls, texts) if t]
    if not got:
        return "unreachable", None, None
    for u, t in got:
        if value_supported(value, t, version):
            return "supported", u, _excerpt(value, t)
    return "unsupported", None, None


# ---------------------------------------------------------------- the sweep

def latest_records(records: list[dict]) -> dict[tuple, dict]:
    """The last record per run key, which is the one graded. A retried run also carries the cost of its
    earlier attempts, and how many there were and failed, so a retry hides neither money nor failures."""
    out: dict[tuple, dict] = {}
    for r in records:
        if r.get("status") == "out_of_credit":   # our account ran dry: not a run Exa should be graded on
            continue
        key = (r["set"], str(r["task_id"]), r["agent"], r["effort"])
        old = out.get(key)
        if old:
            r = {**r, "cost_usd": (old.get("cost_usd") or 0) + (r.get("cost_usd") or 0),
                 "earlier_attempts": old.get("earlier_attempts", 0) + 1,
                 "earlier_failures": old.get("earlier_failures", 0) + (old.get("status") != "completed")}
        out[key] = r
    return out


def _status(score: float | None, value: Any, gold: Any, method: str) -> str:
    if score is None:
        return "no_run" if method == "no_run" else "unscored"
    if score >= 1:
        return "right"
    if score > 0:
        return "partial"
    return "blank" if _blank(value) and not _blank(gold) else "wrong"


async def score_records(records: list[dict], tasks: list[Task], *, judge_client=None, fetch=None, seed: int = 7,
                        stored: list[dict] | None = None, check: int = 1):
    """-> (score rows, new judgments, scoring cost dict). stored: judgments from earlier scorings, reused."""
    latest = latest_records(records)
    tasks_by_key = {t.key: t for t in tasks}
    sets_agents: dict[str, set] = defaultdict(set)
    sets_efforts: dict[str, set] = defaultdict(set)
    task_ids: dict[str, list[str]] = defaultdict(list)
    for (s, tid, agent, effort) in latest:
        sets_agents[s].add(agent)
        sets_efforts[s].add(effort)
        if tid not in task_ids[s]:
            task_ids[s].append(tid)

    rows: list[dict] = []
    meta: dict[int, dict] = {}   # row id -> private info (field, cited urls, our field_type)
    groups: dict[tuple[str, str], dict] = {}
    for s in sorted(task_ids):
        for tid in task_ids[s]:
            task = tasks_by_key.get(f"{s}:{tid}")
            if task is None:
                continue
            fields = flatten_gold(task)
            for effort in sorted(sets_efforts[s]):
                present = {a: latest.get((s, tid, a, effort)) for a in sorted(sets_agents[s])}
                vals = {a: values_for(task, r) for a, r in present.items() if r}
                for agent, rec in present.items():
                    for f in fields:
                        row = {"set": s, "task_id": tid, "category": task.category, "agent": agent, "effort": effort,
                               "path": f.path, "kind": f.kind, "gold": f.gold, "value": None,
                               "expected_type": expected_type(f), "method": "no_run", "score": None,
                               "status": "no_run", "answer_type": None, "citation": "not_applicable",
                               "cited_url": None, "excerpt": None, "judge_type": None, "matched": None, "extra": None}
                        rows.append(row)
                        if rec is None:
                            continue
                        v = vals[agent][f.path]
                        row["value"] = v
                        # A run with no output found nothing out, so its blanks are never "not found, as expected".
                        failed = not _completed(rec)
                        score, why = (0.0, "run failed") if failed else rule_score(f, v)
                        urls, ftype = _cites(task, rec, f.path)
                        meta[id(row)] = {"field": f, "urls": urls, "ftype": ftype, "task": task, "why": why}
                        if score is None:
                            row["method"] = "judge_skipped"
                            if judge_client is not None:
                                g = groups.setdefault((task.key, effort), {"agents": vals, "open": {}})
                                g["open"].setdefault(agent, []).append(f.path)
                        else:
                            row["method"], row["score"] = "run_failed" if failed else "rule", score

    judgments: list[dict] = []
    judge_cost = Decimal(0)
    if judge_client is not None and groups:
        results, judgments, judge_cost = await judge_sweep(judge_client, tasks_by_key, groups, seed, stored)
        for row in rows:
            if row["method"] != "judge_skipped":
                continue
            res = results.get((f"{row['set']}:{row['task_id']}", row["effort"], row["agent"], row["path"]))
            if res is None:
                row["method"] = "judge_error"
            else:
                row["method"] = "judge"
                row["score"] = res["score"]
                row["judge_type"] = res.get("judge_type")
                row["matched"], row["extra"] = res.get("matched"), res.get("extra")

    # citations: the same check for both agents
    texts: dict[str, str | None] = {}
    if fetch is not None:
        want = sorted({u for row in rows if row["kind"] in ("scalar", "cell") and row["value"] is not None
                       and row["method"] != "no_run" for u in meta[id(row)]["urls"]})
        sem = asyncio.Semaphore(8)

        async def one(u: str):
            async with sem:
                try:
                    texts[u] = await fetch(u)
                except Exception:
                    texts[u] = None
        await asyncio.gather(*(one(u) for u in want))
    for row in rows:
        if row["method"] == "no_run":
            continue
        if row["method"] == "run_failed":   # no answer, so no answer type: calibration gives it no credit
            row["status"] = "blank"
            continue
        m = meta[id(row)]
        urls = m["urls"]
        if row["kind"] in ("scalar", "cell") and row["value"] is not None:
            if fetch is None:
                row["citation"] = "not_checked" if urls else "no_citation"
            else:
                state, url, exc = check_citation(row["value"], [texts.get(u) for u in urls], urls, check)
                row["citation"], row["cited_url"], row["excerpt"] = state, url, exc
        if row["value"] is None:
            row["answer_type"] = "not_found"
        elif m["ftype"] == "estimate" or row["judge_type"] == "estimate":
            row["answer_type"] = "labeled_estimate"
        elif row["citation"] == "supported":
            row["answer_type"] = "sourced_fact"
        elif (row["kind"] in ("list", "rubric") or row["citation"] in ("not_checked", "unreachable")) and urls:
            # Kept simple: when the page can't be checked (a list, a report, a fetch that failed),
            # a citation counts, for both agents alike.
            row["answer_type"] = "sourced_fact"
        else:
            row["answer_type"] = "unsupported"
        row["status"] = _status(row["score"], row["value"], row["gold"], row["method"])
        if row["value"] is None and row["score"] == 1.0:
            row["status"] = "right"

    n = len(texts)   # distinct cited pages, at full price even when this scoring read them from the cache
    scoring = {"judge_usd": float(judge_cost), "citation_fetch_usd": float(n * linkup_cost("fetch")),
               "citation_fetches": n}
    return rows, judgments, scoring


# ---------------------------------------------------------------- metrics

def _div(a: float, b: float) -> float | None:
    return a / b if b else None


def _p90(xs: list[float]) -> float | None:
    if not xs:
        return None
    s = sorted(xs)
    return s[max(0, math.ceil(0.9 * len(s)) - 1)]


def _group_metrics(rows: list[dict], recs: list[dict]) -> dict:
    rows = [r for r in rows if r["method"] != "no_run"]
    scored = [r for r in rows if r["score"] is not None]
    right = [r for r in scored if r["score"] >= 1]
    cost = sum(float(r.get("cost_usd") or 0) for r in recs)
    by_task: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        by_task[r["task_id"]].append(r)
    tasks_right = sum(1 for rs in by_task.values() if all(x["score"] is not None and x["score"] >= 1 for x in rs))
    cells = [r for r in scored if r["kind"] == "cell"]
    sup = sum(1 for r in rows if r["citation"] == "supported")
    uns = sum(1 for r in rows if r["citation"] == "unsupported")
    cited = sum(1 for r in rows if r["citation"] in ("supported", "unsupported", "unreachable"))
    checkable = cited + sum(1 for r in rows if r["citation"] == "no_citation")
    fit = sum(1 for r in scored if
              (r["answer_type"] == "sourced_fact" and r["score"] == 1) or
              (r["answer_type"] == "labeled_estimate" and r["score"] >= 0.5) or
              (r["answer_type"] == "not_found" and r["expected_type"] == "not_found"))
    ms = [float(r["ms"]) for r in recs if r.get("ms") is not None]
    return {
        "tasks": len(by_task), "runs": len(recs),
        "fields": len(scored), "right": len(right),
        "partial": sum(1 for r in scored if r["status"] == "partial"),
        "wrong": sum(1 for r in scored if r["status"] == "wrong"),
        "blank": sum(1 for r in scored if r["status"] == "blank"),
        "unscored": len(rows) - len(scored),
        "judge_errors": sum(1 for r in rows if r["method"] == "judge_error"),
        "field_accuracy": _div(sum(r["score"] for r in scored), len(scored)),
        "tasks_right": tasks_right, "task_accuracy": _div(tasks_right, len(by_task)),
        "cells": len(cells), "cell_accuracy": _div(sum(r["score"] for r in cells), len(cells)),
        "cost_usd": cost,
        "cost_per_correct_task": _div(cost, tasks_right),
        "cost_per_correct_field": _div(cost, len(right)),
        "citation_precision": _div(sup, sup + uns),
        "citation_coverage": _div(cited, checkable),
        "calibration": _div(fit, len(scored)),
        "unsupported_not_right": sum(1 for r in scored if r["answer_type"] == "unsupported" and r["score"] < 1),
        "latency_median_ms": statistics.median(ms) if ms else None,
        "latency_p90_ms": _p90(ms),
        "failure_rate": _div(sum((r.get("status") != "completed") + r.get("earlier_failures", 0) for r in recs),
                             len(recs) + sum(r.get("earlier_attempts", 0) for r in recs)),   # over all attempts
    }


def summarize(scores: list[dict], records: list[dict], scoring: dict | None = None) -> dict:
    latest = latest_records(records)
    out: dict[str, Any] = {"sets": {}, "scoring": scoring or {"judge_usd": 0.0, "citation_fetch_usd": 0.0}}
    keys = sorted({(r["set"], r["agent"], r["effort"]) for r in scores})
    for s, agent, effort in keys:
        rows = [r for r in scores if (r["set"], r["agent"], r["effort"]) == (s, agent, effort)]
        recs = [r for k, r in latest.items() if (k[0], k[2], k[3]) == (s, agent, effort)]
        m = _group_metrics(rows, recs)
        cats: dict[str, dict] = {}
        for cat in sorted({r["category"] for r in rows}):
            crow = [r for r in rows if r["category"] == cat]
            crec = [x for x in recs if x.get("category") == cat]
            cats[cat] = _group_metrics(crow, crec)
        accs = [c["field_accuracy"] for c in cats.values() if c["field_accuracy"] is not None]
        m["unweighted_accuracy"] = sum(accs) / len(accs) if accs else None
        m["categories"] = cats
        m["agent"], m["effort"] = agent, effort
        out["sets"].setdefault(s, []).append(m)
    return out


_COLS = [("tasks", "tasks", "i"), ("fields", "fields", "i"), ("right", "right", "i"), ("partial", "partial", "i"),
         ("wrong", "wrong", "i"), ("blank", "blank", "i"), ("unscored", "unscored", "i"),
         ("field_accuracy", "field acc", "f"), ("unweighted_accuracy", "unweighted acc", "f"),
         ("task_accuracy", "task acc", "f"), ("cell_accuracy", "cell acc", "f"), ("cost_usd", "cost $", "m"),
         ("cost_per_correct_task", "$/correct task", "m"), ("cost_per_correct_field", "$/correct field", "m"),
         ("citation_precision", "cite precision", "f"), ("citation_coverage", "cite coverage", "f"),
         ("calibration", "calibration", "f"), ("unsupported_not_right", "unsupported<1", "i"),
         ("latency_median_ms", "p50 ms", "i"), ("latency_p90_ms", "p90 ms", "i"), ("failure_rate", "failure rate", "f")]


def _fmt(v: Any, k: str) -> str:
    if v is None:
        return "-"
    return {"i": f"{v:.0f}", "f": f"{v:.3f}", "m": f"{v:.4f}"}[k]


def _table(head: list[str], body: list[list[str]]) -> str:
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "|".join("---" for _ in head) + "|"]
                     + ["| " + " | ".join(r) + " |" for r in body])


def render_markdown(summary: dict, sweep: str = "") -> str:
    out = [f"# Benchmark scores {sweep}".rstrip(), "",
           "Generated by `bench.score` from scores.jsonl; do not edit by hand. Accuracy is over scored fields "
           "(judge errors and skipped judging are counted as `unscored`, not guessed).", ""]
    for s, groups in sorted(summary["sets"].items()):
        out += [f"## Set {s}", ""]
        body = [[g["agent"], g["effort"]] + [_fmt(g.get(k), t) for k, _, t in _COLS] for g in groups]
        out += [_table(["agent", "effort"] + [h for _, h, _ in _COLS], body), "", f"### Set {s} by category", ""]
        body = []
        for g in groups:
            for cat, c in g["categories"].items():
                if not c.get("tasks"):   # a category this agent and effort never ran
                    continue
                body.append([cat, g["agent"], g["effort"]] + [_fmt(c.get(k), t) for k, _, t in _COLS])
        out += [_table(["category", "agent", "effort"] + [h for _, h, _ in _COLS], body), ""]
    sc = summary.get("scoring") or {}
    out += ["## Cost of scoring", "",
            f"Judge: ${sc.get('judge_usd', 0.0):.4f}. Citation fetches: ${sc.get('citation_fetch_usd', 0.0):.4f}.", ""]
    return "\n".join(out)


# ---------------------------------------------------------------- files and CLI

def load_runs(sweep_dir: Path) -> list[dict]:
    p = Path(sweep_dir) / "runs.jsonl"
    return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]


def _write_jsonl(path: Path, items: list[dict]) -> None:
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        for it in items:
            fh.write(json.dumps(it, ensure_ascii=False, default=str) + "\n")


def title(sweep: str, check: int) -> str:
    return sweep if check == 1 else f"{sweep}, citation check v{check} applied to the same runs"


async def run_scoring(sweep: str, *, root: Path = RESULTS, tasks: list[Task] | None = None,
                      judge_client=None, fetch=None, seed: int = 7, check: int = 1,
                      traces: Path = ROOT / "traces") -> dict:
    d = Path(root) / sweep
    suffix = "" if check == 1 else f"_v{check}"
    records = replay_check(load_runs(d), check, traces)
    if tasks is None:
        tasks = load_tasks(sorted({r["set"] for r in records}))
    jp = d / "judgments.jsonl"
    stored = [json.loads(x) for x in jp.read_text(encoding="utf-8").splitlines() if x.strip()] if jp.exists() else []
    rows, new, scoring = await score_records(records, tasks, judge_client=judge_client, fetch=fetch, seed=seed,
                                             stored=stored, check=check)
    judgments = stored + new   # append-only: every judgment ever paid for, and its cost
    scoring["judge_usd"] = sum(float(j.get("cost_usd") or 0) for j in judgments)
    summary = summarize(rows, records, scoring)
    _write_jsonl(d / f"scores{suffix}.jsonl", rows)
    _write_jsonl(d / "judgments.jsonl", judgments)
    (d / f"summary{suffix}.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False, default=str) + "\n",
                                    encoding="utf-8", newline="\n")
    (d / f"summary{suffix}.md").write_text(render_markdown(summary, title(sweep, check)), encoding="utf-8",
                                           newline="\n")
    return summary


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Score a benchmark sweep")
    ap.add_argument("--sweep", required=True)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--no-judge", action="store_true")
    ap.add_argument("--no-citations", action="store_true")
    a = ap.parse_args(argv)
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    judge_client = fetch = None
    if not a.no_judge:
        import anthropic
        judge_client = anthropic.AsyncAnthropic()
    if not a.no_citations:
        from lagent.linkup import LinkupClient
        client = LinkupClient()

        async def inner(url: str) -> str | None:
            return (await client.fetch(url)).text or None
        fetch = PageCache(inner, RESULTS / ".page_cache")

    async def both() -> None:
        for check in (1, 2):
            summary = await run_scoring(a.sweep, judge_client=judge_client, fetch=fetch, seed=a.seed, check=check)
            print(render_markdown(summary, title(a.sweep, check)))
    asyncio.run(both())


if __name__ == "__main__":
    main()
