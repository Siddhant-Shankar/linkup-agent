"""Page readers (decision 27, T2).

- trim(): low effort. No model. Cuts a long page to about 6k tokens around the field terms and
  reports exactly which character spans it removed, so a fact lost in the cut is a reading error.
- condense(): medium and high. Haiku returns up to 8 verbatim quotes for the fields.
- keep_verbatim(): drops any reader quote that is not on the page (T3).
"""
from __future__ import annotations

import json
import re

from .types import Trimmed
from .verify import quote_on_page

CHARS_PER_TOKEN = 4
LEDE_CHARS = 1500
BLOCK_MAX = 2000

_STOP = set("""a an the of in on at to for and or by with from is are was were be been what who which
when where how why does did do has have had its it this that their his her as per most latest current
recent most recently approximately about quelle est la le les des du de selon ist die der das von""".split())

_SYNONYMS = {
    "hq": ["headquarters", "headquartered", "head office", "based in"],
    "ceo": ["chief executive", "ceo"],
    "cfo": ["chief financial", "cfo"],
    "cto": ["chief technology", "cto"],
    "founded": ["founded", "established", "founder"],
    "founders": ["founded", "co-founder", "founder"],
    "founder": ["founded", "founder"],
    "employees": ["employees", "headcount", "staff", "team of"],
    "revenue": ["revenue", "sales"],
    "price": ["billion", "million", "deal", "price"],
    "amount": ["billion", "million", "raised", "round"],
    "date": ["announced", "date"],
    "since": ["since", "appointed", "took office"],
    "address": ["address", "adresse", "siège", "sitz", "straße", "strasse", "rue"],
    "population": ["population", "habitants", "inhabitants"],
}


def terms_for(fields: list[str], query: str = "") -> list[str]:
    terms: list[str] = []
    for f in fields:
        for part in re.split(r"[_\-\s]+", f.lower()):
            if len(part) >= 2 and part not in _STOP and part not in ("usd", "pct", "id"):
                terms.append(part)
            terms.extend(_SYNONYMS.get(part, []))
    for w in re.findall(r"[\w'-]+", query.lower()):
        if len(w) >= 3 and w not in _STOP:
            terms.append(w)
    return list(dict.fromkeys(terms))


def _blocks(text: str) -> list[tuple[int, int]]:
    """Paragraph spans; long paragraphs split at line breaks or fixed windows."""
    spans, start = [], 0
    for m in re.finditer(r"\n\s*\n", text):
        spans.append((start, m.end()))
        start = m.end()
    if start < len(text):
        spans.append((start, len(text)))
    out = []
    for s, e in spans:
        while e - s > BLOCK_MAX:
            cut = text.rfind("\n", s + BLOCK_MAX // 2, s + BLOCK_MAX)
            cut = cut + 1 if cut > s else s + BLOCK_MAX
            out.append((s, cut))
            s = cut
        out.append((s, e))
    return out


def _merge(spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for s, e in sorted(spans):
        if out and s <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], e))
        else:
            out.append((s, e))
    return out


def trim(text: str, fields: list[str], query: str = "", max_tokens: int = 6000) -> Trimmed:
    max_chars = max_tokens * CHARS_PER_TOKEN
    n = len(text)
    if n <= max_chars:
        return Trimmed(text=text, kept_spans=[(0, n)], removed_spans=[], removed_chars=0)
    terms = terms_for(fields, query)
    blocks = _blocks(text)

    def score(span):
        low = text[span[0]:span[1]].lower()
        return sum(min(3, low.count(t)) * (2 if " " in t else 1) for t in terms)

    kept = [(0, min(LEDE_CHARS, n))]
    used = kept[0][1]
    ranked = sorted(range(len(blocks)), key=lambda i: (-score(blocks[i]), i))
    for i in ranked:
        if score(blocks[i]) == 0 or used >= max_chars:
            break
        s, e = blocks[i]
        if e - s > max_chars - used:
            e = s + (max_chars - used)
        kept.append((s, e))
        used = sum(b - a for a, b in _merge(kept))
    kept = _merge(kept)
    if sum(b - a for a, b in kept) < max_chars // 4:
        # Nothing matched the terms: fall back to the head of the page.
        kept = _merge(kept + [(0, max_chars)])

    removed, prev = [], 0
    for s, e in kept:
        if s > prev:
            removed.append((prev, s))
        prev = e
    if prev < n:
        removed.append((prev, n))
    parts = []
    prev = 0
    for s, e in kept:
        if s > prev:
            parts.append(f"\n[... {s - prev} characters cut ...]\n")
        parts.append(text[s:e])
        prev = e
    if prev < n:
        parts.append(f"\n[... {n - prev} characters cut ...]\n")
    return Trimmed(text="".join(parts), kept_spans=kept, removed_spans=removed,
                   removed_chars=sum(e - s for s, e in removed))


def keep_verbatim(quotes: list[str], page_text: str) -> list[str]:
    """T3: the model only ever sees reader quotes that are really on the page."""
    return [q for q in quotes if quote_on_page(q, page_text)]


CONDENSE_SYSTEM = """You extract evidence from one web page. Copy sentences from the page exactly as written, \
character for character: no paraphrase, no summary, no added words. Return JSON only."""


async def condense(page_text: str, url: str, fields: list[str], question: str, llm, model: str,
                   max_page_chars: int = 60_000) -> tuple[list[str], dict]:
    """Haiku returns up to 8 verbatim quotes that bear on the fields. Returns (quotes, info)."""
    body = page_text[:max_page_chars]
    prompt = (f"Question: {question}\nFields wanted: {', '.join(fields)}\nPage URL: {url}\n\n"
              f"<page>\n{body}\n</page>\n\n"
              "Return up to 8 quotes from the page that state values for the fields (names, numbers, dates, "
              "places), including the date the page gives for the fact if there is one. Each quote is one or "
              "two full sentences or one table row, copied exactly. If nothing on the page helps, return an "
              'empty list. Answer with JSON only: {"quotes": ["...", "..."]}')
    resp = await llm.turn(model=model, effort="low", max_tokens=3000, purpose="reader",
                          system=CONDENSE_SYSTEM, messages=[{"role": "user", "content": prompt}])
    text = "".join(b.text for b in resp.content if b.type == "text")
    m = re.search(r"\{.*\}", text, re.S)
    quotes: list[str] = []
    if m:
        try:
            quotes = [q for q in json.loads(m.group()).get("quotes", []) if isinstance(q, str)]
        except json.JSONDecodeError:
            quotes = []
    kept = keep_verbatim(quotes[:8], page_text)
    return kept, {"returned": len(quotes), "kept": len(kept), "page_chars": len(page_text),
                  "truncated": len(page_text) > max_page_chars}
