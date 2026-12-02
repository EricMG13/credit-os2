"""The period-pair rule of a screen's trend filter, mirroring the page's `changePeriodLabel`
(web/src/pages/connected/report/leads/kit/changes.ts): two figures are compared only when their
WRITTEN period labels are a year apart in one form (FY2023 to FY2024, Q1 2024 to Q1 2025) or
consecutive quarters; any other pair has no trend. Ruling R17-9 (adversary review M1)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

from deploy_vii.period_order import PeriodClass, parse_period

_MONTH = re.compile(
    r"\b(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)[A-Z]*\b", re.IGNORECASE | re.ASCII
)
_YEAR4 = re.compile(r"(?<!\d)(\d{4})(?!\d)", re.ASCII)
_YEAR2 = re.compile(
    r"(?:(?<=\bFY)|(?<=\bCY)|(?<=\b[1-4]Q)|(?<=\b[12]H)|(?<=[\s'\-/–])|^)(\d{2})(?=[A-Z]?$)",
    re.IGNORECASE | re.ASCII,
)
_PERIOD_WORD = re.compile(
    r"\b(?:FY|CY|LTM|TTM|NTM|Q[1-4]|[1-4]Q|H[12]|[12]H)|\b(?:JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)",
    re.IGNORECASE | re.ASCII,
)
_CALENDAR = re.compile(r"^\d{4}-Q[1-4]$", re.IGNORECASE)
_SPLIT = re.compile(r"\s+/\s+")


@dataclass(frozen=True)
class _Period:
    form: str
    year: int


def _written(label: str) -> str:
    """The period name without a valid ` / date` suffix (the page's `writtenPeriodName`)."""
    parts = _SPLIT.split(label.strip())
    if len(parts) == 2 and parts[0]:
        try:
            date.fromisoformat(parts[1])
        except ValueError:
            return label.strip()
        return parts[0]
    return label.strip()


def _year_in(label: str) -> tuple[int, str] | None:
    four = _YEAR4.search(label)
    if four:
        return int(four[1]), label[: four.start()] + " " + label[four.end() :]
    if not _PERIOD_WORD.search(label):
        return None
    two = _YEAR2.search(label)
    if two is None:
        return None
    yy = int(two[1])
    return (2000 + yy if yy < 70 else 1900 + yy), label[: two.start()] + " " + label[two.end() :]


def _form(rest: str) -> str:
    text = re.sub(r"\b([1-4])Q\b", r"Q\1", rest.upper(), flags=re.ASCII)
    text = re.sub(r"\b([12])H\b", r"H\1", text, flags=re.ASCII)
    text = _MONTH.sub(lambda m: m[1].upper(), text)
    return re.sub(r"[^A-Z0-9]", "", text)


def _period(written: str) -> _Period | None:
    label = written.strip()
    found = _year_in(label) if label else None
    return None if found is None else _Period(_form(found[1]), found[0])


def _quarter_index(label: str) -> float | None:
    parsed = parse_period(label)
    if (
        parsed is not None
        and parsed.period_class is PeriodClass.ACTUAL
        and parsed.span == "quarter"
        and parsed.end
    ):
        return parsed.end[0] * 4 + parsed.end[1] / 3
    return None


def change_label(prior: str, current: str) -> str | None:
    """ "YoY" when `current` is the same-form period one year after `prior`, "QoQ" when the next
    quarter (both calendar-named or both not), else None; read from the written labels."""
    a, b = _written(prior), _written(current)
    first, second = _period(a), _period(b)
    if (
        first is not None
        and second is not None
        and first.form == second.form
        and second.year - first.year == 1
    ):
        return "YoY"
    before, after = _quarter_index(a), _quarter_index(b)
    if (
        before is not None
        and after == before + 1
        and bool(_CALENDAR.match(a)) == bool(_CALENDAR.match(b))
    ):
        return "QoQ"
    return None
