"""Citation check v2: does this text state this value, once numbers and dates are normalised? (decision 33)

v1 (verify.digits_in_quote and words_in_quote) compares digit strings and words, so "132117" misses
"132 117" and "Approximately $2.7 billion" misses "$2.7B". v2 compares what the numbers and dates mean:

- 132 117 = 132,117 = 132117; 2.7 billion = $2.7B = 2,700 million = 2700000000; 4.00 = 4
- 478,834 million = 478,834 in a table given in thousands, millions or billions
- 2026-11-02 = November 2, 2026 = 2 Nov 2026 = 02/11/2026 = 11/02/2026
- a version number such as 3.15.2 must appear whole
- approximation and currency words ("approximately", "dollars") don't have to appear

Every number, date and version in the value still has to be in the text, and so do its other words, by
v1's rule. verify.value_supported accepts a value when v1 or v2 does, so v2 never drops what v1 kept.
"""
from __future__ import annotations

import re
from decimal import Decimal

_SCALE = {"thousand": 3, "k": 3, "tausend": 3, "mille": 3,
          "million": 6, "millions": 6, "mn": 6, "m": 6, "mio": 6, "millionen": 6,
          "billion": 9, "billions": 9, "bn": 9, "b": 9, "milliard": 9, "milliards": 9, "mrd": 9,
          "milliarde": 9, "milliarden": 9,
          "trillion": 12, "trillions": 12, "tn": 12}
_LETTERS = {"k", "m", "b"}                     # only right after the digits: "2.7b", not "5 m"
_WORDS = "|".join(sorted((w for w in _SCALE if w not in _LETTERS), key=len, reverse=True))
_NUM = re.compile(
    r"(?<!\d)(?<!\d[.,])"
    r"(?:(?P<comma>\d{1,3}(?:,\d{3})+(?:\.\d+)?)"       # 132,117.5
    r"|(?P<space>\d{1,3}(?: \d{3})+(?:[.,]\d+)?)"       # 132 117,5
    r"|(?P<dots>\d{1,3}(?:\.\d{3}){2,}(?:,\d+)?)"       # 1.636.129
    r"|(?P<dec>\d+,\d{1,2})"                            # 2,7
    r"|(?P<plain>\d+(?:\.\d+)?))(?!\d)"
    rf"(?:[ -]?(?P<word>{_WORDS})\b|(?P<letter>[kmb])\b)?")
_VERSION = re.compile(r"(?<![\d.])\d+(?:\.\d+){2,}(?!\d|\.\d)")
_GROUPED = re.compile(r"\d{1,3}(?:\.\d{3}){2,}")

_MONTHS: dict[str, int] = {}
for _i, _names in enumerate((
        "january jan janvier januar", "february feb fevrier februar", "march mar mars marz", "april apr avril",
        "may mai", "june jun juin juni", "july jul juillet juli", "august aug aout", "september sept sep septembre",
        "october oct octobre oktober okt", "november nov novembre", "december dec decembre dezember dez"), start=1):
    for _n in _names.split():
        _MONTHS[_n] = _i
_MON = "|".join(sorted(_MONTHS, key=len, reverse=True))
_YMD = re.compile(r"(?<!\d)(\d{4})[-/](\d{1,2})(?:[-/](\d{1,2}))?(?![\d])")
_XXY = re.compile(r"(?<!\d)(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})(?!\d)")
_MDY = re.compile(rf"\b({_MON})\b\.? (\d{{1,2}})(?:st|nd|rd|th)?,? (\d{{4}})(?!\d)")
_DMY = re.compile(rf"(?<!\d)(\d{{1,2}})(?:st|nd|rd|th|er)?\.? ({_MON})\b\.?,? (\d{{4}})(?!\d)")
_MY = re.compile(rf"\b({_MON})\b\.?,? (\d{{4}})(?!\d)")

_FILLER = re.compile(r"\b(?:approximately|approx|about|around|roughly|circa|environ|etwa|rund|usd|eur|gbp|"
                     r"dollars?|euros?|percent)\b")

Date = tuple[int, int, int | None]


def _ok(y: int, m: int, d: int | None) -> bool:
    return 1 <= m <= 12 and (d is None or 1 <= d <= 31)


def dates(text: str) -> list[tuple[tuple[int, int], set[Date]]]:
    """(span, possible readings) for each date. 07/10/2026 has two readings."""
    out: list[tuple[tuple[int, int], set[Date]]] = []

    def add(m: re.Match, *readings: Date) -> None:
        good = {r for r in readings if _ok(*r)}
        if good and not any(m.start() < e and s < m.end() for (s, e), _ in out):
            out.append((m.span(), good))

    for m in _YMD.finditer(text):
        add(m, (int(m[1]), int(m[2]), int(m[3]) if m[3] else None))
    for m in _XXY.finditer(text):
        add(m, (int(m[3]), int(m[2]), int(m[1])), (int(m[3]), int(m[1]), int(m[2])))
    for m in _MDY.finditer(text):
        add(m, (int(m[3]), _MONTHS[m[1]], int(m[2])))
    for m in _DMY.finditer(text):
        add(m, (int(m[3]), _MONTHS[m[2]], int(m[1])))
    for m in _MY.finditer(text):
        add(m, (int(m[2]), _MONTHS[m[1]], None))
    return out


def numbers(text: str) -> list[tuple[tuple[int, int], Decimal, bool]]:
    """(span, value, has a scale word) for each number."""
    out = []
    for m in _NUM.finditer(text):
        if m["comma"]:
            n = m["comma"].replace(",", "")
        elif m["space"]:
            n = m["space"].replace(" ", "").replace(",", ".")
        elif m["dots"]:
            n = m["dots"].replace(".", "").replace(",", ".")
        else:
            n = (m["dec"] or m["plain"]).replace(",", ".")
        scale = m["word"] or m["letter"]
        out.append((m.span(), Decimal(n) * 10 ** _SCALE[scale] if scale else Decimal(n), bool(scale)))
    return out


def _same_number(v: Decimal, v_scaled: bool, q: Decimal, q_scaled: bool) -> bool:
    if v == q:
        return True
    # "478,834 million" against a cell reading 478,834 in a table headed "in millions".
    return v_scaled and not q_scaled and q >= 1000 and any(v == q * 10 ** k for k in (3, 6, 9))


def _blank_out(text: str, spans: list[tuple[int, int]]) -> str:
    for s, e in spans:
        text = text[:s] + " " * (e - s) + text[e:]
    return text


def states_value(value, text: str, *, links: bool = False) -> bool:
    """links=True also reads markdown link targets: right for a quote the agent chose, not for a whole page,
    where any link would do."""
    from .verify import _MD_LINK, _fold, words_in_quote

    v, t = _fold(str(value)), _fold(text)
    if links:
        t += " " + " ".join(m.group().split("](", 1)[1] for m in _MD_LINK.finditer(text or "")).lower()

    in_text = {d for _, ds in dates(t) for d in ds}
    vd = dates(v)
    for _, readings in vd:
        if not any(r in in_text or (r[2] is None and any(x[:2] == r[:2] for x in in_text)) for r in readings):
            return False
    v = _blank_out(v, [s for s, _ in vd])

    versions = [m for m in _VERSION.finditer(v) if not _GROUPED.fullmatch(m.group())]
    found = {m.group() for m in _VERSION.finditer(t)}
    if any(m.group() not in found for m in versions):
        return False
    v = _blank_out(v, [m.span() for m in versions])

    nums = numbers(v)
    tn = {(q, s) for _, q, s in numbers(t)} if nums else set()
    if not all(any(_same_number(n, sc, q, qs) for q, qs in tn) for _, n, sc in nums):
        return False
    rest = _FILLER.sub(" ", _blank_out(v, [s for s, _, _ in nums]))
    return words_in_quote(rest, text)
