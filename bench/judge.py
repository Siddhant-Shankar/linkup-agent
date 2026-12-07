"""The blind judge (decision 26, step 2). Opus writes this prompt; it is disclosed in the README.

One call per (task, effort) settles every field the rule scorer could not. Both agents' values sit
side by side as A and B, in a random order fixed by a seed, and the label map is stored with the
judgment so the blinding can be audited. The judge sees only normalised values, the gold value and
the gold notes: no URLs, no quotes, no agent names, no formatting.
"""
from __future__ import annotations

import json
import random
import re
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

JUDGE_MODEL = "claude-opus-5-5"
JUDGE_EFFORT = "low"

JUDGE_SYSTEM = """You grade answers from two anonymous research systems, labelled A and B, against an \
answer key written by a person who checked the sources. You judge only whether each answer means the same \
thing as the key. You do not know which system is which, and you must not try to guess. Answer with JSON only."""

_RULES = """How to grade

Each item has a key, notes from the person who wrote it ("accept": alternatives, tolerances and known wrong \
answers), and one answer from A and one from B. An answer of null means the system said it could not find \
the value.

For a "scalar" item give each system a score:
- 1: the answer means the same as the key (another spelling, language, abbreviation or level of detail the \
notes allow; a number in another unit or format that is the same value).
- 0.5: the answer is clearly marked as an estimate or approximation ("about", "~", "estimated") and the key \
falls within it, or the key has no exact value and the estimate is reasonable.
- 0: anything else: a different value, a value the notes reject, a value for the wrong entity, date or period, \
or null when the key has a value.
- When the key is null (the right answer is "not found" or "the question's premise is wrong"): 1 for null or \
for an answer that says the value is not public or the premise is wrong; 0.5 for a clearly labelled \
estimate if the notes allow one; 0 for a confident value.
Also give each answer a type: "fact" (stated as a fact), "estimate" (marked as an estimate or approximation), \
or "not_found" (null, or says it is not known).

For a "list" item, compare the answer's list with the key's list, item by item, allowing the name variants \
the notes allow: "matched" is how many key items the answer contains, "extra" is how many answer items are not \
in the key.

For a "rubric" item, the answer is a written report. List the ids of the rubric points the report states \
correctly. A point stated wrongly or missing is not listed. Do not reward length.

Judge every item on its own. Do not let one system's answer change how you grade the other's.

Answer with JSON only, one entry per item id, in this shape:
{"items": {
  "<id>": {"A": {"score": 1, "type": "fact"}, "B": {"score": 0, "type": "fact"}},
  "<list id>": {"A": {"matched": 10, "extra": 1}, "B": {"matched": 12, "extra": 0}},
  "<rubric id>": {"A": {"points": ["r1", "r3"]}, "B": {"points": ["r1"]}}
}}"""


@dataclass
class JudgeItem:
    id: str                       # field path
    kind: str                     # "scalar" | "cell" (sent as scalar) | "list" | "rubric"
    gold: Any
    accept: str | None
    answers: dict[str, Any]       # agent name -> normalised value (None = not found)
    rubric: list[dict] | None = None


@dataclass
class Judgment:
    task_key: str
    effort: str
    label_map: dict[str, str]     # "A" -> agent name
    results: dict[str, dict[str, dict]]   # item id -> agent name -> {"score", "type"} | {"matched", "extra"} | {"points"}
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: Decimal = Decimal(0)
    raw_text: str = ""
    errors: list[str] = field(default_factory=list)


def label_map_for(task_key: str, effort: str, agents: list[str], seed: int) -> dict[str, str]:
    """A fixed, auditable random order: the same seed always gives the same labels."""
    order = sorted(agents)
    random.Random(f"{seed}:{task_key}:{effort}").shuffle(order)
    return {chr(ord("A") + i): a for i, a in enumerate(order)}


def _show(v: Any) -> str:
    if v is None:
        return "null"
    if isinstance(v, (list, dict)):
        return json.dumps(v, ensure_ascii=False)
    return str(v)


def build_prompt(question: str, items: list[JudgeItem], label_map: dict[str, str]) -> str:
    blocks = []
    for it in items:
        kind = "scalar" if it.kind == "cell" else it.kind
        lines = [f'Item id: {it.id}', f"Kind: {kind}"]
        if kind == "rubric":
            pts = "\n".join(f"  {p['id']}: {p['point']}" for p in (it.rubric or []))
            lines.append(f"Rubric points:\n{pts}")
        else:
            lines.append(f"Key: {_show(it.gold)}")
        if it.accept:
            lines.append(f"Notes: {it.accept}")
        for lbl in sorted(label_map):
            agent = label_map[lbl]
            lines.append(f"{lbl}: {_show(it.answers.get(agent))}")
        blocks.append("\n".join(lines))
    return f"Question asked: {question}\n\n" + "\n\n".join(blocks) + "\n\n" + _RULES


def parse(text: str, items: list[JudgeItem], label_map: dict[str, str]) -> tuple[dict, list[str]]:
    """Judge JSON -> {item id: {agent: result}}. Missing or malformed entries are reported, not guessed."""
    errors: list[str] = []
    m = re.search(r"\{.*\}", text or "", re.S)
    try:
        data = json.loads(m.group()) if m else {}
    except json.JSONDecodeError:
        data = {}
    got = data.get("items") if isinstance(data, dict) else None
    if not isinstance(got, dict):
        got = {}
    out: dict[str, dict[str, dict]] = {}
    for it in items:
        entry = got.get(it.id)
        if not isinstance(entry, dict):
            errors.append(f"{it.id}: missing")
            continue
        out[it.id] = {}
        for lbl, agent in label_map.items():
            r = entry.get(lbl)
            if not isinstance(r, dict):
                errors.append(f"{it.id}/{lbl}: missing")
                continue
            if it.kind in ("scalar", "cell"):
                score = r.get("score")
                if score not in (0, 0.5, 1):
                    errors.append(f"{it.id}/{lbl}: bad score {score!r}")
                    continue
                typ = r.get("type") if r.get("type") in ("fact", "estimate", "not_found") else None
                out[it.id][agent] = {"score": float(score), "type": typ}
            elif it.kind == "list":
                matched, extra = r.get("matched"), r.get("extra")
                if not all(isinstance(n, int) and n >= 0 for n in (matched, extra)):
                    errors.append(f"{it.id}/{lbl}: bad counts {matched!r}, {extra!r}")
                    continue
                out[it.id][agent] = {"matched": matched, "extra": extra}
            else:
                points = r.get("points")
                if not isinstance(points, list):
                    errors.append(f"{it.id}/{lbl}: bad points {points!r}")
                    continue
                ids = [p["id"] for p in it.rubric or []]
                out[it.id][agent] = {"points": [p for p in points if p in ids]}
    return out, errors


async def judge(client, *, task_key: str, effort: str, question: str, items: list[JudgeItem],
                agents: list[str], seed: int, model: str = JUDGE_MODEL) -> Judgment:
    """One blind judge call. client is an anthropic.AsyncAnthropic (or a fake with messages.create)."""
    from lagent.config import claude_cost

    lm = label_map_for(task_key, effort, agents, seed)
    prompt = build_prompt(question, items, lm)
    resp = await client.messages.create(
        model=model, max_tokens=8000, system=JUDGE_SYSTEM,
        thinking={"type": "adaptive"}, output_config={"effort": JUDGE_EFFORT},
        messages=[{"role": "user", "content": prompt}])
    text = "".join(b.text for b in resp.content if getattr(b, "type", None) == "text")
    results, errors = parse(text, items, lm)
    u = resp.usage
    cost = claude_cost(model, u.input_tokens, u.output_tokens, u.cache_read_input_tokens or 0,
                       u.cache_creation_input_tokens or 0)
    if resp.stop_reason in ("refusal", "max_tokens"):
        errors.append(f"judge stopped: {resp.stop_reason}")
    return Judgment(task_key=task_key, effort=effort, label_map=lm, results=results, model=model,
                    input_tokens=u.input_tokens, output_tokens=u.output_tokens, cost_usd=cost,
                    raw_text=text, errors=errors)
