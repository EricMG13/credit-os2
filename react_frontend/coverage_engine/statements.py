"""Extract Coverage statement cells and calculate ratios on comparable operands."""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, localcontext
from typing import Any, Literal, TypedDict, Unpack

from deploy_workflow.credit_os.source import sections_of, valid_date
from deploy_workflow.owners import cpos_forecast
from deploy_workflow.prose_checks import ISO_4217
from react_frontend.coverage_periods import label_kind, match_label

_ACCOUNTS = {
    "revenue": ("revenue", "net sales", "total revenue"),
    "gross_profit": ("gross profit",),
    "sga": ("selling and administrative expenses", "sg&a"),
    "rd": ("research and development", "r&d"),
    "ebit": ("operating income", "ebit", "income from operations"),
    "ebitda_reported": ("ebitda (reported)", "reported ebitda", "ebitda reported"),
    "ebitda_adjusted": ("ebitda (adjusted)", "adjusted ebitda", "ebitda as defined"),
    "net_income": ("net income",),
    "cfo": ("net cash from operating activities", "operating cash flow", "cfo"),
    "capex": ("capital expenditures", "capex"),
    "fcf": ("free cash flow", "levered free cash flow", "fcf"),
    "cash": ("cash & equivalents", "cash and cash equivalents", "cash"),
    "total_debt": ("total debt", "gross debt"),
    "net_debt": ("net debt",),
    "total_equity": ("total equity",),
    "total_assets": ("total assets",),
    "cash_interest": ("cash interest paid",),
}
# Numerator, denominator, output unit, and explicitly equivalent register names.
_RATIOS = {
    "gross_margin": ("gross_profit", "revenue", "%", ("gross margin", "gross profit / revenue")),
    "ebit_margin": ("ebit", "revenue", "%", ("ebit margin", "operating margin", "ebit / revenue")),
    "ebitda_margin": ("ebitda_reported", "revenue", "%", ("ebitda margin", "ebitda / revenue")),
    "net_margin": (
        "net_income",
        "revenue",
        "%",
        ("net margin", "net income / revenue", "net income margin"),
    ),
    "sga_pct": ("sga", "revenue", "%", ("sg&a %", "sg&a / revenue", "sg&a % of revenue")),
    "rd_pct": ("rd", "revenue", "%", ("r&d %", "r&d / revenue", "r&d % of revenue")),
    "capex_pct": ("capex", "revenue", "%", ("capex %", "capex / revenue", "capex % of revenue")),
    "fcf_margin": ("fcf", "revenue", "%", ("fcf margin", "fcf / revenue")),
    "fcf_conversion": (
        "fcf",
        "ebitda_reported",
        "%",
        ("fcf conversion", "fcf / ebitda", "free cash flow conversion"),
    ),
    "debt_to_cap": ("total_debt", "total_equity", "%", ("debt / cap", "debt to capital")),
    "total_debt_to_ebitda": ("total_debt", "ebitda_reported", "x", ("total debt / ebitda",)),
    "net_debt_to_ebitda": ("net_debt", "ebitda_reported", "x", ("net debt / ebitda",)),
    "ebitda_to_cash_interest": (
        "ebitda_reported",
        "cash_interest",
        "x",
        ("ebitda / cash interest",),
    ),
}
_ACCOUNT_BY_NAME = {
    name: account
    for account, names in _ACCOUNTS.items()
    for name in (*names, account.replace("_", " "))
}
_RATIO_BY_NAME = {name: metric for metric, (_, _, _, names) in _RATIOS.items() for name in names}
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
_SCALE = {"k": "thousands", "m": "millions", "mm": "millions", "mn": "millions", "bn": "billions"}
_SCALE.update({name: name for name in ("thousands", "millions", "billions")})
_MONEY = re.compile(
    r"(US\$|C\$|A\$|€|£|[A-Za-z]{3})\s*(thousands?|millions?|billions?|mm|mn|bn|m|k)?"
)
_CURRENCY = {"US$": "USD", "C$": "CAD", "A$": "AUD", "€": "EUR", "£": "GBP"}
_NUMBER = re.compile(r"[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|[+-]?\.\d+")
_CENT = Decimal("0.01")
_Cohort = tuple[str, str, str, str, str | None]
_ParsedRatio = tuple[str, Decimal, str]
_Fields = Mapping[str, str]


@dataclass(frozen=True)
class ResolvedPeriod:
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
        if heading in _PERIOD_TABLES and [_name(h) for h in table["headers"]] == _PERIOD_COLUMNS:
            for row in table["rows"]:
                label, start, end = (cell.strip() for cell in row["cells"])
                start_day, end_day = (
                    date.fromisoformat(day) if valid_date(day) else None for day in (start, end)
                )
                dates.setdefault(label, set()).add((start_day, end_day))
    periods, gaps = {}, {}
    for label, pairs in dates.items():
        starts = {start for start, _ in pairs if start is not None}
        ends = {end for _, end in pairs if end is not None}
        if len(starts) > 1 or len(ends) > 1:
            gaps[label] = "Period table ambiguous"
        elif not ends or any(end is None for _, end in pairs):
            gaps[label] = "Period end date unresolved"
        elif (kind := _period_kind(label)) is None:
            gaps[label] = "Period kind unresolved"
        else:
            start, end = next(iter(starts), None), next(iter(ends))
            if start and start > end:
                gaps[label] = "Period start follows period end"
                continue
            quarter = f"{end.year}-Q{(end.month + 2) // 3}"
            periods[label] = ResolvedPeriod(label, kind, start, end, quarter)
    return periods, gaps


def _unit(raw: str, stated_currency: str) -> tuple[str, str | None, str | None]:
    currency = stated_currency if stated_currency in ISO_4217 else None
    unit = raw.casefold()
    if unit in {"%", "pct", "percent", "percentage"}:
        return "percent", currency, None
    if unit in {"x", "×", "multiple", "multiples"}:
        return "multiple", currency, None
    match = _MONEY.fullmatch(raw)
    token, suffix = match.groups(default="") if match else ("", "")
    code = _CURRENCY.get(token, token.upper())
    if code in ISO_4217 and currency not in (None, code):
        return "unknown", None, None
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


def _observations(kind: str, fields: _Fields, written: _Fields) -> Iterator[tuple[str, str, str]]:
    if kind == "T4.9":
        yield fields["metric name"], fields["period"], fields["calculated value"]
    elif "field" in fields:
        yield fields["field"], fields["period"], fields["value"]
    elif kind == "Net debt data":
        metadata = {"period", "unit", "reporting unit", "currency", "consolidation basis"}
        metadata.update(("basis", "basis and limitation", "source"))
        yield from (
            (h, fields["period"], v) for h, v in written.items() if _name(h) not in metadata
        )
    elif line_item := fields.get("line item") or fields.get("account"):
        for period, value in written.items():
            if _period_kind(period.split(" / ")[0]) is not None:
                yield line_item, period, value


def _in_scale(cell: PhysicalCell, target: PhysicalCell) -> Decimal | None:
    value = cell.value_decimal
    if value is None or cell.unit_kind != target.unit_kind or cell.currency != target.currency:
        return None
    same_unit = cell.scale or _name(cell.unit_raw) == _name(target.unit_raw)
    if cell.scale == target.scale and same_unit:
        return value
    powers = {"thousands": 3, "millions": 6}
    if cell.currency and cell.scale in powers and target.scale in powers:
        sign, digits, exponent = value.as_tuple()
        assert isinstance(exponent, int)
        return Decimal((sign, digits, exponent + powers[cell.scale] - powers[target.scale]))
    return None


def _ratio_number(
    value: Decimal, denominator: Decimal, unit: str, *, debt_to_cap: bool = False
) -> Decimal:
    with localcontext() as ctx:
        lowest = min(value.as_tuple().exponent, denominator.as_tuple().exponent)
        assert isinstance(lowest, int)
        ctx.prec = max(28, max(value.adjusted(), denominator.adjusted()) - lowest + 10)
        divisor = denominator + value if debt_to_cap else denominator
        return ((value * (100 if unit == "%" else 1)) / divisor).quantize(_CENT, ROUND_HALF_UP)


_Stated = tuple[RatioValue, PhysicalCell]


def _preferred_stated(stated: list[_Stated]) -> RatioValue | None:
    best, source = max(
        stated, key=lambda pair: (pair[1].currency is not None, pair[1].statement_kind == "T4.9")
    )
    cohort = best.cohort_key and best.cohort_key[:-1]
    for ratio, cell in stated:
        context = ratio.cohort_key and ratio.cohort_key[:-1]
        currency_matches = cell.currency in (None, source.currency)
        if (ratio.value, context) != (best.value, cohort) or not currency_matches:
            return None
    return best


@dataclass(frozen=True)
class StatementExtraction:
    periods: dict[str, ResolvedPeriod]
    period_gaps: tuple[dict[str, Any], ...]
    cells: tuple[PhysicalCell, ...]
    _basis: str
    _stated: dict[tuple[str, str], list[_Stated]]

    def canonical(self, account: str, period_label: str) -> CanonicalValue:
        candidates = tuple(
            cell
            for cell in self.cells
            if cell.period_label == period_label
            and cell.consolidation_basis == self._basis
            and cell.statement_kind != "T4.9"
            and _ACCOUNT_BY_NAME.get(_name(cell.written_heading)) == account
        )
        numeric = [cell for cell in candidates if cell.value_decimal is not None]
        representative = next(iter(numeric or candidates), None)
        key = account, period_label
        if representative is None:
            return CanonicalValue(
                *key, None, "unknown", None, None, False, (), "Account not supplied"
            )
        ambiguous = any(
            _in_scale(cell, representative) != representative.value_decimal for cell in numeric[1:]
        )
        unit = representative.unit_kind, representative.currency, representative.scale
        value = None if ambiguous else representative.value_decimal
        gap = "Conflicting account candidates" if ambiguous else representative.gap_reason
        return CanonicalValue(account, period_label, value, *unit, ambiguous, candidates, gap)

    def ratio(self, metric: str, period_label: str) -> RatioValue:
        key = metric, period_label
        if metric not in _RATIOS:
            return RatioValue(*key, None, "", "missing", None, "Unknown ratio", None)
        numerator, denominator, unit, _ = _RATIOS[metric]
        stated = self._stated.get(key)
        if stated:
            return _preferred_stated(stated) or RatioValue(
                *key, None, unit, "missing", None, "Conflicting stated ratios", None
            )
        period = self.periods.get(period_label)
        left = self.canonical(numerator, period_label)
        right = self.canonical(denominator, period_label)
        amount = _comparable_amount(left, right)
        currency = left.currency if left.currency == right.currency else None
        cohort = _cohort(period, self._basis, unit, currency)
        mismatch = "Operands have incompatible units or currency"
        reason = left.gap_reason or right.gap_reason or mismatch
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


def _comparable_amount(left: CanonicalValue, right: CanonicalValue) -> Decimal | None:
    required = left.value, right.value, left.currency, left.scale, right.scale
    if left.unit_kind != "money" or None in required:
        return None
    left_cell = next(c for c in left.candidates if c.value_decimal is not None)
    right_cell = next(c for c in right.candidates if c.value_decimal is not None)
    return _in_scale(left_cell, right_cell)


def _cohort(p: ResolvedPeriod | None, basis: str, unit: str, ccy: str | None) -> _Cohort | None:
    if p:
        return (
            p.period_kind,
            p.calendar_quarter,
            basis,
            "percent" if unit == "%" else "multiple",
            ccy,
        )
    return None


def _is_fraction(cell: PhysicalCell, note: str | None, statement_kind: str, value: Decimal) -> bool:
    if statement_kind == "Coverage data":
        return _name(cell.unit_raw) == "fraction"
    # Read the first unit stated affirmatively, as in "percentage, not fraction".
    wording = (note or "").casefold()
    meaning = re.sub(r"\bnot (?:a |in )?(?:fraction|percent(?:age)?)\b", "", wording)
    semantics = re.search(r"\b(?:fraction|percent(?:age)?)\b", meaning)
    if semantics:
        return semantics[0] == "fraction"
    inferred = cell.unit_kind == "money" and value.copy_abs() <= 1
    return inferred or bool(re.search(r"\bfraction\b", cell.written_heading, re.IGNORECASE))


def _stated(cell: PhysicalCell, note: str | None, statement_kind: str) -> _ParsedRatio | None:
    name = _name(cell.written_heading)
    alias = re.sub(r"\s+\(?fraction\b\)?", "", name)
    metric = _RATIO_BY_NAME.get(alias) or _RATIO_BY_NAME.get(re.sub(r"\s+(?:%|\(%\))$", "", alias))
    value = cell.value_decimal
    if metric is None or value is None:
        return None
    unit = _RATIOS[metric][2]
    raw = cell.raw_text.strip()
    percent = cell.unit_kind == "percent" or raw.endswith("%")
    multiple = cell.unit_kind == "multiple" or raw.endswith(("x", "×"))
    if (unit == "%" and multiple) or (unit == "x" and (percent or name.endswith(("%", "(%)")))):
        return None
    fraction = unit == "%" and not percent and _is_fraction(cell, note, statement_kind, value)
    return metric, _ratio_number(value, Decimal(1), "%" if fraction else "x"), unit


def _row_cells(
    kind: str,
    table: Mapping[str, Any],
    run: tuple[tuple[str, str, str], str],
    periods: Mapping[str, ResolvedPeriod],
    ends: dict[str, str],
) -> Iterator[tuple[PhysicalCell, str | None]]:
    provenance, default_basis = run
    for row in table["rows"]:
        written: dict[str, str] = dict(zip(table["headers"], row["cells"], strict=True))
        fields = {_name(key): value for key, value in written.items()}
        unit_raw = fields.get("unit", fields.get("reporting unit", ""))
        unit = _unit(unit_raw, fields.get("currency", ""))
        basis = fields.get("consolidation basis") or default_basis
        status = fields.get("calculation status", "")
        rejected = kind == "T4.9" and _name(status) not in {"stated", "calculated", "proxy"}
        note = fields.get("limitations") or fields.get("basis")
        for heading, written_period, raw in _observations(kind, fields, written):
            label = match_label(written_period, ends) or written_period
            period = periods.get(label)
            ratio_cell = kind in {"T4.9", "Coverage data"} or unit[0] in {"percent", "multiple"}
            bad_pct = kind == "Coverage data" and unit[0] == "money" and raw.rstrip().endswith("%")
            value = None if rejected else _amount(raw, ratio_cell=ratio_cell and not bad_pct)
            gap = None if value is not None else ((status if rejected else raw) or "Blank cell")
            start, end = (period.period_start, period.period_end) if period else (None, None)
            period_kind = period.period_kind if period else None
            quarter = period.calendar_quarter if period else None
            locator, timing = (kind, heading, basis, label), (period_kind, start, end, quarter)
            data = row["line"], raw, value, gap, unit_raw
            args = (*provenance, *locator, *timing, *data, *unit)
            yield PhysicalCell(*args), note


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
    sections = source.get("sections")
    if (markdown := source.get("markdown")) is not None:
        sections = sections_of(markdown.lstrip("\ufeff"))
    tables = [
        (_name(section["heading"]), block)
        for section in sections or ()
        for block in section["blocks"]
        if block["type"] == "table"
    ]
    periods, gaps = _periods(tables)
    ends = {label: period.period_end.isoformat() for label, period in periods.items()}
    stated: dict[tuple[str, str], list[_Stated]] = {}
    cells: list[PhysicalCell] = []
    run = (issuer_key, run_folder, run_as_of), consolidation_basis
    observations = (
        pair
        for heading, table in tables
        if (kind := _STATEMENTS.get(heading)) is not None
        for pair in _row_cells(kind, table, run, periods, ends)
    )
    for cell, note in observations:
        cells.append(cell)
        label = cell.period_label
        period = periods.get(label)
        if period is None:
            gaps.setdefault(label, "Period end date unresolved")
        if (
            cell.statement_kind in {"T4.9", "Coverage data"}
            and cell.consolidation_basis == consolidation_basis
            and (parsed := _stated(cell, note, cell.statement_kind))
        ):
            metric, value, unit = parsed
            key = metric, label
            cohort = _cohort(period, consolidation_basis, unit, cell.currency)
            ratio = RatioValue(*key, value, unit, "stated", note, None, cohort)
            stated.setdefault(key, []).append((ratio, cell))
    period_gaps = tuple({"period": p, "reason": r} for p, r in gaps.items())
    return StatementExtraction(periods, period_gaps, tuple(cells), consolidation_basis, stated)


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
            cpos_forecast.require_stated_scale(
                cp1_markdown.encode("utf-8"), forecast_markdown.encode("utf-8"), forecast_source
            )
        except ValueError as error:
            return ForecastEligibility(False, None, str(error), True)
        return ForecastEligibility(True, forecast_source, None, False)
    keys = tuple(record[key] for key in ("folder", "runId") if record.get(key))
    for model in models:
        if model.get("runFolder") in keys or model.get("runId") in keys:
            return ForecastEligibility(True, model.get("source") or "CP-2G", None, False)
    return ForecastEligibility(False, None, "No published forecast model", False)
