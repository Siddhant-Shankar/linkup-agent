"""Submit gate: decide in plain code whether to push back once before accepting an answer (decision 27, T4 and T7)."""
from __future__ import annotations

import re
from datetime import timedelta
from urllib.parse import urlsplit

from .context import RunContext
from .types import FieldType, Submission

_CURRENT_WORDS = [
    "current", "currently", "latest", "most recent", "recently", "newest", "now", "today",
    "as of today", "actuel", "actuelle", "dernier", "dernière", "aktuell", "aktuelle",
    "neueste", "derzeit",
]
_CURRENT_RE = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(w) for w in _CURRENT_WORDS) + r")(?!\w)",
                         re.IGNORECASE)

_NON_EN_WORDS = {"quelle", "quel", "est", "le", "la", "les", "des", "du", "selon", "ist", "die",
                 "der", "das", "von", "wie", "wer", "und", "welche"}
_WORD_RE = re.compile(r"[^\W\d_]+", re.UNICODE)


def is_current(query: str) -> bool:
    return _CURRENT_RE.search(query) is not None


def looks_non_english(query: str) -> bool:
    if any(ch.isalpha() and ord(ch) > 127 for ch in query):
        return True
    hits = sum(1 for w in _WORD_RE.findall(query.lower()) if w in _NON_EN_WORDS)
    return hits >= 2


_PRIMARY_SUFFIXES = (
    ".gov", ".gov.uk", ".gouv.fr", ".europa.eu", ".bund.de", ".admin.ch", "sec.gov", "insee.fr",
    "annuaire-entreprises.data.gouv.fr", "data.inpi.fr", "handelsregister.de",
    "unternehmensregister.de", "companieshouse.gov.uk",
    "find-and-update.company-information.service.gov.uk", "ecb.europa.eu", "federalreserve.gov",
    "python.org", "nobelprize.org",
)
_PRIMARY_LABELS = {"investor", "investors", "ir", "newsroom", "press", "news"}


def is_primary(url: str, query: str) -> bool:
    """True when the URL looks like the subject's own site, an official register, a regulator or a filing."""
    try:
        host = (urlsplit(url).hostname or "").lower()
    except ValueError:
        return False
    if host.startswith("www."):
        host = host[4:]
    if not host:
        return False
    if host.endswith(_PRIMARY_SUFFIXES):
        return True
    labels = host.split(".")
    if len(labels) > 2 and labels[0] in _PRIMARY_LABELS:
        return True
    if len(labels) < 2:
        return False
    idx = -2
    if len(labels) >= 3 and 2 <= len(labels[-2]) <= 3 and len(labels[-1]) == 2:
        idx = -3
    name = labels[idx]
    if len(name) < 3:
        return False
    return re.search(rf"(?<!\w){re.escape(name)}(?!\w)", query, re.IGNORECASE) is not None


FRESH_DAYS = 365


def recent_cited_source(sub: Submission, ctx: RunContext) -> tuple[str, str] | None:
    """(url, date) of a cited source that search results dated within 12 months of today, else None.

    Decision 29 (amends 27, T4 rule 1): such a source already meets the "current or latest" check,
    so no extra dated search is needed. Undated sources don't count.
    """
    since = ctx.today - timedelta(days=FRESH_DAYS)
    for a in sub.answers.values():
        if a.field_type == FieldType.NOT_FOUND or not a.url:
            continue
        d = ctx.store.published(a.url)
        if d is not None and since <= d <= ctx.today + timedelta(days=1):
            return a.url, d.isoformat()
    return None


def _fresh_met(sub: Submission, ctx: RunContext) -> bool:
    hit = recent_cited_source(sub, ctx)
    if hit is None:
        return False
    st = ctx.state
    if not st.fresh_by_citation:
        st.fresh_by_citation = True
        ctx.tracer.emit("gate", t4_met_by="cited_source_dated", url=hit[0], published=hit[1])
    return True


def _task_text(ctx: RunContext) -> str:
    """The query, plus the table request for a table row run (its query is only 'entity: columns')."""
    extra = getattr(ctx.params, "instructions", None)
    return f"{ctx.params.query} {extra}" if extra else ctx.params.query


def check_submission(sub: Submission, ctx: RunContext) -> list[tuple[str, str]]:
    """Push-backs not yet used, as (key, message). The caller records the keys in pushbacks_used."""
    st = ctx.state
    if st.final or ctx.ledger.must_stop() or ctx.ledger.left()["searches"] == 0:
        return []

    answers = sub.answers.values()
    any_not_found = any(a.field_type == FieldType.NOT_FOUND for a in answers)
    any_found = any(a.field_type != FieldType.NOT_FOUND for a in answers)
    out: list[tuple[str, str]] = []

    if "t7_rewrite" not in st.pushbacks_used and any_not_found \
            and not any(not s.seeded for s in st.searches):
        lang = " in the task's language and in English" if looks_non_english(ctx.params.query) else ""
        out.append(("t7_rewrite",
                    "Before answering 'not found', run at least one more search: rewrite the task "
                    f"as short keywords{lang}."))

    if "t7_primary" not in st.pushbacks_used and ctx.tier.primary_source_min and any_not_found \
            and not st.primary_query_done:
        out.append(("t7_primary",
                    "Before answering 'not found', search a primary source: the official site, a "
                    "company register or a filing (use include_domains, or name the register in the query)."))

    if "t4_dated" not in st.pushbacks_used and is_current(_task_text(ctx)) and any_found \
            and not st.dated_search_done and not _fresh_met(sub, ctx):
        since = (ctx.today - timedelta(days=365)).isoformat()
        out.append(("t4_dated",
                    "This task asks for a current or latest value. Run one search with from_date "
                    f"{since} using change words (appointed, named, steps down, announces, released) "
                    "and check that your answer is still current today."))

    if "t4_confirm" not in st.pushbacks_used and ctx.tier.confirm_check:
        weak = [a.field for a in sub.answers.values()
                if a.field_type == FieldType.SOURCED and a.url
                and not is_primary(a.url, ctx.params.query)]
        if weak:
            out.append(("t4_confirm",
                        f"Confirm {', '.join(weak)} from a primary source (the company's own site, "
                        "an official register, a regulator or a filing) with one more search, then "
                        "submit again. Keep the answer if the primary source agrees."))
    return out
