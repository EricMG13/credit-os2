"""The CP-2G forecast files a launcher run publishes beside its report. Pure: bytes in, bytes out.

The forecast source's handoff (CP-2G's, else CP-1's run-rate block) states inputs in one
fenced JSON block under ``HEADING``: the CP-1 base amounts, the seven driver
paths, an optional downside shock and the three forecast years. Python (``cp2g.forecast``,
38-digit exact) computes the deterministic outputs. CP-2G may also publish its own forecast
lines in that block with their original units, basis or missing reason. A block that
is missing, malformed or states a base amount CP-1 does not print raises
ValueError; the caller decides what that means (the run fails open, see cpos.run_handoffs).
"""

import hashlib
import json
import re
from collections.abc import Iterator
from dataclasses import fields
from datetime import date, timedelta
from decimal import Decimal, Inexact, localcontext
from typing import Annotated, Any, Literal, get_args

from pydantic import Field, ValidationError, model_validator

from deploy_vii.contracts import Contract
from deploy_vii.live.schema import exact_json, json_object
from deploy_vii.period_order import PeriodClass, parse_period
from deploy_vii.readiness import shape_issues
from deploy_workflow.method_scripts import currency_of, register_table
from deploy_workflow.owners import cp2g
from deploy_workflow.owners.cpos_cp1_statements import _cells as _row_cells
from deploy_workflow.owners.cpos_cp1_statements import money_unit, statement_units
from deploy_workflow.owners.cpos_facilities import (
    _CEILINGS,
    Facility,
    Schedule,
    schedule,
    year_index,
)
from deploy_workflow.owners.cpos_forecast_rows import Block, Unit, withhold_problems
from deploy_workflow.prose_checks import FORECAST_HEADING, ISO_4217, reader_passages

HEADING = FORECAST_HEADING
SCHEMA_VERSION = "cpos-forecast-inputs/1"
SCHEMA_VERSION_V2 = "cpos-forecast-inputs/2"  # adds `downside_shock.rate_increase_base` (D-A4)
_SHOCK_BASE_SLOT = "downside_shock rate_increase_base"
FORECAST_LINES_PIN = "Forecast lines contract R07 v1"
# The modules are named as the issuer library names them (`credit_os_chips.MODULE_NAMES`; a test
# compares), because this text is drawn to the reader: no module code, tool or pipeline step.
LIMIT = (
    "Every figure is arithmetic over inputs the Forward credit model stated; the inputs, not "
    "the arithmetic, are unreviewed. Not analytical review."
)
WRITTEN_LIMIT = (
    "The model grid uses arithmetic over the Forward credit model's stated inputs. "
    "The calculation record also preserves the module's own forecast lines in their stated "
    "unit. The inputs and written lines are unreviewed."
)
NO_FACILITY_LIMIT = (
    "The forecast carries no facility detail: no facility's maturity, repayment or undrawn "
    "expiry is reflected in its debt, interest or liquidity."
)
# Owner, 2026-11-11: a forecast works from layer 1 and is better with CP-2G. Without CP-2G the
# source is CP-1's run-rate block, and the published limit says so.
LAYER1_LIMIT = (
    "Every figure is arithmetic over run-rate inputs Financial foundation stated, from its own "
    "figures; no Forward credit model, case or shock was run. The inputs, not the arithmetic, "
    "are unreviewed. Not analytical review."
)
SOURCES = ("CP-2G", "CP-1")
# A block that predates `currency` states none and is read as USD, the only currency the field's
# absence ever meant. A block that states `scale` without `currency` is refused at acceptance when
# CP-2G writes it (`cpos_launch._unstated_currency`) and withheld in `parse` when it is a layer-1
# block; a retained CP-2G block that skipped acceptance still reads USD millions. A layer-1 block
# that states neither is withheld from a new publication (`require_layer1_scale`).
UNSTATED_CURRENCY = "USD"
CURRENCY_CODE = re.compile(r"[A-Z]{3}")


def scale_limit(currency: str | None = None, *, written: bool = False) -> str:
    code = currency or UNSTATED_CURRENCY
    published = "Calculated figures are" if written else "Every figure here is"
    return (
        f"The forecast inputs state base amounts, amount drivers and facility amounts in {code} "
        "thousands, as Financial foundation prints them (scale 1000); each was divided by 1,000 "
        f"before any calculation. {published} {code} millions."
    )


SCALE_LIMIT = scale_limit()
Signed = Annotated[str, Field(pattern=r"^-?[0-9]{1,6}(\.[0-9]{1,4})?$")]


class Operand(Contract):
    """A base operand. Either source's block may also say where it read an amount: the first cell
    of the table row (`row`) and the header of the period column (`period`). Where the table has
    one row per period and the measure is the column header (CP-1's liquidity and net debt
    tables), `row` is the period's row label and `column` the measure's header; `column` and
    `period` are never both stated."""

    amount: Signed | None
    reason: str | None
    row: str | None = None
    period: str | None = None
    column: str | None = None

    @model_validator(mode="after")
    def one_of(self) -> "Operand":
        if (self.amount is None) == (self.reason is None):
            raise ValueError("an operand states an amount or a reason, never both or neither")
        if self.period is not None and self.column is not None:
            raise ValueError(
                "an operand names the `period` header or the `column` header, not both"
            )
        return self

    @property
    def header(self) -> str:
        """The header of the column the operand's cell is under, whichever key named it."""
        return self.period or self.column or ""


RateIncrease = Annotated[str, Field(pattern=r"^(0|1|0\.\d{1,6}|1\.0{1,6})$")]


class Shock(Contract):
    """CP-2A's EBITDA decline and the module's restated proportional increase in cash interest
    over `rate_increase_base`, its own first forecast year's interest before the shock."""

    ebitda_decline: cp2g.Share
    rate_increase: RateIncrease
    rate_increase_base: cp2g.Amount | None = None


class CaseDrivers(Contract):
    """A CP-2G case's drivers that differ from base; every other driver is inherited from base."""

    revenue_growth: cp2g.GrowthDriver | None = None
    ebitda_margin: cp2g.FractionDriver | None = None
    capex_pct_revenue: cp2g.FractionDriver | None = None
    tax_wc_pct_revenue: cp2g.GrowthDriver | None = None
    interest_rate: cp2g.FractionDriver | None = None
    dividends: cp2g.AmountDriver | None = None
    debt_repayment: cp2g.AmountDriver | None = None
    cash_tax_pct_revenue: cp2g.GrowthDriver | None = None
    working_capital_pct_revenue: cp2g.GrowthDriver | None = None

    @model_validator(mode="after")
    def names_a_driver(self) -> "CaseDrivers":
        if all(driver is None for _, driver in self):
            raise ValueError("a case names at least one driver; write null for no case")
        return self

    def over(self, base: cp2g.BaseDrivers) -> cp2g.BaseDrivers:
        changed = {name: driver for name, driver in self if driver is not None}
        return base.model_copy(update=changed).validate_tax_wc_reconciliation()


class Span(Contract):
    year: int
    start: str
    end: str


ForecastMetric = Literal[
    "revenue",
    "cost_of_sales",
    "gross_profit",
    "operating_expenses",
    "ebitda",
    "add_backs",
    "adjusted_ebitda",
    "depreciation_amortisation",
    "ebit",
    "cash_interest",
    "tax",
    "working_capital",
    "capex",
    "fcf",
    "dividends",
    "debt_repayment",
    "closing_cash",
    "closing_debt",
]
FORECAST_METRICS = get_args(ForecastMetric)
LineText = Annotated[str, Field(min_length=1, max_length=400, pattern=r"^[^\r\n]*\S[^\r\n]*$")]
LineAmount = Annotated[str, Field(pattern=r"^-?[0-9]{1,12}(\.[0-9]{1,12})?$")]


class WrittenLine(Contract):
    amount: LineAmount | None
    basis: LineText | None = None
    reason: LineText | None = None

    @model_validator(mode="after")
    def supported(self) -> "WrittenLine":
        if self.amount is None and self.reason is not None and self.basis is None:
            return self
        if self.amount is not None and self.basis is not None and self.reason is None:
            return self
        raise ValueError("state an amount with its basis, or null with the reason")


class WrittenYear(Contract):
    case: Literal["REFERENCE", "UPSIDE", "DOWNSIDE_DRIVERS", "DOWNSIDE"]
    year: Annotated[int, Field(ge=1000, le=9999)]
    lines: dict[ForecastMetric, WrittenLine]
    business_units: Annotated[dict[LineText, WrittenLine], Field(max_length=40)]
    business_units_reason: LineText | None = None
    cost_label: LineText | None = None

    @model_validator(mode="after")
    def complete(self) -> "WrittenYear":
        missing = [metric for metric in FORECAST_METRICS if metric not in self.lines]
        if missing:
            raise ValueError(f"state every forecast line, including {', '.join(missing)}")
        if bool(self.business_units) == (self.business_units_reason is not None):
            raise ValueError("state business-unit revenue or give a reason for an empty object")
        labels = {name.strip().casefold() for name in self.business_units}
        if len(labels) != len(self.business_units):
            raise ValueError("business-unit names must be unique")
        return self


WrittenYears = Annotated[tuple[WrittenYear, ...], Field(min_length=3, max_length=12)]


class WrittenForecast(Contract):
    """Forecast lines as carried by forecast_exact.json, in their original currency and scale."""

    unit: Annotated[str, Field(pattern=r"^[A-Z]{3} (millions|thousands)$")]
    years: WrittenYears


class ForecastInputs(Contract):
    schema_version: str = Field(pattern=r"^cpos-forecast-inputs/[12]$")
    base: dict[str, Operand]
    base_drivers: cp2g.BaseDrivers
    downside_shock: Shock | None
    upside_drivers: CaseDrivers | None = None
    downside_drivers: CaseDrivers | None = None
    years: tuple[Span, Span, Span]
    facilities: Annotated[tuple[Facility, ...], Field(min_length=1, max_length=40)] | None = None
    scale: Literal[1, 1000] | None = None
    currency: Annotated[str, Field(pattern=r"^[A-Z]{3}$")] | None = None
    scope_limits: tuple[str, ...]
    forecast_lines: WrittenYears | None = None

    @model_validator(mode="after")
    def consistent(self) -> "ForecastInputs":
        if set(self.base) != set(cp2g.OPERAND_METRIC):
            raise ValueError(f"base must state exactly {', '.join(cp2g.OPERAND_METRIC)}")
        first = self.years[0].year
        if [s.year for s in self.years] != [first, first + 1, first + 2]:
            raise ValueError("years must be three consecutive fiscal years")
        if any(date.fromisoformat(s.start) > date.fromisoformat(s.end) for s in self.years):
            raise ValueError("a year starts after it ends")
        if any(
            date.fromisoformat(b.start) != date.fromisoformat(a.end) + timedelta(days=1)
            for a, b in zip(self.years, self.years[1:], strict=False)
        ):
            raise ValueError("each year must start the day after the previous one ends")
        if self.facilities is not None and len({f.name.casefold() for f in self.facilities}) < len(
            self.facilities
        ):
            raise ValueError("facility names must be unique")
        if self.currency is not None and self.scale is None:
            raise ValueError("`currency` is stated with `scale`: state both or neither")
        return self

    @model_validator(mode="after")
    def forecast_terms(self) -> "ForecastInputs":
        from deploy_workflow.owners.cpos_periods import _TWELVE_MONTHS

        for span in self.years:
            start, end = date.fromisoformat(span.start), date.fromisoformat(span.end)
            if (end - start).days + 1 not in _TWELVE_MONTHS:
                raise ValueError(
                    f"FY{span.year} must span a 12-month or 52/53-week fiscal year, "
                    f"but dates are {start} to {end}"
                )
        for field, case in (
            ("upside_drivers", self.upside_drivers),
            ("downside_drivers", self.downside_drivers),
        ):
            if case is None:
                continue
            try:
                case.over(self.base_drivers)
            except ValueError as error:
                raise ValueError(f"{field}: {error}") from error
        return self

    @model_validator(mode="after")
    def written_coordinates(self) -> "ForecastInputs":
        if self.forecast_lines is None:
            return self
        cases = ["REFERENCE"]
        for case, present in (
            ("UPSIDE", self.upside_drivers),
            ("DOWNSIDE_DRIVERS", self.downside_drivers),
            ("DOWNSIDE", self.downside_shock),
        ):
            if present is not None:
                cases.append(case)
        expected = {(case, span.year) for case in cases for span in self.years}
        written = {(entry.case, entry.year) for entry in self.forecast_lines}
        if written != expected or len(written) != len(self.forecast_lines):
            raise ValueError(
                "forecast_lines must contain exactly one entry per case and fiscal year"
            )
        return self


def _block(text: str, source: str = "CP-2G") -> str:
    lines = text.replace("\r\n", "\n").split("\n")
    starts = [i for i, line in enumerate(lines) if line.strip() == HEADING]
    if len(starts) != 1:
        raise ValueError(f"{source}: needs exactly one `{HEADING}` heading, found {len(starts)}")
    body: list[str] = []
    for line in lines[starts[0] + 1 :]:
        if re.match(r"#{1,6}\s", line):
            break
        body.append(line)
    found = re.findall(r"^```json\n(.*?)\n```[ \t]*$", "\n".join(body), re.DOTALL | re.MULTILINE)
    if len(found) != 1 or "\n".join(body).count("```") != 2:
        raise ValueError(f"{source}: `{HEADING}` needs exactly one fenced json block")
    return str(found[0])


def coverage_periods(text: str) -> tuple[str, ...]:
    """The first two fiscal years as stated in the CP-2G inputs block, including a declined run."""
    try:
        block = _block(text)
        raw = json_object(block)
        if raw is None:
            return ()
        json.loads(block, object_pairs_hook=_unique_forecast_keys)
    except ValueError:
        return ()
    years = raw.get("years")
    if not isinstance(years, list) or len(years) < 2:
        return ()
    first, second = (entry.get("year") if isinstance(entry, dict) else None for entry in years[:2])
    if (
        isinstance(first, int)
        and isinstance(second, int)
        and 1000 <= first < 9999
        and second == first + 1
    ):
        return f"FY{first}E", f"FY{second}E"
    return ()


def _printed(text: str, amount: str) -> bool:
    """Whether CP-1 prints the amount as a whole number token, with or without thousands commas."""
    whole, dot, fraction = amount.lstrip("-").partition(".")
    forms = {f"{whole}{dot}{fraction}", f"{int(whole):,}{dot}{fraction}"}
    return any(
        re.search(rf"(?<![0-9.,]){re.escape(form)}(?![0-9]|[.,][0-9])", text) for form in forms
    )


def _printed_percent(text: str, value: str) -> bool:
    """Whether CP-1 prints the rate term as stated, as a percent: `6.00%` or `6.00 %`, the number
    not the tail of a longer one."""
    return re.search(rf"(?<![0-9.,]){re.escape(value)} ?%", text) is not None


_CELL = re.compile(
    r"(?:\+|(?P<minus>[-\u2212]))?(?P<digits>(?:[1-9][0-9]{0,2}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?)"
)
_BRACKET = re.compile(r"\((?P<digits>(?:[1-9][0-9]{0,2}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?)\)")


def _cut(text: str, size: int = 80) -> str:
    """Handoff text quoted in a message: at most `size` characters, then `...`."""
    return text if len(text) <= size else text[:size] + "..."


def _plain(cell: str) -> str:
    """A label or header as compared: trimmed, without Markdown emphasis; case kept."""
    return cell.strip().strip("*_`").strip()


def _signed(cell: str) -> Decimal | None:
    """`1,000`, `+1,000`, `-1,000`, `\u22121,000` and `(1,000)` as signed numbers; anything else,
    such as a unit or scale suffix, a percentage or `n.a.`, is not a number."""
    text = _plain(cell)
    with localcontext(cp2g._EXACT):  # a numeral the context cannot hold raises Inexact, not rounds
        if (bracket := _BRACKET.fullmatch(text)) is not None:
            return -Decimal(bracket["digits"].replace(",", ""))
        if (plain := _CELL.fullmatch(text)) is None:
            return None
        value = Decimal(plain["digits"].replace(",", ""))
        return -value if plain["minus"] else value


def _tables(text: str) -> list[list[list[str]]]:
    """The Markdown tables of CP-1 outside fenced code, `## Sources`, the forecast block and the
    reader passages: each a list of rows of cells, header first, delimiter row dropped."""
    skipped = {number for body in reader_passages(text).values() for number, _ in body}
    tables: list[list[list[str]]] = []
    run: list[list[str]] = []
    seen_delimiter = False
    fence = ""  # the marker (``` or ~~~) of the code fence in force, else empty
    block = sources = False
    for number, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if marker := next((m for m in ("```", "~~~") if stripped.startswith(m)), ""):
            fence = "" if fence == marker else (fence or marker)
        fenced = bool(fence)
        heading = None if fenced else re.match(r"(#{1,6})\s+(.*?)\s*#*\s*$", line)
        if heading is not None:
            block = stripped == HEADING
            if len(heading[1]) <= 2:
                sources = len(heading[1]) == 2 and heading[2] == "Sources"
        cells = _row_cells(stripped) if stripped.startswith("|") and len(stripped) > 1 else None
        if cells is None or fenced or block or sources or number in skipped:
            if len(run) > 1:
                tables.append(run)
            run, seen_delimiter = [], False
            continue
        if run and not seen_delimiter:
            if all(re.fullmatch(r":?-+:?", c) for c in cells):
                seen_delimiter = True
            else:
                run = [cells]  # no delimiter row under the first row: not a table
        else:
            run.append(cells)
    if len(run) > 1:
        tables.append(run)
    return tables


def _cells(tables: list[list[list[str]]], label: str, period: str) -> set[str]:
    """The distinct texts of the cells at `label` (a row's first cell) and `period` (a header
    cell) over every table of the handoff (`_tables` of its text, read not changed)."""
    found: set[str] = set()
    for table in tables:
        header, *rows = table
        for column in (i for i, h in enumerate(header) if i > 0 and _plain(h) == _plain(period)):
            found.update(
                row[column] for row in rows if len(row) > column and _plain(row[0]) == _plain(label)
            )
    return found


def _agrees(key: str, cell: Decimal, amount: Decimal) -> bool:
    """The one sign rule. Working capital is read as CP-2G reads it (`Operands.from_cp1`): the
    operand is the cell with its sign reversed, so a printed (45), an investment, is 45 and a
    printed +45, a release, is -45; a magnitude match would turn a release into an outflow.
    Interest, taxes and capex are positive magnitudes however CP-1 prints them; every other
    operand compares signed."""
    with localcontext(cp2g._EXACT):
        if key == "wc":
            return -cell == amount
        return abs(cell) == amount if key in cp2g.OUTFLOWS else cell == amount


def _layer1_problem(
    tables: list[list[list[str]]], key: str, operand: Operand, amount: str | None
) -> str | None:
    """Why the operand is not the cell it names, or None when it is. Both sources use it: CP-1's
    layer-1 block always, a CP-2G block when it names any cell. `amount` is the amount as the
    block states it (at scale 1000, in thousands, as CP-1 prints it)."""
    if amount is None:
        return (
            None
            if operand.row is None and operand.period is None and operand.column is None
            else (f"base {key} states no amount, so it names no row, period or column")
        )
    row, period = operand.row or "", operand.header
    if not _plain(row) or not _plain(period):
        return (
            f"base {key} must name the `row` label and either the `period` header or the "
            "`column` header it was read from"
        )
    kind = "column" if operand.column is not None else "period"
    where = f"row `{_cut(row, 77)}`, {kind} `{_cut(period, 77)}`"
    found = _cells(tables, row, period)
    if not found:
        return f"base {key}: no table cell of CP-1 is at {where}"
    not_the_cell = f"base {key} {amount} is not CP-1's cell at {where} ({_cut(min(found), 77)})"
    try:
        values = {_signed(cell) for cell in found}
    except Inexact:
        return not_the_cell
    if len(found) > 1 and len(values) > 1 or None in values:
        shown = sorted(_cut(cell, 77) for cell in found)
        more = f" and {len(shown) - 5} more" if len(shown) > 5 else ""
        count = f"{len(found)} cells: {shown[:5]}{more}"
        return f"base {key}: {where} is not one number in CP-1 ({count})"
    (value,) = values
    try:
        agrees = value is not None and _agrees(key, value, Decimal(amount))
    except Inexact:
        agrees = False
    return None if agrees else not_the_cell


# Any ISO 4217 code names a currency (docs/rulings/2026-11-16-reporting-currency-from-sources.md: a
# run is in the currency its sources report in), in capitals and not inside a word, so `CHFk` is
# thousands and `Bank` or `Item` name no unit; USD, EUR, GBP and the signs are read in any case.
_ISO_CODE = rf"(?<![A-Za-z])(?-i:{'|'.join(sorted(ISO_4217))})"
_CURRENCY = rf"(?:US\$|USD|EUR|GBP|[$\u20ac\u00a3]|{_ISO_CODE})"
_NAMES_THOUSANDS = re.compile(
    rf"\bthousands?\b|[$\u20ac\u00a3'\u2019]000s?\b|{_CURRENCY}\s?(?:k\b|000s?\b)",
    re.IGNORECASE,
)
_NAMES_MILLIONS = re.compile(rf"\bmillions?\b|{_CURRENCY}\s?(?:m|mm|mn)\b", re.IGNORECASE)
_NAMES_BILLIONS = re.compile(rf"\bbillions?\b|{_CURRENCY}\s?bn\b", re.IGNORECASE)
# The sign of each currency that has one. `US$` after a letter is not the dollar (`AUS$`); a euro or
# pound sign is, whatever precedes it (`M\u20ac`, `120m\u00a3`).
_CURRENCY_SIGN = {"USD": r"(?i:(?<![A-Za-z])US\$)", "EUR": "\u20ac", "GBP": "\u00a3"}


def _names_currency(text: str, currency: str) -> bool:
    """Whether CP-1 names `currency` anywhere, headings included: its code, in capitals, as a whole
    token or glued to a scale suffix (`GBPm`, `GBPk`, `GBP000`), or, for the three that have one,
    its sign (`US$`, a euro or pound sign). A bare `$` names no currency; the code is not matched
    in lower case, so `all` and `net debt` name neither `ALL` nor `NET`.
    ponytail: presence only. A handoff that names the stated currency anywhere (a USD issuer that
    mentions a EUR tranche, block wrongly `EUR`) passes, and so does one row in another currency;
    reading each cell's own currency refused real handoffs.
    trigger: switch to per-cell currency checks if multi-currency CP-1 tables mix currencies."""
    forms = [rf"(?<![A-Za-z]){currency}(?i:mm|mn|bn|m|k|000s?)?(?![A-Za-z0-9])"]
    if currency in _CURRENCY_SIGN:
        forms.append(_CURRENCY_SIGN[currency])
    return re.search("|".join(forms), text) is not None


def _unit_of(scale: int, currency: str | None) -> str:
    """The block's unit in a refusal text; with no stated currency it names none."""
    code = f"{currency} " if currency else ""
    return f"{code}millions, scale 1" if scale == 1 else f"{code}thousands, scale 1000"


def _units_named(text: str) -> frozenset[str]:
    """Which of `thousands`, `millions` and `billions` a cell of CP-1 names as a unit,
    case-insensitive. Thousands: the word `thousand` or `thousands`; `$000`, `'000` (with a
    trailing s); a currency (`US$`, `$`, euro or pound sign, or an ISO 4217 code: `USD`, `EUR` and
    `GBP` in any case, any other in capitals, `CHF`) then `k`, at a word end. Millions: the words
    `million`, `millions`; a currency then `m`, `mm` or `mn`, at a word end (`US$m`, `USD m`,
    `$mn`). Billions: the words `billion`, `billions`; a currency then `bn` (`US$bn`, `US$ bn`).
    A bare number, `9M`, or `m` without a currency names none. Several may be named at once."""
    return frozenset(
        name
        for name, pattern in (
            ("thousands", _NAMES_THOUSANDS),
            ("millions", _NAMES_MILLIONS),
            ("billions", _NAMES_BILLIONS),
        )
        if pattern.search(text)
    )


def _unit_cells(
    tables: list[list[list[str]]], label: str, period: str, kind: str = "period"
) -> list[list[tuple[str, str]]]:
    """For each row labelled `label` under a column headed `period`, in any table of the
    handoff: the `(what, text)` of every cell that may state the row's unit: the row's other
    cells (never the amount cell), the named column's header and the table's first header cell."""
    groups: list[list[tuple[str, str]]] = []
    for table in tables:
        header, *rows = table
        for column in (i for i, h in enumerate(header) if i > 0 and _plain(h) == _plain(period)):
            for row in (r for r in rows if len(r) > column and _plain(r[0]) == _plain(label)):
                groups.append(
                    [(f"{kind} header", header[column]), ("first header cell", header[0])]
                    + [
                        (_plain(header[i]) if i < len(header) else "unit", cell)
                        for i, cell in enumerate(row)
                        if i != column
                    ]
                )
    return groups


def _unit_problem(
    text: str, key: str, operand: Operand, scale: int, currency: str | None = None
) -> str | None:
    """`_unit_problem_in` over the tables of CP-1's `text`."""
    return _unit_problem_in(_tables(text), key, operand, scale, currency)


def _unit_problem_in(
    tables: list[list[list[str]]],
    key: str,
    operand: Operand,
    scale: int,
    currency: str | None = None,
) -> str | None:
    """Why the named operand's row is in the other unit than the block's, or None. A row is
    refused when a cell that may state its unit (`_unit_cells`) names a unit other than the block's
    (billions is one, under either scale) and none of them names the block's. `currency` only
    words the message."""
    block = "thousands" if scale == 1000 else "millions"
    issues = []
    kind = "column" if operand.column is not None else "period"
    for group in _unit_cells(tables, operand.row or "", operand.header, kind):
        named = [(what, cell, _units_named(cell)) for what, cell in group]
        if not any(block in units for *_, units in named):
            issues += [(what, cell) for what, cell, units in named if units - {block}]
    if not issues:
        return None
    what, cell = min(issues)
    return (
        f"base {key}: row `{_cut(_plain(operand.row or ''), 60)}` states its {_cut(what, 40)} as "
        f"`{_cut(_plain(cell), 40)}`, not the block's unit ({_unit_of(scale, currency)}); state a "
        "reason instead of an amount"
    )


def unscaled_other_unit(inputs: ForecastInputs, cp1_text: str) -> bool:
    """Whether a block that states no `scale`, so is read as millions, sits over another unit:
    a statement row of CP-1, or a row a base amount names, states a unit and not millions. For
    acceptance of a new block only: `parse` still reads a retained block without `scale`."""
    if inputs.scale is not None:
        return False
    named = (_units_named(unit) for unit in statement_units(cp1_text))
    if any(units and "millions" not in units for units in named):
        return True
    tables = _tables(cp1_text)
    return any(
        operand.row is not None
        and operand.amount is not None
        and _unit_problem_in(tables, key, operand, 1) is not None
        for key, operand in inputs.base.items()
    )


def require_stated_scale(cp1: bytes, handoff: bytes, source: str = "CP-2G") -> None:
    """Refuses `source`'s forecast block (CP-2G's, or CP-1's own layer-1 one) when it states no
    `scale` over a CP-1 in another unit than millions (D256): accepted unasked, its amounts would
    read as millions. New publications ask it of CP-2G's block, the library of either. Not part of
    `parse` or `model_files`: a delivery already made from such a block still re-derives, so it can
    be read and its model left unpublished. ValueError, as for any unreadable block."""
    inputs, _ = _stated_block(handoff.decode("utf-8"), source, False)
    if unscaled_other_unit(inputs, cp1.decode("utf-8")):
        raise ValueError(
            "the forecast inputs state no `scale`, and the financial statements are in a unit "
            "other than millions, so it is unknown whether their amounts are millions or thousands"
        )


class _Layer1Declined(ValueError):
    """Carry a declined CP-1 block into the fresh acceptance check."""

    def __init__(self, message: str, document: dict[str, object]) -> None:
        super().__init__(message)
        self.document = document


def _declined(document: dict[str, object], source: str) -> None:
    """A block whose every driver has all-null values is the method declining to forecast."""
    drivers = document.get("base_drivers")
    if not isinstance(drivers, dict) or not drivers:
        return
    if not all(
        isinstance(d, dict)
        and isinstance(d.get("values"), list)
        and bool(d["values"])
        and all(v is None for v in d["values"])
        for d in drivers.values()
    ):
        return
    if document.get("forecast_lines") is not None:
        raise ValueError(f"{source}: omit `forecast_lines` when declining to forecast")
    limits = document.get("scope_limits")
    why = limits[0] if isinstance(limits, list) and limits and isinstance(limits[0], str) else ""
    why = why if len(why) <= 200 else why[:197] + "..."
    tail = f" ({why})" if why else ""
    message = f"{source}: the handoff gives no forecast drivers, so no forecast was computed{tail}"
    if source == "CP-1":
        raise _Layer1Declined(message, document)
    raise ValueError(message)


_AMOUNT_DRIVERS = ("dividends", "debt_repayment")
_THOUSANDS = re.compile(r"-?[0-9]{1,9}(\.[0-9])?")


def _scale_refusal(document: dict[str, Any]) -> str:
    stated = document.get("currency")
    code = f"{stated} " if isinstance(stated, str) and CURRENCY_CODE.fullmatch(stated) else ""
    return f"`scale` must be 1 (CP-1 prints {code}millions) or 1000 ({code}thousands)"


def _slots(document: dict[str, Any]) -> Iterator[tuple[str, Any, Any]]:
    """`(name, holder, key)` of every amount slot the document's shape allows: the base operands,
    the dividends and debt repayment drivers of the base and the two cases, and each facility's
    balance, annual amortisation and undrawn. A slot the model left out is no slot: the schema
    refuses the missing key with its usual message. Ratios, shares, rates and dates are never
    slots."""
    base = document.get("base")
    if isinstance(base, dict):
        for key, operand in base.items():
            if isinstance(operand, dict) and "amount" in operand:
                yield f"base {key}", operand, "amount"
    for case in ("base_drivers", "upside_drivers", "downside_drivers"):
        group = document.get(case)
        if not isinstance(group, dict):
            continue
        for name in _AMOUNT_DRIVERS:
            driver = group.get(name)
            values = driver.get("values") if isinstance(driver, dict) else None
            for i in range(len(values) if isinstance(values, list) else 0):
                yield f"{case} {name} year {i + 1}", values, i
    shock = document.get("downside_shock")
    if isinstance(shock, dict) and "rate_increase_base" in shock:
        yield _SHOCK_BASE_SLOT, shock, "rate_increase_base"
    facilities = document.get("facilities")
    for number, facility in enumerate(facilities if isinstance(facilities, list) else (), 1):
        fields = ("balance", "annual_amortisation", "undrawn")
        for field in fields if isinstance(facility, dict) else ():
            if field in facility:
                yield f"facility {number} {field}", facility, field


def _to_millions(document: dict[str, Any], source: str) -> dict[str, str]:
    """At `scale` 1000 the block states thousands of its currency as CP-1 prints them: each amount
    text is replaced, in place, by its exact millions value, and the stated texts are returned by
    slot name. Anything else changes nothing. A scale that is not 1 or 1000, and an amount that is
    not at most nine digits and one decimal place, are refused, never rounded."""
    scale = document.get("scale")
    if scale is None:
        return {}
    if scale not in (1, 1000):
        raise ValueError(f"{source}: {_scale_refusal(document)}")
    stated: dict[str, str] = {}
    if scale == 1:
        return stated
    for name, holder, key in _slots(document):
        text = holder[key]
        if not isinstance(text, str):
            continue  # null stays null; any other type is the schema's to refuse
        # An amount driver or facility amount is never negative: `-0` is refused as without scale.
        if _THOUSANDS.fullmatch(text) is None or (
            text.startswith("-") and not name.startswith("base ") and Decimal(text) == 0
        ):
            raise ValueError(
                f"{source}: {_cut(name, 45)} {_cut(text, 40)} is not an amount in thousands as "
                "CP-1 prints it (scale 1000): at most nine digits and one decimal place, "
                "no separators"
            )
        stated[name] = text
        with localcontext(cp2g._EXACT):
            holder[key] = format(cp2g._exact(Decimal(text).scaleb(-3)), "f")
    return stated


class BaseOperandError(ValueError):
    """Ordered (operand, message) pairs for acceptance, with the first message for delivery."""

    def __init__(self, problems: tuple[tuple[str, str], ...]) -> None:
        super().__init__(problems[0][1])
        self.problems = problems


def _check_base(
    inputs: ForecastInputs,
    cp1_text: str,
    source: str,
    stated: dict[str, str],
    tables: list[list[list[str]]] | None = None,
) -> None:
    """Each base amount, as the block states it, is the cell it names (a named block, or the
    layer-1 block) or is printed somewhere in CP-1. A CP-2G block at scale 1000 must name."""
    named = source == "CP-1" or any(
        operand.row is not None or operand.period is not None or operand.column is not None
        for operand in inputs.base.values()
    )
    if (
        not named
        and inputs.scale == 1000
        and any(operand.amount is not None for operand in inputs.base.values())
    ):
        raise ValueError(
            f"{source}: a block at scale 1000 must name the row and period of every base operand "
            "that has an amount"
        )
    if tables is None and named:
        tables = _tables(cp1_text)  # parsed once, read by every operand's checks
    tables = tables or []
    problems = []
    for key, operand in inputs.base.items():
        amount = stated.get(f"base {key}", operand.amount)
        problem = None
        if named:
            problem = _layer1_problem(tables, key, operand, amount)
            if problem is None and amount is not None and inputs.scale is not None:
                problem = _unit_problem_in(tables, key, operand, inputs.scale, inputs.currency)
        elif amount is not None and not _printed(cp1_text, amount):
            problem = f"base {key} {amount} is not printed in CP-1"
        if problem is not None:
            problems.append((key, f"{source}: {problem}"))
    if problems:
        raise BaseOperandError(tuple(problems))


UNNAMED_FLOW = "must name the row and period of every base flow operand that has an amount"
FLOWS = ("revenue", "ebitda", "interest", "taxes", "wc", "capex")


def _flow_headers(inputs: ForecastInputs) -> dict[str, str]:
    """The period header each named flow operand reads under (by its row label when the operand
    is named by column), keyed by operand."""
    return {
        key: (operand.row if operand.column is not None else operand.period) or ""
        for key in FLOWS
        if (operand := inputs.base[key]).amount is not None
        and (operand.row if operand.column is not None else operand.period)
    }


def _day_after(day: date, source: str) -> date:
    """The day after `day`; ValueError (not OverflowError) when there is none."""
    try:
        return day + timedelta(days=1)
    except OverflowError:
        raise ValueError(
            f"{source}: CP-1 dates a period ending {day}, which has no day after it"
        ) from None


# A fiscal-year header: its label names the year, whatever date follows (`FY2024 / 2025-02-01`).
_FY_LABEL = re.compile(r"FY(\d{4})(?: / \d{4}-\d{2}-\d{2})?", re.ASCII)
# Words and forms that make a dated header a part-year column (`Q3 2025 (2025-06-30)`,
# `1Q25 (2025-03-31)`).
_PART_YEAR = re.compile(
    r"\b(?:Q[1-4]|H[12]|\d{1,2}M|YTD|quarter|half|(?:[1-9]|1[01]|three|six|nine) months?)\b"
    r"|(?<![0-9A-Z])(?:[1-4]Q|[12]H)(?![A-Z])",
    re.IGNORECASE,
)


def _reads_as_year_or_ltm(header: str) -> bool:
    """A header `period_of` cannot read is still a twelve-month column when it is an LTM/TTM
    header or a fiscal year (`FY2024 / 2024-09-30` included); a part-year header that carries a
    date (`Q3 2025 (2025-06-30)`) is not."""
    parsed = parse_period(header)
    if parsed is None:
        return False
    if parsed.period_class is PeriodClass.LTM:
        return True
    if parsed.period_class is not PeriodClass.ACTUAL:
        return False
    return (parsed.span == "year" and not _PART_YEAR.search(header)) or (
        parsed.span == "date"
        and (_FY_LABEL.fullmatch(header.strip()) is not None or not _PART_YEAR.search(header))
    )


_YEAR_WORD = re.compile(r"\byear\b", re.IGNORECASE)


def _undated_date(header: str, year_ends: frozenset[date], part_ends: frozenset[date]) -> bool:
    """A dated header other than an FY label or LTM/TTM is a twelve-month column only when CP-1
    dates a twelve-month period ending on its date, or it says `year` and CP-1 dates no shorter
    period ending then; any other may be an interim column, so it is no flow base."""
    parsed = parse_period(header)
    if (
        parsed is None
        or parsed.period_class is not PeriodClass.ACTUAL
        or parsed.span != "date"
        or parsed.end is None
        or _FY_LABEL.fullmatch(header.strip()) is not None
    ):
        return False
    end = date(*parsed.end)
    return end in part_ends or (end not in year_ends and _YEAR_WORD.search(header) is None)


def _flow_base(header: str) -> tuple[str, int, int] | None:
    """The fiscal year a flow header names, or None for an LTM/TTM header (no year rule).
    `period_of` reads the usual headers; any other year column (`FY2024A`, `FY24`) is read by
    `parse_period`, whose end year is the fiscal year."""
    from deploy_workflow.owners.cpos_periods import period_of

    if (base := period_of(header)) is not None:
        return base
    if labelled := _FY_LABEL.fullmatch(header.strip()):
        return ("FY", int(labelled[1]), 4)
    parsed = parse_period(header)
    if parsed is None or parsed.period_class is PeriodClass.LTM or parsed.end is None:
        return None
    return ("FY", parsed.end[0], 4)


def _check_flow_period(inputs: ForecastInputs, cp1_text: str, source: str) -> None:
    """A flow base is a twelve-month figure under one header, and the forecast starts the year
    after it. A balance may be a quarter-end figure; only the flows are held to this."""
    from deploy_workflow.owners.cpos_periods import (
        _TWELVE_MONTHS,
        period_dates,
        period_label,
        period_of,
        period_tables,
    )

    headers = _flow_headers(inputs)
    spans = period_dates(period_tables(cp1_text))[0].values()
    year_ends = frozenset(end for start, end in spans if (end - start).days + 1 in _TWELVE_MONTHS)
    part_ends = frozenset(end for _, end in spans) - year_ends
    for key, header in headers.items():
        if period_of(header) is None and (
            not _reads_as_year_or_ltm(header) or _undated_date(header, year_ends, part_ends)
        ):
            raise ValueError(
                f"{source}: base {key} is named under `{_cut(header, 40)}`, which is not a period "
                "the Forecast page can read; name the fiscal-year or LTM column"
            )
        if (period := period_of(header)) is not None and period[0] != "FY":
            raise ValueError(
                f"{source}: base {key} is named under `{_cut(header, 40)}`, which is not twelve "
                "months; a flow base is a twelve-month figure: name the fiscal-year column "
                "(`FY2024`) or an LTM column, or state the operand missing with the reason"
            )
    identities = {
        (period_of(header) or _plain(header).casefold()): header for header in headers.values()
    }
    if len(identities) > 1:
        first, other = list(identities.values())[:2]
        raise ValueError(
            f"{source}: the flow operands are named under different headers (`{_cut(first, 40)}` "
            f"and `{_cut(other, 40)}`); name every flow under the same twelve-month column"
        )
    base = _flow_base(next(iter(headers.values()), ""))
    if base is None:
        return  # an LTM/TTM header: no year rule (it carries no fiscal year)
    expected, first_year = base[1] + 1, inputs.years[0]
    dates, twice = period_dates(period_tables(cp1_text))
    if period_label(base) in twice:
        raise ValueError(
            f"{source}: CP-1 dates FY{base[1]} more than once, differently, so its length cannot "
            "be checked; name an LTM column or state the flow missing"
        )
    dated = dates.get(base)
    after = _day_after(dated[1], source) if dated else None
    if dated is not None and (days := (dated[1] - dated[0]).days + 1) not in _TWELVE_MONTHS:
        raise ValueError(
            f"{source}: FY{base[1]} is {days} days by CP-1's period dates, not twelve months; "
            "name an LTM column or state the flow missing"
        )
    if first_year.year != expected:
        raise ValueError(
            f"{source}: the flows are named under FY{base[1]}, so the first forecast year is "
            f"FY{expected}" + (f" starting {after}" if after else "") + f", not FY{first_year.year}"
        )
    if dated is not None and date.fromisoformat(first_year.start) != after:
        raise ValueError(
            f"{source}: CP-1 dates FY{base[1]} ending {dated[1]}, so the first forecast year "
            f"FY{expected} starts {after}, not {first_year.start}"
        )


def parse(
    source_text: str, cp1_text: str, source: str = "CP-2G", *, require_lines: bool = False
) -> ForecastInputs:
    """The validated inputs block; ValueError names the first thing wrong with it. `source` is
    the module that wrote the block: CP-2G, or CP-1 for a layer-1 forecast (base operands and
    run-rate drivers only: no shock and no cases)."""
    inputs, _ = _parse(source_text, cp1_text, source, require_lines, None)
    return inputs


def _parse(
    source_text: str,
    cp1_text: str,
    source: str,
    require_lines: bool,
    tables: list[list[list[str]]] | None,
) -> tuple[ForecastInputs, list[str]]:
    """Validated inputs and facility evidence gaps, reusing CP-1's tables for history."""
    if source not in SOURCES:
        raise ValueError(f"{source}: is not a forecast source")
    inputs, stated = _stated_block(source_text, source, require_lines)
    if source == "CP-1" and (
        inputs.downside_shock or inputs.upside_drivers or inputs.downside_drivers
    ):
        raise ValueError("CP-1: a layer-1 forecast states no shock and no cases")
    if source == "CP-1" and inputs.facilities:
        raise ValueError("CP-1: a layer-1 forecast states no facilities")
    run = _cp1_currency(cp1_text)
    if inputs.currency is not None and run is not None and inputs.currency != run:
        raise ValueError(
            f"{source}: the block states `currency` `{inputs.currency}`, but CP-1's statements "
            f"are in `{run}`; state `currency` as `{run}`"
        )
    _check_base(inputs, cp1_text, source, stated, tables)
    _check_flow_period(inputs, cp1_text, source)
    limits = (
        _check_facilities(inputs, inputs.facilities, cp1_text, stated) if inputs.facilities else []
    )
    # A layer-1 handoff holds its own block: its `currency` key must not name itself.
    named_in = cp1_text.replace("\r\n", "\n")
    if source == "CP-1":
        named_in = named_in.replace(_block(source_text, source), "")
    if inputs.currency is not None and not _names_currency(named_in, inputs.currency):
        raise ValueError(
            f"CP-1 nowhere names `{inputs.currency}`: state `currency` as the three-letter code "
            "of the currency CP-1 reports its figures in."
        )
    if source == "CP-1" and inputs.scale is not None and inputs.currency is None:
        # Check the layer-1 unit during both fresh acceptance and retained delivery.
        raise ValueError("the forecast inputs state `scale` but not `currency`")
    return inputs, limits


def _stated_block(
    source_text: str, source: str, require_lines: bool
) -> tuple[ForecastInputs, dict[str, str]]:
    """The block as its own shape allows it, before any check against CP-1: the inputs in
    millions, and the texts stated in thousands by slot name."""
    block = _block(source_text, source)
    document = json_object(block)
    if document is None:
        raise ValueError(f"{source}: the forecast inputs block is not a bounded JSON object")
    json.loads(block, object_pairs_hook=_unique_forecast_keys)
    if source != "CP-2G" and document.get("schema_version") == SCHEMA_VERSION_V2:
        raise ValueError(f"{source}: {SCHEMA_VERSION_V2} is reserved for CP-2G")
    _declined(document, source)
    _check_written_contract(document, source, require_lines)
    stated = _to_millions(document, source)
    try:
        inputs = ForecastInputs.model_validate_json(exact_json(document))
    except ValidationError as error:
        issues = shape_issues(error)
        if len(issues) <= 3:
            raise ValueError(f"{source}: forecast inputs: {'; '.join(issues)}") from error
        raise ValueError(
            f"{source}: forecast inputs: {len(issues)} problems; first: {'; '.join(issues[:3])}"
        ) from error
    return inputs, stated


def _check_written_contract(document: dict[str, Any], source: str, required: bool) -> None:
    if document.get("forecast_lines") is None:
        if required:
            raise ValueError("CP-2G: add `forecast_lines` with a basis or reason for each line")
        return
    if source != "CP-2G":
        raise ValueError(f"{source}: only CP-2G states `forecast_lines`")
    if document.get("currency") is None or document.get("scale") is None:
        raise ValueError(f"{source}: `forecast_lines` require the block's `currency` and `scale`")


def _unique_forecast_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    keys = dict(pairs)
    if len(keys) != len(pairs):
        raise ValueError("CP-2G: forecast inputs must not repeat a JSON key")
    return keys


_FACILITY_TERMS = {
    "balance": "balance",
    "undrawn": "undrawn amount",
    "fixed_rate_pct": "fixed rate",
    "spread_pct": "spread",
    "floor_pct": "floor",
}
_UNSIGNED_NUMBER = r"[0-9]+(?:\.[0-9]+)?"
_UNSIGNED_PERCENT = rf"{_UNSIGNED_NUMBER}\s*%"
_RATE_NAME = r"[a-z0-9](?:[a-z0-9 -]*[a-z0-9])?"
_RATE_NAME_EXCLUSIONS = re.compile(r"\b(?:plus|bps?)\b", re.IGNORECASE)
_FIXED_COUPON = re.compile(rf"(?P<rate>[-−]?{_UNSIGNED_PERCENT})(?:\s+fixed)?", re.IGNORECASE)
_SPREAD_COUPON = re.compile(
    rf"(?:(?P<name>{_RATE_NAME})\s*)?(?:\+|\bplus\b)\s*"
    rf"(?P<rate>{_UNSIGNED_NUMBER})\s*(?P<unit>%|bps?\b)(?P<tail>.*)",
    re.IGNORECASE,
)
_FLOOR_PHRASE = re.compile(
    rf"(?P<before>{_UNSIGNED_PERCENT})\s+(?:(?!no\b)[a-z]+\s+){{0,2}}floor"
    rf"|floor\s+of\s+(?P<after>{_UNSIGNED_PERCENT})",
    re.IGNORECASE,
)
_BPS_UNIT = re.compile(r"\s*(?:bps?|basis points)\s*$", re.IGNORECASE)
_RateKind = Literal["fixed", "floating", "unknown"]


def _facility_key(name: str) -> str:
    return _plain(name).casefold()


def _facility_term_rows(cp1_text: str) -> dict[str, list[dict[str, str]]]:
    """Only T4.18 identifies the latest balance-sheet row. Keep repeated names ambiguous."""
    table = register_table(cp1_text, "T4.18", raw_cells=True)
    if isinstance(table, str):
        return {}
    header, rows = table
    labels = [_plain(cell) for cell in header]
    by_name: dict[str, list[dict[str, str]]] = {}
    if "Instrument" not in labels or len(set(labels)) != len(labels):
        return by_name
    for row in rows:
        cells = dict(zip(labels, row, strict=True))
        key = _facility_key(cells["Instrument"])
        if key != _FINANCING_ADJUSTMENT:
            by_name.setdefault(key, []).append(cells)
    return by_name


def _coupon_floor(tail: str) -> Decimal | None:
    if tail.startswith((",", ";")):
        phrase = tail[1:]
    elif (tail.startswith("(") and tail.endswith(")")) or (
        tail.startswith("[") and tail.endswith("]")
    ):
        phrase = tail[1:-1]
    else:
        return None
    match = _FLOOR_PHRASE.fullmatch(phrase.strip())
    return None if match is None else Decimal((match["before"] or match["after"])[:-1])


def _coupon_terms(cell: str) -> tuple[Decimal | None, Decimal | None, Decimal | None]:
    """Read a whole fixed coupon or spread with at most one floor phrase."""
    coupon = _plain(cell)
    if (fixed := _FIXED_COUPON.fullmatch(coupon)) is not None:
        return Decimal(fixed["rate"][:-1].replace("−", "-")), None, None
    spread = _SPREAD_COUPON.fullmatch(coupon)
    if spread is None or _RATE_NAME_EXCLUSIONS.search(spread["name"] or ""):
        return None, None, None
    tail = spread["tail"].strip()
    floor = _coupon_floor(tail)
    if tail and floor is None:
        return None, None, None
    rate = Decimal(spread["rate"])
    with localcontext(cp2g._EXACT):
        try:
            return None, rate if spread["unit"] == "%" else rate.scaleb(-2), floor
        except Inexact:
            return None, None, None


def _signed_or_none(cell: str) -> Decimal | None:
    try:
        with localcontext(cp2g._EXACT):
            value = _signed(cell)
            return None if value is None else +value
    except Inexact:
        return None


def _bps(cell: str) -> Decimal | None:
    bps = _signed_or_none(_BPS_UNIT.sub("", _plain(cell)))
    if bps is None:
        return None
    with localcontext(cp2g._EXACT):
        try:
            return bps.scaleb(-2)
        except Inexact:
            return None


def _bps_terms(row: dict[str, str], *, ignore_zero: bool) -> tuple[Decimal | None, Decimal | None]:
    spread_bps = _bps(row.get("Spread (bps)", ""))
    floor_bps = _bps(row.get("Floor (bps)", ""))
    if ignore_zero and not spread_bps and not floor_bps:
        return None, None
    return spread_bps, floor_bps


def _row_facility_rates(
    row: dict[str, str],
) -> tuple[_RateKind, dict[str, Decimal | None]]:
    fixed, spread, floor = _coupon_terms(row.get("Coupon or Margin", ""))
    rate_type = _plain(row.get("Rate Type", "")).casefold()
    unspecified = rate_type in ("", "-", "–", "—", "n/a") or rate_type.startswith("not ")
    if rate_type == "fixed":
        return "fixed", {"fixed_rate_pct": fixed}
    spread_bps, floor_bps = _bps_terms(
        row, ignore_zero=rate_type != "floating" and fixed is not None and spread is None
    )
    if rate_type == "floating" or spread_bps is not None or floor_bps is not None:
        return "floating", {
            "spread_pct": spread if spread_bps is None else spread_bps,
            "floor_pct": floor if floor_bps is None else floor_bps,
        }
    if unspecified and spread is not None:
        return "floating", {"spread_pct": spread, "floor_pct": floor}
    if unspecified and fixed is not None:
        return "fixed", {"fixed_rate_pct": fixed}
    return "unknown", {}


def _row_facility_terms(row: dict[str, str]) -> tuple[_RateKind, dict[str, Decimal | None]]:
    drawn = _signed_or_none(row.get("Drawn", ""))
    commitment = _signed_or_none(row.get("Commitment", ""))
    with localcontext(cp2g._EXACT):
        kind, rates = _row_facility_rates(row)
        try:
            undrawn = (
                max(commitment - drawn, Decimal(0))
                if commitment is not None and drawn is not None
                else None
            )
        except Inexact:
            undrawn = None
        if drawn is not None and drawn < 0:
            undrawn = None
    return kind, {
        "balance": _signed_or_none(row.get("Principal", "")) if drawn is None else drawn,
        "undrawn": undrawn,
        **rates,
    }


def _facility_correction(field: str, expected: Decimal | None, scale: int | None) -> str | None:
    """Format a usable debt-row figure in its original units."""
    if expected is None or expected < 0:
        return None
    text = format(expected.copy_abs(), "f")
    percent = field.endswith("_pct")
    places = 1 if scale == 1000 and not percent else 4
    if len(text.partition(".")[2]) > places:
        text = text.rstrip("0").rstrip(".")
    if percent and len(text.partition(".")[2]) > 4:
        return None
    return text


def _facility_term_issue(
    field: str, written: str | None, correction: str | None, cp1_text: str
) -> str | None:
    if written is None:
        if correction is None or Decimal(correction) == 0:
            return None
        return (
            f"states no floor_pct; its CP-1 debt row states one: write floor_pct as {correction}%"
        )
    percent = field.endswith("_pct")
    suffix = "%" if percent else ""
    stated = f"{field} {written}{suffix}"
    if correction is None:
        printed = _printed_percent if percent else _printed
        return None if printed(cp1_text, written) else f"{stated} is not printed in CP-1"
    return f"{stated} disagrees with its CP-1 debt row: write {field} as {correction}{suffix}"


def _facility_schema_issue(
    expected: dict[str, Decimal | None],
    corrections: dict[str, str | None],
    written: dict[str, str | None],
    scale: int | None,
) -> str | None:
    """When the row's figure cannot be written, do not offer it as a repair."""
    amount_pattern = _THOUSANDS if scale == 1000 else re.compile(cp2g.AMOUNT_PATTERN)
    amount = corrections.get("balance")
    if (
        written["balance"] is not None
        and amount is not None
        and not amount_pattern.fullmatch(amount)
    ):
        return (
            f"CP-1 debt row balance {amount} does not fit the facility amount format: "
            "leave the facility out"
        )
    for field, ceiling in _CEILINGS:
        if (
            field == "floor_pct"
            and written["spread_pct"] is None
            and not corrections.get("spread_pct")
        ):
            continue  # A floor alone cannot establish the floating rate for this answer.
        value = expected.get(field)
        if value is not None and value > ceiling:
            return f"CP-1 debt row {field} {value:f}% exceeds {ceiling}%: leave the facility out"
    return None


def _expiry_row_issue(
    written: dict[str, str | None], corrections: dict[str, str | None]
) -> str | None:
    balance = corrections.get("balance")
    if balance is not None and Decimal(balance) > 0:
        return (
            f"balance {written['balance']} disagrees with its CP-1 debt row: write balance as "
            f"{balance} and state `repaid` or `refinanced`: `expires` is only for a facility "
            "with nothing drawn"
        )
    return None


def _rate_kind_issue(
    kind: _RateKind, facility: Facility, corrections: dict[str, str | None]
) -> str | None:
    if kind == "fixed" and facility.spread_pct is not None:
        if fixed := corrections.get("fixed_rate_pct"):
            return (
                f"has a floating rate but its CP-1 debt row is fixed: write fixed_rate_pct as "
                f"{fixed}% and the other rate fields as null"
            )
        return (
            "has a floating rate but its CP-1 debt row is fixed: write fixed_rate_pct with the "
            "other rate fields as null, or leave the facility out"
        )
    if kind == "floating" and facility.fixed_rate_pct is not None:
        if spread := corrections.get("spread_pct"):
            issue = (
                f"has a fixed rate but its CP-1 debt row is floating: write spread_pct as "
                f"{spread}% with reference_rate, and fixed_rate_pct as null"
            )
            floor = corrections.get("floor_pct")
            return (
                f"{issue}. Also write floor_pct as {floor}%"
                if floor and Decimal(floor) > 0
                else issue
            )
        return (
            "has a fixed rate but its CP-1 debt row is floating: write spread_pct with "
            "reference_rate and fixed_rate_pct as null, or leave the facility out"
        )
    return None


def _facility_gap(name: str, terms: list[str], rows: int, unusable: bool) -> str:
    """The scope limit for terms not compared with a row, in plain words, no table id."""
    many = len(terms) > 1
    listed = ", ".join(terms[:-1]) + f" and {terms[-1]}" if many else terms[0]
    table = "Financial foundation's debt table"
    verb = "were" if many else "was"
    if unusable:
        return f"{name}: its {listed} could not be checked against {table}."
    if rows == 1:
        return (
            f"{name}: {table} gives no figure for its {listed}, "
            f"so {'they' if many else 'it'} {verb} not checked."
        )
    row = "more than one row" if rows else "no row"
    return f"{name}: {table} has {row} of that name, so its {listed} {verb} not checked."


_ASK_ONE = (
    "Write the amount CP-1 gives as available for this facility, after letters of credit and "
    "other limits, or null if it gives none or base undrawn does not count the facility."
)


def _undrawn_issue(term: str, row: Decimal, cp1_text: str) -> str | None:
    """A facility's undrawn is at most its debt row's commitment less drawn; a lower amount, other
    than 0, must be printed in CP-1."""
    value = Decimal(term)
    if value > row:
        return (
            f"undrawn {term} is more than its commitment less drawn, {_plain_amount(row)}, in "
            f"CP-1's debt table. {_ASK_ONE}"
        )
    if 0 < value < row and not _printed(cp1_text, term):
        return f"undrawn {term} is not printed in CP-1. {_ASK_ONE}"
    return None


def _field_issue(
    field: str, term: str | None, value: Decimal | None, correction: str | None, cp1_text: str
) -> str | None:
    if field == "undrawn" and value is not None and term is not None:
        return _undrawn_issue(term, value, cp1_text)
    return _facility_term_issue(field, term, correction, cp1_text)


def _facility_rows(
    facilities: tuple[Facility, ...], rows: dict[str, list[dict[str, str]]]
) -> list[tuple[list[dict[str, str]], _RateKind, dict[str, Decimal | None]]]:
    """Each facility's matching debt rows, and the one row's rate kind and terms when it is the
    only match (the row's `undrawn` is its commitment less drawn, 0 if over-drawn)."""
    matched = [
        rows.get(_facility_key(f.name), []) if f.treatment is not None else [] for f in facilities
    ]
    return [(m, *(_row_facility_terms(m[0]) if len(m) == 1 else ("unknown", {}))) for m in matched]


def _check_facility_terms(
    facilities: tuple[Facility, ...],
    cp1_text: str,
    stated: dict[str, str],
    rows: dict[str, list[dict[str, str]]],
    scale: int | None,
) -> list[str]:
    limits: list[str] = []
    refusals: list[str] = []
    for number, (facility, (matches, kind, expected)) in enumerate(
        zip(facilities, _facility_rows(facilities, rows), strict=True), 1
    ):
        written: dict[str, str | None] = {
            field: stated.get(f"facility {number} {field}", getattr(facility, field))
            for field in _FACILITY_TERMS
        }
        corrections = {
            field: _facility_correction(field, value, scale) for field, value in expected.items()
        }
        issue = _facility_schema_issue(expected, corrections, written, scale)
        if not issue and facility.treatment == "expires":
            issue = _expiry_row_issue(written, corrections)
        if not issue:
            issue = _rate_kind_issue(kind, facility, corrections)
        if issue:
            refusals.append(f"facility {facility.name} {issue}")
            continue
        missing: list[str] = []
        unusable = False
        for field, label in _FACILITY_TERMS.items():
            term = written[field]
            if term is None and (field != "floor_pct" or facility.spread_pct is None):
                continue
            value = expected.get(field)
            if value is not None and term is not None and Decimal(term) == value:
                continue  # The handoff already supplied this value and passed schema validation.
            correction = corrections.get(field)
            if issue := _field_issue(field, term, value, correction, cp1_text):
                refusals.append(f"facility {facility.name} {issue}")
                if facility.treatment is None:
                    break  # legacy validation reports the first unprinted term
            if correction is None and (term is not None or value is not None):
                missing.append(label)
                unusable |= value is not None
        if facility.treatment is not None and missing:
            limits.append(_facility_gap(facility.name, missing, len(matches), unusable))
    if refusals:
        raise ValueError(f"CP-2G: {'; '.join(refusals)}")
    return limits


def _maturity_date(cell: str) -> date | None:
    """Read a full calendar day, without assuming a day for a partial maturity."""
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", cell):
        return None
    try:
        return date.fromisoformat(cell)
    except ValueError:
        return None


def _omitted_maturity_limits(
    rows: dict[str, list[dict[str, str]]],
    facilities: tuple[Facility, ...],
    start: date,
    end: date,
) -> list[str]:
    """Disclose debt-table maturities missing from the facility schedule."""
    stated = {_facility_key(facility.name) for facility in facilities}
    limits: list[str] = []
    undated: list[str] = []
    for key, instruments in rows.items():
        if key in stated:
            continue
        for row in instruments:
            maturity = _plain(row.get("Maturity", ""))
            if maturity.casefold() == "not applicable":
                continue
            name = _plain(row["Instrument"])
            due = _maturity_date(maturity)
            if due is not None:
                if due <= end:
                    when = "before the forecast" if due < start else "inside the forecast"
                    limits.append(
                        f"{name} matures on {due}, {when}, and is not a stated facility: "
                        "its debt is not repaid here, and no undrawn amount of it is removed "
                        "from accessible liquidity."
                    )
                continue
            year = re.match(r"([0-9]{4})\b", maturity)
            if year is None or int(year[1]) <= end.year:
                undated.append(name)
    if undated:
        names = ", ".join(undated[:-1]) + f" and {undated[-1]}" if len(undated) > 1 else undated[0]
        subject = "they mature" if len(undated) > 1 else "it matures"
        limits.append(
            f"Financial foundation's debt table gives no readable maturity date for {names}, "
            f"so it was not checked whether {subject} inside the forecast."
        )
    return limits


def _check_facilities(
    inputs: ForecastInputs, facilities: tuple[Facility, ...], cp1_text: str, stated: dict[str, str]
) -> list[str]:
    """Validate facility currency, terms and schedule, returning any gaps in row evidence."""
    code = _facility_currency(inputs, cp1_text)
    _check_facility_currencies(facilities, cp1_text, code)
    rows = _facility_term_rows(cp1_text) if any(f.treatment for f in facilities) else {}
    limits = _check_facility_terms(facilities, cp1_text, stated, rows, inputs.scale)
    debt = inputs.base["debt"].amount
    divided = f", in {code} millions after dividing by scale 1000" if inputs.scale == 1000 else ""
    spans = _spans(inputs)
    plan = schedule(facilities, spans)
    _check_undrawn(inputs, facilities, stated, spans)
    if debt is not None:
        with localcontext(cp2g._EXACT):
            total = sum((Decimal(f.balance) for f in facilities), Decimal(0))
            too_much = total > Decimal("1.25") * Decimal(debt)
            repaid = sum((r for _, r in plan.totals()), Decimal(0))
            over_debt = repaid > Decimal(debt)
        if too_much:
            raise ValueError(
                f"CP-2G: facility balances total {format(total, 'f')}, more than 1.25 times base "
                f"debt {debt}{divided}; check the unit"
            )
        if over_debt:
            raise ValueError(
                f"CP-2G: scheduled repayments total {_plain_amount(repaid)}, more than base debt "
                f"{_plain_amount(Decimal(debt))}{divided}"
            )
    for name in ("upside_drivers", "downside_drivers"):
        case: CaseDrivers | None = getattr(inputs, name)
        if case is not None and case.debt_repayment is not None:
            raise ValueError(
                f"CP-2G: {name} states debt_repayment, which is not used when facilities are stated"
            )
    return limits + _omitted_maturity_limits(rows, facilities, spans[0][0], spans[-1][1])


def _spans(inputs: ForecastInputs) -> list[tuple[date, date]]:
    return [(date.fromisoformat(s.start), date.fromisoformat(s.end)) for s in inputs.years]


def _check_undrawn(
    inputs: ForecastInputs,
    facilities: tuple[Facility, ...],
    stated: dict[str, str],
    spans: list[tuple[date, date]],
) -> None:
    """The facilities that leave inside the forecast total at most base undrawn, each amount and
    base undrawn allowed half of its last written place (in the block's unit) for rounding. Only
    amounts above 0 count, in the total and in the allowance; a total above base undrawn is
    refused when it reaches base plus the allowance, and any amount above 0 when base is 0."""
    amount = inputs.base["undrawn"].amount
    texts = [
        stated.get(f"facility {number} undrawn", f.undrawn)
        for number, f in enumerate(facilities, 1)
        if f.treatment in ("repaid", "expires")
        and f.undrawn is not None
        and Decimal(stated.get(f"facility {number} undrawn", f.undrawn)) > 0
        and f.maturity is not None
        and year_index(date.fromisoformat(f.maturity), spans) is not None
    ]
    if amount is None or not texts:
        return
    base_text = stated.get("base undrawn", amount)
    with localcontext(cp2g._EXACT):
        total = sum((Decimal(t) for t in texts), Decimal(0))
        half = sum(
            (
                Decimal(5).scaleb(int(Decimal(t).as_tuple().exponent) - 1)
                for t in [base_text, *texts]
            ),
            Decimal(0),
        )
        base = Decimal(base_text)
    if total > base and (base == 0 or total >= base + half):
        raise ValueError(
            f"CP-2G: the facilities that leave have undrawn amounts totalling "
            f"{_plain_amount(total)}, more than base undrawn {_plain_amount(base)}. "
            "Write the amount CP-1 gives as available for each, after letters of credit and "
            "other limits, or null where it gives none or base undrawn does not count the "
            "facility."
        )


def _cp1_currency(cp1_text: str) -> str | None:
    """The ISO 4217 code of CP-1's money unit (`US$m` is USD, `GBPm` is GBP), or None when CP-1
    states no single currency in its statements."""
    unit = money_unit(cp1_text)
    if unit is None:
        return None
    return "USD" if unit == "US$m" else unit.removesuffix("m")


def _facility_currency(inputs: ForecastInputs, cp1_text: str) -> str:
    """The currency the facilities are checked against: the block's `currency` (refused in `parse`
    when it is not CP-1's), else CP-1's money unit's. Where CP-1 states none either, the block
    cannot be read as USD against a T4.18 that is not in one known currency: that block is refused
    and asked to state `currency`; a T4.18 in one known currency is that currency, and none is USD
    (`UNSTATED_CURRENCY`, as before)."""
    if inputs.currency is not None:
        return inputs.currency
    run = _cp1_currency(cp1_text)
    if run is not None:
        return run
    codes = {currency for _, currency in _t418_rows(cp1_text)}
    if not codes:
        return UNSTATED_CURRENCY
    only = next(iter(codes)) if len(codes) == 1 else None
    if only is not None:
        return only
    raise ValueError(
        "CP-2G: the block states no `currency`, CP-1's statements state no single currency, and "
        "T4.18 holds instruments not in one known currency; state `currency` as the three-letter "
        "code of the currency CP-1 reports its figures in"
    )


# CP-1's own T4.18 row (REF_CP-1_STEPS step 6, when carrying values are not disclosed): not an
# instrument, so its `Currency` cell says `Not applicable` and must not decide the table's mode.
_FINANCING_ADJUSTMENT = "financing cost adjustment"


def _t418_rows(cp1_text: str) -> list[tuple[str, str | None]]:
    """Each row of CP-1's T4.18 (a table with `Instrument` and `Currency` columns): its instrument
    name as compared (trimmed, emphasis removed, casefolded) and the ISO 4217 code its `Currency`
    cell states, or None when the cell states no single code. The method's `Financing cost
    adjustment` row is not an instrument and is left out."""
    found: list[tuple[str, str | None]] = []
    for header, *rows in _tables(cp1_text):
        labels = [_plain(cell) for cell in header]
        if "Instrument" not in labels or "Currency" not in labels:
            continue
        at, currency = labels.index("Instrument"), labels.index("Currency")
        found += [
            (_facility_key(row[at]), currency_of(row[currency]))
            for row in rows
            if len(row) > max(at, currency) and _facility_key(row[at]) != _FINANCING_ADJUSTMENT
        ]
    return found


_LEAVE_OUT = (
    "leave it out of `facilities`: its debt stays in base debt at the `interest_rate` driver"
)


def _currency_refusal(name: str, rows: list[tuple[str, str | None]], code: str) -> str:
    """Why a facility is not one T4.18 prints in the block's currency, and what to do instead."""
    key = _facility_key(name)
    stated = [currency for row_name, currency in rows if row_name == key]
    if stated and stated[0] is not None:
        return (
            f"CP-2G: facility `{name}` is in `{stated[0]}` in CP-1's T4.18, not the run's "
            f"`{code}`; {_LEAVE_OUT}"
        )
    why = (
        "its T4.18 `Currency` cell gives no ISO 4217 code"
        if stated
        else "no T4.18 `Instrument` is named exactly so"
    )
    return (
        f"CP-2G: facility `{name}` is not an instrument CP-1's T4.18 prints in `{code}` ({why}), "
        "and T4.18 holds an instrument in another currency or in none it states; copy its name "
        f"exactly as T4.18's `Instrument` prints it, or {_LEAVE_OUT}"
    )


def _check_facility_currencies(facilities: tuple[Facility, ...], cp1_text: str, code: str) -> None:
    """Where any T4.18 row's `Currency` does not read as the block's currency (another code, or no
    single code), T4.18 prints amounts in another currency (docs/rulings/2026-11-16-reporting-
    currency-from-sources.md), so every facility must be an instrument T4.18 prints in the block's
    currency, its name copied exactly (trimmed, emphasis removed, ignoring case); any other is
    refused, named, and left to base debt at the `interest_rate` driver (PR 46 review M1). Where
    every row reads as the block's currency, or CP-1 has no T4.18, nothing is refused here."""
    rows = _t418_rows(cp1_text)
    if all(currency == code for _, currency in rows):
        return
    own = {name for name, currency in rows if currency == code}
    for facility in facilities:
        if _facility_key(facility.name) not in own:
            raise ValueError(_currency_refusal(facility.name, rows, code))


_FACILITY_YEAR = ("opening", "rate", "interest", "repaid", "closing")
FACILITY_LIMIT = (
    "Cash interest on the stated facilities and scheduled repayment are computed from the "
    "facility terms the Forward credit model stated; the analyst's repayment assumption is not "
    "used."
)


def _cell(value: cp2g.Val) -> dict[str, str | None]:
    amount = None if value.amount is None else format(value.amount, "f")
    return {"amount": amount, "reason": value.reason}


NEGATIVE_CASH = "Not calculable: cash is negative before funding"
_NET_OF_CASH = ("net_debt", "net_leverage", "liquidity")


def _published(year: cp2g.Year) -> dict[str, dict[str, str | None]]:
    """A forecast year's cells as published. Negative closing cash is an unfunded gap, not cash:
    netting it against debt or adding undrawn facilities to it states figures the module calls
    not calculable, so those three are published missing. Unstated split lines are omitted so
    earlier forecasts retain their exact bytes."""
    cash = year.closing_cash.amount
    gap = cash is not None and cash < 0
    return {
        f.name: _cell(cp2g.Val(None, NEGATIVE_CASH) if gap and f.name in _NET_OF_CASH else value)
        for f in fields(cp2g.Year)
        for value in (getattr(year, f.name),)
        if value is not None
    }


def _stated(key: str, case: CaseDrivers | None) -> dict[str, object]:
    return {} if case is None else {key: case.model_dump(mode="json", exclude_none=True)}


def _written_forecast(inputs: ForecastInputs) -> dict[str, object]:
    if inputs.forecast_lines is None:
        return {}
    size = "thousands" if inputs.scale == 1000 else "millions"
    stated = WrittenForecast(unit=f"{inputs.currency} {size}", years=inputs.forecast_lines)
    return {"written_forecast": stated.model_dump(mode="json")}


def _plain_amount(amount: Decimal) -> str:
    return format(amount.normalize(), "f")


def _facility_detail(
    inputs: ForecastInputs, facilities: tuple[Facility, ...], plan: Schedule, cp1_text: str
) -> tuple[dict[str, object], list[str]]:
    """The published facility keys and the three appended scope limits."""
    per_facility = [
        {
            "name": facility.name,
            "years": [
                {"year": span.year, **{k: format(getattr(y, k), "f") for k in _FACILITY_YEAR}}
                for span, y in zip(inputs.years, row, strict=True)
            ],
        }
        for facility, row in zip(facilities, plan.rows, strict=True)
    ]
    debt = inputs.base["debt"]
    with localcontext(cp2g._EXACT):
        unallocated = (
            None
            if debt.amount is None
            else Decimal(debt.amount) - sum((Decimal(f.balance) for f in facilities), Decimal(0))
        )
    limits = [FACILITY_LIMIT]
    if unallocated is None:
        limits.append("Base debt is missing, so debt outside the stated facilities is not known.")
    elif unallocated > 0:
        limits.append(
            f"Debt of {_plain_amount(unallocated)} is not in a stated facility; it bears interest "
            "at the analyst's assumed rate and is not repaid in this forecast."
        )
    elif unallocated < 0:
        limits.append(
            f"Stated facility balances exceed base debt by {_plain_amount(-unallocated)}; "
            "interest is computed on the stated balances."
        )
    limits.extend(_maturity_limits(inputs, facilities, cp1_text))
    return {
        "facilities": [f.model_dump(mode="json", exclude=_unstated(f)) for f in facilities],
        "facility_schedule": per_facility,
        "unallocated_debt": {
            "amount": None if unallocated is None else format(unallocated, "f"),
            "reason": debt.reason if unallocated is None else None,
        },
    }, limits


def _unstated(facility: Facility) -> set[str]:
    """The D659 keys a facility does not state, left out of what is published (byte-identity)."""
    return {key for key in ("treatment", "undrawn") if getattr(facility, key) is None}


def _maturity_limits(
    inputs: ForecastInputs, facilities: tuple[Facility, ...], cp1_text: str
) -> list[str]:
    spans = _spans(inputs)
    has_base_undrawn = inputs.base["undrawn"].amount is not None
    debt_rows = _facility_rows(facilities, _facility_term_rows(cp1_text))
    limits: list[str] = []
    for facility, (_, _, expected) in zip(facilities, debt_rows, strict=True):
        if facility.maturity is None:
            continue
        due = date.fromisoformat(facility.maturity)
        index = year_index(due, spans)
        if index is not None:
            before = due < spans[0][0]
            row = expected.get("undrawn")
            with localcontext(cp2g._EXACT):  # the row is in the block's unit, the line in millions
                in_millions = None if row is None else row / (inputs.scale or 1)
            limits.append(
                _maturity_limit(
                    facility, inputs.years[index].year, before, has_base_undrawn, in_millions
                )
            )
    return limits


def _maturity_limit(
    facility: Facility, year: int, before: bool, has_base_undrawn: bool, row: Decimal | None
) -> str:
    name, due = facility.name, facility.maturity
    if facility.treatment == "repaid":
        stem = (
            f"{name} is repaid at maturity {due} (FY{year}), as the forward credit model states; "
            "that year bears a full year's interest"
        )
        return _maturity_liquidity_limit(stem, facility, year, has_base_undrawn, row)
    if facility.treatment == "expires":
        return _maturity_liquidity_limit(
            f"{name} expires on {due}", facility, year, has_base_undrawn, row
        )
    if facility.treatment == "refinanced":
        when = (
            f"has a stated maturity of {due}, before the forecast"
            if before
            else (f"matures in FY{year}")
        )
        return (
            f"{name} {when} and is refinanced, as the forward credit model states; "
            "its balance is carried."
        )
    if before:
        return (
            f"{name} has a stated maturity of {due}, before the "
            "forecast; it is assumed refinanced and no repayment at maturity is modelled."
        )
    return (
        f"{name} matures in FY{year} and is assumed refinanced; "
        "no repayment at maturity is modelled."
    )


def _maturity_liquidity_limit(
    stem: str, facility: Facility, year: int, has_base_undrawn: bool, row: Decimal | None
) -> str:
    """The facility's sentence, then (base undrawn stated, a readable debt row with something
    undrawn, or 0 stated with no readable row) what the amount removed rests on: the full row,
    less, or nothing. `row` None is no readable row; 0 is nothing undrawn, without a sentence."""
    if facility.undrawn is None:
        return (
            f"{stem}. No undrawn commitment is stated for it, "
            "so none is removed from accessible liquidity."
        )
    undrawn = Decimal(facility.undrawn)
    unread_zero = row is None and undrawn == 0
    sentence = (
        _row_sentence(undrawn, row)
        if has_base_undrawn and (unread_zero or (row is not None and row > 0))
        else ""
    )
    if undrawn == 0:
        return f"{stem}.{sentence}"
    amount = _plain_amount(undrawn)
    if not has_base_undrawn:
        return (
            f"{stem}. Its undrawn {amount} is not deducted, because the base undrawn is not stated."
        )
    wording = "; its" if facility.treatment == "expires" else ". Its"
    return (
        f"{stem}{wording} undrawn {amount} leaves accessible liquidity from the end of "
        f"FY{year}.{sentence}"
    )


def _row_sentence(undrawn: Decimal, row: Decimal | None) -> str:
    """What the amount removed rests on, against the debt row's commitment less drawn; with no
    readable row (None), only the sentence for a stated 0."""
    if row is None:
        return (
            " The forward credit model states nothing undrawn for it, so none is removed from "
            "accessible liquidity."
        )
    shown = _plain_amount(row)
    if undrawn == 0:
        return (
            " The forward credit model states nothing undrawn for it, so none is removed from "
            f"accessible liquidity. Its commitment less what is drawn is {shown}; if the starting "
            "liquidity counts any of that, too little is removed."
        )
    if undrawn == row:
        return (
            " That is its full commitment less what is drawn. If letters of credit or other "
            "limits reduce what can be borrowed, or the starting liquidity does not count this "
            "facility, too much is removed."
        )
    return (
        f" Its commitment less what is drawn is {shown}. Letters of credit or other limits may "
        f"explain the difference; if {_plain_amount(undrawn)} is not the amount the starting "
        "liquidity counts for it, the wrong amount is removed."
    )


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _json(document: object) -> bytes:
    return (json.dumps(document, indent=2, sort_keys=True) + "\n").encode()


def _unallocated(debt: Decimal | None, facilities: tuple[Facility, ...] | None) -> Decimal | None:
    """Base debt not in a stated facility, when known and positive; else None."""
    if debt is None or facilities is None:
        return None
    with localcontext(cp2g._EXACT):
        rest = Decimal(debt) - sum((Decimal(f.balance) for f in facilities), Decimal(0))
    return rest if rest > 0 else None


def _with_remainder(
    totals: tuple[tuple[Decimal, Decimal], ...] | None,
    remainder: Decimal | None,
    rate: cp2g.Triple,
) -> tuple[tuple[Decimal, Decimal], ...] | None:
    """The schedule's pairs with the unallocated debt's interest at the case's own rate added;
    it is not repaid."""
    if totals is None or remainder is None:
        return totals
    with localcontext(cp2g._EXACT):
        return tuple(
            (i + remainder * r, repaid) for (i, repaid), r in zip(totals, rate, strict=True)
        )


def base_operands(inputs: ForecastInputs) -> cp2g.Operands:
    """The base operands as CP-2G reads them; a missing amount stays `None` with its reason.
    The one build, shared by publication and by acceptance's `reported_forecast_years`."""
    return cp2g.Operands(
        **{
            key: cp2g.Val(None if o.amount is None else Decimal(o.amount), o.reason)
            for key, o in inputs.base.items()
        }
    )


def _computed(
    inputs: ForecastInputs,
) -> tuple[cp2g.Operands, dict[str, cp2g.CaseForecast], Schedule | None]:
    """Every case the inputs state, computed: what is published and what acceptance reconciles
    CP-2G's written ratios with."""
    operands = base_operands(inputs)
    # Owner ruling docs/rulings/2026-11-13-downside-follows-forward-model.md (reverses the owner
    # ruling of 2026-11-10, which kept CP-2A's shock on base drivers): the stress case is the shock
    # over the forward model's own downside drivers, or over the base drivers when it sets none.
    base = inputs.base_drivers
    stress_basis = base if inputs.downside_drivers is None else inputs.downside_drivers.over(base)
    cases: dict[str, tuple[cp2g.BaseDrivers, tuple[Decimal, Decimal] | None]] = {
        "REFERENCE": (base, None)
    }
    if inputs.upside_drivers is not None:
        cases["UPSIDE"] = (inputs.upside_drivers.over(base), None)
    if inputs.downside_drivers is not None:
        cases["DOWNSIDE_DRIVERS"] = (stress_basis, None)
    if inputs.downside_shock is not None:
        shock = inputs.downside_shock
        cases["DOWNSIDE"] = (
            stress_basis,
            (Decimal(shock.ebitda_decline), Decimal(shock.rate_increase)),
        )
    plan = None if inputs.facilities is None else schedule(inputs.facilities, _spans(inputs))
    removed = None if plan is None or not any(plan.removed_undrawn) else plan.removed_undrawn
    totals = None if plan is None else plan.totals()
    remainder = _unallocated(operands.debt.amount, inputs.facilities)
    results = {}
    for case, (submitted, shock_pair) in cases.items():
        drivers = cp2g.Drivers.from_submission(submitted)
        results[case] = cp2g.forecast(
            operands=operands,
            drivers=drivers,
            shock=shock_pair,
            schedule=_with_remainder(totals, remainder, drivers.interest_rate),
            undrawn_removed=removed,
        )
    return operands, results, plan


def calculated_cases(text: str) -> dict[str, list[dict[str, dict[str, str | None]]]]:
    """Each case's years as `model_files` would publish their cells, from CP-2G's inputs block
    alone; ValueError when the block supports no calculation (a declined forecast included).
    The checks of the block against CP-1 are `parse`'s."""
    inputs, stated = _stated_block(text, "CP-2G", False)
    if inputs.facilities is not None:
        _check_undrawn(inputs, inputs.facilities, stated, _spans(inputs))
    _, results, _ = _computed(inputs)
    return {case: [_published(y) for y in result.years] for case, result in results.items()}


def stated_rate_base(text: str) -> str | None:
    """The block's `rate_increase_base` as the module wrote it, in the block's own unit; None
    when the block states no shock or no base. ValueError as for any unreadable block."""
    inputs, stated = _stated_block(text, "CP-2G", False)
    shock = inputs.downside_shock
    if shock is None or shock.rate_increase_base is None:
        return None
    return stated.get(_SHOCK_BASE_SLOT, shock.rate_increase_base)


def require_layer1_scale(cp1: bytes) -> None:
    """Require an explicit scale for fresh CP-1 acceptance and forecast publication.

    Kept outside `parse` and `model_files` so existing deliveries can still re-derive.
    """
    inputs, _ = _stated_block(cp1.decode("utf-8"), "CP-1", False)
    if inputs.scale is None:
        raise ValueError(
            "the forecast inputs state no `scale` or `currency`, so it is unknown whether their "
            "amounts are millions or thousands"
        )


def _require_layer1_decline(document: dict[str, object]) -> None:
    drivers = document.get("base_drivers")
    if (
        not isinstance(drivers, dict)
        or set(drivers) != set(cp2g.DRIVERS)
        or not all(
            isinstance(driver, dict) and driver.get("values") == [None, None, None]
            for driver in drivers.values()
        )
    ):
        raise ValueError("a layer-1 decline needs all seven drivers with three nulls each")
    limits = document.get("scope_limits")
    if (
        not isinstance(limits, list)
        or not limits
        or not all(isinstance(limit, str) and limit.strip() for limit in limits)
    ):
        raise ValueError("a layer-1 decline needs at least one non-blank reason in scope_limits")
    if any(
        document.get(key) is not None
        for key in ("downside_shock", "upside_drivers", "downside_drivers", "facilities")
    ):
        raise ValueError("a layer-1 decline leaves the shock, cases and facilities null")


def require_layer1_acceptance(text: str) -> None:
    """Require publishable inputs or a complete, explained decline for fresh CP-1 handoffs."""
    try:
        parse(text, text, source="CP-1")
    except _Layer1Declined as error:
        _require_layer1_decline(error.document)
    else:
        require_layer1_scale(text.encode("utf-8"))


def model_files(
    cp1: bytes,
    handoff: bytes,
    source: str = "CP-2G",
    *,
    history: bool = False,
    check_rows: bool = True,
) -> dict[str, bytes]:
    """The five files `credit_os/cashflow.py` reads for a model, from the CP-1 handoff and the
    forecast source's (CP-2G's, or CP-1's own for a layer-1 forecast: then `handoff` is `cp1`).
    A `cpos-forecast-inputs/2` CP-2G block is published only if its base and the handoff's own
    Base and Downside rows agree with what it computes (D-A4, D659): ValueError otherwise, naming
    the cause. `check_rows=False` skips that, for acceptance, which sends the module back instead.
    A /1 block is not checked."""
    cp1_text = cp1.decode("utf-8")
    # Parsed once when the history will read it too (`parse` and `history` share the one parse).
    tables = _tables(cp1_text) if history else None
    inputs, evidence_limits = _parse(handoff.decode("utf-8"), cp1_text, source, False, tables)
    currency = inputs.currency or _cp1_currency(cp1.decode("utf-8")) or UNSTATED_CURRENCY
    operands, results, plan = _computed(inputs)
    facilities = inputs.facilities
    publish_v2 = check_rows and source == "CP-2G" and inputs.schema_version == SCHEMA_VERSION_V2
    if publish_v2:
        _withhold_unless_agreed(handoff.decode("utf-8"), inputs, results)
    outputs = {
        case: {
            "years": [
                {
                    "year": span.year,
                    "planning_start": span.start,
                    "planning_end": span.end,
                    **_published(year),
                }
                for span, year in zip(inputs.years, result.years, strict=True)
            ]
        }
        for case, result in results.items()
    }
    detail, limits = (
        ({}, [])
        if facilities is None or plan is None
        else _facility_detail(inputs, facilities, plan, cp1_text)
    )
    if publish_v2 and facilities is None and NO_FACILITY_LIMIT not in inputs.scope_limits:
        limits.append(NO_FACILITY_LIMIT)
    exact = _json(
        {
            "schema_version": "cpos-forecast-exact/1",
            "consumed": {
                "CP-1.md": _sha(cp1),
                **({"CP-2G.md": _sha(handoff)} if source == "CP-2G" else {}),
            },
            "base": {key: _cell(value) for key, value in operands.items()},
            "reference_drivers": inputs.base_drivers.model_dump(mode="json"),
            "downside_shock": None
            if inputs.downside_shock is None
            else inputs.downside_shock.model_dump(mode="json", exclude_none=True),
            # Written only when stated, so a delivery made before cases existed re-derives
            # byte for byte.
            **_stated("upside_drivers", inputs.upside_drivers),
            **_stated("downside_drivers", inputs.downside_drivers),
            # Written only when the shock was applied over downside drivers, so a block without
            # either is byte for byte what it was.
            **(
                {"downside_basis": "downside_drivers"}
                if inputs.downside_shock is not None and inputs.downside_drivers is not None
                else {}
            ),
            "outputs": outputs,
            **_written_forecast(inputs),
            **detail,
            # Written only when the block states `scale`, so a block without it is byte for byte
            # what it was.
            **(
                {}
                if inputs.scale is None
                else {
                    "scale": inputs.scale,
                    "units": f"{currency} millions",
                }
            ),
            "scope_limits": [
                _publication_limit(source, inputs),
                *(
                    [scale_limit(currency, written=inputs.forecast_lines is not None)]
                    if inputs.scale == 1000
                    else []
                ),
                *inputs.scope_limits,
                *limits,
                *evidence_limits,
            ],
        }
    )
    # Imported here: cpos_periods imports this module's helpers at module level.
    from deploy_workflow.owners.cpos_periods import Cp1Tables, named_operands, period_tables
    from deploy_workflow.owners.cpos_periods import history as period_history

    named = named_operands(inputs)
    calculation = _json(
        {
            "schema_version": "cpos-model/1",
            "annual_periods": [],
            "values": {},
            # Written only when asked, so a delivery made before it re-derives byte for byte.
            **(
                {
                    "history": period_history(
                        Cp1Tables(tables or [], period_tables(cp1_text)),
                        operands,
                        named=named,
                        forecast_year=inputs.years[0].year,
                        scale=inputs.scale or 1,
                    )
                }
                if history
                else {}
            ),
            "forecast_exact_file": "forecast_exact.json",
            "forecast_exact_sha256": _sha(exact),
        }
    )
    return {
        "annual.md": cp1,
        "forecast.md": handoff,
        "forecast_exact.json": exact,
        "calculation.json": calculation,
        "quarter.md": b"No quarter handoff in this run.\n",
    }


def _withhold_unless_agreed(
    handoff: str, inputs: ForecastInputs, results: dict[str, cp2g.CaseForecast]
) -> None:
    problems = withhold_problems(
        handoff,
        Block(
            tuple(span.year for span in inputs.years),
            Unit(inputs.currency, inputs.scale or 1),
            inputs.downside_shock is not None,
            stated_rate_base(handoff),
        ),
        {c: [_published(y) for y in r.years] for c, r in results.items()},
    )
    if problems:
        raise ValueError(f"the forecast is withheld: {'; '.join(problems)}")


def _publication_limit(source: str, inputs: ForecastInputs) -> str:
    if inputs.forecast_lines is not None:
        return WRITTEN_LIMIT
    return LIMIT if source == "CP-2G" else LAYER1_LIMIT
