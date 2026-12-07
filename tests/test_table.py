"""Enrichment tables, offline: the helpers, parse_cells edge cases, and agent.run on an input.data request.

The fake Claude answers by request content (row runs and batch chunks run concurrently, so never by
order). The fake Linkup returns hits whose snippets hold the facts for the companies named in the query.
"""
import asyncio
import json
import re
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest

from lagent import agent, config, table
from lagent.linkup import SearchResult
from lagent.types import Hit, RunParams, table_spec

TODAY = date(2026, 12, 6)
QUERY = "Fill in the CEO, headquarters city and founding year of each company."
COMPANIES = ["Acme", "Borealis", "Cobalt", "Delta", "Ember", "Fjord", "Gamma"]
CEOS = ["Ada Lin", "Bo Chen", "Cy Ruiz", "Di Park", "Ed Frost", "Flo Weiss", "Gus Ito"]
CITIES = ["Austin", "Boston", "Chicago", "Denver", "El Paso", "Fresno", "Galveston"]
YEARS = [1999, 2004, 2011, 1987, 2015, 1973, 2020]

# company -> column -> (value, sentence); the sentence is verbatim in that company's snippet
FACTS = {}
for _n, _c, _city, _y in zip(COMPANIES, CEOS, CITIES, YEARS):
    FACTS[_n] = {
        "ceo": (_c, f"{_c} is the chief executive officer of {_n}."),
        "hq_city": (_city, f"{_n} is headquartered in {_city}, in the United States."),
        "founded_year": (_y, f"{_n} was founded in {_y} by a group of engineers."),
    }
URLS = {n: f"https://example.com/{n.lower()}" for n in COMPANIES}

ITEM = {"type": "object",
        "properties": {"company": {"type": "string"}, "ceo": {"type": ["string", "null"]},
                       "hq_city": {"type": ["string", "null"]}, "founded_year": {"type": ["integer", "null"]}},
        "required": ["company", "ceo", "hq_city", "founded_year"], "additionalProperties": False}
SCHEMA = {"type": "object", "properties": {"rows": {"type": "array", "items": ITEM}},
          "required": ["rows"], "additionalProperties": False}
ROWS = [{"company": n} for n in COMPANIES]


def make_params(rows=ROWS, effort="low", schema=SCHEMA):
    return RunParams(query=QUERY, effort=effort, output_schema=schema, input_data=rows)


def spec7():
    return table_spec(make_params())


# ---------------------------------------------------------------- fakes

def usage(inp=1000, out=100):
    return SimpleNamespace(input_tokens=inp, output_tokens=out, cache_read_input_tokens=0,
                           cache_creation_input_tokens=0)


def resp(*blocks):
    stop = "tool_use" if any(b.type == "tool_use" for b in blocks) else "end_turn"
    return SimpleNamespace(content=list(blocks), stop_reason=stop, usage=usage(), stop_details=None)


def answer(value, url, quote):
    return {"value": value, "field_type": "sourced", "url": url, "quote": quote, "reason": ""}


class FakeMessages:
    def __init__(self, bad=(), fail=()):
        self.bad, self.fail = set(bad), set(fail)
        self.calls: list[dict] = []

    async def create(self, **kw):
        self.calls.append(kw)
        content = kw["messages"][0]["content"]
        if kw.get("system") == table.BATCH_SYSTEM:
            return resp(SimpleNamespace(type="text", text=json.dumps({"cells": self._cells(content)})))
        company = re.search(r"Task: ([^:]+):", content).group(1)
        if company in self.fail:
            raise RuntimeError("claude is down")
        submit_tool = next(t for t in kw["tools"] if t["name"] == "submit_answer")
        fields = submit_tool["input_schema"]["properties"]["answers"]["properties"]
        answers = {}
        for f in fields:
            value, sentence = FACTS[company][f]
            answers[f] = answer(value, URLS[company], sentence)
        use = SimpleNamespace(type="tool_use", id="s1", name="submit_answer",
                              input={"answers": answers, "note": ""})
        return resp(use)

    def _cells(self, prompt):
        cells = []
        for k, line in re.findall(r"^R(\d+): (\{.*\})$", prompt, re.M):
            company = json.loads(line)["company"]
            for col, (value, sentence) in FACTS[company].items():
                if (company, col) in self.bad:
                    sentence = f"{company} was reportedly founded on the moon, long ago."
                elif sentence not in prompt:
                    continue   # the company's snippet is not among the results
                cells.append({"row": f"R{k}", "field": col, "value": value, "url": URLS[company],
                              "quote": sentence})
        return cells


class FakeClaude:
    def __init__(self, bad=(), fail=()):
        self.messages = FakeMessages(bad, fail)


class FakeLinkup:
    def __init__(self, hide_in_batch=(), no_batch=False):
        self.hide, self.no_batch = set(hide_in_batch), no_batch
        self.searches: list[dict] = []

    async def search(self, query, depth="standard", **kw):
        self.searches.append({"query": query, "depth": depth, **kw})
        batch = kw.get("max_results") == config.TABLE_BATCH_RESULTS
        if batch and self.no_batch:
            return SearchResult(hits=[], ms=1)
        hits = []
        for n in COMPANIES:
            if n in query and not (batch and n in self.hide):
                snippet = " ".join(s for _, s in FACTS[n].values())
                hits.append(Hit(URLS[n], f"{n} company profile", snippet, None))
        return SearchResult(hits=hits, ms=1)

    async def fetch(self, url, render_js=False):
        raise AssertionError("no fetch in these tests")


def go(claude, linkup, cap=None, params=None, effort="low"):
    events: list[dict] = []
    params = params or {"query": QUERY, "effort": effort, "outputSchema": SCHEMA, "input": {"data": ROWS}}
    res = asyncio.run(agent.run(params, events.append, anthropic_client=claude, linkup=linkup,
                                today=TODAY, cap=cap))
    return res, events


def kinds(events, kind):
    return [e for e in events if e["kind"] == kind]


def traced_cost(events):
    return sum(Decimal(e["cost_usd"]) for e in events if e["kind"] in ("llm_call", "tool_call"))


# ---------------------------------------------------------------- helpers

def test_chunk_rows():
    assert table.chunk_rows(0) == []
    assert table.chunk_rows(5) == [[0, 1, 2, 3, 4]]
    assert table.chunk_rows(7) == [[0, 1, 2, 3, 4], [5, 6]]
    assert table.chunk_rows(4, size=2) == [[0, 1], [2, 3]]


def test_column_phrase_and_batch_query():
    assert table.column_phrase("hq_city") == "hq city"
    assert table.batch_query(spec7(), [5, 6]) == "Fjord; Gamma: ceo, hq city, founded year"


def test_gap_list_most_gaps_first_then_row_order():
    spec = spec7()
    filled = {(0, "ceo"): 1, (0, "hq_city"): 1, (0, "founded_year"): 1,     # row 0 complete
              (1, "ceo"): 1, (2, "ceo"): 1, (2, "hq_city"): 1, (4, "ceo"): 1}
    gaps = table.gap_list(spec, filled)
    assert [r for r, _ in gaps] == [3, 5, 6, 1, 4, 2]
    assert dict(gaps)[2] == ["founded_year"] and dict(gaps)[1] == ["hq_city", "founded_year"]


def test_row_params():
    p = table.row_params(spec7(), 6, ["hq_city", "founded_year"], make_params(effort="medium"))
    assert p.query == "Gamma: hq city, founded year"
    assert p.effort == "medium" and p.instructions == QUERY and p.input_data is None
    assert list(p.output_schema["properties"]) == ["hq_city", "founded_year"]
    assert p.output_schema["properties"]["founded_year"] == {"type": ["integer", "null"]}
    assert p.output_schema["required"] == ["hq_city", "founded_year"]
    assert p.output_schema["additionalProperties"] is False
    assert p.fields == ["hq_city", "founded_year"]


# ---------------------------------------------------------------- parse_cells

def cells_json(*cells):
    return json.dumps({"cells": list(cells)})


def cell(row="R1", field="ceo", value="Ada Lin", url="https://x.test/a", quote="Ada Lin runs Acme."):
    return {"row": row, "field": field, "value": value, "url": url, "quote": quote}


def test_parse_cells_keeps_a_good_cell_and_maps_the_row():
    out = table.parse_cells(cells_json(cell()), spec7(), [0, 1, 2])
    assert out == [{"row": 0, "field": "ceo", "value": "Ada Lin", "url": "https://x.test/a",
                    "quote": "Ada Lin runs Acme."}]


@pytest.mark.parametrize("bad", [
    cell(row="R9"), cell(row="R0"), cell(row="X1"),          # unknown row ids
    cell(field="revenue"),                                   # unknown column
    cell(value=""), cell(value="  "), cell(value=None),      # empty value
    cell(quote=""), cell(quote=None), cell(url=""),          # missing quote or url
])
def test_parse_cells_drops_malformed(bad):
    assert table.parse_cells(cells_json(bad), spec7(), [0, 1, 2]) == []


def test_parse_cells_duplicate_first_wins_and_prose_around_json_is_ok():
    text = "Here you go:\n" + cells_json(cell(value="First"), cell(value="Second")) + "\nDone."
    out = table.parse_cells(text, spec7(), [0])
    assert [c["value"] for c in out] == ["First"]
    assert table.parse_cells("not json", spec7(), [0]) == []


def test_parse_cells_maps_ids_in_a_second_chunk_to_table_rows():
    out = table.parse_cells(cells_json(cell(row="R1"), cell(row="r2", field="hq_city", value="Fresno")),
                            spec7(), [5, 6])
    assert [(c["row"], c["field"]) for c in out] == [(5, "ceo"), (6, "hq_city")]


# ---------------------------------------------------------------- end to end

def test_table_end_to_end_batch_then_gap_rows():
    claude = FakeClaude(bad={("Acme", "founded_year")})
    linkup = FakeLinkup(hide_in_batch={"Gamma"})
    res, ev = go(claude, linkup)

    assert res["status"] == "completed" and res["validation"] == {"valid": True, "errors": []}
    rows = res["output"]["structured"]["rows"]
    assert [r["company"] for r in rows] == COMPANIES
    assert [r["ceo"] for r in rows] == CEOS
    assert [r["hq_city"] for r in rows] == CITIES
    assert [r["founded_year"] for r in rows] == YEARS
    assert all(isinstance(r["founded_year"], int) for r in rows)

    # every non-null cell is verified
    assert len(res["citations"]) == 21
    for path, c in res["citations"].items():
        assert c["value"] is not None and c["citation_status"] == "verified", path

    # two chunks; batch fills 21 - 1 (bad quote) - 3 (Gamma hidden); gap rows 6 (3 gaps) and 0 (1 gap)
    batch_ev = [e for e in kinds(ev, "table") if e.get("stage") == "batch" and "chunks" in e]
    assert batch_ev[0]["chunks"] == 2 and batch_ev[0]["filled"] == 17
    batch_searches = [s for s in linkup.searches if s["max_results"] == config.TABLE_BATCH_RESULTS]
    assert [s["query"] for s in batch_searches] == [
        "Acme; Borealis; Cobalt; Delta; Ember: ceo, hq city, founded year",
        "Fjord; Gamma: ceo, hq city, founded year"]
    t = res["table"]
    assert (t["batchFilled"], t["gapRows"], t["gapFilled"], t["skippedRows"]) == (17, 2, 4, 0)
    assert t["rows"] == 7 and t["cells"] == 21 and t["filled"] == 21 and t["verified"] == 21
    assert t["batchUsd"] + t["gapUsd"] == pytest.approx(res["costDollars"]["total"])
    assert res["stopReason"] == "schema_satisfied"
    done = [e for e in kinds(ev, "table") if e.get("stage") == "done"]
    assert len(done) == 1 and done[0]["gapFilled"] == 4

    # the bad-quote batch cell was traced as failing, then filled by the row run
    bad = [e for e in kinds(ev, "verify") if e.get("stage") == "batch" and e["status"] != "verified"]
    assert [(e["field"], e["row_index"]) for e in bad] == [("rows[0].founded_year", 0)]

    # money: result cost is the traced cost, and within the table cap
    assert res["costDollars"]["total"] == pytest.approx(float(traced_cost(ev)))
    assert traced_cost(ev) <= config.table_cap("low") == Decimal("0.05")
    assert res["budget"]["capDollars"] == pytest.approx(0.05)

    # row-run events carry their row
    loop_calls = [e for e in kinds(ev, "llm_call") if e["purpose"] == "loop"]
    assert sorted(e["row_index"] for e in loop_calls) == [0, 6]
    row_searches = [e for e in kinds(ev, "tool_call") if e["args"].get("max_results") is None]
    assert sorted(e["row_index"] for e in row_searches) == [0, 6]
    for e in row_searches:
        assert e["args"]["query"].startswith(COMPANIES[e["row_index"]])
    assert all(e["row_index"] is None for e in kinds(ev, "llm_call") if e["purpose"] == "table_batch")


def test_low_row_gets_one_quote_repair_inside_the_table_cap():
    """Decision 34: a row run at low has 2 turns, and the second may fix a quote."""
    claude = FakeClaude()
    real, row_calls = claude.messages.create, []

    async def short_quote_first(**kw):
        out = await real(**kw)
        if kw.get("system") != table.BATCH_SYSTEM:
            row_calls.append(kw)
            if len(row_calls) == 1:
                out.content[0].input["answers"]["ceo"]["quote"] = "is the chief executive officer of Gamma."
        return out
    claude.messages.create = short_quote_first
    linkup = FakeLinkup(hide_in_batch={"Gamma"})
    res, ev = go(claude, linkup)
    assert len(row_calls) == 2 and res["output"]["structured"]["rows"][6]["ceo"] == "Gus Ito"
    assert [(g["repair"], g["row_index"]) for g in kinds(ev, "gate") if "repair" in g] == [(["ceo"], 6)]
    assert len(linkup.searches) == 3   # two batches and the row's one search
    assert res["costDollars"]["total"] == pytest.approx(float(traced_cost(ev)))
    assert traced_cost(ev) <= Decimal("0.05")


def test_small_cap_leaves_rows_skipped():
    claude, linkup = FakeClaude(), FakeLinkup(no_batch=True)
    res, ev = go(claude, linkup, cap=Decimal("0.03"))
    t = res["table"]
    assert t["batchFilled"] == 0 and t["skippedRows"] >= 1 and t["gapRows"] >= 1
    assert t["gapRows"] + t["skippedRows"] == 7
    assert res["stopReason"] == "budget_reached"
    assert res["costDollars"]["total"] <= 0.03 + 1e-9
    assert traced_cost(ev) <= Decimal("0.03")
    assert res["budget"]["capDollars"] == pytest.approx(0.03)
    skipped = [p for p, c in res["citations"].items() if c["reason"] == table.SKIPPED_REASON]
    assert len(skipped) == 3 * t["skippedRows"]
    assert all(res["citations"][p]["value"] is None for p in skipped)
    # skipped rows are the later ones: rows run in gap-list order (all tied at 3 gaps, so row order)
    done_rows = {int(re.match(r"rows\[(\d+)\]", p).group(1)) for p in res["citations"]
                 if p not in skipped}
    assert done_rows == set(range(t["gapRows"]))
    assert res["validation"]["valid"]


def test_cap_argument_never_exceeds_the_table_cap():
    res, _ = go(FakeClaude(), FakeLinkup(), cap=Decimal("5"))
    assert res["budget"]["capDollars"] == pytest.approx(0.05)


def test_a_row_run_that_raises_leaves_null_cells_and_the_table_completes():
    claude = FakeClaude(fail={"Gamma"})
    res, ev = go(claude, FakeLinkup(hide_in_batch={"Gamma"}))
    assert res["status"] == "completed"
    rows = res["output"]["structured"]["rows"]
    assert rows[6] == {"company": "Gamma", "ceo": None, "hq_city": None, "founded_year": None}
    assert [r["ceo"] for r in rows[:6]] == CEOS[:6]
    for col in ("ceo", "hq_city", "founded_year"):
        assert res["citations"][f"rows[6].{col}"]["reason"] == "row run failed: RuntimeError"
    assert res["table"]["gapRows"] == 1 and res["table"]["gapFilled"] == 0
    assert res["validation"]["valid"]


def test_request_without_input_data_takes_the_single_question_path():
    schema = {"type": "object", "properties": {"ceo": {"type": ["string", "null"]}},
              "required": ["ceo"], "additionalProperties": False}
    value, sentence = FACTS["Acme"]["ceo"]
    use = SimpleNamespace(type="tool_use", id="s1", name="submit_answer",
                          input={"answers": {"ceo": answer(value, URLS["Acme"], sentence)}, "note": ""})

    class One:
        class messages:
            @staticmethod
            async def create(**kw):
                return resp(use)

    params = {"query": "Who is the CEO of Acme?", "effort": "low", "outputSchema": schema}
    res, _ = go(One(), FakeLinkup(), params=params)
    assert "table" not in res
    assert res["output"]["structured"] == {"ceo": "Ada Lin"}
    assert res["budget"]["capDollars"] == pytest.approx(0.025)
