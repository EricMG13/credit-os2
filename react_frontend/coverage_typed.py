"""Coverage's typed fields: each module's `### Coverage data` table, read as the module wrote it.

Docs: docs/superpowers/specs/2026-11-30-redo-redesign.md section 6.1; rulings R15-5, R15-10.
A value stays the module's text (a figure is never turned into a float here); `Not supplied:
<reason>` is a gap carrying its reason. A module that ran with no typed table is `not in this
run`; a malformed one is `unreadable`; neither is a zero."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from deploy_workflow.credit_os.handoff_fields import PLAIN_AMOUNT, STATED_GAP
from deploy_workflow.owners.cpos_launch_tables import (
    CAPITAL_STRUCTURE_FIELDS,
    COVERAGE_COLUMNS,
    COVERAGE_FIELDS,
    COVERAGE_HEADING,
    LEGAL_BLOCKER,
    R07_COVERAGE_FIELDS,
)

TYPED = "typed"
NOT_IN_RUN = "not in this run"
UNREADABLE = "unreadable"
NOT_IN_PATHWAY = "not in pathway"
GROUP = "Coverage data"
BLOCKER = "blocker"  # CP-4's `blocker (<name>)` rows share one field; the name is the qualifier.
_QUALIFIED = re.compile(r"(.+?) \((.+)\)")
_SLUG = re.compile(r"[^a-z0-9]+")

# The modules that write a typed table, with each one's fields (imported, never copied).
MODULE_FIELDS: dict[str, dict[str, str]] = {**COVERAGE_FIELDS, **R07_COVERAGE_FIELDS}
MODULE_FIELDS["CP-1"] = {**MODULE_FIELDS["CP-1"], **CAPITAL_STRUCTURE_FIELDS}
# A field written without a number: its facts are text, not figures.
TEXT_UNITS = frozenset({"text", "date"})

# An older chart fact joins a typed field only where the two are the same measure, written under
# the reported heading (R15-10). Anything not listed stays `not in this run`.
OLDER_CHART_TO_TYPED: dict[str, tuple[str, str]] = {
    "cp-1/leverage/total-debt-ebitda": ("CP-1", "gross leverage"),
    "cp-1/leverage/net-debt-ebitda": ("CP-1", "net leverage"),
    "cp-1/interest-cover/ebitda-cash-interest": ("CP-1", "interest cover"),
    "cp-1/liquidity/undrawn-committed-facilities": ("CP-1", "undrawn committed facilities"),
    "cp-1/revenue-and-ebitda/revenue": ("CP-1", "revenue"),
    "cp-1/revenue-and-ebitda/adjusted-ebitda": ("CP-1", "EBITDA adjusted"),
}


@dataclass(frozen=True)
class Row:
    """One typed row: the field's base name, its written qualifier and the four written cells."""

    base: str
    qualifier: str | None
    written: str  # the Field cell as written
    period: str
    value: str
    unit: str
    basis: str
    line: int


@dataclass
class Read:
    state: str
    rows: list[Row] = field(default_factory=list)
    unknown: int = 0  # rows whose base name no field list holds; counted, never dropped silently
    reason: str | None = None


def field_id(module: str, base: str) -> str:
    return "/".join(_SLUG.sub("-", part.casefold()).strip("-") for part in (module, GROUP, base))


def split_name(module: str, written: str) -> tuple[str, str | None] | None:
    """The base field and written qualifier of a Field cell, or None for an unknown name."""
    fields = MODULE_FIELDS.get(module, {})
    if written in fields:
        return written, None
    if module == "CP-4" and (blocker := LEGAL_BLOCKER.fullmatch(written)):
        return BLOCKER, blocker[1]
    split = _QUALIFIED.fullmatch(written)
    if split and split[1] in fields:
        return split[1], split[2]
    return None


def unit_family(module: str, base: str) -> str:
    return MODULE_FIELDS.get(module, {}).get(base, "text" if base == BLOCKER else "")


def field_record(module: str, base: str, *, qualified: bool) -> dict[str, Any]:
    """The reply's field: a qualified field's facts are rows (the qualifier names the row)."""
    return {
        "id": field_id(module, base),
        "module": module,
        "group": GROUP,
        "label": base,
        "kind": "text" if unit_family(module, base) in TEXT_UNITS else "number",
        "series": "row" if qualified else "period",
        "typed": True,
    }


def _tables(sections: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
    """The tables under each `Coverage data` heading; None when no such heading is written."""
    found = [s for s in sections if s["heading"] == COVERAGE_HEADING]
    if not found:
        return None
    return [b for s in found for b in s["blocks"] if b["type"] == "table"]


def read(module: str, sections: list[dict[str, Any]]) -> Read:
    """The module's typed table. A module that wrote none reads `not in this run`."""
    if module not in MODULE_FIELDS:
        return Read(NOT_IN_RUN)
    tables = _tables(sections)
    if tables is None:
        return Read(NOT_IN_RUN)
    if len(tables) != 1 or tables[0]["headers"] != list(COVERAGE_COLUMNS):
        return Read(UNREADABLE, reason="the Coverage data table is not in its shape")
    result = Read(TYPED)
    for row in tables[0]["rows"]:
        cells = row["cells"]
        if len(cells) != len(COVERAGE_COLUMNS) or not cells[0] or not cells[1]:
            return Read(UNREADABLE, reason=f"line {row['line']} is not in its shape")
        name = split_name(module, cells[0])
        if name is None:
            result.unknown += 1
            continue
        result.rows.append(
            Row(*name, cells[0], cells[1], cells[2], cells[3], cells[4], row["line"])
        )
    return result


def number(text: str) -> float | None:
    """Sort-only, as for every fact: never shown, never summed. One leading `+` is the same positive
    number (R15-33); any other sign form is no number."""
    plain = text[1:] if text.startswith("+") and not text.startswith("+-") else text  # R15-33
    return float(plain.replace(",", "")) if PLAIN_AMOUNT.fullmatch(plain) else None


def facts(module: str, typed: Read) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """One (field, fact) per typed row, the written cells kept; a gap carries its reason."""
    found = []
    for row in typed.rows:
        gap = bool(STATED_GAP.match(row.value))
        fact: dict[str, Any] = {
            "period": row.period,
            "row": row.qualifier,
            "text": row.value,
            "at": number(row.value),
            "gap": gap or not row.value,
            "unit": row.unit,
            "basis": row.basis,
            "line": row.line,
            "typed": True,
            "written": row.written,
        }
        if gap:
            fact["reason"] = row.value.split(":", 1)[1].strip()
        elif not row.value:
            fact["reason"] = "value not written"
        if row.qualifier is not None:
            fact["qualifier"] = row.qualifier
        found.append((field_record(module, row.base, qualified=row.qualifier is not None), fact))
    return found


def older(
    chart_field: dict[str, Any], fact: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """The typed field an older chart fact states exactly, with the fact re-stated under it."""
    target = OLDER_CHART_TO_TYPED.get(chart_field["id"])
    if target is None or fact.get("heading") is not None or fact["period"] is None:
        return None
    module, base = target
    return field_record(module, base, qualified=False), {**fact, "mappedFrom": chart_field["id"]}
