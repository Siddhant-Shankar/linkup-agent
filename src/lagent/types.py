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
    instructions: str | None = None    # a table row run: the whole table's request, shown in the first message

    @property
    def fields(self) -> list[str]:
        props = (self.output_schema or {}).get("properties") or {}
        return list(props) if props else ["answer"]

    @classmethod
    def from_request(cls, req: dict) -> "RunParams":
        return cls(query=req["query"], effort=Effort(req.get("effort", "low")),
                   output_schema=req.get("outputSchema"),
                   input_data=(req.get("input") or {}).get("data"))


@dataclass(frozen=True)
class TableSpec:
    """How an input.data request maps onto the caller's schema (milestone 5, decision 27 T5).

    The output is {array_field: [one object per input row, in input order]}. Key columns are item
    properties the input rows already carry (echoed, not researched); answer columns are the rest.
    """

    array_field: str                 # e.g. "rows"
    key_columns: list[str]           # echoed from the input row
    answer_columns: list[str]        # researched, one cell per row and column
    item_schema: dict                # JSON schema of one output row
    rows: list[dict]                 # input.data, as given
    output_schema: dict              # what output.structured must validate against

    def path(self, row: int, column: str) -> str:
        """The field path of one cell, as used in citations and grounding: 'rows[2].ceo'."""
        return f"{self.array_field}[{row}].{column}"

    def label(self, row: int) -> str:
        """The row's entity, for queries and prompts: its input values joined, e.g. 'Hormel Foods, HRL'."""
        return ", ".join(str(v) for v in self.rows[row].values() if v not in (None, ""))


_NULLABLE_STRING = {"type": ["string", "null"]}


def table_spec(params: "RunParams") -> TableSpec | None:
    """None unless the request carries input.data rows.

    - The schema has an array property whose items are objects with properties (Set B's "rows"):
      that array is the table. Item properties named like an input key are key columns.
    - Otherwise (no schema, or a flat schema): the table is "rows"; each item has the input keys as
      strings plus the schema's properties (or one "answer" column) as nullable answer columns, and
      output.structured is checked against that synthesized schema.
    """
    rows = params.input_data
    if not rows or not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        return None
    input_keys = list(dict.fromkeys(k for r in rows for k in r))
    schema = params.output_schema or {}
    props = schema.get("properties") or {}
    for name, prop in props.items():
        t = prop.get("type") if isinstance(prop, dict) else None
        types = [t] if isinstance(t, str) else (t or [])
        items = prop.get("items") if isinstance(prop, dict) else None
        if "array" in types and isinstance(items, dict) and isinstance(items.get("properties"), dict):
            item_props = items["properties"]
            keys = [c for c in item_props if c in input_keys]
            answers = [c for c in item_props if c not in input_keys]
            return TableSpec(name, keys, answers, items, rows, schema)
    answer_props = {k: v for k, v in props.items() if k not in input_keys} or {"answer": _NULLABLE_STRING}
    item_props = {k: {"type": "string"} for k in input_keys} | answer_props
    item = {"type": "object", "properties": item_props, "required": list(item_props),
            "additionalProperties": False}
    synth = {"type": "object", "properties": {"rows": {"type": "array", "items": item}},
             "required": ["rows"], "additionalProperties": False}
    return TableSpec("rows", input_keys, list(answer_props), item, rows, synth)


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
