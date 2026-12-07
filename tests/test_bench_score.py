"""bench.score: rule scorer, row matching, cited URLs, judge mapping, citation states, metrics. No network."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from bench.judge import label_map_for
from bench.model import GoldField, Task, flatten_gold
from bench import score as S


# ---------------------------------------------------------------- builders

def scalar_task(tid="1", gold=None, meta=None, cat="company"):
    gold = gold or {"ceo": "Tim Cook", "hq": "Cupertino"}
    return Task(set="A", id=tid, category=cat, scoring="fields",
                request={"query": "Who runs Apple?", "outputSchema": {"type": "object", "properties": {k: {} for k in gold}}},
                gold=gold, gold_meta=meta or {})


def table_task():
    return Task(
        set="B", id="B05", category="enrichment", scoring="table",
        request={"query": "ceo and siren", "input": {"data": [{"company": "Alpha"}, {"company": "Beta"}, {"company": "Gamma"}]},
                 "outputSchema": {"type": "object", "properties": {"rows": {"type": "array", "items": {
                     "type": "object", "properties": {"company": {}, "siren": {}, "ceo": {}}}}}}},
        gold={"rows": [{"company": "Alpha", "siren": "111111111", "ceo": "Ann Lee"},
                       {"company": "Beta", "siren": "222222222", "ceo": "Bob Roy"},
                       {"company": "Gamma", "siren": "333333333", "ceo": "Cy Dunn"}]},
        gold_meta={"rows": {"Alpha": {"ceo": {"accept": ""}}}})


def rec(task, agent, structured, effort="low", status="completed", cost=0.01, ms=100, citations=None, grounding=None):
    return {"sweep": "t", "set": task.set, "task_id": task.id, "category": task.category, "agent": agent,
            "effort": effort, "started_at": "x", "ms": ms, "status": status, "stop_reason": None, "cost_usd": cost,
            "structured": structured, "text": None, "grounding": grounding or [], "citations": citations,
            "run_id": "r", "error": None, "request": {}, "agent_version": "v", "raw": None}


def field(kind="scalar", gold="x", meta=None):
    return GoldField(path="f", kind=kind, gold=gold, meta=meta or {})


# ---------------------------------------------------------------- rule scorer

@pytest.mark.parametrize("gold,value,meta,expect", [
    ("Clément Petit", "clement PETIT", None, 1.0),                       # accents and case
    ("Back Market", "Back Market, Inc.", None, 1.0),                      # company suffix
    ("Standard & Poor's", "Standard and Poors", None, 1.0),
    ("Paris", "Ile-de-France", {"accept": "Greater Paris; Ile-de-France"}, 1.0),   # accept alternative
    ("5660000000", "5.66 billion", None, 1.0),                           # numbers
    ("5660000000", "$5,660,000,000", None, 1.0),
    ("2014-08-01", "1 August 2014", None, 1.0),                          # dates
    ("2014-08-01", "August 1, 2014", None, 1.0),
    ("2014", "2014-08-01", None, None),                                  # more precise than the key: judge
    ("Paris", None, None, 0.0),                                          # blank
    (None, None, None, 1.0),                                             # not found, as expected
    ("2014", "2015", None, 0.0),                                         # year mismatch
    ("2014-08-01", "2014-08-02", None, 0.0),
    ("2014", "2015", {"accept": "2015 also seen"}, None),               # accept present: no automatic wrong
    ("Chief Executive Officer", "CEO of the company", None, None),       # free text: judge
    (None, "about $4 billion", None, None),
])
def test_rule_score(gold, value, meta, expect):
    assert S.rule_score(field(gold=gold, meta=meta), value)[0] == expect


def test_rule_rejects_wrong_alternatives_in_accept():
    got = S.accepted_values("Paris", "Reject Lyon; Greater Paris; a very long sentence with more than six words here; x = y")
    assert got == ["Paris", "Greater Paris"]


def test_rule_list_and_rubric():
    f = field("list", ["Belgium", "Canada"])
    assert S.rule_score(f, ["canada", "BELGIUM"])[0] == 1.0
    assert S.rule_score(f, ["Canada", "Belgium", "Greece"])[0] is None
    assert S.rule_score(f, None)[0] == 0.0
    r = field("rubric", None)
    assert S.rule_score(r, "a long report")[0] is None


# ---------------------------------------------------------------- reading a run

def test_values_for_table_matches_by_key_and_missing_row():
    t = table_task()
    r = rec(t, "linkup", {"rows": [{"company": "gamma", "siren": "333333333", "ceo": "Cy Dunn"},
                                   {"company": "ALPHA", "siren": "111111111", "ceo": None}]})
    v = S.values_for(t, r)
    assert v["rows[Alpha].siren"] == "111111111"
    assert v["rows[Alpha].ceo"] is None
    assert v["rows[Gamma].ceo"] == "Cy Dunn"
    assert v["rows[Beta].siren"] is None and v["rows[Beta].ceo"] is None


def test_values_for_not_completed_is_none():
    t = scalar_task()
    r = rec(t, "exa", {"ceo": "Tim Cook"}, status="failed")
    assert S.values_for(t, r) == {"ceo": None, "hq": None}


@pytest.mark.parametrize("status", ["failed", "timed_out", "error"])
async def test_a_failed_run_gets_no_credit_for_not_found_fields(status):
    t = scalar_task(gold={"ceo": "Tim Cook", "berlin_staff": None})
    nulls = {"ceo": None, "berlin_staff": None}
    recs = [rec(t, "exa", nulls), rec(t, "linkup", nulls, status=status)]
    rows, _, _ = await S.score_records(recs, [t])
    by = {(r["agent"], r["path"]): r for r in rows}
    assert by[("exa", "berlin_staff")]["score"] == 1.0                  # an honest null from a finished run
    for path in nulls:
        r = by[("linkup", path)]
        assert (r["score"], r["status"], r["method"], r["answer_type"]) == (0.0, "blank", "run_failed", None)
    exa, ours = S.summarize(rows, recs)["sets"]["A"]
    assert (exa["right"], exa["calibration"]) == (1, 0.5) and (ours["right"], ours["calibration"]) == (0, 0.0)


def test_cited_urls_ours_and_exa_grounding():
    t = table_task()
    rows = [{"company": "Gamma", "ceo": "Cy Dunn"}, {"company": "Alpha", "ceo": "Ann Lee"},
            {"company": "Beta", "ceo": "Bob Roy"}]
    ours = rec(t, "linkup", {"rows": rows},
               citations={"rows[2].ceo": {"url": "http://beta", "field_type": "sourced"},
                          "rows[1].ceo": {"url": "http://alpha", "field_type": "estimate"}},
               grounding=[{"field": "rows[0].ceo", "citations": [{"url": "http://g-fallback"}]}])
    assert S.cited_urls(t, ours, "rows[Beta].ceo") == ["http://beta"]
    assert S.cited_urls(t, ours, "rows[Alpha].ceo") == ["http://alpha"]
    assert S._cites(t, ours, "rows[Alpha].ceo")[1] == "estimate"
    assert S.cited_urls(t, ours, "rows[Gamma].ceo") == ["http://g-fallback"]   # falls back to grounding
    exa = rec(t, "exa", {"rows": [{"company": "Alpha", "ceo": "Ann Lee"}, {"company": "Beta", "ceo": "x"}]},
              grounding=[{"field": "rows.0.ceo", "citations": [{"url": "http://a1"}, {"url": "http://a2"}]},
                         {"field": 'rows[1]["ceo"]', "citations": [{"url": "http://b1"}]},
                         {"field": "rows[1]", "citations": [{"url": "http://row-level"}]}])
    assert S.cited_urls(t, exa, "rows[Alpha].ceo") == ["http://a1", "http://a2"]
    assert S.cited_urls(t, exa, "rows[Beta].ceo") == ["http://b1"]
    assert S.cited_urls(t, exa, "rows[Beta].siren") == ["http://row-level"]
    assert S.cited_urls(t, exa, "rows[Gamma].ceo") == []                       # exa dropped that row
    st = scalar_task()
    plain = rec(st, "exa", {"ceo": "Tim Cook"}, grounding=[{"field": "ceo", "citations": [{"url": "http://c"}]}])
    assert S.cited_urls(st, plain, "ceo") == ["http://c"]


# ---------------------------------------------------------------- the judge

class FakeJudge:
    """Grades by the label map: results is {(item id, agent): result dict}."""

    def __init__(self, results, seed=7, task_key="", effort="low", agents=("exa", "linkup")):
        self.results, self.seed, self.prompts = results, seed, []
        self.messages = SimpleNamespace(create=self._create)

    async def _create(self, **kw):
        prompt = kw["messages"][0]["content"]
        self.prompts.append(prompt)
        tkey, effort = self.key
        lm = label_map_for(tkey, effort, ["linkup", "exa"], self.seed)
        items = {}
        for (iid, agent), res in self.results.items():
            lbl = next(k for k, v in lm.items() if v == agent)
            items.setdefault(iid, {})[lbl] = res
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=json.dumps({"items": items}))],
                               stop_reason="end_turn",
                               usage=SimpleNamespace(input_tokens=1000, output_tokens=200,
                                                     cache_read_input_tokens=0, cache_creation_input_tokens=0))


def world():
    free = scalar_task("1", {"role": "Chief Executive Officer", "hq": "Cupertino"})
    lst = Task(set="B", id="B27", category="long_list", scoring="list",
               request={"query": "founders?", "outputSchema": {"type": "object", "properties": {"items": {}, "count": {}}}},
               gold={"items": ["Belgium", "Canada", "Denmark", "France"], "count": 4},
               gold_meta={"count": {"accept": "4"}})
    rub = Task(set="B", id="B29", category="deep_research", scoring="fields+rubric",
               request={"query": "explain", "outputSchema": {"type": "object", "properties": {"year": {}, "report": {}}}},
               gold={"year": "2025-08-02", "report": None}, rubric=[{"id": "r1", "point": "p1", "weight": 2},
                                                                    {"id": "r2", "point": "p2", "weight": 1}])
    recs = [
        rec(free, "linkup", {"role": "CEO of the company", "hq": "Cupertino"}, cost=0.02),
        rec(free, "exa", {"role": "CFO", "hq": "Cupertino"}, cost=0.05),
        rec(lst, "linkup", {"items": ["Belgium", "Canada", "Denmark", "Spain"], "count": "4"}),
        rec(lst, "exa", {"items": ["Belgium", "Canada", "Denmark", "France"], "count": 4}),
        rec(rub, "linkup", {"year": "2025-08-02", "report": "report text one"}),
        rec(rub, "exa", {"year": "2025-08-03", "report": "report text two"}),
    ]
    return [free, lst, rub], recs


async def test_judge_maps_back_to_the_right_agent_and_scores_lists_and_rubrics():
    tasks, recs = world()
    judge = FakeJudge({("role", "linkup"): {"score": 1, "type": "fact"}, ("role", "exa"): {"score": 0, "type": "fact"}})
    results = {
        "A:1": {("role", "linkup"): {"score": 1, "type": "fact"}, ("role", "exa"): {"score": 0, "type": "fact"}},
        "B:B27": {("items", "linkup"): {"matched": 3, "extra": 1}},
        "B:B29": {("report", "linkup"): {"points": ["r1"]}, ("report", "exa"): {"points": ["r1", "r2"]}},
    }

    class Router:
        def __init__(self):
            self.messages = SimpleNamespace(create=self.create)
            self.prompts = []

        async def create(self, **kw):
            p = kw["messages"][0]["content"]
            self.prompts.append(p)
            key = ("A:1", "low") if "Who runs Apple?" in p else (("B:B27", "low") if "founders?" in p else ("B:B29", "low"))
            fj = FakeJudge(results[key[0]])
            fj.key = key
            return await fj._create(**kw)

    router = Router()
    rows, judgments, scoring = await S.score_records(recs, tasks, judge_client=router, fetch=None, seed=7)
    by = {(r["task_id"], r["agent"], r["path"]): r for r in rows}
    assert by[("1", "linkup", "role")]["score"] == 1.0 and by[("1", "linkup", "role")]["method"] == "judge"
    assert by[("1", "exa", "role")]["score"] == 0.0 and by[("1", "exa", "role")]["status"] == "wrong"
    assert by[("1", "linkup", "hq")]["method"] == "rule"
    li = by[("B27", "linkup", "items")]
    assert li["score"] == 0.6 and (li["matched"], li["extra"]) == (3, 1) and li["status"] == "partial"
    assert by[("B27", "exa", "items")]["method"] == "rule" and by[("B27", "exa", "items")]["score"] == 1.0
    assert by[("B27", "linkup", "count")]["score"] == 1.0
    assert by[("B29", "linkup", "report")]["score"] == pytest.approx(2 / 3)
    assert by[("B29", "exa", "report")]["score"] == 1.0
    assert by[("B29", "exa", "year")]["score"] == 0.0           # date mismatch, rule
    jm = {j["task_key"]: j for j in judgments}
    assert jm["A:1"]["label_map"] == label_map_for("A:1", "low", ["linkup", "exa"], 7)
    assert scoring["judge_usd"] > 0 and jm["A:1"]["raw_text"]
    # blindness: the prompt shows values under labels, never the agent names
    p = next(x for x in router.prompts if "Who runs Apple?" in x)
    lbl = next(k for k, v in jm["A:1"]["label_map"].items() if v == "linkup")
    block = p.split("How to grade")[0].lower()
    assert f"{lbl}: CEO of the company" in p and "linkup" not in block and "exa" not in block


@pytest.mark.parametrize("matched,extra,expect", [
    (4, 0, 1.0), (3, 0, 0.75), (0, 0, 0.0),     # no extras: the share of the key found
    (4, 4, 0.5), (4, 12, 0.25), (3, 1, 0.6),    # every wrong extra costs, even with the whole key found
])
def test_wrong_extra_list_items_lower_the_score(matched, extra, expect):
    f = field("list", ["Belgium", "Canada", "Denmark", "France"])
    assert S._judge_result(f, scalar_task(), {"matched": matched, "extra": extra})["score"] == expect


async def test_judge_errors_are_counted_not_guessed_and_no_judge_skips():
    tasks, recs = world()

    class Empty:
        def __init__(self):
            self.messages = SimpleNamespace(create=self.create)

        async def create(self, **kw):
            return SimpleNamespace(content=[SimpleNamespace(type="text", text='{"items": {}}')], stop_reason="end_turn",
                                   usage=SimpleNamespace(input_tokens=1, output_tokens=1, cache_read_input_tokens=0,
                                                         cache_creation_input_tokens=0))
    rows, judgments, _ = await S.score_records(recs, tasks, judge_client=Empty())
    err = [r for r in rows if r["method"] == "judge_error"]
    assert err and all(r["score"] is None and r["status"] == "unscored" for r in err)
    assert judgments and all(j["errors"] for j in judgments)
    rows2, j2, _ = await S.score_records(recs, tasks, judge_client=None)
    assert j2 == [] and any(r["method"] == "judge_skipped" and r["score"] is None for r in rows2)
    summ = S.summarize(rows, recs)
    assert summ["sets"]["A"][0]["judge_errors"] >= 1


async def test_one_malformed_judge_entry_keeps_the_other_grades_and_the_cost():
    gold = {"items": ["Belgium", "Canada"], "role": "Chief Executive Officer", "report": None}
    t = Task(set="B", id="B1", category="c", scoring="fields+rubric", request={"query": "Q"}, gold=gold,
             rubric=[{"id": "r1", "point": "p1"}])
    answer = {"items": ["Belgium", "Spain"], "role": "CEO of the company", "report": "text"}
    recs = [rec(t, a, answer) for a in ("linkup", "exa")]
    bad = {"items": {"matched": "all", "extra": 0}, "role": {"score": 1, "type": "fact"}, "report": {"points": 3}}
    good = {"items": {"matched": 1, "extra": 1}, "role": {"score": 1, "type": "fact"}, "report": {"points": ["r1"]}}
    judge = FakeJudge({(p, a): res[p] for a, res in (("linkup", bad), ("exa", good)) for p in gold})
    judge.key = ("B:B1", "low")
    rows, (j,), scoring = await S.score_records(recs, [t], judge_client=judge)
    by = {(r["agent"], r["path"]): (r["method"], r["score"]) for r in rows}
    assert by[("linkup", "items")] == by[("linkup", "report")] == ("judge_error", None)
    assert by[("linkup", "role")] == by[("exa", "role")] == by[("exa", "report")] == ("judge", 1.0)
    assert by[("exa", "items")] == ("judge", 1 / 3)
    assert len(j["errors"]) == 2 and j["cost_usd"] > 0 and scoring["judge_usd"] > 0


@pytest.mark.parametrize("text", ['{"items": [1, 2]}', '["x"]', "no json", "{broken}"])
def test_a_judge_reply_in_the_wrong_shape_is_reported(text):
    from bench.judge import JudgeItem, parse
    assert parse(text, [JudgeItem("f", "scalar", "x", None, {})], {"A": "exa"}) == ({}, ["f: missing"])


# ---------------------------------------------------------------- citations

def test_check_citation_states():
    page = "Tim Cook is the chief executive officer of Apple. Apple was founded in 1976."
    assert S.check_citation("Tim Cook", [page], ["u1"])[0] == "supported"
    assert "Tim Cook" in S.check_citation("Tim Cook", [page], ["u1"])[2]
    assert S.check_citation("Sundar Pichai", [page], ["u1"])[0] == "unsupported"
    assert S.check_citation("1977", [page], ["u1"])[0] == "unsupported"
    assert S.check_citation("Tim Cook", [None, None], ["u1", "u2"])[0] == "unreachable"
    assert S.check_citation("Tim Cook", [None, page], ["u1", "u2"]) [:2] == ("supported", "u2")
    assert S.check_citation("Tim Cook", [], [])[0] == "no_citation"


async def test_citation_check_same_for_both_agents_and_counts_cost(tmp_path):
    t = scalar_task()
    pages = {"http://ok": "Tim Cook leads the company from Cupertino.", "http://other": "nothing relevant here"}
    calls = []

    async def inner(url):
        calls.append(url)
        return pages.get(url)
    fetch = S.PageCache(inner, tmp_path / "cache")
    recs = [rec(t, "linkup", {"ceo": "Tim Cook", "hq": "Cupertino"},
                citations={"ceo": {"url": "http://ok", "field_type": "sourced"}, "hq": {"url": "http://gone"}}),
            rec(t, "exa", {"ceo": "Tim Cook", "hq": "Cupertino"},
                grounding=[{"field": "ceo", "citations": [{"url": "http://other"}]},
                           {"field": "hq", "citations": [{"url": "http://ok"}]}])]
    rows, _, scoring = await S.score_records(recs, [t], fetch=fetch)
    by = {(r["agent"], r["path"]): r for r in rows}
    assert by[("linkup", "ceo")]["citation"] == "supported" and by[("linkup", "ceo")]["cited_url"] == "http://ok"
    assert by[("linkup", "ceo")]["answer_type"] == "sourced_fact" and by[("linkup", "ceo")]["excerpt"]
    # a page that could not be fetched is not held against either agent
    assert by[("linkup", "hq")]["citation"] == "unreachable" and by[("linkup", "hq")]["answer_type"] == "sourced_fact"
    assert by[("exa", "ceo")]["citation"] == "unsupported"
    assert by[("exa", "hq")]["citation"] == "supported"
    assert sorted(calls) == ["http://gone", "http://ok", "http://other"]
    assert scoring["citation_fetches"] == 3 and scoring["citation_fetch_usd"] > 0
    await fetch("http://ok")           # cached: no new live fetch
    assert len(calls) == 3
    # no citation at all
    recs2 = [rec(t, "exa", {"ceo": "Tim Cook", "hq": None})]
    rows2, _, _ = await S.score_records(recs2, [t], fetch=fetch)
    d = {r["path"]: r for r in rows2}
    assert d["ceo"]["citation"] == "no_citation" and d["ceo"]["answer_type"] == "unsupported"
    assert d["hq"]["citation"] == "not_applicable" and d["hq"]["answer_type"] == "not_found" and d["hq"]["status"] == "blank"


async def test_estimate_answer_type_and_last_record_wins():
    t = scalar_task(gold={"ceo": "Tim Cook"})
    old = rec(t, "linkup", {"ceo": "Wrong"})
    new = rec(t, "linkup", {"ceo": "Tim Cook"}, citations={"ceo": {"url": "http://x", "field_type": "estimate"}})
    rows, _, _ = await S.score_records([old, new], [t])
    assert len(rows) == 1 and rows[0]["score"] == 1.0 and rows[0]["answer_type"] == "labeled_estimate"


# ---------------------------------------------------------------- metrics

def srow(task_id, cat, score, status, atype, citation, value="v", gold="g", expected="sourced", method="rule", kind="scalar", path="f"):
    return {"set": "A", "task_id": task_id, "category": cat, "agent": "linkup", "effort": "low", "path": path,
            "kind": kind, "gold": gold, "value": value, "expected_type": expected, "method": method, "score": score,
            "status": status, "answer_type": atype, "citation": citation, "cited_url": None, "excerpt": None,
            "judge_type": None, "matched": None, "extra": None}


def test_summarize_hand_computed():
    rows = [srow("t1", "c1", 1.0, "right", "sourced_fact", "supported"),
            srow("t1", "c1", 0.0, "wrong", "unsupported", "unsupported", path="g"),
            srow("t2", "c1", 1.0, "right", "not_found", "not_applicable", value=None, gold=None, expected="not_found"),
            srow("t3", "c2", 0.5, "partial", "labeled_estimate", "no_citation")]
    base = {"set": "A", "agent": "linkup", "effort": "low"}
    recs = [dict(base, task_id="t1", category="c1", status="completed", cost_usd=0.01, ms=100),
            dict(base, task_id="t2", category="c1", status="completed", cost_usd=0.02, ms=200),
            dict(base, task_id="t3", category="c2", status="failed", cost_usd=0.03, ms=300)]
    m = S.summarize(rows, recs)["sets"]["A"][0]
    assert (m["fields"], m["right"], m["partial"], m["wrong"], m["blank"]) == (4, 2, 1, 1, 0)
    assert m["field_accuracy"] == pytest.approx(0.625)
    assert m["tasks_right"] == 1 and m["task_accuracy"] == pytest.approx(1 / 3)
    assert m["cost_usd"] == pytest.approx(0.06)
    assert m["cost_per_correct_task"] == pytest.approx(0.06) and m["cost_per_correct_field"] == pytest.approx(0.03)
    assert m["citation_precision"] == pytest.approx(0.5)
    assert m["citation_coverage"] == pytest.approx(2 / 3)
    assert m["calibration"] == pytest.approx(0.75) and m["unsupported_not_right"] == 1
    assert m["latency_median_ms"] == 200 and m["latency_p90_ms"] == 300
    assert m["failure_rate"] == pytest.approx(1 / 3)
    assert m["categories"]["c1"]["field_accuracy"] == pytest.approx(2 / 3)
    assert m["categories"]["c2"]["field_accuracy"] == pytest.approx(0.5)
    assert m["unweighted_accuracy"] == pytest.approx((2 / 3 + 0.5) / 2)
    assert m["cell_accuracy"] is None


async def test_retries_keep_the_cost_and_failures_of_earlier_attempts():
    t = scalar_task(gold={"ceo": "Tim Cook"})
    recs = [rec(t, "linkup", None, status="failed", cost=0.30), rec(t, "linkup", None, status="error", cost=None),
            rec(t, "linkup", {"ceo": "Tim Cook"}, cost=0.35, ms=700),
            rec(t, "exa", {"ceo": "Tim Cook"}, cost=0.50), rec(t, "exa", None, status="out_of_credit", cost=0.0)]
    before = json.dumps(recs)
    rows, _, _ = await S.score_records(recs, [t])
    exa, ours = S.summarize(rows, recs)["sets"]["A"]
    assert ours["right"] == 1 and ours["runs"] == 1 and ours["latency_median_ms"] == 700   # the last attempt is graded
    assert ours["cost_usd"] == pytest.approx(0.65) and ours["cost_per_correct_task"] == pytest.approx(0.65)
    assert ours["failure_rate"] == pytest.approx(2 / 3)
    assert exa["cost_usd"] == 0.50 and exa["failure_rate"] == 0
    assert json.dumps(recs) == before


def test_summarize_no_correct_gives_null_cost_per_correct():
    rows = [srow("t1", "c1", 0.0, "wrong", "unsupported", "unsupported")]
    recs = [{"set": "A", "agent": "linkup", "effort": "low", "task_id": "t1", "category": "c1", "status": "completed",
             "cost_usd": 0.01, "ms": 5}]
    m = S.summarize(rows, recs)["sets"]["A"][0]
    assert m["cost_per_correct_task"] is None and m["cost_per_correct_field"] is None


async def test_run_scoring_writes_files(tmp_path):
    tasks, recs = world()
    d = tmp_path / "sw"
    d.mkdir()
    (d / "runs.jsonl").write_text("\n".join(json.dumps(r) for r in recs) + "\n", encoding="utf-8")
    summary = await S.run_scoring("sw", root=tmp_path, tasks=tasks, judge_client=None, fetch=None)
    for name in ("scores.jsonl", "judgments.jsonl", "summary.json", "summary.md"):
        assert (d / name).exists()
    md = (d / "summary.md").read_text(encoding="utf-8")
    assert "## Set A" in md and "## Set B" in md and "by category" in md and "field acc" in md
    assert "\r" not in md
    assert json.loads((d / "summary.json").read_text(encoding="utf-8"))["sets"].keys() == summary["sets"].keys()
    scored = [json.loads(x) for x in (d / "scores.jsonl").read_text(encoding="utf-8").splitlines()]
    assert {"method", "score", "status", "answer_type", "citation", "judge_type"} <= set(scored[0])


def test_set_a_notes_reach_the_judge_but_never_the_rule_scorer():
    from bench.model import flatten_gold as flat, load_set_a
    from bench.score import latest_records, rule_score as rule
    tasks = {t.id: t for t in load_set_a()}
    employees = flat(tasks["6"])[0]
    assert "accept 300-700" in employees.meta["notes"] and "accept" not in employees.meta
    cto = flat(tasks["16"])[0]                      # ambiguous: an honest null is right, a name is judged
    assert rule(cto, None)[0] == 1.0 and rule(cto, "Rahul Patil")[0] is None
    revenue = next(f for f in flat(tasks["10"]) if f.path == "revenue_usd")
    assert rule(revenue, "115782000000")[0] is None and rule(revenue, "57006000000")[0] == 0.0
    ok = {"set": "A", "task_id": "1", "agent": "exa", "effort": "low", "status": "completed"}
    assert list(latest_records([ok, {**ok, "status": "out_of_credit"}]).values()) == [ok]


async def test_rescoring_reuses_judgments_until_the_key_or_the_answer_changes(tmp_path):
    t = Task(set="A", id="1", category="c", scoring="fields", request={"query": "Q"}, gold={"role": "chief of staff"},
             gold_meta={"role": {}})
    runs = [{**rec(t, a, {"role": v})} for a, v in (("linkup", "head of staff"), ("exa", "boss"))]
    (tmp_path / "sw").mkdir()
    runs_file = tmp_path / "sw" / "runs.jsonl"

    class Judge:
        n = 0

        def __init__(self):
            self.messages = self

        async def create(self, **kw):
            Judge.n += 1
            return SimpleNamespace(
                content=[SimpleNamespace(type="text", text=json.dumps({"items": {"role": {
                    "A": {"score": 1, "type": "fact"}, "B": {"score": 1, "type": "fact"}}}}))],
                stop_reason="end_turn", usage=SimpleNamespace(input_tokens=1, output_tokens=1,
                                                              cache_read_input_tokens=0, cache_creation_input_tokens=0))

    async def score():
        runs_file.write_text("\n".join(json.dumps(r) for r in runs) + "\n", encoding="utf-8")
        await S.run_scoring("sw", root=tmp_path, tasks=[t], judge_client=Judge())
        return Judge.n

    assert await score() == 1
    assert await score() == 1                                  # nothing changed: no new call
    runs[0]["structured"] = {"role": "aide"}
    assert await score() == 2                                  # a new answer is judged
    t.gold_meta["role"]["accept"] = "an aide counts as well here, the note now says so"
    assert await score() == 3                                  # a new key is judged


def test_task_2_accepts_either_round():
    from bench.model import load_set_a
    amount, date = S.flatten_gold(next(t for t in load_set_a() if t.id == "2"))
    assert S.rule_score(date, "2026-09-08")[0] == 1.0 and S.rule_score(date, "November 19, 2026")[0] == 1.0
    assert S.rule_score(amount, "110000000")[0] == 1.0
    assert S.rule_score(amount, "EUR 1.7B")[0] is None and "Deutsche Telekom" in S._accept_text(amount)


def test_replay_restores_only_what_check_v2_accepts(tmp_path):
    t = Task(set="A", id="28", category="c", scoring="fields", gold={"population": "132117", "year": "2023"},
             request={"query": "Q", "outputSchema": {"properties": {"population": {"type": ["string", "null"]}}}})
    r = rec(t, "linkup", {"population": None, "year": None})
    r["run_id"] = "tr"
    r["request"] = t.request
    r["citations"] = {k: {"value": None, "field_type": "not_found", "url": "u", "citation_status": "value_not_in_quote",
                          "reason": "unverified (value_not_in_quote): x"} for k in ("population", "year")}
    (tmp_path / "tr.jsonl").write_text("\n".join(json.dumps({
        "kind": "verify", "row_index": None, "field": f, "value": v, "quote": "Annecy : 132 117",
        "field_type": "sourced"}) for f, v in (("population", "132117"), ("year", "2023"))), encoding="utf-8")
    assert S.replay_check([r], 1, tmp_path) == [r]
    new = S.replay_check([r], 2, tmp_path)[0]
    assert new["structured"] == {"population": "132117", "year": None} and r["structured"]["population"] is None
    assert new["citations"]["population"]["field_type"] == "sourced"


def test_replay_ignores_a_failed_repair_quote(tmp_path):
    """Set A task 2 in setA-v2: the repair quoted "Published: 2026-09-08", which is not on the page."""
    t = Task(set="A", id="2", category="c", scoring="fields", gold={"date": "2026-09-08"}, request={"query": "Q"})
    r = rec(t, "linkup", {"date": None})
    r.update(run_id="tr", request=t.request, citations={"date": {"reason": "unverified (value_not_in_quote): x"}})
    base = {"kind": "verify", "row_index": None, "field": "date", "value": "2026-09-08", "field_type": "sourced"}
    (tmp_path / "tr.jsonl").write_text("\n".join(json.dumps(base | e) for e in (
        {"quote": "Mistral AI on Tuesday said it has raised money"},
        {"quote": "Published: 2026-09-08", "stage": "repair", "status": "quote_not_on_page"})), encoding="utf-8")
    assert S.replay_check([r], 2, tmp_path)[0]["structured"] == {"date": None}


def test_page_check_versions():
    page = ["Cresta was bought for $2.7B on 2026-11-02."]
    for value in ("Approximately $2.7 billion", "November 2, 2026"):
        assert S.check_citation(value, page, ["u"], 1)[0] == "unsupported"
        assert S.check_citation(value, page, ["u"], 2)[0] == "supported"


def test_every_set_b_cell_finds_its_notes_and_dropped_cells_are_not_scored():
    from bench.model import load_set_b
    tasks = {t.id: {f.path: f for f in S.flatten_gold(t)} for t in load_set_b()}
    cells = [f for fs in tasks.values() for f in fs.values() if f.kind != "rubric"]
    assert all(f.meta.get("accept") and f.meta.get("source") for f in cells)
    for tid, gone in (("B04", "rows[Rappi].ceo_since"), ("B04", "rows[Razorpay].ceo_since"), ("B08", "rows[Mollie].ceo")):
        assert gone not in tasks[tid]
    dimon = tasks["B01"]["rows[JPMorgan Chase].ceo_since"]
    assert S.rule_score(dimon, "2005-12-31")[0] is None          # in the accept note: the judge decides
    ermotti = tasks["B03"]["rows[UBS Group].ceo_since"]
    assert S.rule_score(ermotti, "2023-04")[0] == 1.0 and S.rule_score(ermotti, "2011")[0] is None


def test_funding_rounds_allow_a_month_either_way():
    from bench.model import load_set_a, load_set_b
    b = {t.id: {f.row_key: f for f in S.flatten_gold(t) if f.column == "latest_round"} for t in load_set_b()}
    assert {k for k, v in b.items() if v} == {"B07", "B08"}
    modal, mollie, supabase = b["B07"]["Modal"], b["B08"]["Mollie"], b["B07"]["Supabase"]   # 2026-10, 2021-06, 2026-10
    for ok in ("Series D, $750M, 2026-09", "Series D, $750 million, 2026-11", "Series D, $750M, 2026-10-14"):
        assert S.rule_score(modal, ok)[0] == 1.0
    assert S.rule_score(mollie, "Series C, \u20ac665M, 2021-07")[0] == 1.0          # either currency in the key
    assert S.rule_score(supabase, "$150M, 2026-09")[0] == 1.0
    # Two months out, another amount, another series or no date: never settled by this rule.
    for other in ("Series D, $750M, 2026-08", "Series C, $355M, 2026-10", "Series C, $750M, 2026-10", "Series D, $750M",
                  "Series D, $750M at a $15.75B valuation, 2026-10"):
        assert S.rule_score(modal, other)[0] is None
    assert S._accept_text(modal).endswith(S.ROUND_NOTE)
    # Year ends count as one month; Set A is untouched.
    assert S.same_round("Series D, $250M, 2025-12", b["B07"]["Decagon"].gold)
    assert all(f.column is None and S.ROUND_NOTE not in (S._accept_text(f) or "")
               for t in load_set_a() for f in S.flatten_gold(t))
