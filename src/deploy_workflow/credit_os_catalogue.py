"""The Credit OS catalogue built from the runs the Issuer Library lists. Reads files only.

Credit OS's library screens read one JSON (``apps/issuer-library/credit_os/store.py``):
``{"real": [run, ...], "sources": {...}, "issues": [...]}``.
A run here is a record ``library_index`` admitted, so every handoff is read through the delivery
copy whose path and sha256 it verified, never from a folder it left out. A value the run does not
state is left empty or absent, never filled in.
"""

from __future__ import annotations

import calendar
import os
import re
from collections.abc import Iterable, Mapping
from datetime import UTC, date, datetime
from decimal import Decimal, localcontext
from pathlib import Path, PurePath
from typing import Any
from urllib.parse import quote

from deploy_vii.period_order import ParsedPeriod, PeriodClass, parse_period, period_key
from deploy_workflow.context import CONTEXT_SOURCE_ID, ContextRefused, RunContext, load_context
from deploy_workflow.library_index import (
    FORECAST_FIGURES,
    Library,
    Refused,
    delivery_folder,
    json_object,
    read_inside,
    read_pinned,
)
from deploy_workflow.owners.cpos_cp1_statements import money_unit
from deploy_workflow.reader_summary import cells, crlf_lines

SEGMENT_SAFE = "$&+:=@"  # What url.PathEscape keeps in one path segment.
LISTED = {".md", ".txt", ".pdf", ".html", ".htm", ".json", ".csv", ".xlsx"}
RUN_FILE_LIMIT = 5000
BASIS = "Basis and limitation"
_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")
_MONEY = re.compile(r"-?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?")  # money may group thousands
_MONEY_KEYS = frozenset({"revenue", "adjusted_ebitda", "cash", "undrawn"})  # read as money
_PERIOD = re.compile(r"^(q[1-4]|h[12]|fy)-\d{4}$")
_PERIOD_KINDS = {"f": "Annual", "h": "Half-year", "q": "Quarterly"}  # By first letter.
_NOT_SUPPLIED = "Not supplied"
# The catalogue issue wording; Coverage reads it back (R15-31).
CONTEXT_NOT_USED = ": context not used"
# (chart table, metric key, value column) in the CP-1 handoff; the unit and basis columns are
# the table's own "Reporting unit" and "Basis and limitation".
_METRICS = (
    ("leverage", "leverage", "Total debt / EBITDA"),
    ("leverage", "net_leverage", "Net debt / EBITDA"),
    ("interest cover", "coverage", "EBITDA / cash interest"),
    ("liquidity", "cash", "Cash"),
    ("liquidity", "undrawn", "Undrawn committed facilities"),
    ("revenue and EBITDA", "revenue", "Revenue"),
    ("revenue and EBITDA", "adjusted_ebitda", "Adjusted EBITDA"),
)


def file_url(name: str) -> str:
    return "/files/" + "/".join(quote(part, safe=SEGMENT_SAFE) for part in name.split("/"))


def pinned_url(name: str, sha256: str) -> str:
    return f"{file_url(name)}?sha256={sha256}"


def pathway_title(pathway: str) -> str:
    from deploy_vii.report_view import pathways

    return next((item.title for item in pathways() if item.id == pathway), pathway)


def period_order(cell: str) -> tuple[int, ...] | None:
    """Sort key of a Period cell under the one ordering rule (`deploy_vii.period_order`): (class,
    year, month, day, span, PYTD-first), so fiscal years, interim dates, YTD, LTM, pro forma and
    forecast cells all order; None for a cell the rule cannot place (no year, an impossible date).
    The first element is the period class (`PeriodClass`), not the cell's written form."""
    return period_key(cell)


type RankedRow = tuple[tuple[int, ...], dict[str, str], int]

CHART_PREFIX = "Chart data: "


def chart_rows(lines: list[str], chart: str, prefix: str = CHART_PREFIX) -> list[RankedRow] | None:
    """Every row of ``### <prefix><chart>`` as (period key, {column: cell}, 1-based line), as
    written. None when the table is absent; ValueError when a Period cannot be placed by the
    ordering rule or two rows have one key (never a guess). Rows of different forms and classes
    (fiscal years, interim dates, LTM, pro forma, forecasts) order together."""
    try:
        start = lines.index(f"### {prefix}{chart}")
    except ValueError:
        return None
    table: list[int] = []
    for number in range(start + 1, len(lines)):
        if lines[number].startswith("|"):
            table.append(number)
        elif table or lines[number].startswith("#"):
            break
    if len(table) < 3:  # header, separator, at least one row
        return None
    header = cells(lines[table[0]])
    ranked: list[RankedRow] = []
    for number in table[2:]:
        values = cells(lines[number])
        key = period_order(dict(zip(header, values, strict=False)).get("Period", ""))
        if len(values) != len(header) or key is None:
            raise ValueError("a row has no period that can be ordered")
        ranked.append((key, dict(zip(header, values, strict=True)), number + 1))
    if len({key for key, _, _ in ranked}) != len(ranked):
        raise ValueError("two rows state one period")
    return ranked


def is_reported(key: tuple[int, ...]) -> bool:
    """Whether a `period_order` key is of the actual, YTD or LTM class: a reported period, not a
    pro forma one and not a forecast."""
    return key[0] <= PeriodClass.LTM


class MixedPeriodForms(ValueError):
    """The actual rows mix dated and fiscal-labelled periods: no latest reported row is chosen."""

    def __init__(self) -> None:
        super().__init__("the reported rows mix dated and fiscal-labelled periods")


def carries_date(cell: str) -> bool | None:
    """Whether an actual-class period carries its own date (`2025-06-30`, `FY2024 / 2024-09-30`)
    or is fiscal-labelled (`FY2025`, `Q3 2025`, `Jun 2025`); None for a cell of another class or
    one the rule cannot place."""
    parsed = parse_period(cell)
    if parsed is None or parsed.period_class is not PeriodClass.ACTUAL:
        return None
    return parsed.span == "date"


def mixes_dated_and_fiscal(periods: Iterable[str]) -> bool:
    """Whether the actual-class periods among these mix dated and fiscal-labelled ones. Which of
    `FY2025` and `2025-06-30` is later depends on the year end, so no latest reported figure is
    chosen from such a set; charts still draw both, in rule order."""
    return {carries_date(cell) for cell in periods} >= {True, False}


def latest_reported(ranked: list[RankedRow]) -> RankedRow:
    """The latest reported row: the last in rule order among the actual, YTD and LTM classes. A
    pro forma or forecast row is never the latest reported figure; ValueError when every row is
    one, or when the actual rows mix dated and fiscal-labelled periods (never a guess)."""
    reported = [item for item in ranked if is_reported(item[0])]
    if not reported:
        raise ValueError("no row is a reported period: each is pro forma or a forecast")
    if mixes_dated_and_fiscal(row.get("Period", "") for _, row, _ in ranked):
        raise MixedPeriodForms
    return max(reported, key=lambda item: item[0])


def chart_row(
    lines: list[str], chart: str, prefix: str = CHART_PREFIX
) -> tuple[dict[str, str], int] | None:
    """The latest reported row of ``### <prefix><chart>`` (``Chart data: <chart>``) as {column:
    cell}, with its 1-based line: the last in rule order among the actual, YTD and LTM rows,
    whatever the row order, never a pro forma or forecast row. None when the table is absent;
    ValueError when its periods cannot be ordered, none is a reported period, or the actual rows
    mix dated and fiscal-labelled periods (never a guess)."""
    ranked = chart_rows(lines, chart, prefix)
    if ranked is None:
        return None
    _, row, number = latest_reported(ranked)
    return row, number


_YEAR = re.compile(r"(?<!\d)\d{4}(?!\d)")
_DATED_WINDOW_DAYS = 7
_PERIOD_PUNCT = re.compile(r"['’(),.:]")
_PERIOD_ISO_DATE = re.compile(r"(?<![0-9])[0-9]{4}-[0-9]{2}-[0-9]{2}(?![0-9])")
_PERIOD_CLASS_MARKERS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("PF", re.compile(r"(?<![A-Z])(?:PF|PRO[ -]?FORMA)(?![A-Z])")),
    ("LTM", re.compile(r"(?<![A-Z])(?:LTM|TTM)(?![A-Z])")),
    ("PYTD", re.compile(r"(?<![A-Z])PYTD(?![A-Z])")),
    ("YTD", re.compile(r"(?<![A-Z])YTD(?![A-Z])")),
    ("NTM", re.compile(r"(?<![A-Z])NTM(?![A-Z])")),
)
_PERIOD_COUNT = re.compile(r"(?<![0-9A-Z])([369])M(?![A-Z])")
_PERIOD_MONTH = re.compile(
    r"(?:(?<![0-9])(?:0?[1-9]|[12][0-9]|3[01])[ -])?"
    r"(?<![A-Z])(?:JAN(?:UARY)?|FEB(?:RUARY)?|MAR(?:CH)?|APR(?:IL)?|MAY|JUNE?|JULY?|AUG(?:UST)?"
    r"|SEP(?:T|TEMBER)?|OCT(?:OBER)?|NOV(?:EMBER)?|DEC(?:EMBER)?)(?![A-Z])"
    r"(?:[ -](?:0?[1-9]|[12][0-9]|3[01])(?=[ -][0-9]{4}(?![0-9])))?"
)
_PERIOD_PREFIX = r"(?:(?<![A-Z])(FYE|FY|CY) ?)?(?<![0-9])"
_PERIOD_SUFFIX = r"(?![0-9])(?: ?[AEFBP](?![0-9A-Z]))?"
_PERIOD_CENTURY_YEAR = r"(?:19[0-9]{2}|2[01][0-9]{2})"
_PERIOD_SPLIT_YEAR = re.compile(
    rf"{_PERIOD_PREFIX}{_PERIOD_CENTURY_YEAR}[/-](?:[0-9]{{4}}|[0-9]{{2}})(?![0-9])"
)
_PERIOD_FOUR_DIGITS = re.compile(rf"{_PERIOD_PREFIX}{_PERIOD_CENTURY_YEAR}{_PERIOD_SUFFIX}")
_PERIOD_TWO_DIGITS = re.compile(rf"{_PERIOD_PREFIX}[0-9]{{2}}{_PERIOD_SUFFIX}")
_PERIOD_LONE_PREFIX = re.compile(r"(?<![A-Z])(FYE|FY|CY)(?![0-9A-Z])")
_PERIOD_PART = re.compile(r"(?<![0-9A-Z])(?:Q([1-4])|([1-4])Q|H([12])|([12])H)(?![0-9A-Z])")
_PERIOD_SPAN_QUALIFIERS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("YEAR", re.compile(r"(?<![A-Z])YEAR(?![A-Z])")),
    ("QUARTER", re.compile(r"(?<![A-Z])QUARTER(?![A-Z])")),
    ("HALF", re.compile(r"(?<![A-Z])HALF(?![A-Z])")),
    ("PERIOD", re.compile(r"(?<![A-Z])PERIOD(?![A-Z])")),
    ("AS", re.compile(r"(?<![A-Z])AS(?![A-Z])")),
    ("AT", re.compile(r"(?<![A-Z])AT(?![A-Z])")),
)
_PERIOD_BASIS_QUALIFIERS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("ADJUSTED", re.compile(r"(?<![A-Z])(?:ADJUSTED|ADJ)(?![A-Z])")),
    ("REPORTED", re.compile(r"(?<![A-Z])REPORTED(?![A-Z])")),
    ("RESTATED", re.compile(r"(?<![A-Z])RESTATED(?![A-Z])")),
)

type _PeriodSignature = tuple[
    PeriodClass,
    bool,
    tuple[str, ...],
    str | None,
    str | None,
    str | None,
    bool,
    tuple[str, ...],
    tuple[str, ...],
]


_LOCATOR = re.compile(
    r"\b(?:pages?|pp?|paras?|paragraphs?|sections?|notes?|lines?|slides?|exhibits?)\b\.?\s*"
    r"(?:\d+(?:[.,]\d+)*(?:\s*(?:[-\u2013/&,]|and(?=\s*\d)|to(?=\s*\d))\s*\d+(?:[.,]\d+)*)*)",
    re.IGNORECASE,
)


# A year after an instrument word names the instrument (`notes 2027`), not a place in a document:
# it is kept (as letters, so the digit and locator removal leave it) and so tells two debts apart.
_INSTRUMENT_YEAR = re.compile(
    r"\b(notes?|bonds?|loans?|facility|facilities|due|maturing|maturity)\s+((?:19|20)\d{2})\b"
)
_YEAR_LETTERS = str.maketrans("0123456789", "abcdefghij")


def definition_key(text: str | None) -> str | None:
    """A definition text compared: no page or locator references, no digits, no punctuation, lower
    case, one space between words. None stays None (no text)."""
    if text is None:
        return None
    kept = _INSTRUMENT_YEAR.sub(
        lambda m: f"{m[1]} {m[2].translate(_YEAR_LETTERS)}", text.casefold()
    )
    bare = _LOCATOR.sub(" ", kept)
    return " ".join(re.sub(r"[^\w\s]|_|\d", " ", bare).split())


def _cut_span(text: str, match: re.Match[str]) -> str:
    return f"{text[: match.start()]} {text[match.end() :]}"


def _take_fiscal_year(text: str, match: re.Match[str]) -> tuple[str | None, bool, str]:
    rest = _cut_span(text, match)
    lone = None if match[1] else _PERIOD_LONE_PREFIX.search(rest)
    prefix = match[1] or (lone[1] if lone is not None else None)
    return prefix, True, (_cut_span(rest, lone) if lone is not None else rest)


def _extract_fiscal_prefix(text: str) -> tuple[str | None, bool, str]:
    """Return `(fiscal_prefix, has_year, rest)` with any matched year and prefix cut out."""
    for pattern in (_PERIOD_SPLIT_YEAR, _PERIOD_FOUR_DIGITS):
        match = pattern.search(text)
        if match is not None:
            return _take_fiscal_year(text, match)
    two_digits = list(_PERIOD_TWO_DIGITS.finditer(text))
    if two_digits:
        return _take_fiscal_year(text, two_digits[-1])
    lone = _PERIOD_LONE_PREFIX.search(text)
    if lone is not None:
        return lone[1], False, _cut_span(text, lone)
    return None, False, text


def _extract_tokens(
    text: str, patterns: tuple[tuple[str, re.Pattern[str]], ...]
) -> tuple[tuple[str, ...], str]:
    found: list[str] = []
    for token, pattern in patterns:
        text, hits = pattern.subn(" ", text)
        if hits:
            found.append(token)
    return tuple(found), text


def _extract_part(text: str) -> str | None:
    match = _PERIOD_PART.search(text)
    if match is None:
        return None
    if match[1] or match[2]:
        return f"Q{match[1] or match[2]}"
    return f"H{match[3] or match[4]}"


def _period_kind_signature(label: str, parsed: ParsedPeriod) -> _PeriodSignature:
    """Case-insensitive structural signature of a dated period label."""
    text = " ".join(_PERIOD_PUNCT.sub(" ", label.upper()).replace("\ufeff", " ").split())
    text = _PERIOD_ISO_DATE.sub(" ", text)
    markers, text = _extract_tokens(text, _PERIOD_CLASS_MARKERS)
    count_match = _PERIOD_COUNT.search(text)
    count = f"{count_match[1]}M" if count_match is not None else None
    text = _PERIOD_COUNT.sub(" ", text, count=1)
    text, month_hits = _PERIOD_MONTH.subn(" ", text, count=1)
    has_month = month_hits > 0
    fiscal, has_year, rest = _extract_fiscal_prefix(text)
    part = _extract_part(rest)
    span_qualifiers, rest = _extract_tokens(rest, _PERIOD_SPAN_QUALIFIERS)
    basis_qualifiers, _ = _extract_tokens(rest, _PERIOD_BASIS_QUALIFIERS)
    bare_year = (
        has_year
        and fiscal is None
        and part is None
        and count is None
        and not has_month
        and not markers
    )
    return (
        parsed.period_class,
        parsed.prior_ytd,
        markers,
        "YEAR" if bare_year else fiscal,
        part,
        count,
        has_month,
        span_qualifiers,
        basis_qualifiers,
    )


def _prior_calendar_date(year: int, month: int, day: int) -> date | None:
    """One year before `(year, month, day)`, clamping Feb 29 to Feb 28 in non-leap years."""
    if year <= 1:
        return None
    prior_year = year - 1
    prior_day = 28 if month == 2 and day == 29 and not calendar.isleap(prior_year) else day
    return date(prior_year, month, prior_day)


def _dated_prior_row(rows: list[dict[str, str]], label: str) -> dict[str, str] | None:
    """Unique row with the same period-kind signature within +-7 days of one year before `label`."""
    parsed = parse_period(label)
    if parsed is None or parsed.span != "date" or parsed.end is None:
        return None
    target = _prior_calendar_date(*parsed.end)
    if target is None:
        return None
    signature = _period_kind_signature(label, parsed)
    matches: list[dict[str, str]] = []
    for other in rows:
        cand_label = other.get("Period", "")
        cand = parse_period(cand_label)
        if cand is None or cand.span != "date" or cand.end is None:
            continue
        if _period_kind_signature(cand_label, cand) != signature:
            continue
        if abs((date(*cand.end) - target).days) <= _DATED_WINDOW_DAYS:
            matches.append(other)
    return matches[0] if len(matches) == 1 else None


def prior_metric(
    rows: list[dict[str, str]], row: dict[str, str], column: str, number: re.Pattern[str] = _NUMBER
) -> tuple[dict[str, str], str] | None:
    """The same column a year earlier and the exact change, or None.

    The prior row is the one row whose Period is ``row``'s with every 4-digit year lowered by one,
    or, for a dated 52/53-week period when no exact match exists, the unique dated row of the same
    period kind within +-7 calendar days of a year earlier (with Feb 29 clamped to Feb 28 in
    non-leap years); its cell must be a quotable number, its Reporting unit the current row's and
    its Basis and limitation the same definition under ``definition_key`` (the cross-run rule)."""
    label = row.get("Period", "")
    years = _YEAR.findall(label)
    if not years or any(int(year) < 1 for year in years):
        return None
    earlier = _YEAR.sub(lambda year: f"{int(year[0]) - 1:04d}", label)
    found = [other for other in rows if other.get("Period") == earlier]
    if len(found) > 1:
        return None
    matched = found[0] if found else _dated_prior_row(rows, label)
    if matched is None:
        return None
    prior_value = matched.get(column, "")
    unit = row.get("Reporting unit", "")
    if not (number.fullmatch(prior_value) and matched.get("Reporting unit", "") == unit):
        return None
    if definition_key(row.get(BASIS)) != definition_key(matched.get(BASIS)):
        return None
    return (
        {"value": prior_value, "period": matched.get("Period", "")},
        _exact_change(row[column], prior_value),
    )


def _exact_change(current: str, prior: str) -> str:
    """``current - prior`` with every digit kept; a zero change carries no sign."""
    with localcontext() as context:
        context.prec = len(current) + len(prior) + 2
        change = Decimal(current.replace(",", "")) - Decimal(prior.replace(",", ""))
    return format(abs(change) if change == 0 else change, "f")


SIDECAR_DIR = "context-sidecars"
_SHA = re.compile(r"^[0-9a-f]{64}$")
_REQUIRED_IDENTITY = ("issuer_id", "issuer_name", "as_of", "pathway")


def missing_pinned_input(folder: Path, digest: object) -> bool:
    """True only when ``digest`` is a valid SHA-256 and ``folder/inputs/<digest>`` is absent."""
    if not isinstance(digest, str) or _SHA.fullmatch(digest) is None:
        return False
    inputs_dir = folder / "inputs"
    return not os.path.islink(inputs_dir) and not os.path.lexists(inputs_dir / digest)


def _workflow_identity(workflow: Mapping[str, Any]) -> dict[str, str]:
    run = workflow.get("run")
    if not isinstance(run, Mapping):
        raise Refused("workflow.json does not state the run identity")
    identity: dict[str, str] = {}
    for key in _REQUIRED_IDENTITY:
        value = run.get(key)
        if not isinstance(value, str) or not value.strip():
            raise Refused(f"workflow.json does not state the run's {key}")
        identity[key] = value
    case_kind = run.get("case_kind")
    if isinstance(case_kind, str) and case_kind.strip():
        identity["case_kind"] = case_kind
    return identity


def _check_sidecar_identity(context: RunContext, identity: Mapping[str, str]) -> None:
    checks = (
        ("issuer_id", context.identity.issuer_id),
        ("issuer_name", context.identity.issuer_name),
        ("as_of", context.run.as_of),
        ("pathway", context.run.pathway),
    )
    for key, actual in checks:
        if actual != identity[key]:
            raise Refused(f"context sidecar names a different run ({key})")
    case_kind = identity.get("case_kind")
    if case_kind and context.run.case_kind != case_kind:
        raise Refused("context sidecar names a different run (case_kind)")


def sidecar_context(folder: Path, identity: Mapping[str, str]) -> RunContext | None:
    """Read ``<workspace>/context-sidecars/<run_folder>.json`` when present and identity-matched.

    Never overrides a pinned ``inputs/<sha>`` file: callers must gate on ``missing_pinned_input``.
    Returns None when no sidecar directory or file exists; raises ``Refused`` or ``ContextRefused``
    when a sidecar exists but is invalid, symlinked or names another run.
    """
    if folder.parent.name != "runs" or os.path.islink(folder.parent):
        return None
    sidecars = folder.parent.parent / SIDECAR_DIR
    if not os.path.lexists(sidecars):
        return None
    if os.path.islink(sidecars) or not sidecars.is_dir():
        raise Refused(f"{SIDECAR_DIR} is not a regular directory")
    filename = f"{folder.name}.json"
    if not os.path.lexists(sidecars / filename):
        return None
    context = load_context(read_inside(sidecars, filename))
    _check_sidecar_identity(context, identity)
    return context


def pinned_context(folder: Path, issues: list[str]) -> RunContext | None:
    """The context CP-OS pinned for the run, or None when there is none or it is not used.

    ``workflow.json`` names the context by hash (``sources["context"]``); its bytes are under
    ``inputs/<sha256>``. When that pinned file is genuinely absent (as in source-stripped archives),
    an identity-matched sidecar under ``<workspace>/context-sidecars/<run>.json`` is used instead.
    Bytes that fail the hash or the context rules give None and are recorded as an issue.
    """
    try:
        workflow = json_object(read_inside(folder, "workflow.json"), "workflow.json")
        sources = workflow.get("sources")
        pin = sources.get(CONTEXT_SOURCE_ID) if isinstance(sources, dict) else None
        if not isinstance(pin, dict):
            return None  # This run was launched without a context form; its fields stay empty.
        digest = pin.get("sha256")
        if missing_pinned_input(folder, digest):
            sidecar = sidecar_context(folder, _workflow_identity(workflow))
            if sidecar is not None:
                return sidecar
        raw = read_pinned(folder, f"inputs/{digest}", digest)
        return load_context(raw)
    except (Refused, ContextRefused) as error:
        issues.append(f"{folder.name}{CONTEXT_NOT_USED} ({error})")
        return None


def context_values(context: RunContext | None) -> dict[str, str]:
    """Ticker, sector, country and period of the run's context; empty without one."""
    if context is None:
        return {}
    found = {
        "ticker": context.identity.ticker,
        "sector": context.identity.sector,
        "country": context.identity.country,
        "current_period": context.run.current_period,
    }
    return {key: value.strip() for key, value in found.items() if value.strip()}


def entered_ratings(context: RunContext | None) -> list[dict[str, str]]:
    """The ratings the analyst entered, in the shape the library page reads (`label` is the rating
    symbol, `date` its as-of date); empty without a context."""
    if context is None:
        return []
    return [
        {
            "label": r.rating,
            "agency": r.agency,
            "scope": r.scope,
            "outlook": r.outlook,
            "date": r.as_of,
        }
        for r in context.ratings
    ]


def period_fields(context: dict[str, str]) -> tuple[str, str]:
    period = context.get("current_period", "")
    if not _PERIOD.match(period):
        return "", ""
    return period.upper(), _PERIOD_KINDS[period[0]]


def summary_fields(run: dict[str, Any]) -> tuple[str, list[str]]:
    """CP-2's bottom line, else the latest module's, with that module's main limitation. CP-8, the
    comparison, is never the lead."""
    modules = [m for m in run["modules"] if m["summary"] is not None and m["id"] != "CP-8"]
    chosen = next((m for m in modules if m["id"] == "CP-2"), modules[-1] if modules else None)
    if chosen is None:
        return "", []
    summary = chosen["summary"]
    return summary["bottom_line"], [summary["limitation"]]


def run_files(folder: Path, name: str, issues: list[str]) -> list[dict[str, str]]:
    """The run's retained files in name order; links and hidden entries are not listed."""
    found: list[dict[str, str]] = []
    for base, directories, files in os.walk(folder):
        directories[:] = sorted(d for d in directories if not d.startswith("."))
        inside = Path(base).relative_to(folder).as_posix()
        prefix = "" if inside == "." else f"{inside}/"
        href = file_url(f"runs/{name}/{prefix}")  # ends with "/": the entry is the last segment
        for entry in sorted(files):
            if entry.startswith(".") or PurePath(entry).suffix.lower() not in LISTED:
                continue
            if os.path.islink(os.path.join(base, entry)):
                continue
            found.append({"name": prefix + entry, "href": href + quote(entry, safe=SEGMENT_SAFE)})
    if len(found) > RUN_FILE_LIMIT:
        issues.append(f"{name}: run file limit ({RUN_FILE_LIMIT}) reached; files not listed")
        return []
    return found


def published_files(
    found: list[dict[str, str]], verified: Mapping[str, Any] | None
) -> list[dict[str, str]]:
    """``found`` without the figures of a forecast model the delivery withholds (D256)."""
    if verified is None or verified.get("forecast_withheld") is None:
        return found
    held = {f"{verified['folder']}/{name}" for name in FORECAST_FIGURES}
    return [file for file in found if file["name"] not in held]


def twin_of(column: str) -> str:
    """The adjusted twin of a reported chart column (`Total debt / EBITDA` -> `Total debt /
    adjusted EBITDA`); the column itself when it has none."""
    from deploy_workflow.owners.cpos_cp1_check import ADJUSTED_TWIN

    return ADJUSTED_TWIN.get(column, column)


def handoff_metrics(
    name: str, pin: dict[str, str], text: str, sources: dict[str, Any], issues: list[str]
) -> dict[str, dict[str, Any]]:
    """Metrics quoted from the CP-1 chart tables' latest rows; a cell not supplied gives no key.
    A metric whose row a year earlier states the same column in the same unit also carries that
    ``prior`` and the exact ``change``."""
    lines = crlf_lines(text)
    metrics: dict[str, dict[str, Any]] = {}
    unordered: set[str] = set()
    for chart, key, column in _METRICS:
        try:
            ranked = chart_rows(lines, chart)
            latest = None if ranked is None else latest_reported(ranked)
        except ValueError as error:
            if chart not in unordered:
                unordered.add(chart)
                issues.append(f"{name}: CP-1 {chart} table has no metric ({error})")
            continue
        if ranked is None or latest is None:
            continue
        _, row, number = latest
        held = column if column in row or twin_of(column) not in row else twin_of(column)
        value = row.get(held, "")
        if value.startswith(_NOT_SUPPLIED):
            continue
        unit, basis, period = (
            row.get(c, "") for c in ("Reporting unit", "Basis and limitation", "Period")
        )
        pattern = _MONEY if key in _MONEY_KEYS else _NUMBER
        if not (pattern.fullmatch(value) and unit and basis and period):
            issues.append(f"{name}: CP-1 {chart} {column!r} is not a quotable metric; left out")
            continue
        source = f"{name}.cp1-{chart.replace(' ', '-')}"
        quote_text = lines[number - 1]
        sources[source] = {
            **pin,
            "line": number,
            "quote": quote_text,
            "href": pinned_url(pin["path"], pin["sha256"]),
        }
        metrics[key] = {
            "value": value,
            "unit": unit,
            "period": period,
            "basis": basis,
            "source": source,
            "provenance": "cited",
        }
        compared = prior_metric([r for _, r, _ in ranked], row, held, pattern)
        if compared is not None:
            metrics[key]["prior"], metrics[key]["change"] = compared
        if held != column:  # an adjusted name is stated, not implied
            metrics[key]["label"] = held
    return metrics


# The files `credit_os` reads for a model (CASHFLOW_FILES in `credit_os/cashflow.py`).
MODEL_FILES = ("forecast_exact.json", "calculation.json", "annual.md", "quarter.md")


def forecast_published(folder: Path, relative: str, files: Mapping[str, str]) -> bool:
    """Whether the verified delivery's receipt says it carries the Python-computed forecast."""
    receipt = json_object(read_inside(folder, f"{relative}/delivery.json"), "delivery.json")
    return receipt.get("cp_forecast_published") is True and set(MODEL_FILES) <= set(files)


NO_REPORT_PAGE = "this delivery has no report page; the library shows the run itself"


def model_artifact(
    report: dict[str, Any], delivered: str, files: Mapping[str, str]
) -> dict[str, Any]:
    """The Forecast artifact of a delivery, pinned to a file the delivery publishes.

    An earlier-format delivery shows it through its report page. A newer one has no report page, so
    the reader-facing published file (``model.html``, else ``annual.md``) is pinned instead. A
    caller reaches this only when ``forecast_published`` held, which requires ``annual.md``."""
    model = {**report, "kind": "model", "label": "Forecast"}
    if "report.html" in files:
        return {**model, "issue": "", "available": True}
    name = "model.html" if "model.html" in files else "annual.md"
    return {
        **model,
        "issue": "",
        "available": True,
        "href": pinned_url(f"{delivered}/{name}", files[name]),
    }


def delivery_fields(
    workspace: Path,
    run: dict[str, Any],
    sources: dict[str, Any],
    issues: list[str],
    verified: Mapping[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, dict[str, str]], str]:
    """The run's verified delivery as one artifact, the metrics its CP-1 handoff states, and the
    run's currency (the ISO code of CP-1's money unit; empty when CP-1 states none).

    ``verified`` is the delivery this build already verified (``Library.deliveries``), used as is
    and never changed; without it the delivery is verified here."""
    name = run["id"]
    folder = workspace / "runs" / name
    try:
        if verified is not None:
            relative, files, view = verified["folder"], verified["files"], verified["view"]
        else:
            report = run["report"]
            relative, files = (
                delivery_folder(folder, report["sha256"])
                if report is not None
                else delivery_folder(folder, run["delivery_sha256"], receipt_hash=True)
            )
            view = json_object(read_inside(folder, f"{relative}/view.json"), "view.json")
        published = forecast_published(folder, relative, files)
        cp1 = next((m for m in run["modules"] if m["id"] == "CP-1"), None)
        text = ""
        if cp1 is not None:
            raw = read_pinned(folder, f"{relative}/CP-1.md", cp1["sha256"])
            text = raw.decode("utf-8", errors="replace")
    except (Refused, OSError) as error:
        # A refusal's reason is run-relative; an OSError's text holds the absolute path, so only
        # its kind reaches the issue, which the library page and /connected/snapshot show.
        why = str(error) if isinstance(error, Refused) else type(error).__name__
        issues.append(f"{name}: delivery not catalogued ({why})")
        return [], {}, ""
    delivered = f"runs/{name}/{relative}"
    mode = view.get("mode")
    artifact = {
        "folder": delivered,
        "kind": "report",
        "label": relative.rsplit("/", 1)[-1],
        "state": mode if isinstance(mode, str) and mode else "candidate",
        "relationship": "direct",
        "issue": "" if "report.html" in files else NO_REPORT_PAGE,
        "available": "report.html" in files,
        "href": pinned_url(f"{delivered}/report.html", files["report.html"])
        if "report.html" in files
        else "",
    }
    metrics = {}
    if cp1 is not None:
        pin = {"path": f"{delivered}/CP-1.md", "sha256": cp1["sha256"]}
        metrics = handoff_metrics(name, pin, text, sources, issues)
    artifacts = [artifact]
    if published:
        artifacts.append(model_artifact(artifact, delivered, files))
    return artifacts, metrics, cp1_currency(text)


def cp1_currency(text: str) -> str:
    """The ISO code of the currency CP-1's statements are printed in, from CP-1's money unit
    (`US$m` is USD, `GBPm` is GBP); empty when CP-1 states no single currency. Never the context's
    `reporting_currency` (docs/rulings/2026-11-16-reporting-currency-from-sources.md)."""
    unit = money_unit(text)
    if unit is None:
        return ""
    return "USD" if unit == "US$m" else unit.removesuffix("m")


def run_record(
    workspace: Path,
    run: dict[str, Any],
    sources: dict[str, Any],
    issues: list[str],
    verified: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    name = run["id"]
    pinned = pinned_context(workspace / "runs" / name, issues)
    context = context_values(pinned)
    period, period_kind = period_fields(context)
    summary, gaps = summary_fields(run)
    title = pathway_title(run["pathway"])
    artifacts, metrics, currency = delivery_fields(workspace, run, sources, issues, verified)
    return {
        "id": name,
        "issuer": context.get("ticker") or run["issuer_id"].upper(),
        "ticker": context.get("ticker"),
        "name": run["issuer_name"],
        "title": title,
        "workflow": title,
        "sector": context.get("sector", ""),
        "country": context.get("country", ""),
        "currency": currency,
        "date": run["as_of"],
        "period": period,
        "period_kind": period_kind,
        "summary": summary,
        "gaps": gaps,
        "metrics": metrics,
        "artifacts": artifacts,
        "files": published_files(run_files(workspace / "runs" / name, name, issues), verified),
        "completion": None,
        "checkpoints": None,
        "ratings": entered_ratings(pinned),
        "classification": "",
        "classification_source": "",
        "private_side": False,
        "private_side_source": "",
        "facilities": [],
        "identity_source": "",
        "sector_source": "",
        "handoff": "",
        "handoff_href": "",
        "checklist": None,
    }


def catalogue(workspace: Path, library: Library) -> dict[str, Any]:
    """Every run ``library_index`` listed, in its order, as the JSON Credit OS reads."""
    sources: dict[str, Any] = {}
    issues: list[str] = []
    real = [
        run_record(workspace, run, sources, issues, library.deliveries.get(run["id"]))
        for run in library.runs
    ]
    return {
        "real": real,
        "illustrative": [],
        "sources": sources,
        "built_at": datetime.now(UTC).strftime("%d %b %Y, %H:%M:%S UTC"),
        "issues": issues,
        "live": False,
        "policy_locked": False,
    }
