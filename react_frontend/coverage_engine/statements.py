"""Extract Coverage statement cells and calculate ratios on comparable operands."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, localcontext
from typing import Any, Literal, NamedTuple, TypedDict, Unpack

from deploy_workflow.credit_os.source import sections_of, valid_date
from deploy_workflow.owners import cpos_forecast
from deploy_workflow.prose_checks import ISO_4217
from react_frontend.coverage_periods import NOT_GROUPED, label_kind, match_label

# Account ids followed by the alternative headings that can supply them.
_ACCOUNT_ROWS = (
    ("revenue", "net sales", "total revenue"),
    ("sga", "selling and administrative expenses", "sg&a"),
    ("rd", "research and development", "r&d"),
    ("ebit", "operating income", "income from operations"),
    ("ebitda_reported", "ebitda (reported)", "reported ebitda"),
    ("ebitda_adjusted", "ebitda (adjusted)", "adjusted ebitda", "ebitda as defined"),
    ("cfo", "net cash from operating activities", "operating cash flow"),
    ("capex", "capital expenditures"),
    ("fcf", "free cash flow", "levered free cash flow"),
    ("cash", "cash & equivalents", "cash and cash equivalents"),
    ("total_debt", "gross debt"),
    ("cash_interest", "cash interest paid"),
)
_ACCOUNT_BY_NAME = {
    heading: account
    for account, *aliases in _ACCOUNT_ROWS
    for heading in (account.replace("_", " "), *aliases)
}
_UNALIASED = ("gross_profit", "net_income", "net_debt", "total_equity", "total_assets")
_ACCOUNT_BY_NAME.update({account.replace("_", " "): account for account in _UNALIASED})
_NOTE_KEYS = ("limitations", "note", "basis", "basis and limitation")
_BLANK_NOTES = frozenset({"", "-", "–", "n/a", "none", "null"})
# Metric | numerator | denominator | output unit | explicitly equivalent register names.
_RATIO_ROWS = """gross_margin|gross_profit|revenue|%|gross margin|gross profit / revenue
ebit_margin|ebit|revenue|%|ebit margin|operating margin|ebit / revenue
ebitda_margin|ebitda_reported|revenue|%|ebitda margin|ebitda / revenue
net_margin|net_income|revenue|%|net margin|net income / revenue|net income margin
sga_pct|sga|revenue|%|sg&a %|sg&a / revenue|sg&a % of revenue
rd_pct|rd|revenue|%|r&d %|r&d / revenue|r&d % of revenue
capex_pct|capex|revenue|%|capex %|capex / revenue|capex % of revenue
fcf_margin|fcf|revenue|%|fcf margin|fcf / revenue
fcf_conversion|fcf|ebitda_reported|%|fcf conversion|fcf / ebitda|free cash flow conversion
revenue_growth|||%|revenue growth|revenue yoy growth|revenue year-over-year growth
debt_to_cap|total_debt|total_equity|%|debt / cap|debt to capital
total_debt_to_ebitda|total_debt|ebitda_reported|x|total debt / ebitda|gross leverage
net_debt_to_ebitda|net_debt|ebitda_reported|x|net debt / ebitda|net leverage
ebitda_to_cash_interest|ebitda_reported|cash_interest|x|ebitda / cash interest""".splitlines()
_RATIOS = {
    metric: (numerator, denominator, unit, names)
    for metric, numerator, denominator, unit, *names in (row.split("|") for row in _RATIO_ROWS)
}
RATIO_METRICS = tuple(_RATIOS)
# Owner ruling 2026-12-06: leverage and coverage multiples are read only as stated in T4.9;
# when unstated they are an explicit gap, never computed from statement lines.
_STATED_ONLY = frozenset({"total_debt_to_ebitda", "net_debt_to_ebitda", "ebitda_to_cash_interest"})
_STATED_ONLY_GAP = "Not stated in the calculation register"
_RATIO_BY_NAME = {name: metric for metric, (_, _, _, names) in _RATIOS.items() for name in names}
_RATIO_BY_NAME["revenue growth yoy"] = "revenue_growth"
_RATIO_BY_NAME["interest cover"] = "ebitda_to_cash_interest"
_RATIO_BY_NAME["interest coverage"] = "ebitda_to_cash_interest"
_STATEMENTS = {
    "t4.4 income statement": "T4.4",
    "t4.5 cash flow statement": "T4.5",
    "t4.6 balance sheet": "T4.6",
    "t4.9 calculation register": "T4.9",
    "coverage data": "Coverage data",
    "net debt data": "Net debt data",
}
_PERIOD_TABLES = {"period table", "t4.2 entity period key"}
_PERIOD_COLUMNS = ["period", "start", "end"]
_RATIO_COLUMNS = {"T4.9": ("metric name", "calculated value"), "Coverage data": ("field", "value")}
_VALUE_UNIT = re.compile(r"(calculated value|value)\s*\(?(%|percent(?:age)?|fraction|ratio)\)?")
_PRIMARY = {"T4.4", "T4.5", "T4.6", "Net debt data"}
_SCALE = {"k": "thousands", "m": "millions", "mm": "millions", "mn": "millions", "bn": "billions"}
_SCALE.update({name: name for name in ("thousands", "millions", "billions")})
_POWERS = {"thousands": 3, "millions": 6, "billions": 9}
_MONEY = re.compile(r"([A-Z]{1,3}\$?|[€£])\s*(thousands?|millions?|billions?|mm|mn|bn|m|k)?")
_CURRENCY = {"US$": "USD", "C$": "CAD", "A$": "AUD", "€": "EUR", "£": "GBP"}
_NUMBER = re.compile(r"[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|[+-]?\.\d+")
_FRACTION = r"\b(?:fraction|ratio)\b"
_PERCENT = r"\bpercent(?:age)?\b|%"
_NEGATED = re.compile(rf"\bnot\b[^.;,\n]{{0,30}}?(?:{_FRACTION}|{_PERCENT})")
_LTM_HINT = re.compile(r"\bLTM\b", re.IGNORECASE)
_LTM_QUARTER_PHRASE = re.compile(r"\bLTM\s+Q[1-4](?:\s+\d{4})?(?![A-Za-z])", re.IGNORECASE)
_PRO_FORMA_HINT = re.compile(r"\bPF(?![A-Za-z])|pro[\s-]?forma", re.IGNORECASE)
_NON_LTM_PERIOD_HINT = re.compile(
    r"\b(?:9M|PYTD|YTD|PF|FY|Q[1-4]|H[12])(?![A-Za-z])|pro[\s-]?forma", re.IGNORECASE
)
# A source cell that cites the filings an LTM is built from names their fiscal periods (a bridge
# such as "FY2025 + 9M 2026 - 9M 2025", a file name "ALSN-Q3-2026-10Q.htm"); those periods are the
# LTM's inputs, not its own period, so they are dropped before the non-LTM period scan.
_FILING_FILE = re.compile(r"\S+\.(?:html?|jsonl?|pdf|xlsx?|txt)\b", re.IGNORECASE)
_FILING_CITATION = re.compile(r"\b(?:10-[KQ]|20-F|40-F|6-K|8-K)\b[^;]*", re.IGNORECASE)
_STOCK_NUMERATOR_RATIOS = frozenset({"total_debt_to_ebitda", "net_debt_to_ebitda", "debt_to_cap"})
_CENT = Decimal("0.01")
_Cohort = tuple[str, str, str, str, str | None]
_Fields = Mapping[str, str]
_Observation = tuple[str, str, str, str]
_Stated = tuple["PhysicalCell", Decimal, str | None]


class ResolvedPeriod(NamedTuple):
    label: str
    period_kind: str
    period_start: date | None
    period_end: date
    calendar_quarter: str


@dataclass(frozen=True)
class PhysicalCell:
    issuer_key: str
    run_folder: str
    run_as_of: str
    statement_kind: str
    written_heading: str
    consolidation_basis: str
    period_label: str
    period_kind: str | None
    period_start: date | None
    period_end: date | None
    calendar_quarter: str | None
    physical_line: int
    raw_text: str
    value_decimal: Decimal | None
    gap_reason: str | None
    unit_raw: str
    unit_kind: str
    currency: str | None
    scale: str | None
    note: str | None = None
    source: str | None = None
    basis: str | None = None


@dataclass(frozen=True)
class CanonicalValue:
    account: str
    period_label: str
    value: Decimal | None
    unit_kind: str
    currency: str | None
    scale: str | None
    ambiguous: bool
    candidates: tuple[PhysicalCell, ...]
    gap_reason: str | None


@dataclass(frozen=True)
class RatioValue:
    metric: str
    period_label: str
    value: Decimal | None
    unit: str
    origin: Literal["stated", "computed", "missing"]
    note: str | None
    gap_reason: str | None
    cohort_key: _Cohort | None
    physical_cell: PhysicalCell | None = None


@dataclass(frozen=True)
class ForecastEligibility:
    eligible: bool
    source: str | None
    reason: str | None
    suppress_handoff_tables: bool


def _name(text: str) -> str:
    return " ".join(text.casefold().strip("* ").split())


def _period_kind(label: str) -> str | None:
    kind = label_kind(re.sub(r"^FQ(?=[1-4])", "Q", label.upper()))
    return "FQ" if kind == "Q" else kind


def _periods(
    tables: Sequence[tuple[str, dict[str, Any]]],
) -> tuple[dict[str, ResolvedPeriod], dict[str, str]]:
    dates: dict[str, set[tuple[date | None, date | None]]] = {}
    for heading, table in tables:
        if heading not in _PERIOD_TABLES or list(map(_name, table["headers"])) != _PERIOD_COLUMNS:
            continue
        for row in table["rows"]:
            label, start, end = (cell.strip() for cell in row["cells"])
            start_day = date.fromisoformat(start) if valid_date(start) else None
            end_day = date.fromisoformat(end) if valid_date(end) else None
            base = label.removesuffix(f" / {end}") if end_day else label
            dates.setdefault(base, set()).add((start_day, end_day))
    periods, gaps = {}, {}
    for label, pairs in dates.items():
        starts = {start for start, _ in pairs if start is not None}
        ends = {end for _, end in pairs if end is not None}
        start, end = next(iter(starts), None), next(iter(ends), None)
        if len(starts) > 1 or len(ends) > 1:
            gaps[label] = "Period table ambiguous"
        elif end is None or any(day is None for _, day in pairs):
            gaps[label] = "Period end date unresolved"
        elif (kind := _period_kind(label)) is None:
            gaps[label] = "Period kind unresolved"
        elif start and start > end:
            gaps[label] = "Period start follows period end"
        else:
            quarter = f"{end.year}-Q{(end.month + 2) // 3}"
            periods[label] = ResolvedPeriod(label, kind, start, end, quarter)
    return periods, gaps


def _unit(raw: str, stated_currency: str) -> tuple[str, str | None, str | None]:
    currency = stated_currency if stated_currency in ISO_4217 else None
    if stated_currency and currency is None:
        return "incompatible", None, None
    unit = raw.casefold()
    if unit in {"%", "pct", "percent", "percentage"}:
        return "percent", currency, None
    if unit in {"x", "×", "multiple", "multiples"}:
        return "multiple", currency, None
    match = _MONEY.fullmatch(raw)
    token, suffix = match.groups(default="") if match else ("", "")
    if (code := _CURRENCY.get(token, token)) in ISO_4217 and currency not in (None, code):
        return "incompatible", None, None
    scale_unit = suffix.casefold() if code in ISO_4217 else unit
    scale = _SCALE.get(scale_unit) or _SCALE.get(scale_unit + "s")
    if code in ISO_4217 or (currency and scale):
        return "money", currency or code, scale
    return unit or "unknown", currency, None


def _amount(raw: str, *, ratio_cell: bool) -> Decimal | None:
    text = raw.strip()
    if ratio_cell and text.endswith(("%", "x", "×")):
        text = text[:-1].rstrip()
    if text.startswith("(") and text.endswith(")"):
        text = "-" + text[1:-1].strip()
    return Decimal(text.replace(",", "")) if _NUMBER.fullmatch(text) else None


def _observations(kind: str, fields: _Fields, row: _Fields) -> Iterator[_Observation]:
    period = fields.get("period", "")
    if columns := _RATIO_COLUMNS.get(kind):
        title, measure = columns
        if period and (heading := fields.get(title)):
            for column, value in fields.items():
                unit = _VALUE_UNIT.fullmatch(column)
                if column == measure or (unit and unit[1] == measure):
                    yield heading, period, value, unit[2] if unit else ""
                    break
    elif kind == "Net debt data":
        skip = {"period", "unit", "reporting unit", "currency", "consolidation basis"}
        skip |= {"basis", "basis and limitation", "source"}
        yield from ((h, period, v, "") for h, v in row.items() if period and _name(h) not in skip)
    elif line_item := fields.get("line item") or fields.get("account"):
        yield from ((line_item, h, v, "") for h, v in row.items() if _period_kind(h))


def _in_scale(value: Decimal | None, source: str | None, target: str | None) -> Decimal | None:
    if source == target:
        return value
    if value is None or source not in _POWERS or target not in _POWERS:
        return None
    sign, digits, exponent = value.as_tuple()
    if not isinstance(exponent, int):
        raise TypeError("Cannot rescale a non-finite operand")
    return Decimal((sign, digits, exponent + _POWERS[source] - _POWERS[target]))


def _ratio_number(
    value: Decimal, denominator: Decimal, unit: str, *, debt_to_cap: bool = False
) -> Decimal:
    with localcontext() as ctx:
        low, high = value.as_tuple().exponent, denominator.as_tuple().exponent
        if not isinstance(low, int) or not isinstance(high, int):
            raise TypeError("Cannot calculate a ratio with non-finite operands")
        lowest = min(low, high)
        ctx.prec = max(28, max(value.adjusted(), denominator.adjusted()) - lowest + 10)
        divisor = denominator + value if debt_to_cap else denominator
        rounded = ((value * (100 if unit == "%" else 1)) / divisor).quantize(_CENT, ROUND_HALF_UP)
        return rounded if rounded else rounded.copy_abs()


@dataclass(frozen=True)
class StatementExtraction:
    periods: dict[str, ResolvedPeriod]
    period_gaps: tuple[dict[str, Any], ...]
    cells: tuple[PhysicalCell, ...]
    _basis: str
    _stated: dict[tuple[str, str], list[_Stated]]
    _ambiguous: dict[tuple[str, str], str] = field(default_factory=dict)

    def canonical(self, account: str, period_label: str) -> CanonicalValue:
        key = account, period_label
        candidates = tuple(
            cell
            for cell in self.cells
            if cell.period_label == period_label
            and cell.consolidation_basis == self._basis
            and cell.statement_kind != "T4.9"
            and _ACCOUNT_BY_NAME.get(_name(cell.written_heading)) == account
        )
        primary = tuple(cell for cell in candidates if cell.statement_kind in _PRIMARY)
        candidates = primary or candidates
        numeric = [cell for cell in candidates if cell.value_decimal is not None]
        if (first := next(iter(numeric or candidates), None)) is None:
            missing = "Account not supplied"
            return CanonicalValue(*key, None, "unknown", None, None, False, (), missing)
        family, currency, scale = first.unit_kind, first.currency, first.scale
        value, raw_unit = first.value_decimal, _name(first.unit_raw)
        ambiguous = any(
            (cell.unit_kind, cell.currency) != (family, currency)
            or (not scale and not cell.scale and _name(cell.unit_raw) != raw_unit)
            or _in_scale(cell.value_decimal, cell.scale, scale) != value
            for cell in numeric[1:]
        )
        gap = "Conflicting account candidates" if ambiguous else first.gap_reason
        value = None if ambiguous else value
        return CanonicalValue(*key, value, family, currency, scale, ambiguous, candidates, gap)

    def ratio(self, metric: str, period_label: str) -> RatioValue:
        key = metric, period_label
        if metric not in _RATIOS:
            return RatioValue(*key, None, "", "missing", None, "Unknown ratio", None)
        numerator, denominator, unit, _ = _RATIOS[metric]
        period = self.periods.get(period_label)
        if stated := self._stated.get(key):
            if len({(value, cell.currency) for cell, value, _ in stated}) != 1:
                return RatioValue(
                    *key, None, unit, "missing", None, "Conflicting stated ratios", None
                )
            cell, value, note = max(stated, key=lambda entry: entry[0].statement_kind == "T4.9")
            cohort = _cohort(period, self._basis, unit, cell.currency)
            return RatioValue(*key, value, unit, "stated", note, None, cohort, cell)
        if reason := (
            self._ambiguous.get(key)
            or (_STATED_ONLY_GAP if metric in _STATED_ONLY else "")
            or ("Revenue growth not supplied" if not numerator else "")
        ):
            return RatioValue(*key, None, unit, "missing", None, reason, None)
        left = self.canonical(numerator, period_label)
        right = self.canonical(denominator, period_label)
        currency = left.currency if left.currency == right.currency else None
        amount = None
        if currency and left.unit_kind == right.unit_kind == "money" and left.scale and right.scale:
            amount = _in_scale(left.value, left.scale, right.scale)
        cohort = _cohort(period, self._basis, unit, currency)
        reason = left.gap_reason or right.gap_reason or "Incompatible operand units or currency"
        if period is None:
            reason = "Unresolved period"
        elif amount is not None and right.value is not None:
            debt_to_cap = metric == "debt_to_cap"
            if right.value > 0 and (not debt_to_cap or amount > right.value.copy_negate()):
                note = None
                if metric == "capex_pct" and amount < 0:
                    note = "Uses the magnitude of the negative cash-flow outflow."
                    amount = amount.copy_abs()
                value = _ratio_number(amount, right.value, unit, debt_to_cap=debt_to_cap)
                return RatioValue(*key, value, unit, "computed", note, None, cohort)
            reason = "The denominator and, for debt to capital, total equity must be positive"
        return RatioValue(*key, None, unit, "missing", None, reason, cohort)


def _cohort(p: ResolvedPeriod | None, basis: str, unit: str, ccy: str | None) -> _Cohort | None:
    if p and p.period_kind not in NOT_GROUPED:
        family = "percent" if unit == "%" else "multiple"
        return p.period_kind, p.calendar_quarter, basis, family, ccy
    return None


def _ratio_metric(heading: str) -> str | None:
    alias = re.sub(r"\s+\(?fraction\b\)?", "", _name(heading))
    return _RATIO_BY_NAME.get(alias) or _RATIO_BY_NAME.get(re.sub(r"\s+(?:%|\(%\))$", "", alias))


def _stated(cell: PhysicalCell, wording: str, column_unit: str) -> tuple[str, Decimal | str] | None:
    name = _name(cell.written_heading)
    metric = _ratio_metric(cell.written_heading)
    value = cell.value_decimal
    if metric is None or value is None or cell.unit_kind == "incompatible":
        return None
    unit = _RATIOS[metric][2]
    raw = cell.raw_text.strip()
    wording = _NEGATED.sub("", wording.casefold())
    # Percent comes only from the unit (cell or "Value (%)" column) or the written value, never
    # from free prose: a "%" in a limitation ("tariff of 10%") says nothing about how this cell
    # is written. An unclear unit with no fraction declaration stays a gap (missing, never 0).
    declared = re.fullmatch(_PERCENT, column_unit.strip().casefold()) is not None
    percent = cell.unit_kind == "percent" or raw.endswith("%") or declared
    multiple = cell.unit_kind == "multiple" or raw.endswith(("x", "×"))
    if (unit == "%" and multiple) or (unit == "x" and (percent or name.endswith(("%", "(%)")))):
        return None
    # A known quotient heading declares a ratio, as in the retained "Capex / revenue" rows.
    # A fraction declared by the unit or the name converts as written; one declared only in the
    # prose converts a value of at most one in magnitude, and a larger one is an ambiguous scale.
    structural = f"{cell.unit_raw.casefold()} {name}"
    fraction = not percent and (re.search(_FRACTION, structural) or " / " in name)
    prose = not percent and not fraction and re.search(_FRACTION, wording)
    if prose and abs(value) > 1:
        return metric, "Ambiguous scale: a fraction declared only in prose, but the value exceeds 1"
    if not (percent or multiple or fraction or prose):
        return None
    return metric, _ratio_number(
        value, Decimal(1), "%" if unit == "%" and (fraction or prose) else "x"
    )


def _without_filing_citations(text: str, is_source: bool) -> str:
    return _FILING_CITATION.sub("", _FILING_FILE.sub("", text)) if is_source else text


def _ltm_period_for_date(
    kind: str,
    heading: str,
    fields: _Fields,
    written_period: str,
    periods: Mapping[str, ResolvedPeriod],
) -> str | None:
    if kind != "T4.9" or not valid_date(written_period):
        return None
    matches = [
        label
        for label, period in periods.items()
        if period.period_kind == "LTM" and period.period_end.isoformat() == written_period
    ]
    if len(matches) != 1:
        return None
    base_hints = (
        heading,
        fields.get("formula", ""),
        fields.get("denominator", ""),
        fields.get("denominator source", ""),
    )
    num_hints = (fields.get("numerator", ""), fields.get("numerator source", ""))
    if any(_PRO_FORMA_HINT.search(text) for text in (*base_hints, *num_hints)):
        return None
    metric = _ratio_metric(heading)
    checked_hints = base_hints if metric in _STOCK_NUMERATOR_RATIOS else (*base_hints, *num_hints)
    source_cells = (fields.get("denominator source", ""), fields.get("numerator source", ""))
    if any(
        _NON_LTM_PERIOD_HINT.search(
            _LTM_QUARTER_PHRASE.sub("", _without_filing_citations(text, text in source_cells))
        )
        for text in checked_hints
    ):
        return None
    return matches[0] if any(_LTM_HINT.search(text) for text in base_hints) else None


class _StatementSource(TypedDict, total=False):
    markdown: str | None
    sections: Sequence[Mapping[str, Any]] | None


def extract_statements(
    *,
    issuer_key: str,
    run_folder: str,
    run_as_of: str,
    consolidation_basis: str = "consolidated",
    **source: Unpack[_StatementSource],
) -> StatementExtraction:
    """Read CP-1 statements with their written values, dates, units and physical locators."""
    if unknown := source.keys() - _StatementSource.__annotations__.keys():
        raise TypeError(f"unexpected keyword argument(s): {', '.join(sorted(unknown))}")
    sections = (
        sections_of(text.lstrip("\ufeff"))
        if (text := source.get("markdown")) is not None
        else source.get("sections")
    )
    tables = [
        (_name(section["heading"]), block)
        for section in sections or ()
        for block in section["blocks"]
        if block["type"] == "table"
    ]
    periods, gaps = _periods(tables)
    ends = {label: period.period_end.isoformat() for label, period in periods.items()}
    stated: dict[tuple[str, str], list[_Stated]] = defaultdict(list)
    provenance = issuer_key, run_folder, run_as_of

    def read_rows(
        kind: str, table: Mapping[str, Any]
    ) -> Iterator[tuple[PhysicalCell, str | None, str]]:
        for row in table["rows"]:
            written: dict[str, str] = dict(zip(table["headers"], row["cells"], strict=True))
            fields = {_name(title): value for title, value in written.items()}
            unit_raw = fields.get("unit", fields.get("reporting unit", ""))
            unit = _unit(unit_raw, fields.get("currency", ""))
            basis = fields.get("consolidation basis") or consolidation_basis
            status = fields.get("calculation status", "")
            rejected = kind == "T4.9" and _name(status) not in {"stated", "calculated", "proxy"}
            notes = [
                v
                for k in _NOTE_KEYS
                if (v := fields.get(k, "").strip()) and v.casefold() not in _BLANK_NOTES
            ]
            note = "; ".join(dict.fromkeys(notes)) or None
            source = fields.get("source") or "; ".join(
                dict.fromkeys(
                    filter(None, map(fields.get, ("numerator source", "denominator source")))
                )
            )
            ratio_cell = kind in _RATIO_COLUMNS or unit[0] in {"percent", "multiple"}
            for heading, written_period, raw, declaration in _observations(kind, fields, written):
                label = (
                    match_label(written_period, ends)
                    or _ltm_period_for_date(kind, heading, fields, written_period, periods)
                    or written_period
                )
                account = kind == "Coverage data" and _name(heading) in _ACCOUNT_BY_NAME
                value = None if rejected else _amount(raw, ratio_cell=ratio_cell and not account)
                gap = None if value is not None else ((status if rejected else raw) or "Blank cell")
                timing = period[1:] if (period := periods.get(label)) else (None, None, None, None)
                data = row["line"], raw, value, gap, unit_raw
                locators = note, source or None, fields.get("basis")
                args = (*provenance, kind, heading, basis, label, *timing, *data, *unit, *locators)
                yield PhysicalCell(*args), note, declaration

    observations = [
        pair
        for heading, table in tables
        if (kind := _STATEMENTS.get(heading)) is not None
        for pair in read_rows(kind, table)
    ]
    currencies: dict[tuple[str, bool], set[str]] = defaultdict(set)
    for cell, _, _ in observations:
        if cell.consolidation_basis == consolidation_basis and cell.currency is not None:
            currencies[cell.period_label, cell.statement_kind in _PRIMARY].add(cell.currency)
    cells: list[PhysicalCell] = []
    ambiguous: dict[tuple[str, str], str] = {}
    for cell, note, declaration in observations:
        label = cell.period_label
        if label not in periods:
            gaps.setdefault(label, "Period end date unresolved")
        if (
            cell.statement_kind in _RATIO_COLUMNS
            and cell.consolidation_basis == consolidation_basis
            and (parsed := _stated(cell, f"{declaration}; {note or ''}", declaration))
        ):
            metric, value = parsed
            if isinstance(value, str):
                ambiguous[metric, label] = value
            else:
                reporting = currencies[label, True] or currencies[label, False]
                if cell.currency is None and len(reporting) == 1:
                    cell = replace(cell, currency=next(iter(reporting)))
                stated[metric, label].append((cell, value, note))
        cells.append(cell)
    period_gaps = tuple({"period": p, "reason": r} for p, r in gaps.items())
    return StatementExtraction(
        periods, period_gaps, tuple(cells), consolidation_basis, stated, ambiguous
    )


def _model_source(explicit: object, sources: Sequence[Mapping[str, Any]], recorded: object) -> str:
    if isinstance(explicit, str) and explicit:
        return explicit
    modules: list[str] = []
    for src in sources:
        if isinstance(module := src.get("module"), str) and module:
            modules.append(module)
        role = src.get("role")
        paths = " ".join(str(src.get(key) or "") for key in ("output", "path"))
        if role == "forecast" or "CP-2G" in paths:
            modules.append("CP-2G")
        elif role in ("annual", "financials") or "CP-1" in paths:
            modules.append("CP-1")
    if not modules and isinstance(recorded, (Mapping, Sequence)):
        modules = [module for module in recorded if module in ("CP-2G", "CP-1")]
    return next((m for m in ("CP-2G", "CP-1") if m in modules), next(iter(modules), "CP-2G"))


def check_forecast_eligibility(
    *,
    run_record: Mapping[str, Any] | None = None,
    models: Sequence[Mapping[str, Any]] = (),
    cp1_markdown: str | None = None,
    forecast_markdown: str | None = None,
    forecast_source: str = "CP-2G",
) -> ForecastEligibility:
    """Use the library's withholding decision or validate the raw forecast's stated scale."""
    record = run_record or {}
    if withheld := record.get("forecastWithheld"):
        return ForecastEligibility(False, None, str(withheld), True)
    if cp1_markdown is not None and forecast_markdown is not None:
        try:
            cp1, forecast = cp1_markdown.encode(), forecast_markdown.encode()
            cpos_forecast.require_stated_scale(cp1, forecast, forecast_source)
        except ValueError as error:
            return ForecastEligibility(False, None, str(error), True)
        return ForecastEligibility(True, forecast_source, None, False)
    keys = tuple(record[key] for key in ("folder", "runId") if record.get(key))
    for model in models:
        sources = [src for src in model.get("sources") or () if isinstance(src, Mapping)]
        linked = any(src.get("run") in keys for src in sources)
        if linked or model.get("runFolder") in keys or model.get("runId") in keys:
            source = _model_source(model.get("source"), sources, record.get("modules"))
            return ForecastEligibility(True, source, None, False)
    return ForecastEligibility(False, None, "No published forecast model", False)
