"""The citation verifier: plain code, no model (decision 27, T3).

For each sourced field: the URL was seen in this run, the quote is on the text we hold for that URL
(fetched page or search snippet, decision 28), and the digits in the value appear in the quote.
The bench runs the same functions on Exa's citations.
"""
from __future__ import annotations

import re
import unicodedata

from rapidfuzz import fuzz

from .pages import PageStore
from .types import CitationStatus, FieldAnswer, FieldCheck, FieldType, Submission, VerifyReport
from .valuecheck import states_value

FUZZY_MIN = 90          # rapidfuzz partial_ratio, 0-100
MIN_QUOTE_CHARS = 8     # after normalising, for an exact match ("Nov 9, 2026" in a listing)
MIN_FUZZY_CHARS = 20    # fuzzy matching only for longer quotes: "Nov 8, 2026" must not match "Nov 9, 2026"

_TRANSLATE = str.maketrans({
    "‘": "'", "’": "'", "‚": "'", "‛": "'", "′": "'",
    "“": '"', "”": '"', "„": '"', "″": '"', "«": '"', "»": '"',
    "‐": "-", "‑": "-", "‒": "-", "–": "-", "—": "-", "−": "-",
    " ": " ", " ": " ", " ": " ", "​": "",
    "*": "", "_": " ", "`": "", "#": "", "|": " ", "\\": "",
})
_MD_LINK = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
_WS = re.compile(r"\s+")


def normalize(s: str) -> str:
    """Lowercase, NFKC, straight quotes and dashes, markdown links and emphasis removed, whitespace collapsed."""
    s = unicodedata.normalize("NFKC", s or "")
    s = _MD_LINK.sub(r"\1", s)
    s = s.translate(_TRANSLATE).lower()
    return _WS.sub(" ", s).strip()


def quote_on_page(quote: str, text: str) -> bool:
    q, t = normalize(quote), normalize(text)
    if len(q) < MIN_QUOTE_CHARS or not t:
        return False
    if q in t:
        return True
    # Strip an ellipsis the model may add at either end, then allow small differences.
    q = q.strip(" .…").strip()
    if q in t:
        return True
    if len(q) < MIN_FUZZY_CHARS or len(q) > len(t):
        # partial_ratio aligns the shorter string inside the longer one; a quote longer than the
        # page would pass just by containing it.
        return False
    # A near match may differ in wording, never in numbers: every number in the quote is on the page.
    page_nums = set(_digit_tokens(t))
    if any(n not in page_nums for n in _digit_tokens(q)):
        return False
    return fuzz.partial_ratio(q, t) >= FUZZY_MIN


# ---- numbers ----
_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")
_ISO_DATE = re.compile(r"^\s*(\d{4})-(\d{1,2})(?:-(\d{1,2}))?")
_MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august",
           "september", "october", "november", "december"]


def _digit_tokens(s: str) -> list[str]:
    """Each number as a bare digit string: separators and the decimal point dropped, leading zeros too."""
    out = []
    for m in _NUM.finditer(s):
        d = re.sub(r"\D", "", m.group()).lstrip("0")
        out.append(d or "0")
    return out


def _token_in(v: str, quote_tokens: list[str]) -> bool:
    for q in quote_tokens:
        if v == q:
            return True
        # 394328000000 vs "394,328 million"; 5660000000 vs "5.66 billion". Only for long values.
        if len(v) >= 4 and v.rstrip("0") and v.rstrip("0") == q.rstrip("0"):
            return True
    return False


def digits_in_quote(value, quote: str) -> bool:
    """Every number in the value also appears in the quote. True when the value has no digits."""
    if value is None:
        return True
    v = str(value)
    vt = _digit_tokens(v)
    if not vt:
        return True
    qn = normalize(quote)
    qt = _digit_tokens(qn)
    date = _ISO_DATE.match(v)
    for i, tok in enumerate(vt):
        if _token_in(tok, qt):
            continue
        # An ISO date's month may be written as a name: 2026-11-24 vs "November 24, 2026".
        if date and i == 1 and 1 <= int(tok) <= 12:
            name = _MONTHS[int(tok) - 1]
            if name in qn or f"{name[:3]} " in qn or f"{name[:3]}." in qn:
                continue
        return False
    return True


# ---- words ----
_WORD = re.compile(r"[^\W\d_]{3,}")
_VALUE_STOP = {"the", "and", "for", "inc", "ltd", "plc", "llc", "corp", "corporation", "company", "group",
               "of", "at", "de", "du", "des", "la", "le", "les", "und", "der", "die", "das", "von"}


def _fold(s: str) -> str:
    """normalize() plus accents removed, so 'Siège' matches 'siege'."""
    s = unicodedata.normalize("NFKD", normalize(s))
    return "".join(c for c in s if not unicodedata.combining(c))


def words_in_quote(value, quote: str) -> bool:
    """The value's words (3+ letters, not filler) appear in the quote: all of them for one or two
    words; for longer values at least 2, or a quarter, whichever is more.

    Catches a quote that is on the page but says nothing about the value, e.g. a headline about
    other executives cited for "Richard McPhail". True when the value has no such words.
    """
    if value is None:
        return True
    words = [w for w in _WORD.findall(_fold(str(value))) if w not in _VALUE_STOP]
    if not words:
        return True
    q = set(_WORD.findall(_fold(quote)))
    hits = sum(1 for w in words if w in q)
    if len(words) <= 2:   # names: "Daniela Amodei" must not pass on a quote about Dario Amodei
        return hits == len(words)
    # Longer values are often spelled out where the page abbreviates ("EVP and CFO"): a backstop only.
    return hits >= max(2, -(-len(words) // 4))


CHECK_VERSION = 2   # decision 33. v1 is what v1-frozen ran; the scorer can still apply it.


def value_supported(value, text: str, version: int = CHECK_VERSION, *, links: bool = False) -> bool:
    """The text states the value. v1 compares digits and words; v2 also accepts equal numbers and dates."""
    if digits_in_quote(value, text) and words_in_quote(value, text):
        return True
    return version >= 2 and value is not None and states_value(value, text, links=links)


# ---- fields and submissions ----
def verify_field(ans: FieldAnswer, store: PageStore, version: int = CHECK_VERSION) -> FieldCheck:
    if ans.field_type == FieldType.NOT_FOUND or ans.value is None:
        return FieldCheck(ans.field, CitationStatus.NOT_CHECKED, "not_found")
    if not ans.url:
        return FieldCheck(ans.field, CitationStatus.URL_NOT_SEEN, "no url")
    if not store.was_seen(ans.url):
        return FieldCheck(ans.field, CitationStatus.URL_NOT_SEEN, ans.url)
    if not ans.quote:
        return FieldCheck(ans.field, CitationStatus.QUOTE_NOT_ON_PAGE, "no quote")
    if normalize(ans.quote) == normalize(str(ans.value)):
        return FieldCheck(ans.field, CitationStatus.QUOTE_NOT_ON_PAGE, "quote is only the value")
    if len(normalize(ans.quote)) < MIN_QUOTE_CHARS:
        return FieldCheck(ans.field, CitationStatus.QUOTE_NOT_ON_PAGE, "quote too short")
    texts = store.texts_for(ans.url)
    if not texts:
        return FieldCheck(ans.field, CitationStatus.QUOTE_NOT_ON_PAGE, "no text held for url")
    if not any(quote_on_page(ans.quote, t) for t in texts):
        return FieldCheck(ans.field, CitationStatus.QUOTE_NOT_ON_PAGE, ans.quote[:200])
    # An estimate is derived, so its digits need not be in the quote; a sourced value's must be.
    if ans.field_type == FieldType.SOURCED and not value_supported(ans.value, ans.quote, version, links=True):
        what = "words of" if digits_in_quote(ans.value, ans.quote) else "numbers in"
        return FieldCheck(ans.field, CitationStatus.VALUE_NOT_IN_QUOTE, f"{what} {ans.value!r} not in quote")
    return FieldCheck(ans.field, CitationStatus.VERIFIED)


def verify_submission(sub: Submission, store: PageStore) -> VerifyReport:
    """Checks every field and records the status on each FieldAnswer."""
    report = VerifyReport()
    for name, ans in sub.answers.items():
        check = verify_field(ans, store)
        ans.citation_status = check.status
        report.checks[name] = check
    return report


def nullify_failed(sub: Submission, report: VerifyReport) -> list[str]:
    """Failed fields become null, not_found, reason 'unverified'. The failed citation stays for the trace."""
    failed = report.failed
    for name in failed:
        a = sub.answers[name]
        a.reason = f"unverified ({report.checks[name].status.value}): {a.value!r}"
        a.value = None
        a.field_type = FieldType.NOT_FOUND
    return failed
