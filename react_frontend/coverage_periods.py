"""Coverage's period groups: issuers whose periods are of one kind and end in one calendar quarter.

Docs: docs/superpowers/specs/2026-11-30-redo-redesign.md section 6.4; rulings D-10, R15-8.
A group is (kind, calendar quarter of the end date). A fact joins a group only when its Period
cell equals, as written, a period label of its issuer's CP-1 kind and end rows. YTD, PYTD and PF
are never grouped. A period whose kind or end cannot be read is left out, with its reason."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import Any

from deploy_workflow.owners.cpos_launch_tables import COVERAGE_PERIOD_KINDS
from react_frontend import coverage_typed

KIND_FIELD = "period kind"
END_FIELD = "period end date"
NO_END = "end date not stated"
UNREADABLE = "CP-1 Coverage data table unreadable"
NO_KIND = "period kind not stated"
AMBIGUOUS = "period table ambiguous"
PREFERRED_HEADING = "Period table"
NOT_GROUPED = frozenset({"YTD", "PYTD", "PF"})
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
# An older run's Period label names its kind by its prefix; longest first so 9M, PYTD win.
_PREFIX = re.compile(r"(9M|PYTD|YTD|LTM|FY|PF|Q[1-4]|H[12])(?![A-Za-z])")


@dataclass(frozen=True)
class Period:
    label: str
    kind: str
    end: date


def label_kind(label: str) -> str | None:
    """The kind an older run's period label names by its prefix, else None."""
    found = _PREFIX.match(label)
    if found is None:
        return None
    return found[1][0] if found[1][0] in "QH" and len(found[1]) == 2 else found[1]


def _end(text: str) -> date | None:
    try:
        return date.fromisoformat(text) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text) else None
    except ValueError:
        return None


def _stated(rows: list[coverage_typed.Row], base: str, label: str) -> str | None | bool:
    """The one written value of `base` for a period: text, None when absent or a gap, False when
    the rows disagree."""
    values = {
        row.value
        for row in rows
        if row.base == base and row.period == label and row.qualifier is None
    }
    if len(values) > 1:
        return False
    only = next(iter(values), "")
    return None if not only or only.startswith("Not supplied") else only


def from_typed(rows: list[coverage_typed.Row]) -> tuple[list[Period], list[dict[str, Any]]]:
    """The periods of CP-1's typed kind and end rows, and those left out with their reason."""
    found: list[Period] = []
    left: list[dict[str, Any]] = []
    for label in dict.fromkeys(row.period for row in rows):
        kind = _stated(rows, KIND_FIELD, label)
        end = _stated(rows, END_FIELD, label)
        if not isinstance(kind, str):
            left.append(
                {"period": label, "reason": "period kind conflicting" if kind is False else NO_KIND}
            )
        elif kind in NOT_GROUPED:
            left.append({"period": label, "reason": f"{kind} periods are not grouped"})
        elif kind not in COVERAGE_PERIOD_KINDS:
            left.append({"period": label, "reason": "period kind not recognised"})
        elif not isinstance(end, str) or (stated := _end(end)) is None:
            left.append(
                {"period": label, "reason": "end date conflicting" if end is False else NO_END}
            )
        else:
            found.append(Period(label, kind, stated))
    return found, left


def from_period_table(sections: list[dict[str, Any]]) -> tuple[list[Period], list[dict[str, Any]]]:
    """An older run's periods: the kind from the label's prefix, the end from its Period table."""
    candidates = [
        (section["heading"] == PREFERRED_HEADING, block)
        for section in sections
        for block in section["blocks"]
        if block["type"] == "table" and block["headers"] == ["Period", "Start", "End"]
    ]
    chosen = [block for preferred, block in candidates if preferred] or [
        block for _, block in candidates
    ]
    if len(chosen) > 1:
        return [], [{"period": None, "reason": AMBIGUOUS}]
    if not chosen:
        return [], [{"period": None, "reason": NO_END}]
    found: list[Period] = []
    left: list[dict[str, Any]] = []
    ends: dict[str, set[date | str]] = {}
    for row in chosen[0]["rows"]:
        cell = row["cells"][2].strip()
        parsed = _end(cell)
        ends.setdefault(row["cells"][0], set()).add(parsed if parsed is not None else cell)
    for label, values in ends.items():
        kind = label_kind(label)
        if kind is None:
            left.append({"period": label, "reason": NO_KIND})
        elif kind in NOT_GROUPED:
            left.append({"period": label, "reason": f"{kind} periods are not grouped"})
        elif len(values) > 1:
            left.append({"period": label, "reason": "end date conflicting"})
        else:
            end = next(iter(values))
            if not isinstance(end, date):
                left.append({"period": label, "reason": NO_END})
            else:
                found.append(Period(label, kind, end))
    return found, left


def match_label(label: str, by_label: dict[str, str]) -> str | None:
    """The issuer period label a fact's Period cell names: the cell as written, or `<label> / <end>`
    whose end date is that label's end (CP-1's `FY2024 / 2024-09-30`); no other loosening."""
    if label in by_label:
        return label
    head, sep, tail = label.rpartition(" / ")
    if sep and head in by_label and _end(tail) is not None and tail == by_label[head]:
        return head
    return None


def _quarter(end: date) -> tuple[int, int]:
    return end.year, (end.month - 1) // 3 + 1


def _month(end: date) -> str:
    return f"{_MONTHS[end.month - 1]}-{end.year % 100:02d}"


def _issuers(count: int) -> str:
    return f"{count} issuer" if count == 1 else f"{count} issuers"


def groups(
    periods: dict[str, tuple[str, list[Period]]],
) -> list[dict[str, Any]]:
    """Groups newest first from each issuer's periods (issuer key -> (name, periods))."""
    held: dict[tuple[str, int, int], list[tuple[str, str, Period]]] = {}
    for issuer, (name, listed) in periods.items():
        for period in listed:
            year, quarter = _quarter(period.end)
            held.setdefault((period.kind, year, quarter), []).append((issuer, name, period))
    order = {kind: at for at, kind in enumerate(COVERAGE_PERIOD_KINDS)}
    result = []
    for (kind, year, quarter), members in sorted(
        held.items(), key=lambda item: (-item[0][1], -item[0][2], order[item[0][0]])
    ):
        count = len({issuer for issuer, _, _ in members})
        ends = sorted(period.end for _, _, period in members)
        shown = f"Q{quarter}-{year % 100:02d}"
        group = {
            "id": f"{kind}/{year}-Q{quarter}",
            "kind": kind,
            "year": year,
            "quarter": quarter,
            "label": f"{kind} · {shown} ({_issuers(count)})",
            "issuerCount": count,
            "members": [
                {
                    "issuer": issuer,
                    "name": name,
                    "period": period.label,
                    "end": period.end.isoformat(),
                }
                for issuer, name, period in members
            ],
        }
        if len({(end.year, end.month) for end in ends}) > 1:
            group["note"] = f"ends {_month(ends[0])} to {_month(ends[-1])}"
        result.append(group)
    return result


def opening(listed: list[dict[str, Any]]) -> str | None:
    """The group that opens: the most issuers; a tie goes to the newest (the list's order)."""
    if not listed:
        return None
    return str(max(listed, key=lambda group: group["issuerCount"])["id"])  # max keeps the first
