"""Shared data types. Every module imports from here, so interfaces stay in one place.

Plain dataclasses and string enums: no pydantic, no I/O.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class Effort(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class FieldType(StrEnum):
    """What the agent claims about one answer field (decision 23)."""

    SOURCED = "sourced"        # the value is stated on the cited page
    ESTIMATE = "estimate"      # labelled estimate, with its basis; only when the question allows one
    NOT_FOUND = "not_found"    # null, with a reason


class CitationStatus(StrEnum):
    """Result of the plain-code citation check (decision 24 enum, plus value_not_in_quote)."""

    VERIFIED = "verified"
    URL_NOT_SEEN = "url_not_seen"
    QUOTE_NOT_ON_PAGE = "quote_not_on_page"
    VALUE_NOT_IN_QUOTE = "value_not_in_quote"   # quote is on the page but doesn't contain the value's digits
    NOT_CHECKED = "not_checked"


@dataclass(frozen=True)
class Hit:
    """One Linkup /search result."""

    url: str
    title: str
    snippet: str
    published_at: str | None = None


@dataclass(frozen=True)
class Page:
    """One fetched page, as stored in the PageStore."""

    page_id: str          # sha1 of url + text, first 16 hex chars
    url: str
    text: str             # full markdown from Linkup /fetch
    render_js: bool = False


@dataclass(frozen=True)
class Trimmed:
    """Output of reader.trim: what the low-effort model sees, and what was cut (decision 27, T2)."""

    text: str
    kept_spans: list[tuple[int, int]]       # [start, end) character ranges of page.text that were kept
    removed_spans: list[tuple[int, int]]    # [start, end) ranges that were cut
    removed_chars: int


@dataclass(frozen=True)
class Quote:
    field: str
    text: str
    url: str


@dataclass
class FieldAnswer:
    field: str
    value: Any = None
    field_type: FieldType = FieldType.NOT_FOUND
    url: str | None = None
    quote: str | None = None
    reason: str | None = None       # why not_found; or the basis of an estimate
    citation_status: CitationStatus = CitationStatus.NOT_CHECKED


@dataclass
class Submission:
    answers: dict[str, FieldAnswer]
    note: str | None = None          # e.g. "the question's premise is wrong: ..."

    @classmethod
    def all_null(cls, fields: list[str], reason: str) -> "Submission":
        return cls({f: FieldAnswer(field=f, reason=reason) for f in fields})


@dataclass
class RunParams:
    """One request, in Exa Agent's shape (decision 7): query, effort, outputSchema, input.data."""

    query: str
    effort: Effort = Effort.LOW
    output_schema: dict | None = None
    input_data: list[dict] | None = None

    @property
    def fields(self) -> list[str]:
        props = (self.output_schema or {}).get("properties") or {}
        return list(props) if props else ["answer"]

    @classmethod
    def from_request(cls, req: dict) -> "RunParams":
        return cls(query=req["query"], effort=Effort(req.get("effort", "low")),
                   output_schema=req.get("outputSchema"),
                   input_data=(req.get("input") or {}).get("data"))


def schema_from_fields(fields: list[str]) -> dict:
    """The CLI's schema for a task's output_fields: every field a nullable string."""
    return {"type": "object", "properties": {f: {"type": ["string", "null"]} for f in fields},
            "required": list(fields), "additionalProperties": False}


@dataclass
class FieldCheck:
    field: str
    status: CitationStatus
    detail: str = ""


@dataclass
class VerifyReport:
    checks: dict[str, FieldCheck] = field(default_factory=dict)

    @property
    def failed(self) -> list[str]:
        return [f for f, c in self.checks.items()
                if c.status not in (CitationStatus.VERIFIED, CitationStatus.NOT_CHECKED)]
