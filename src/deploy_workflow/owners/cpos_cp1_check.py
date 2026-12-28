"""CP-1's figures, checked in code when its handoff is accepted.

Every arithmetic comparison runs only when each figure in it is a stated plain number, and a `Not
supplied:` or `Not calculable:` cell is never read as zero. A tie between two tables is two-sided:
a figure stated on one side and a gap (or nothing) on the other is refused, never skipped. The
tables the check reads, and their fixed rows and names, are defined here once; the launcher text
sent to CP-1 is rendered from these constants. Decimal and Fraction only: no float touches an
amount or ratio.

Tables are read only inside `## Findings` and outside code fences. A checked heading is written
once, exactly `### <name>`, and is followed only by blank lines, then its table, then a blank line;
no HTML comment and no line break other than a newline appears anywhere. The other readers of the
handoff (the report adapter reads every copy of a heading by its normalised title; the library
reads other line breaks and comments differently) then read the same rows by construction.
Fiscal years are identified by dates: the Period table (`| Period | Start | End |`) gives each
statement column its `End`, and a row is a fiscal-year row when its date is that `End`. This module
imports nothing from `cpos_launch` (which imports it), so it keeps its own small table reader."""

import re
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Context, Decimal, Inexact
from fractions import Fraction
from typing import NamedTuple

from deploy_vii.model._cells import beyond_rounding, half_unit
from deploy_workflow.credit_os_catalogue import period_order
from deploy_workflow.handoff_delivery import heading_of, plain
from deploy_workflow.method_scripts import register_table
from deploy_workflow.model_handoff_delivery import BOLD_LABEL
from deploy_workflow.owners.cpos_cp1_statements import (
    _SEPARATOR,
    _UNIT,
    ADJUSTED,
    INTEREST,
    REPORTED,
    STATEMENTS,
    Statement,
    _cells,
    _currencies,
    _findings,
    _money_of,
    _statement,
    _table,
    money_unit,
)
from deploy_workflow.owners.cpos_periods import (
    PERIOD_HEADER,
    _blocks,
    _date,
    period_dates,
    period_label,
    period_of,
)

# `money_unit` moved to `cpos_cp1_statements` (below the forecast) and `PERIOD_HEADER` to
# `cpos_periods` (the forecast reads the Period table too); importers keep these names.
__all__ = ["PERIOD_HEADER", "money_unit"]

_NUMBER = re.compile(r"-?(?:[1-9]\d{0,2}(?:,\d{3})+|\d+)(?:\.\d+)?", re.ASCII)
_TWO_PLACES = re.compile(r"-?(?:[1-9]\d{0,2}(?:,\d{3})+|\d+)\.\d{2}", re.ASCII)
_PERIOD_HEADER = re.compile(r"FY\d{4}|Q[1-4] \d{4}|H1 \d{4}|9M \d{4}", re.ASCII)
_FISCAL = re.compile(r"(FY\d{4})(?: / (\d{4}-\d{2}-\d{2}))?", re.ASCII)
_FY_HEADER = re.compile(r"FY\d{4}", re.ASCII)
_BREAKS = re.compile("\r(?!\n)|[\x0b\x0c\x1c-\x1e\x85\u2028\u2029]")
_EXACT = Context(prec=1000, traps=[Inexact])  # exact sums of figures of at most MAX_CELL digits
GAP_WORDS = ("Not supplied:", "Not calculable:")
MAX_CELL = 25  # A longer cell is not a plain number; this also bounds every sum.
PERIOD_FORMS = ("FY2024", "Q3 2025", "H1 2025", "9M 2025")
# Shown with a non-USD example beside it, so a model does not copy USD onto another currency
# (docs/rulings/2026-11-16-reporting-currency-from-sources.md).
UNIT_EXAMPLE = "`USD millions` or `GBP millions`"
MONEY = "the money unit"  # Stands for the issuer's own currency unit in CP-1's money tables.
REGISTER_UNIT = MONEY  # The Net debt table's Reporting unit.
PLAIN = (
    f"a plain number of at most {MAX_CELL} characters (a negative has a minus sign, a positive "
    "no plus sign) or `Not supplied: <reason>` / `Not calculable: <reason>`"
)


REGISTER_HEADING = "T4.9 Calculation register"
REGISTER_COLUMNS = (
    "Metric Name",
    "Formula",
    "Numerator Value",
    "Numerator Source",
    "Denominator Value",
    "Denominator Source",
    "Period",
    "Currency",
    "Unit",
    "Calculated Value",
    "Calculation Status",
    "Evidence Quality Tier",
    "Limitations",
)
RECON_HEADING = "Debt principal to carrying value"
RECON_COLUMNS = ("Contractual principal", "Reconciling items", "Carrying value")
RECON_HEADER = ["Period", *RECON_COLUMNS, "Reporting unit", "Basis and limitation"]
PERIOD_TABLE = "Period table"
NET_DEBT_HEADING = "Net debt data"
NET_DEBT_COLUMNS = ("Gross debt", "Cash", "Net debt")
LADDER_HEADING = "Chart data: debt maturities"
CHART_COLUMNS = {
    "Chart data: leverage": ("Total debt / EBITDA", "Net debt / EBITDA"),
    "Chart data: interest cover": ("EBITDA / cash interest",),
}


@dataclass(frozen=True)
class Metric:
    """A fixed register row: `numerator` is the Net debt data column the numerator must equal, or
    None when the numerator is EBITDA (cover); `ebitda` is the statement row EBITDA must equal."""

    name: str
    numerator: str | None
    ebitda: str

    @property
    def cover(self) -> bool:
        return self.numerator is None


METRICS = (
    Metric("Total debt / EBITDA", "Gross debt", REPORTED),
    Metric("Net debt / EBITDA", "Net debt", REPORTED),
    Metric("EBITDA / cash interest", None, REPORTED),
    Metric("Total debt / adjusted EBITDA", "Gross debt", ADJUSTED),
    Metric("Net debt / adjusted EBITDA", "Net debt", ADJUSTED),
    Metric("Adjusted EBITDA / cash interest", None, ADJUSTED),
)
_METRIC = {m.name: m for m in METRICS}
# Each reported metric's adjusted twin. A chart table may be headed with either set (an issuer that
# states only an adjusted EBITDA heads it with the adjusted names), never a mix of the two.
ADJUSTED_TWIN = {m.name: a.name for m, a in zip(METRICS[:3], METRICS[3:], strict=True)}
_READ_COLUMNS = {
    heading: (*columns, *(ADJUSTED_TWIN[c] for c in columns))
    for heading, columns in CHART_COLUMNS.items()
}
CORRECT = "correct whichever figure is wrong"
IDENTITY = (
    f"{CORRECT}; if the filing itself prints the difference, write `Not supplied: <reason>` on "
    "the total it cannot support and add a line under `## Gaps`"
)


def _number(cell: str) -> Decimal | None:
    return Decimal(cell.replace(",", "")) if _NUMBER.fullmatch(cell) else None


def _stated(cell: str | None) -> Decimal | None:
    """The plain number a cell holds, None for a gap, an absent cell or one too long to read."""
    return _number(cell) if cell is not None and len(cell) <= MAX_CELL else None


def _gap(cell: str) -> bool:
    return cell.startswith(GAP_WORDS) and bool(cell.partition(":")[2].strip())


def _readable(cell: str) -> bool:
    return _stated(cell) is not None or _gap(cell)


def _fmt(value: Decimal) -> str:
    return f"{value:,}"


def _sum(values: Sequence[Decimal]) -> Decimal:
    total = Decimal(0)
    for value in values:
        total = _EXACT.add(total, value)
    return total


# --- the table reader ----------------------------------------------------------------------


def _title(line: str) -> str:
    """The words a line gives as a heading, however a reader of the handoff reads it: an ATX
    heading of any level, a bold label line, or an indented `### ` line; else the line's text."""
    found = heading_of(line)
    if found is not None:
        return plain(found[1])
    if BOLD_LABEL.fullmatch(line.strip()):
        return plain(line.strip())
    return line.strip().removeprefix("### ")


def _sites(text: str, tracked: Sequence[str]) -> dict[str, list[tuple[int, str | None]]]:
    """Where each tracked `### heading` line stands in the whole handoff, fenced lines included:
    (line number, what is wrong with its place or None when it is inside `## Findings` and
    outside a code fence)."""
    found: dict[str, list[tuple[int, str | None]]] = {}
    section, fence = "", None
    for number, line in enumerate(text.splitlines(), 1):
        marker = line.lstrip()[:3]
        if marker in ("```", "~~~"):
            fence = None if fence == marker else (fence or marker)
        elif fence is None and line.startswith("## "):
            section = line.rstrip()
        title = _title(line)
        if title in tracked:
            where = None
            if line != f"### {title}":
                where = f"written `{line.strip()}`"
            elif fence is not None:
                where = "inside a code fence"
            elif section != "## Findings":
                where = f"under `{section}`" if section else "before any `##` section"
            found.setdefault(title, []).append((number, where))
    return found


def _placement(text: str, tracked: Sequence[str]) -> list[str]:
    """A table the check reads must be headed once in the handoff, exactly `### <name>`, inside
    `## Findings` and outside a code fence: the other readers of the handoff read every copy."""
    issues = []
    for heading, places in _sites(text, tracked).items():
        if len(places) == 1 and places[0][1] is None:
            continue
        seen = ", ".join(f"line {n} {where or 'in `## Findings`'}" for n, where in places)
        many = "appears more than once" if len(places) > 1 else "is misplaced"
        issues.append(
            f"`### {heading}` {many} ({seen}); write it once, exactly `### {heading}`, inside "
            "`## Findings` and outside a code fence, where every reader of the handoff reads it."
        )
    return issues


def _transport(text: str) -> list[str]:
    """Characters one reader of the handoff treats differently from another: a line break other
    than a newline, and an HTML comment."""
    issues = []
    found = _BREAKS.search(text)
    if found:
        n = text.count("\n", 0, found.start()) + 1
        issues.append(
            f"Line {n} of the handoff contains an invisible line-break character "
            f"(U+{ord(found[0]):04X}); the report and the library split lines differently at it, "
            "so a table row can be read whole by one and cut by another. Replace it with a space "
            "or a normal line break."
        )
    at = text.find("<!--")
    if at >= 0:
        issues.append(
            f"Line {text.count(chr(10), 0, at) + 1} opens an HTML comment (`<!--`); the report "
            "hides commented text while the library reads it, so one table could show two "
            "different figures. Write no HTML comment; put the note in prose or under `## Gaps`."
        )
    return issues


def _problem(lines: list[str], start: int) -> str | None:
    """What is wrong with the lines after the heading at `start`, None when they are blank lines,
    then a table (header row, separator row, rows), then a blank line or the end."""
    rest = [(i, line) for i, line in enumerate(lines[start + 1 :], start + 1) if line.strip()]
    if not rest or not rest[0][1].startswith("|"):
        first = rest[0][1][:40] if rest else ""
        return f"the first line after the heading is `{first}`, not the table's header row"
    at = rest[0][0]
    end = at
    while end < len(lines) and lines[end].startswith("|"):
        end += 1
    run = lines[at:end]
    if len(run) < 2 or not all(_SEPARATOR.fullmatch(c) for c in _cells(run[1])):
        return "the table's second row is not a separator row"
    if end < len(lines) and lines[end].strip():
        return f"the line after its last row is `{lines[end][:40]}`, not a blank line"
    return None


def _adjacent(text: str, tracked: Sequence[str]) -> list[str]:
    """Each checked heading is followed only by blank lines, then its table, then a blank line, so
    that every reader of the handoff reads the same rows under it."""
    lines = text.splitlines()
    issues = []
    for heading in tracked:
        if f"### {heading}" not in lines:
            continue
        problem = _problem(lines, lines.index(f"### {heading}"))
        if problem:
            issues.append(
                f"`### {heading}`: {problem}; a checked heading is followed only by blank lines, "
                "then its table (header row, separator row, then rows), then a blank line, so "
                "every reader of the handoff reads the same rows."
            )
    return issues


@dataclass(frozen=True)
class Periods:
    """The Period table: each period header's `End` and the labels dated twice differently."""

    present: bool
    ends: dict[str, date]
    spans: dict[str, tuple[date, date]]
    twice: tuple[str, ...]
    dated_ends: frozenset[date] = frozenset()  # every `End` of the table, whatever its label
    undated: tuple[str, ...] = ()  # labels whose Start and End are both `Not supplied:` gaps
    # each period dated twice under several labels: its label and the printed labels naming it
    alike: tuple[tuple[str, tuple[str, ...]], ...] = ()

    def fiscal(self, cell: str) -> str | None:
        """The statement column (`FY2024`) a Period cell names: by its label (`FY2024`,
        `FY2024 / 2024-09-30`) or, for the day alone, by the fiscal-year row ending that day;
        None for an interim (a day that ends no fiscal year) or any other cell."""
        found = _FISCAL.fullmatch(cell)
        if found:
            return found[1]
        day = _date(cell)
        years = [k for k, end in self.ends.items() if _FY_HEADER.fullmatch(k) and end == day]
        return min(years, default=None) if day else None

    def key(self, cell: str) -> str:
        """The one key every cross-table match uses: the day the period ends. `FY2024`,
        `FY2024 / 2024-09-30` and the day alone of that fiscal row's `End` share a key; an interim's
        `End` is its own; a fiscal label the table does not date once (a year-only match), or any
        other text, stands for itself."""
        text = cell.strip()
        found = _FISCAL.fullmatch(text)
        if found is None:
            return text
        end = self.ends.get(found[1])
        return end.isoformat() if end else found[1]


def _periods(lines: list[str]) -> Periods:
    seen: dict[str, set[tuple[date, date]]] = {}
    gapped: dict[str, None] = {}
    present = False
    for rows in _blocks(lines):
        if rows[0] != PERIOD_HEADER:
            continue
        present = True
        for row in rows[1:]:
            if (
                len(row) >= 3
                and (start := _date(row[1]))
                and (end := _date(row[2]))
                and start <= end
            ):
                seen.setdefault(row[0], set()).add((start, end))
            elif len(row) >= 3 and _gap(row[1]) and _gap(row[2]):
                gapped[row[0]] = None
    once = {k: next(iter(v)) for k, v in seen.items() if len(v) == 1}
    return Periods(
        present,
        {k: v[1] for k, v in once.items()},
        once,
        tuple(k for k, v in seen.items() if len(v) > 1),
        frozenset(end for spans in seen.values() for _, end in spans),
        tuple(k for k in gapped if k not in seen),
        _alike(lines, seen),
    )


def _alike(
    lines: list[str], seen: dict[str, set[tuple[date, date]]]
) -> tuple[tuple[str, tuple[str, ...]], ...]:
    """Each period the forecast's reading (`period_dates`, keyed by `period_of`) finds dated twice
    under two or more printed labels (`FY2024`, `FY2024 recast`), with those labels; one label
    dated twice is `twice`."""
    groups = []
    for label in period_dates(_blocks(lines))[1]:
        names = tuple(
            k for k in seen if (p := period_of(k)) is not None and period_label(p) == label
        )
        if len(names) > 1:
            groups.append((label, names))
    return tuple(groups)


def _records(
    lines: list[str], heading: str, header: list[str] | None = None
) -> list[dict[str, str]]:
    """The rows of a table as {column: cell}, rows of the wrong width left to that table's own
    check; empty when the table is absent or, given `header`, headed otherwise."""
    rows = _table(lines, heading)
    if not rows or "Period" not in rows[0] or (header is not None and rows[0] != header):
        return []
    return [dict(zip(rows[0], row, strict=True)) for row in rows[1:] if len(row) == len(rows[0])]


@dataclass(frozen=True)
class Reg:
    metric: Metric
    cells: dict[str, str]
    nd: dict[str, str] | None  # the `Net debt data` row whose Period this row's matches
    year: str | None  # the statement column (`FY2024`) of a fiscal-year row; None for an interim

    @property
    def period(self) -> str:
        return self.cells["Period"]

    @property
    def where(self) -> str:
        return f"`{REGISTER_HEADING}` {self.metric.name} {self.period}"


def _listed(net_debt: list[dict[str, str]]) -> str:
    return ", ".join(f"`{r['Period']}`" for r in net_debt)


def _net_row(
    net_debt: list[dict[str, str]], period: str, periods: Periods
) -> dict[str, str] | None:
    return next((r for r in net_debt if periods.key(period) == periods.key(r["Period"])), None)


def _register(
    lines: list[str], net_debt: list[dict[str, str]], periods: Periods
) -> tuple[list[Reg] | None, list[str]]:
    """The fixed-name rows of the register (None when the table is absent or misheaded: the count
    in `_completeness` says so), and the issues of rows that cannot be read."""
    rows = _table(lines, REGISTER_HEADING)
    if not rows or rows[0] != list(REGISTER_COLUMNS):
        return None, []
    regs, issues = [], []
    for row in rows[1:]:
        if row[0] not in _METRIC:
            continue
        if len(row) != len(REGISTER_COLUMNS):
            issues.append(
                f"`{REGISTER_HEADING}` {row[0]} row needs {len(REGISTER_COLUMNS)} cells: "
                + " | ".join(row)
            )
            continue
        cells = dict(zip(REGISTER_COLUMNS, row, strict=True))
        nd = _net_row(net_debt, cells["Period"], periods)
        year = periods.fiscal(cells["Period"]) or (nd and periods.fiscal(nd["Period"])) or None
        regs.append(Reg(_METRIC[row[0]], cells, nd, year))
    return regs, issues


def register_numerator(text: str, name: str) -> tuple[str, Decimal] | None:
    """The (Period, Numerator Value) of the register row `name` for the latest Period (the one
    ordering rule, `period_order`), or None where the register states no row of that name, no row
    whose Period can be placed, or a numerator that is not a plain number. The reading of the
    register itself (absent, misheaded or malformed) is reported by `cp1_issues`, not here."""
    lines = _findings(text)
    regs, _ = _register(lines, [], _periods(lines))
    ranked = [
        (order, r)
        for r in regs or []
        if r.metric.name == name and (order := period_order(r.period))
    ]
    if not ranked:
        return None
    latest = max(ranked, key=lambda pair: pair[0])[1]
    value = _stated(latest.cells["Numerator Value"])
    return None if value is None else (latest.period, value)


def _find(regs: list[Reg], name: str, period: str, periods: Periods) -> Reg | None:
    key = periods.key(period)
    return next((r for r in regs if r.metric.name == name and periods.key(r.period) == key), None)


# --- two-sided ties ------------------------------------------------------------------------


class Side(NamedTuple):
    """One side of a tie: what it is called, its cell (None when no such cell exists), where it
    is stated, and `per`, how many of its units make one of the money tables' unit."""

    name: str
    cell: str | None
    source: str = ""
    per: int = 1

    @property
    def said(self) -> str:
        """The figure as the message gives it: `Gross debt 24,880 stated for FY2024 in ...`."""
        return f"{self.name} {self.cell}" + (f" {self.source}" if self.source else "")

    @property
    def where(self) -> str:
        """The place alone, for a side that states nothing."""
        return f"{self.name} {self.source}".strip()


def _figure(side: Side) -> Decimal | None:
    value = _stated(side.cell)
    return value.scaleb(-3) if value is not None and side.per == 1000 else value


def _tie(where: str, left: Side, right: Side) -> str | None:
    """The issue when two stated figures differ, when one is stated and the other is a gap or
    absent, or when a cell is neither a plain number nor a gap; None when both agree or neither
    is stated. Figures in the same unit agree exactly; one
    in thousands agrees within half a unit of the millions figure's last printed place."""
    for side in (left, right):
        if side.cell is not None and not _readable(side.cell):
            return f"{where}: {side.name} `{side.cell}` must be {PLAIN}."
    a, b = _figure(left), _figure(right)
    if a is None and b is None:
        return None
    if a is None or b is None:
        stated, other = (left, right) if a is not None else (right, left)
        shown = "not stated" if other.cell is None else f"`{other.cell}`"
        return (
            f"{where}: {stated.said} is a figure, but {other.where} is {shown}, so "
            "the two cannot be compared (no difference can be worked); state the figure on both "
            "sides or write `Not supplied: <reason>` on both."
        )
    unscaled = [f for s, f in ((left, a), (right, b)) if s.per == 1]
    allowed = half_unit(unscaled) if len(unscaled) < 2 else Decimal(0)
    if abs(a - b) <= allowed:
        return None
    return f"{where}: {left.said} is not {right.said} (difference {_fmt(abs(a - b))}); {CORRECT}."


def _line_tie(found: Statement, label: str, year: str, side: Side, where: str) -> list[str]:
    """A figure of a money table against the statement line for the same fiscal year (`year`, the
    statement column's header). A fiscal year with no column in the statement is refused when the
    figure is stated."""
    at = found.column(year)
    if at is None:
        if _stated(side.cell) is None:
            return []
        text = (
            f"{where}: {side.said} is a figure, but `{found.spec.heading}` has no column for the "
            f"fiscal year of {year} (no difference can be worked); add the column, headed "
            f"`{year}`."
        )
        return [text]
    if label not in found.rows:
        if _stated(side.cell) is None:
            return []
        text = (
            f"{where}: {side.said} is a figure, but `### {found.spec.heading}` has no `{label}` "
            f"row, so it ties to no statement line (no difference can be worked); add the row "
            f"`{label}` to it, stating {year}'s figure, or write `Not supplied: <reason>` here."
        )
        return [text]
    per, cell = found.per(label), found.cell(label, at)
    if per is None or (label == INTEREST and (_stated(cell) or 0) < 0):
        return []  # refused where the Unit cell or the sign is read
    source = f"in `{found.spec.heading}` for {found.periods[at]}"
    issue = _tie(where, side, Side(f"the {label}", cell, source, per))
    return [issue] if issue else []


# --- 2a: the tables and fixed rows exist ---------------------------------------------------

REQUIRED = len(STATEMENTS) + 3  # the statements, the register, the reconciliation, the periods
TRACKED = (
    *(spec.heading for spec in STATEMENTS),
    REGISTER_HEADING,
    RECON_HEADING,
    NET_DEBT_HEADING,
    LADDER_HEADING,
    *CHART_COLUMNS,
)


def _names(names: Sequence[str]) -> str:
    return ", ".join(f"`{n}`" for n in names)


def _completeness(
    lines: list[str], statements: list[Statement | None], periods: Periods
) -> list[str]:
    missing = [
        f"`{spec.heading}`"
        for spec, found in zip(STATEMENTS, statements, strict=True)
        if found is None
    ]
    register = _table(lines, REGISTER_HEADING)
    if not register or register[0] != list(REGISTER_COLUMNS):
        missing.append(f"`{REGISTER_HEADING}`")
    recon = _table(lines, RECON_HEADING)
    if not recon or recon[0] != RECON_HEADER:
        missing.append(f"`{RECON_HEADING}`")
    if not periods.present:
        missing.append(
            f"`{PERIOD_TABLE}` (no heading; header exactly `| {' | '.join(PERIOD_HEADER)} |`)"
        )
    notes = []
    for found in statements:
        if found is None:
            continue
        lacking = [r for r in found.spec.fixed if r not in found.rows]
        if lacking:
            notes.append(f"`{found.spec.heading}` has no row for {_names(lacking)}")
        if found.stated_twice:
            notes.append(
                f"`{found.spec.heading}` states {_names(found.stated_twice)} more than once; "
                "each fixed row is written once"
            )
    if not missing and not notes:
        return []
    parts = [f"{REQUIRED - len(missing)} of {REQUIRED} required tables are present"]
    if missing:
        parts.append(f"missing or headed otherwise than the method states: {', '.join(missing)}")
    parts += notes
    return ["; ".join(parts) + ". Add what is missing; nothing is filled in for you."]


INTERIM_FORMS = ("Q1", "Q2", "Q3", "H1", "9M")  # Q4 is the year end; the rule does not test it.
_INTERIM = re.compile(rf"({'|'.join(INTERIM_FORMS)}) (\d{{4}})", re.ASCII)
_RANK = {"Q1": 1, "Q2": 2, "H1": 2, "Q3": 3, "9M": 3, "Q4": 4, "FY": 4}


def _span(period: str) -> tuple[int, int] | None:
    """(year, quarter position) of a period header: `Q3 2025` and `9M 2025` share one."""
    if not _PERIOD_HEADER.fullmatch(period):
        return None
    if period.startswith("FY"):
        return int(period[2:]), _RANK["FY"]
    rank = _RANK.get(period[:2])
    return None if rank is None else (int(period[-4:]), rank)


def _year_earlier(text: str, statements: list[Statement | None]) -> list[str]:
    """For the income and cash flow statements, each interim column ending the latest period
    needs the same period one year earlier as a column or named in `## Gaps`."""
    gaps = "\n".join(_findings(text, "## Gaps"))
    issues = []
    for found in statements[:2]:
        spans = {p: _span(p) for p in (found.periods if found else ())}
        if not found or not spans or not all(spans.values()):
            continue  # an unreadable header is refused by `_header_issues`, once
        latest = max(s for s in spans.values() if s)
        missing = []
        for period, span in spans.items():
            interim = _INTERIM.fullmatch(period)
            if span != latest or not interim:
                continue
            earlier = f"{interim[1]} {int(interim[2]) - 1}"
            if earlier not in found.periods and not re.search(
                rf"(?<!\w){re.escape(earlier)}(?!\w)", gaps, re.ASCII
            ):
                missing.append(earlier)
        if missing:
            issues.append(
                f"`{found.spec.heading}` has no year-earlier figures for its latest period: "
                f"{_names(missing)}. Add the column (write `Not supplied: <reason>` in each cell "
                "the source does not print), or name the period in `## Gaps`."
            )
    return issues


def _period_cells(
    lines: list[str], regs: list[Reg], net_debt: list[dict[str, str]]
) -> dict[str, list[str]]:
    """The distinct Period cells of each table that states them, by heading."""
    recon = _records(lines, RECON_HEADING, RECON_HEADER)
    cells = {
        NET_DEBT_HEADING: [r["Period"] for r in net_debt],
        REGISTER_HEADING: [r.period for r in regs],
        RECON_HEADING: [r["Period"] for r in recon],
        **{h: [r["Period"] for r in _records(lines, h)] for h in CHART_COLUMNS},
    }
    return {heading: list(dict.fromkeys(found)) for heading, found in cells.items()}


def _period_issues(
    periods: Periods,
    statements: list[Statement | None],
    cells: dict[str, list[str]],
    stated: str | None = None,
) -> list[str]:
    """What the Period table has to say for the fiscal years to be found by date: no period dated
    twice, a row for each statement column, and each `FY2024 / 2024-09-30` Period cell naming a
    row of it and that row's `End`. Without the table the count says so."""
    if not periods.present:
        return []
    issues = [
        f"`{PERIOD_TABLE}` dates `{label}` twice, with different dates; write one row for it."
        for label in periods.twice
    ]
    issues += [
        f"`{PERIOD_TABLE}` rows {', '.join(f'`{n}`' for n in names)} date one period, {label}, "
        "with different dates; write one row for it."
        for label, names in periods.alike
    ]
    headers = dict.fromkeys(
        p for found in statements if found for p in found.periods if _PERIOD_HEADER.fullmatch(p)
    )
    issues += [
        f"`{PERIOD_TABLE}` has no row with `YYYY-MM-DD` dates for the statement column `{p}`; "
        f"add `| {p} | <first day> | <last day> |`."
        for p in headers
        if p not in periods.spans and p not in periods.twice and p not in periods.undated
    ]
    issues += [
        f"`{PERIOD_TABLE}` row `{label}` gives `Not supplied:` dates while `{stated}` states "
        f"figures; dates may be left unsupplied only when no checked table states a figure, so "
        f"write its first and last day as YYYY-MM-DD."
        for label in periods.undated
        if stated is not None
    ]
    for heading, found in cells.items():
        for cell in found:
            issue = _unmatched_period(periods, heading, cell)
            if issue:
                issues.append(issue)
    return issues


def _first_stated(
    lines: list[str],
    statements: list[Statement | None],
    regs: list[Reg],
    net_debt: list[dict[str, str]],
) -> str | None:
    """The heading of the first checked table that states a figure, None when none does."""
    figures: list[tuple[str, Sequence[str | None]]] = [
        (found.spec.heading, [c for r in found.rows.values() for c in r[1:-3]])
        for found in statements
        if found
    ]
    figures.append(
        (
            REGISTER_HEADING,
            [r.cells[c] for r in regs for c in ("Numerator Value", "Denominator Value")]
            + [r.cells["Calculated Value"] for r in regs],
        )
    )
    figures.append((NET_DEBT_HEADING, [r.get(c) for r in net_debt for c in NET_DEBT_COLUMNS]))
    figures += [
        (heading, [r.get(c) for r in _records(lines, heading) for c in names])
        for heading, names in _READ_COLUMNS.items()
    ]
    recon = _records(lines, RECON_HEADING, RECON_HEADER)
    figures.append((RECON_HEADING, [r[c] for r in recon for c in RECON_COLUMNS]))
    ladder = _records(lines, LADDER_HEADING)
    figures.append((LADDER_HEADING, [r.get("Debt maturing") for r in ladder]))
    return next((h for h, cells in figures if any(_stated(c) is not None for c in cells)), None)


def _undated_day(periods: Periods, heading: str, cell: str) -> str | None:
    """A date-only Period cell must be the `End` of a row of the Period table."""
    day = _date(cell)
    if day is None or day in periods.dated_ends:
        return None
    ends = ", ".join(sorted(end.isoformat() for end in periods.dated_ends)) or "no day"
    return (
        f"`{heading}` Period `{cell}`: no row of the `{PERIOD_TABLE}` ends on {cell} (its rows "
        f"end on {ends}), so the row cannot be matched to a statement column; correct the "
        f"date or the Period table, or add that period's row (`| <period> | <first day> | "
        f"{cell} |`)."
    )


def _unmatched_period(periods: Periods, heading: str, cell: str) -> str | None:
    named = _FISCAL.fullmatch(cell)
    if named is None:
        return _undated_day(periods, heading, cell)
    if not named[2] or named[1] in periods.twice or named[1] in periods.undated:
        return None
    label, day = named[1], named[2]
    if label not in periods.spans:
        return (
            f"`{heading}` Period `{cell}`: `{label}` is not a row of the `{PERIOD_TABLE}`; "
            "add its row or write the Period cell with the fiscal year's own header."
        )
    end = periods.ends[label].isoformat()
    if end == day:
        return None
    return (
        f"`{heading}` Period `{cell}`: the `{PERIOD_TABLE}` ends `{label}` on {end}, not {day}; "
        f"write `{label} / {end}`, the date alone, or correct the Period table."
    )


# --- 2b: operands readable -----------------------------------------------------------------


def _header_issues(found: Statement) -> list[str]:
    heading, forms = found.spec.heading, ", ".join(f"`{f}`" for f in PERIOD_FORMS)
    issues = [
        f"`{heading}` column header `{p}` is not a period: write exactly one of {forms}."
        for p in found.periods
        if not _PERIOD_HEADER.fullmatch(p)
    ]
    counts = Counter(found.periods)
    issues += [f"`{heading}` has two columns headed `{p}`." for p in counts if counts[p] > 1]
    return issues


def _line_issues(found: Statement, label: str) -> list[str]:
    heading, unit = found.spec.heading, found.unit(label)
    issues = []
    if unit is not None and _UNIT.fullmatch(unit) is None:
        issues.append(
            f"`{heading}` {label}: Unit `{unit}` must be a three-letter currency code and "
            f"`millions` or `thousands`, for example {UNIT_EXAMPLE}."
        )
    for at, period in enumerate(found.periods):
        cell = found.cell(label, at)
        if cell is None:
            continue
        if not _readable(cell):
            issues.append(f"`{heading}` {label} {period}: `{cell}` must be {PLAIN}.")
        elif label == INTEREST and (_stated(cell) or 0) < 0:
            issues.append(
                f"`{heading}` {label} {period}: {cell} is negative; write cash interest as the "
                "positive amount paid (the three activity totals and `FX Effect on Cash` are the "
                "signed rows, an outflow negative)."
            )
    return issues


def _statement_cells(found: Statement) -> list[str]:
    issues = [
        f"`{found.spec.heading}` row `{label}` needs {len(found.periods) + 4} cells"
        for label in found.wrong_width
    ]
    issues += _header_issues(found)
    for label in (*found.spec.fixed, *found.spec.optional):
        issues += _line_issues(found, label)
    return issues


def _orderable(period: str) -> bool:
    """Whether a register row's Period is one the ordering rule can place (a fiscal year, a date,
    an interim, LTM, pro forma or forecast label) or a statement period header."""
    return period_order(period) is not None or period_of(period) is not None


def _currency_issues(found: list[tuple[str, str, str]]) -> list[str]:
    """Rows (fixed or optional) naming more than one currency are refused, naming the first two
    that differ."""
    other = next((row for row in found if row[2] != found[0][2]), None) if found else None
    if other is None:
        return []
    table, label, code = found[0]
    text = (
        f"The statement tables state more than one currency: `{table}` {label} is {code} but "
        f"`{other[0]}` {other[1]} is {other[2]}; write every statement in the issuer's own "
        "currency."
    )
    return [text]


def _row_issues(reg: Reg, listed: list[dict[str, str]], code: str | None = None) -> list[str]:
    """One register row's cells: readable, its Period one of the Net debt rows', its Unit that
    row's Reporting unit and the money unit, its Currency the statements' code, its Calculated
    Value to two places."""
    issues = [
        f"{reg.where}: {column} `{reg.cells[column]}` must be {PLAIN}."
        for column in ("Numerator Value", "Denominator Value", "Calculated Value")
        if not _readable(reg.cells[column])
    ]
    if not _orderable(reg.period):
        forms = ", ".join(f"`{f}`" for f in PERIOD_FORMS)
        issues.append(
            f"{reg.where}: Period `{reg.period}` is not a Period of `{NET_DEBT_HEADING}` or a "
            f"period column header such as {forms}."
        )
    elif listed and reg.nd is None:
        issues.append(
            f"{reg.where}: Period `{reg.period}` matches no Period cell of `{NET_DEBT_HEADING}` "
            f"({_listed(listed)}); write the Period cell of the Net "
            "debt row it belongs to, for example `FY2024 / 2024-09-30`."
        )
    issues += [
        f"{reg.where}: {column} is empty."
        for column in ("Currency", "Unit")
        if not reg.cells[column]
    ]
    unit, currency = reg.cells["Unit"], reg.cells["Currency"]
    if code and currency and currency != code:
        issues.append(
            f"{reg.where}: Currency `{currency}` is not `{code}`, the statements' currency."
        )
    if code and unit and unit != _money_of(code):
        issues.append(
            f"{reg.where}: Unit `{unit}` is not `{_money_of(code)}`, the money unit (the "
            "statements' currency code and `m`, `US$m` for USD)."
        )
    nd = reg.nd
    shown = nd.get("Reporting unit", unit) if nd else unit
    if nd and unit and shown != unit and (code is None or shown == _money_of(code)):
        issues.append(
            f"{reg.where}: Unit `{unit}` is not the Reporting unit `{shown}` "
            f"of the `{NET_DEBT_HEADING}` row for {nd['Period']}; the register's Unit must "
            "equal it."
        )
    return issues


def _net_debt_units(net_debt: list[dict[str, str]], code: str | None) -> list[str]:
    """Each `Net debt data` row's Reporting unit is the money unit whenever the statements state
    one currency, a row of gaps included: the register's Unit follows it."""
    if code is None:
        return []
    return [
        f"`{NET_DEBT_HEADING}` {record['Period']}: Reporting unit `{record['Reporting unit']}` is "
        f"not `{_money_of(code)}`, the money unit; write `{_money_of(code)}` in this row, gap "
        "rows included."
        for record in net_debt
        if record.get("Reporting unit", _money_of(code)) != _money_of(code)
    ]


def _register_cells(
    regs: list[Reg], net_debt: list[dict[str, str]], code: str | None = None
) -> list[str]:
    issues = []
    seen: set[tuple[str, str]] = set()
    for reg in regs:
        issues += _row_issues(reg, net_debt, code)
        issues += _precision(reg)
        key = (reg.metric.name, reg.period)
        if key in seen:
            issues.append(f"{reg.where}: stated twice; one row names each metric and period once.")
        seen.add(key)
    return issues


def _precision(reg: Reg) -> list[str]:
    """The Calculated Value of a fixed row is printed to exactly two decimal places."""
    cell = reg.cells["Calculated Value"]
    if _stated(cell) is None or _TWO_PLACES.fullmatch(cell):
        return []
    n, d = (_stated(reg.cells[c]) for c in ("Numerator Value", "Denominator Value"))
    worked = (
        f" ({n:,} divided by {d:,} is {_quotient(n, d, 2)})"
        if n is not None and d is not None and d > 0
        else ""
    )
    text = (
        f"{reg.where}: Calculated Value {cell} must be printed to exactly two decimal "
        f"places, for example 6.53{worked}."
    )
    return [text]


# --- 2c: ratio recomputed ------------------------------------------------------------------


def _fixed(value: Fraction, places: int) -> str:
    """`value` to `places` decimal places, half up, written digit by digit (no context precision
    applies to an integer)."""
    scaled = value * 10**places
    half_up = (abs(scaled.numerator) * 2 + scaled.denominator) // (2 * scaled.denominator)
    digits = str(half_up).rjust(places + 1, "0")
    return f"{'-' if value < 0 else ''}{digits[:-places]}.{digits[-places:]}"


def _quotient(numerator: Decimal, denominator: Decimal, places: int) -> str:
    """The exact quotient to `places` + 2 decimal places."""
    return _fixed(Fraction(numerator) / Fraction(denominator), places + 2)


def recomputation(numerator: str, denominator: str, calculated: str) -> str | None:
    """Why `calculated` is not numerator / denominator, or None when it is (to half a unit of its
    own last printed place) or when a figure is not a stated number. A stated denominator that is
    not above zero leaves no ratio to state."""
    n, d, c = _number(numerator), _number(denominator), _number(calculated)
    if d is None or c is None:
        return None
    if d <= 0:
        return (
            f"the denominator {denominator} is not above zero, so the Calculated Value "
            f"{calculated} cannot be a number; write `Not calculable: <reason>`"
        )
    if n is None:
        return None
    places = len(calculated.partition(".")[2])
    exact = Fraction(n) / Fraction(d)
    if abs(Fraction(c) - exact) <= Fraction(1, 2 * 10**places):
        return None
    return (
        f"the Calculated Value {calculated} is not {numerator} divided by {denominator} "
        f"({_quotient(n, d, places)}; difference {_fixed(abs(Fraction(c) - exact), places + 2)}); "
        "it must be within half a unit of its last printed place"
    )


def _unstated_operands(numerator: str, denominator: str, calculated: str) -> str | None:
    """A stated Calculated Value needs both operands stated."""
    if _stated(calculated) is None:
        return None
    lacking = [
        f"{name} `{cell}`"
        for name, cell in (("numerator", numerator), ("denominator", denominator))
        if _stated(cell) is None
    ]
    if not lacking:
        return None
    return (
        f"the Calculated Value {calculated} is stated, but the {' and the '.join(lacking)} state "
        "no figure, so it cannot be worked out (no difference can be worked); state the operands "
        "or write `Not calculable: <reason>`"
    )


def _ratios(regs: list[Reg]) -> list[str]:
    issues = []
    for reg in regs:
        n, d, c = (
            reg.cells[k] for k in ("Numerator Value", "Denominator Value", "Calculated Value")
        )
        if all(_readable(cell) for cell in (n, d, c)):  # an unreadable cell is refused as such
            why = recomputation(n, d, c) or _unstated_operands(n, d, c)
            if why:
                issues.append(f"{reg.where}: {why}; {CORRECT}.")
    return issues


def _long_cells(lines: list[str], net_debt: list[dict[str, str]]) -> list[str]:
    """A figure cell of the chart or Net debt tables longer than MAX_CELL is not a plain number."""
    tables = [(h, c, _records(lines, h)) for h, c in _READ_COLUMNS.items()]
    tables.append((NET_DEBT_HEADING, NET_DEBT_COLUMNS, net_debt))
    return [
        f"`{heading}` {record['Period']} {column}: `{record[column][:30]}...` is not {PLAIN}."
        for heading, columns, records in tables
        for record in records
        for column in columns
        if len(record.get(column, "")) > MAX_CELL and not _gap(record[column])
    ]


# --- 2d: chart ties ------------------------------------------------------------------------


def _chart_ties(lines: list[str], regs: list[Reg], periods: Periods) -> list[str]:
    issues = []
    for heading, columns in _READ_COLUMNS.items():
        for record in _records(lines, heading):
            for column in columns:
                if column not in record:
                    continue  # the chart table's own check says so (or it is the other name set)
                reg = _find(regs, column, record["Period"], periods)
                if reg is None and _stated(record[column]) is not None:
                    issues.append(
                        f"`{heading}` {record['Period']}: {column} {record[column]} is a figure, "
                        f"but `{REGISTER_HEADING}` has no {column} row for that period; add the "
                        "register row for it or correct the chart's Period cell."
                    )
                    continue
                value = reg.cells["Calculated Value"] if reg else None
                issue = _tie(
                    f"`{heading}` {record['Period']}",
                    Side(column, record[column]),
                    Side("the Calculated Value", value, f"in `{REGISTER_HEADING}`"),
                )
                if issue:
                    issues.append(issue)
    return issues


def _numerator_ties(regs: list[Reg]) -> list[str]:
    issues = []
    for reg in regs:
        column = reg.metric.numerator
        if column is None or reg.nd is None or column not in reg.nd:
            continue
        source = f"stated for {reg.nd['Period']} in `{NET_DEBT_HEADING}`"
        issue = _tie(
            reg.where,
            Side("the numerator", reg.cells["Numerator Value"]),
            Side(f"the {column}", reg.nd[column], source),
        )
        if issue:
            issues.append(issue)
    return issues


# --- 2d': which EBITDA the chart columns are on ----------------------------------------------


def _identity(header: list[str], heading: str) -> str | None:
    """`reported` or `adjusted` for the names a chart table's header holds, `mixed` for both,
    None for neither."""
    reported = any(c in header for c in CHART_COLUMNS[heading])
    adjusted = any(ADJUSTED_TWIN[c] in header for c in CHART_COLUMNS[heading])
    return (
        "mixed"
        if reported and adjusted
        else "adjusted"
        if adjusted
        else "reported"
        if reported
        else None
    )


def _reported_stated(regs: list[Reg], income: Statement | None) -> list[str]:
    """The periods for which reported EBITDA is stated, charted or not: in a column of the income
    statement's `EBITDA (Reported)` row, or as the EBITDA operand of a reported-metric register
    row."""
    stated: dict[str, None] = {}
    if income:
        for at, period in enumerate(income.periods):
            if _stated(income.cell(REPORTED, at)) is not None:
                stated[period] = None
    for reg in regs:
        operand = reg.cells["Numerator Value" if reg.metric.cover else "Denominator Value"]
        if reg.metric.ebitda == REPORTED and _stated(operand) is not None:
            stated[reg.year or reg.period] = None
    return list(stated)


def _chart_identity(lines: list[str], regs: list[Reg], income: Statement | None) -> list[str]:
    """The leverage and interest-cover tables are headed with the reported names or the adjusted
    ones, never a mix of the two and never different in the two tables; the adjusted names only
    while reported EBITDA is stated for no period at all."""
    kinds: dict[str, str] = {}
    issues = []
    for heading in CHART_COLUMNS:
        rows = _table(lines, heading)
        header = rows[0] if rows else []
        kind = _identity(header, heading)
        if kind == "mixed":
            held = _names([c for c in header if c in _READ_COLUMNS[heading]])
            issues.append(
                f"`### {heading}` is headed with a reported name and an adjusted one ({held}); "
                "head every column of the table with the reported names or every column with "
                "the adjusted names, never both."
            )
        elif kind:
            kinds[heading] = kind
    if len(set(kinds.values())) > 1:
        first, second = list(kinds)[:2]
        issues.append(
            f"`### {first}` is headed with the {kinds[first]} names but `### {second}` with "
            f"the {kinds[second]} ones, so the two tables are different EBITDA measures; head "
            "both with the reported names or both with the adjusted names."
        )
    adjusted = [h for h, kind in kinds.items() if kind == "adjusted"]
    stated = _reported_stated(regs, income) if adjusted else []
    if stated:
        issues.append(
            f"{' and '.join(f'`### {h}`' for h in adjusted)} headed with the adjusted names, but "
            f"reported EBITDA is stated for {', '.join(stated)}, so the chart columns are the "
            "reported ones; the adjusted ratios stay in the register."
        )
    return issues


# --- 2e: statement ties (fiscal-year rows) -------------------------------------------------


def _operand_ties(reg: Reg, income: Statement | None, flow: Statement | None) -> list[str]:
    """A fiscal-year register row's EBITDA and cash interest operands against their statement
    lines (found by the fiscal year of its Net debt row); an interim row has no statement tie."""
    if reg.year is None:
        return []
    column = "Numerator Value" if reg.metric.cover else "Denominator Value"
    pairs = [(income, reg.metric.ebitda, column)]
    if reg.metric.cover:
        pairs.append((flow, INTEREST, "Denominator Value"))
    issues = []
    for found, label, operand in pairs:
        if found is not None:
            side = Side(operand, reg.cells[operand])
            issues += _line_tie(found, label, reg.year, side, reg.where)
    return issues


def _net_debt_ties(
    balance: Statement | None, net_debt: list[dict[str, str]], periods: Periods
) -> list[str]:
    """A fiscal-year Net debt row's gross debt and cash against the balance sheet's Total Debt and
    Cash & Equivalents for that year."""
    if balance is None:
        return []
    issues = []
    for record in net_debt:
        year = periods.fiscal(record["Period"])
        if year is None:
            continue
        for column, label in (("Gross debt", "Total Debt"), ("Cash", "Cash & Equivalents")):
            if column in record:
                where = f"`{NET_DEBT_HEADING}` {record['Period']}"
                issues += _line_tie(balance, label, year, Side(column, record[column]), where)
    return issues


# --- 2f: statement reconciliations ---------------------------------------------------------


def _adds_up(
    found: Statement, at: int, parts: list[str], total: str, optional: tuple[str, ...] = ()
) -> str | None:
    """Parts (and the optional rows when stated) must add to the total, to half a unit of the
    finest printed place among them."""
    present = [o for o in optional if found.cell(o, at) is not None]
    labels = [*parts, *present]
    figures = [_stated(found.cell(label, at)) for label in labels]
    held = _stated(found.cell(total, at))
    if held is None or any(f is None for f in figures):
        return None
    values = [f for f in figures if f is not None]
    shown = ", ".join(f"{label} {found.cell(label, at)}" for label in labels)
    pers = [found.per(label) for label in labels] + [found.per(total)]
    if None not in pers and len(set(pers)) > 1:
        # Rows state different Units: the tie runs in millions, to half a unit of the finest
        # place among the rows written in millions.
        converted = _in_millions([*values, held], pers)
        held_m, added_m = converted[-1], _sum(converted[:-1])
        allowed = half_unit([v for v, per in zip([*values, held], pers, strict=True) if per == 1])
        if abs(held_m - added_m) <= allowed:
            return None
        return (
            f"`{found.spec.heading}` {found.periods[at]}: {shown} add to {_fmt(added_m)} in "
            f"millions, not the {total} {found.cell(total, at)} (difference "
            f"{_fmt(abs(held_m - added_m))} in millions); {IDENTITY}."
        )
    added = _sum(values)
    if not beyond_rounding(held, added, values):
        return None
    return (
        f"`{found.spec.heading}` {found.periods[at]}: {shown} add to {_fmt(added)}, not the "
        f"{total} {found.cell(total, at)} (difference {_fmt(abs(held - added))}); {IDENTITY}."
    )


def _in_millions(figures: list[Decimal], pers: list[int | None]) -> list[Decimal]:
    """Each figure in millions: a row in thousands is divided by 1,000."""
    return [v.scaleb(-3) if per == 1000 else v for v, per in zip(figures, pers, strict=True)]


def _statement_sums(
    found: Statement | None, rules: list[tuple[list[str], str, tuple[str, ...]]]
) -> list[str]:
    if found is None:
        return []
    issues = (
        _adds_up(found, at, parts, total, optional)
        for at in range(len(found.periods))
        for parts, total, optional in rules
    )
    return [i for i in issues if i]


FLOWS = [
    "Net Cash from Operating Activities",
    "Net Cash from Investing Activities",
    "Net Cash from Financing Activities",
]
BALANCE_RULES: list[tuple[list[str], str, tuple[str, ...]]] = [
    (["Total Liabilities", "Total Equity"], "Total Assets", ("Temporary Equity",))
]
CASH_RULES: list[tuple[list[str], str, tuple[str, ...]]] = [
    (FLOWS, "Net Cash Change", ("FX Effect on Cash",)),
    (["Opening Cash", "Net Cash Change"], "Closing Cash", ()),
]
_REVENUE_ROWS = ("total revenue", "total revenues", "net sales", "revenue")
_COST_ROWS = ("cost of sales", "cost of goods sold", "cost of revenue", "cogs")
_GROSS_PROFIT_ROWS = ("gross profit",)


def _income_row(income: Statement, aliases: Sequence[str]) -> str | None:
    by_name: dict[str, str] = {}
    for label in income.rows:
        by_name.setdefault(" ".join(plain(label).casefold().split()), label)
    return next((by_name[name] for name in aliases if name in by_name), None)


# Any other `cost of ...` row or other `total revenue...` row leaves the identity ambiguous, so the
# check is skipped; metric rows (growth, %, margin, ratio, per ...) and finance or non-operating
# terms ("Cost of debt", "Cost of living adjustment", "Total revenue growth (%)") are not cost or
# revenue lines and leave it checkable.
_OTHER_COST_LINE = re.compile(r"(?:total )?costs? of\b")
_OTHER_REVENUE_TOTAL = re.compile(r"total (?:net )?revenues?\b")
_NOT_A_COST_OR_REVENUE_LINE = re.compile(
    r"%|\b(?:growth|margin|ratio|per|debt|capital|borrowings?|funds|living|equity|financing)\b"
)


def _gross_profit_ambiguous(income: Statement, rev_label: str, cost_label: str) -> bool:
    """True when the statement carries another cost line or another revenue total than the two
    rows picked, so Revenue minus the one picked cost row is not the identity it states."""
    names = {label: " ".join(plain(label).casefold().split()) for label in income.rows}
    for label, name in names.items():
        if label == cost_label:
            continue
        if name in _COST_ROWS:
            return True
        if _NOT_A_COST_OR_REVENUE_LINE.search(name):
            continue
        if _OTHER_COST_LINE.match(name):
            return True
        if _OTHER_REVENUE_TOTAL.match(name) and label != rev_label:
            return True
    return False


def _gross_profit_mismatch(
    income: Statement, at: int, rev_label: str, cost_label: str, gp_label: str
) -> str | None:
    """Gross profit must equal Revenue minus Cost of sales (or plus when Cost of sales is
    reported negative), within `beyond_rounding`."""
    rev = _stated(income.cell(rev_label, at))
    cost = _stated(income.cell(cost_label, at))
    gp = _stated(income.cell(gp_label, at))
    if rev is None or cost is None or gp is None:
        return None
    pers = [income.per(rev_label), income.per(cost_label), income.per(gp_label)]
    if None in pers and len(set(pers)) > 1:
        return None
    if None not in pers and len(set(pers)) > 1:
        rev_v, cost_v, gp_v = _in_millions([rev, cost, gp], pers)
        expected = _EXACT.add(rev_v, -cost_v if cost_v >= 0 else cost_v)
        allowed = half_unit(
            [v for v, per in zip((rev_v, cost_v, gp_v), pers, strict=True) if per == 1]
        )
        if abs(gp_v - expected) <= allowed:
            return None
        diff, suffix = abs(gp_v - expected), " in millions"
    else:
        expected = _EXACT.add(rev, -cost if cost >= 0 else cost)
        if not beyond_rounding(gp, expected, [rev, cost]):
            return None
        diff, suffix = abs(gp - expected), ""
    op = "minus" if cost >= 0 else "plus"
    return (
        f"`{income.spec.heading}` {income.periods[at]}: {rev_label} {income.cell(rev_label, at)} "
        f"{op} {cost_label} {income.cell(cost_label, at)} is {_fmt(expected)}{suffix}, not the "
        f"{gp_label} {income.cell(gp_label, at)} (difference {_fmt(diff)}{suffix}); {IDENTITY}."
    )


def _gross_profit_issues(income: Statement | None) -> list[str]:
    if income is None:
        return []
    rev_label = _income_row(income, _REVENUE_ROWS)
    cost_label = _income_row(income, _COST_ROWS)
    gp_label = _income_row(income, _GROSS_PROFIT_ROWS)
    if rev_label is None or cost_label is None or gp_label is None:
        return []
    if _gross_profit_ambiguous(income, rev_label, cost_label):
        return []
    issues = (
        _gross_profit_mismatch(income, at, rev_label, cost_label, gp_label)
        for at in range(len(income.periods))
    )
    return [i for i in issues if i]


# --- 2g: the ladder ------------------------------------------------------------------------


def ladder_issues(
    ladder: list[str], principal: str, items: str, carrying: str, period: str = ""
) -> list[str]:
    """When the Contractual principal is stated, every ladder row is stated and they add to it
    exactly; when all three reconciliation figures are stated, principal plus reconciling items is
    the carrying value exactly. Figures are plain numbers (the table check caps their length)."""
    issues, at = [], f" for {period}" if period else ""
    rows, stated = [_number(c) for c in ladder], _number(principal)
    if stated is not None:
        lacking = [
            (n, c) for n, (c, v) in enumerate(zip(ladder, rows, strict=True), 1) if v is None
        ]
        if lacking:
            issues.append(
                f"`{LADDER_HEADING}`{at}: the Contractual principal {principal} is stated, but "
                + " and ".join(f"Debt maturing row {n} is `{c}`" for n, c in lacking)
                + f", so the rows cannot add to it (no difference can be worked); {CORRECT}."
            )
        elif rows:
            total = _sum([v for v in rows if v is not None])
            if total != stated:
                issues.append(
                    f"`{LADDER_HEADING}`{at}: the rows add to {_fmt(total)}, not the Contractual "
                    f"principal {principal} (difference {_fmt(abs(stated - total))}); {CORRECT}."
                )
    figures = [_number(c) for c in (principal, items, carrying)]
    if all(f is not None for f in figures):
        p, i, c = (f for f in figures if f is not None)
        if _sum([p, i]) != c:
            issues.append(
                f"`{RECON_HEADING}`{at}: Contractual principal {principal} plus Reconciling items "
                f"{items} is {_fmt(_sum([p, i]))}, not the Carrying value {carrying} (difference "
                f"{_fmt(abs(c - _sum([p, i])))}); {CORRECT}."
            )
    return issues


def _reconciliation(
    lines: list[str], net_debt: list[dict[str, str]], periods: Periods
) -> list[str]:
    table = _table(lines, RECON_HEADING)
    if not table or table[0] != RECON_HEADER:
        return []  # absent or misheaded: `_completeness` says so
    if len(table) != 2:
        return [
            (
                f"`{RECON_HEADING}` states {len(table) - 1} rows; write exactly one, for the "
                "balance-sheet date the ladder is drawn at."
            )
        ]
    rows = _records(lines, RECON_HEADING, RECON_HEADER)
    if not rows:
        return [f"`{RECON_HEADING}` row needs {len(RECON_HEADER)} cells: {' | '.join(table[1])}"]
    row, period = rows[0], rows[0]["Period"]
    ladder = [r["Debt maturing"] for r in _records(lines, LADDER_HEADING) if "Debt maturing" in r]
    figures = [row[c] for c in RECON_COLUMNS]
    unreadable = [c for c in (*figures, *ladder) if not _readable(c)]
    if unreadable:  # a cell no tie can read (a long one included) is refused, never skipped
        shown = unreadable[0] if len(unreadable[0]) <= MAX_CELL else f"{unreadable[0][:30]}..."
        return [f"`{RECON_HEADING}` or `{LADDER_HEADING}`: `{shown}` is not {PLAIN}."]
    issues = ladder_issues(ladder, figures[0], figures[1], figures[2], period)
    nd = _net_row(net_debt, period, periods)
    if nd is None and net_debt:
        issues.append(
            f"`{RECON_HEADING}` Period `{period}` matches no Period cell of `{NET_DEBT_HEADING}` "
            f"({_listed(net_debt)}); write the Period cell of the "
            "Net debt row for the balance-sheet date, for example `FY2024 / 2024-09-30`."
        )
    elif nd is not None and "Gross debt" in nd:
        tie = _tie(
            f"`{RECON_HEADING}` {period}",
            Side("Carrying value", row["Carrying value"]),
            Side(
                "the Gross debt",
                nd["Gross debt"],
                f"stated for {nd['Period']} in `{NET_DEBT_HEADING}`",
            ),
        )
        issues += [tie] if tie else []
    return issues


# --- the check -----------------------------------------------------------------------------


def asset_type_columns(headers: Sequence[str]) -> tuple[int, ...]:
    return tuple(
        at
        for at, header in enumerate(headers)
        if " ".join(plain(header).casefold().split()) == "asset type"
    )


def stated_asset_type(text: str, *, instrument: str = "") -> str | None:
    if _financing_adjustment(instrument):
        return None
    kind = plain(text).strip().casefold()
    return kind if kind in {"loan", "bond", "other"} else None


def _asset_type_issues(lines: list[str], *, required: bool) -> list[str]:
    register = register_table("\n".join(lines), "T4.18", raw_cells=True)
    if isinstance(register, str):
        no_register = register.startswith("the handoff has no ")
        return [] if no_register or not required else [f"T4.18: {register}."]
    headers, rows = register
    columns = asset_type_columns(headers)
    if not columns and not required:  # Inspecting a historical handoff permits the old shape.
        return []
    if len(columns) != 1:
        return ["T4.18 Asset type must appear in exactly one column."]
    names = {plain(header).strip().casefold(): index for index, header in enumerate(headers)}
    instrument = names.get("instrument", names.get("facility_name", 0))
    issues = []
    for row in rows:
        name = row[instrument]
        value = row[columns[0]]
        if _valid_asset_type(name, value):
            continue
        requirement = (
            "must be `Not applicable`"
            if _financing_adjustment(name)
            else "must be `loan`, `bond`, `other`, or `Not supplied: <reason>`"
        )
        issues.append(f"T4.18 Asset type for `{name}` {requirement}.")
    return issues


def _financing_adjustment(name: str) -> bool:
    return " ".join(plain(name).casefold().split()) == "financing cost adjustment"


def _valid_asset_type(name: str, value: str) -> bool:
    stated = plain(value).strip()
    if _financing_adjustment(name):
        return stated.casefold() == "not applicable"
    gap, _, reason = stated.partition(":")
    return stated_asset_type(stated) is not None or (
        gap.casefold() == "not supplied" and reason.strip().casefold() not in {"", "<reason>"}
    )


def cp1_issues(text: str, *, require_asset_type: bool = False) -> tuple[str, ...]:
    """Each way CP-1's statement tables, calculation register and debt reconciliation fail the
    method's own arithmetic and completeness, one sentence each, for the rejection path."""
    lines = _findings(text)
    statements = [_statement(lines, spec) for spec in STATEMENTS]
    income, flow, balance = statements
    net_debt = _records(lines, NET_DEBT_HEADING)
    periods = _periods(lines)
    found_regs, unreadable = _register(lines, net_debt, periods)
    regs = found_regs or []
    currencies = _currencies(statements)
    code = currencies[0][2] if len({c for _, _, c in currencies}) == 1 else None
    steps: list[Callable[[], list[str]]] = [
        lambda: _placement(text, TRACKED),
        lambda: _transport(text),
        lambda: _adjacent(text, TRACKED),
        lambda: _completeness(lines, statements, periods),
        lambda: _year_earlier(text, statements),
        lambda: _period_issues(
            periods,
            statements,
            _period_cells(lines, regs, net_debt),
            _first_stated(lines, statements, regs, net_debt),
        ),
        lambda: [i for found in statements if found for i in _statement_cells(found)],
        lambda: unreadable,
        lambda: _currency_issues(_currencies(statements, optional=True)),
        lambda: _register_cells(regs, net_debt, code),
        lambda: _net_debt_units(net_debt, code),
        lambda: _long_cells(lines, net_debt),
        lambda: _ratios(regs),
        lambda: _chart_identity(lines, regs, income),
        lambda: _chart_ties(lines, regs, periods) if found_regs is not None else [],
        lambda: _numerator_ties(regs),
        lambda: [i for reg in regs for i in _operand_ties(reg, income, flow)],
        lambda: _net_debt_ties(balance, net_debt, periods),
        lambda: _statement_sums(balance, BALANCE_RULES),
        lambda: _statement_sums(flow, CASH_RULES),
        lambda: _gross_profit_issues(income),
        lambda: _reconciliation(lines, net_debt, periods),
        lambda: _asset_type_issues(lines, required=require_asset_type),
    ]
    return tuple(dict.fromkeys(issue for step in steps for issue in step()))
