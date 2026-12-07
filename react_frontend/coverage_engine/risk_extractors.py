"""Layer 3 risk extractors: maturities & liquidity, covenants, recovery, downside stress."""

from __future__ import annotations

import re
from calendar import monthrange
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Context, Decimal
from fractions import Fraction
from typing import Any, Literal

from deploy_vii.period_order import PeriodClass, parse_period
from deploy_workflow.credit_os.source import structured
from deploy_workflow.prose_checks import ISO_4217

from . import analytics

type SectionsArg = Sequence[Mapping[str, Any]] | None
type TableData = tuple[list[str], dict[str, int], list[list[str]]]

_GAP_PREFIX = re.compile(
    r"^(?:not (?:supplied|calculated|stated|available|applicable|calculable|determinable|assessed)"
    r"|unknown|tbd|n/a)\b",
    re.IGNORECASE,
)
_DECIMAL = r"([+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)"
_PLAIN_DEC = re.compile(_DECIMAL, re.ASCII)
_LEAD_DEC = re.compile(_DECIMAL + r"(?:\s*\(.*\)|\s*[x%])?", re.ASCII)
_DESIGNATED = re.compile(r"\b(?:downside|stress|stressed|severe|adverse|worst)\b", re.IGNORECASE)
_ANNUAL = re.compile(r"(?:[FC]Y\s*)?((?:19|20)\d{2})(?:\s*/\s*\1-12-31)?", re.IGNORECASE | re.ASCII)
_MONEY_SCALE = r"m|millions?|k|thousands?|bn|b|billions?"
_MONEY_CODE = r"US\$|[A-Z]{3}|[$€£]"
_MONEY_UNIT = re.compile(rf"({_MONEY_CODE})\s*({_MONEY_SCALE})", re.IGNORECASE | re.ASCII)
_COV_DEC = re.compile(
    rf"{_DECIMAL}\s*(x|×|%|pp|bps?|(?:{_MONEY_CODE})\s*(?:{_MONEY_SCALE}))?",
    re.IGNORECASE | re.ASCII,
)
_COV_DISCLOSURE = re.compile(
    r"^(?:not tested|untested|covenant-lite|springing|not disclosed)\b", re.IGNORECASE
)
_UNIT_ALIASES = {"pp": "%", "bp": "bps", "×": "x"}
_CCY = {"US$": "USD", "€": "EUR", "£": "GBP"}
_FULCRUM_RE = re.compile(r"^fulcrum class \((.+)\)$", re.IGNORECASE)
_SEN_COLS = ("seniority", "class", "debt class", "seniority/class", "seniority / class")
_T_APP = frozenset({"yes", "true", "y", "1", "applies", "active"})
_F_APP = frozenset({"no", "false", "n", "0", "does not apply", "inactive"})
_DIR_MAX = frozenset({"passes at or below", "passes below", "max", "at or below", "below"})
_DIR_MIN = frozenset({"passes at or above", "passes above", "min", "at or above", "above"})
_STRESS_HEADER = re.compile(r"(?:base|downside|stress|severe|upside|control|s[0-9]+(?:\W.*)?)")
_SCENARIO_SEP = re.compile(r"\s+[—–-]\s+")
_FULCRUM_COLS = ("fulcrum class/range", "fulcrum class", "fulcrum")
_FULCRUM_SCENARIO = ("scenario/ev range", "scenario")
_PERIMETER = re.compile(
    r"(?:entity perimeter:\s*)?"
    r"(consolidated(?: group)?|restricted (?:subsidiary group|group|subsidiaries)(?: only)?)"
)
_SCOPE_COLS = ("entity perimeter", "consolidation basis", "perimeter")
_BASIS_COLS = ("basis and limitation", "basis")
_DATE_COLS = ("as of", "as of date", "as-of date")
_LIQ_CHART = "Chart data: liquidity"
_MAT_CHART = "Chart data: debt maturities"
_BASIS_CITATION = re.compile(r"(?:^|, )(?:(?:source|basis): )?annual report p\. [0-9]+\.$")
_BASIS_PART = re.compile(r"[,;]|\s+(?=as (?:of|at)\b|(?:includ|exclud)(?:ing|es)\b)")
_BASIS_DATE = re.compile(r"as (?:of|at)\b\s*(.*)")
_ISO_DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_SCOPE_QUALIFIER = re.compile(
    r"(includ|exclud)(?:ing|es) (?:the )?"
    r"((?:[\w'-]+ ){0,12}(?:subsidiar(?:y|ies)|entit(?:y|ies)|operations?|facilit(?:y|ies)|"
    r"vehicles?|ltd|limited|plc|llc|inc))"
)
_UNRESOLVED_SCOPE = re.compile(
    r"\b(?:and|or|but|except|unless|only|not|without|outside|all|certain|some|other|"
    r"unknown|unidentified|unspecified|undisclosed)\b"
)


@dataclass(frozen=True)
class MaturityBar:
    period: str
    year: int | None
    amount: Decimal | None
    unit: str
    seniority: str | None
    gap_reason: str | None


@dataclass(frozen=True)
class _BasisClaims:
    perimeter: str | None = None
    qualifiers: frozenset[tuple[str, str]] = frozenset()
    as_of: date | None = None
    gap: str | None = None


@dataclass(frozen=True)
class _RiskBasis:
    claims: _BasisClaims
    basis: str
    source: str


@dataclass(frozen=True)
class _Liquidity:
    total: Decimal | None
    unit: str | None
    end: date | None
    period: str
    cash: Decimal | None
    undrawn: Decimal | None
    evidence: _RiskBasis


@dataclass(frozen=True)
class _LiquidityOperand:
    metric: str
    value: Decimal
    unit: str
    period: str
    basis: str
    source: str
    note: str | None = None


@dataclass(frozen=True)
class MaturityLiquidityProfile:
    annual_bars: tuple[MaturityBar, ...]
    stacked_by_seniority: bool
    seniority_note: str | None
    total_liquidity: Decimal | None
    liquidity_unit: str | None
    coverage_24m_ratio: Decimal | None
    coverage_24m_status: str
    coverage_24m_gap: str | None
    coverage_24m_operands: tuple[_LiquidityOperand, ...]
    coverage_24m_fraction: analytics.FractionTrace | None


@dataclass(frozen=True)
class CovenantTest:
    name: str
    test_direction: Literal["max", "min"] | None
    threshold: Decimal | None
    current: Decimal | None
    headroom: Decimal | None
    unit: str
    test_date: str | None
    waiver_status: str | None
    applies: bool | None
    bullet_eligible: bool
    gap_reason: str | None
    financial_marker: Decimal | None
    financial_marker_label: str | None


@dataclass(frozen=True)
class CovenantProfile:
    tests: tuple[CovenantTest, ...]


@dataclass(frozen=True)
class RecoveryClass:
    class_name: str
    recovery_pct: Decimal | None
    claim: Decimal | None
    recovery_amount: Decimal | None
    unit: str
    is_fulcrum: bool
    stacked: bool
    gap_reason: str | None


@dataclass(frozen=True)
class ScenarioRecovery:
    scenario: str
    fulcrum_class: str | None
    classes: tuple[RecoveryClass, ...]


@dataclass(frozen=True)
class RecoveryProfile:
    scenarios: dict[str, ScenarioRecovery]


@dataclass(frozen=True)
class DownsideScenario:
    scenario_id: str
    name: str
    ebitda_decline: str
    interest_increase: str
    designation: str | None = None


@dataclass(frozen=True)
class DownsideDumbbell:
    metric: str
    base_scenario: str
    downside_scenario: str
    base_value: Decimal | None
    downside_value: Decimal | None
    gap_reason: str | None


@dataclass(frozen=True)
class DownsideProfile:
    scenarios: tuple[DownsideScenario, ...]
    dumbbells: tuple[DownsideDumbbell, ...]
    gap_reason: str | None = None


def _sec(md: str | None, sections: SectionsArg) -> Sequence[Mapping[str, Any]]:
    if sections is None and md is not None:
        return structured(md.encode("utf-8"), strict=False)[0]
    return sections or ()


def _items(value: object) -> Sequence[object]:
    return value if isinstance(value, (list, tuple)) else ()


def _text(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def _tbl(
    sections: SectionsArg, name: str, *required: Sequence[str], code: bool = False
) -> TableData | None:
    heading = re.compile(re.escape(name) + (r"(?![\w.])" if code else "$"), re.IGNORECASE)
    blocks = (
        block
        for section in sections or ()
        if isinstance(section, Mapping) and heading.match(_text(section.get("heading")))
        for block in _items(section.get("blocks"))
        if isinstance(block, Mapping) and block.get("type") == "table"
    )
    for block in blocks:
        headers = [_text(h) for h in _items(block.get("headers"))]
        idx: dict[str, int] = {}
        for i, header in enumerate(headers):
            idx.setdefault(header.casefold(), i)
        if not any(headers) or any(idx.keys().isdisjoint(aliases) for aliases in required):
            continue
        cells_by_row = (
            _items(row.get("cells") if isinstance(row, Mapping) else row)
            for row in _items(block.get("rows"))
        )
        if rows := [row for cells in cells_by_row if any(row := [_text(c) for c in cells])]:
            return headers, idx, rows
    return None


def _c(row: Sequence[str], idx: Mapping[str, int], *names: str) -> str:
    for n in names:
        if (pos := idx.get(n.casefold())) is not None and pos < len(row):
            return row[pos]
    return ""


def _gap(text: str) -> str | None:
    s = text.strip()
    if not s or s in {"—", "–", "-"}:
        return "Not supplied"
    return s if _GAP_PREFIX.match(s) or s.casefold() == "na" else None


def _dec(
    text: str, pattern: re.Pattern[str] = _PLAIN_DEC, unit: str | None = None
) -> Decimal | None:
    match = pattern.fullmatch(text.replace("−", "-", 1))
    if match is None:
        return None
    if match.lastindex == 2 and unit and (expected := _unit(unit)) and _unit(match[2]) != expected:
        return None
    return Decimal(match[1].replace(",", ""))


def _period_end(period: str, *, actual_only: bool = False) -> date | None:
    parsed = parse_period(period)
    if parsed and parsed.end and (not actual_only or parsed.period_class < PeriodClass.FORECAST):
        year, month, day = parsed.end
        return date(year, month, min(day, monthrange(year, month)[1]))
    return None


def _unit(unit: str) -> tuple[str, str] | None:
    cleaned = " ".join(unit.strip().split())
    if _gap(cleaned) is not None:
        return None
    if (m := _MONEY_UNIT.fullmatch(cleaned)) is None:
        key = cleaned.casefold()
        return (_UNIT_ALIASES.get(key, key), "")
    code = _CCY.get(m[1].upper(), m[1].upper())
    s = m[2].casefold()
    scale = "millions" if s.startswith("m") else ("billions" if s.startswith("b") else "thousands")
    return (code, scale)


def _arithmetic(values: Sequence[Decimal]) -> Context:
    # Put all amounts on a common decimal scale before sizing the working precision.
    high = max(value.adjusted() for value in values)
    low = min(int(value.as_tuple().exponent) for value in values)
    return Context(prec=max(28, 2 * (high - low + len(str(len(values)))) + 8))


def _perimeter_key(perimeter: str | None) -> str | None:
    normalized = " ".join((perimeter or "").casefold().split()).replace("_", " ")
    if normalized == "consolidated group":
        return "consolidated"
    return normalized if _gap(normalized) is None else None


def _date_claim(value: str) -> _BasisClaims:
    if _ISO_DAY.fullmatch(value):
        try:
            return _BasisClaims(as_of=date.fromisoformat(value))
        except ValueError:
            pass
    return _BasisClaims(gap="has an invalid or unrecognized observation date")


def _basis_part(text: str) -> _BasisClaims:
    if match := _BASIS_DATE.fullmatch(text):
        return _date_claim(match[1])
    if match := _PERIMETER.fullmatch(text):
        return _BasisClaims(perimeter=_perimeter_key(match[1]))
    if (match := _SCOPE_QUALIFIER.fullmatch(text)) and not _UNRESOLVED_SCOPE.search(match[2]):
        return _BasisClaims(qualifiers=frozenset({(match[1], match[2])}))
    return _BasisClaims(gap="has an unproven entity perimeter or qualification")


def _reconcile_basis(claims: Sequence[_BasisClaims], *, same_scope: bool = False) -> _BasisClaims:
    if gap := next((claim.gap for claim in claims if claim.gap), None):
        return _BasisClaims(gap=gap)
    dates = {claim.as_of for claim in claims if claim.as_of is not None}
    if len(dates) > 1:
        return _BasisClaims(gap="has conflicting observation dates")
    perimeters = {claim.perimeter for claim in claims if claim.perimeter is not None}
    scopes = {
        (claim.perimeter, claim.qualifiers)
        for claim in claims
        if claim.perimeter or claim.qualifiers
    }
    if len(perimeters) > 1 or (same_scope and len(scopes) > 1):
        return _BasisClaims(gap="has conflicting entity perimeters or qualifications")
    qualifiers = frozenset(qualifier for claim in claims for qualifier in claim.qualifiers)
    if len(qualifiers) != len({entity for _, entity in qualifiers}):
        return _BasisClaims(gap="has contradictory entity inclusions and exclusions")
    return _BasisClaims(next(iter(perimeters), None), qualifiers, next(iter(dates), None))


def _written_basis(value: str) -> _BasisClaims:
    normalized = " ".join(value.casefold().split())
    scope_and_date = _BASIS_CITATION.sub("", normalized).removesuffix(".").strip()
    return _reconcile_basis(
        [_basis_part(part.strip()) for part in _BASIS_PART.split(scope_and_date) if part.strip()]
    )


def _chart_basis(sections: SectionsArg, heading: str) -> tuple[_BasisClaims, list[str]]:
    sections = sections or ()
    matches = [
        i
        for i, section in enumerate(sections)
        if isinstance(section, Mapping)
        and _text(section.get("heading")).casefold() == heading.casefold()
    ]
    if not matches:
        return _BasisClaims(), []
    if len(matches) > 1 or _has_chart_subsection(sections, matches[0]):
        return _BasisClaims(gap="has unresolved chart sections"), []
    blocks = [
        block for block in _items(sections[matches[0]].get("blocks")) if isinstance(block, Mapping)
    ]
    notes = [_text(block.get("text")) for block in blocks if block.get("type") == "text"]
    if sum(block.get("type") == "table" for block in blocks) > 1 or any(
        _text(block.get("type")) not in {"table", "text"} for block in blocks
    ):
        return _BasisClaims(gap="has unresolved chart tables"), notes
    claims = [
        _written_basis(re.sub(r"^(?:note|basis):\s*", "", line.strip(), flags=re.IGNORECASE))
        for note in notes
        for line in note.splitlines()
        if line.strip()
    ]
    return _reconcile_basis(claims), notes


def _has_chart_subsection(sections: Sequence[Mapping[str, Any]], index: int) -> bool:
    if index + 1 >= len(sections) or not isinstance(sections[index + 1], Mapping):
        return False
    level = sections[index].get("level")
    following = sections[index + 1].get("level")
    return isinstance(level, int) and isinstance(following, int) and following > level


def _maturity_basis(
    row: Sequence[str],
    table: TableData,
    chart: tuple[_BasisClaims, list[str]],
    period_date: date | None = None,
) -> _RiskBasis:
    headers, idx, _ = table
    scope_fields = [
        cell for h, cell in zip(headers, row) if h.casefold() in _BASIS_COLS + _SCOPE_COLS and cell
    ]
    date_fields = [cell for h, cell in zip(headers, row) if h.casefold() in _DATE_COLS and cell]
    scope = _reconcile_basis([_written_basis(value) for value in scope_fields], same_scope=True)
    section, notes = chart
    claims = _reconcile_basis(
        [scope, section, _BasisClaims(as_of=period_date), *map(_date_claim, date_fields)]
    )
    return _RiskBasis(
        claims, "\n".join([*scope_fields, *date_fields, *notes]), _c(row, idx, "source")
    )


def _cov_24m(
    schedule: Sequence[tuple[MaturityBar, _RiskBasis]],
    as_of: date | None,
    liq: _Liquidity,
    perimeters: tuple[str | None, str | None],
    *,
    published: bool,
) -> tuple[Fraction | None, str | None]:
    if as_of is None:
        return None, "as_of date not supplied"
    if liq.total is None or liq.unit is None:
        return None, "Liquidity (Cash and Undrawn committed facilities) not supplied"
    gap = _coverage_basis_gap(schedule, as_of, liq, perimeters, published)
    if gap is not None:
        return None, gap
    amounts, gap = _annual_amounts([bar for bar, _ in schedule], as_of.year, liq.unit)
    due = sum(map(Fraction, amounts))
    return (Fraction(liq.total) / due if due else None), gap


def _coverage_basis_gap(
    schedule: Sequence[tuple[MaturityBar, _RiskBasis]],
    as_of: date,
    liq: _Liquidity,
    perimeters: tuple[str | None, str | None],
    published: bool,
) -> str | None:
    if liq.end != as_of:
        return "Liquidity date does not match as_of"
    if (as_of.month, as_of.day) != (12, 31):
        return "Annual maturities cannot prove 24M coverage from this as_of date"
    liquidity = liq.evidence.claims
    window = [
        basis.claims for bar, basis in schedule if bar.year in (as_of.year + 1, as_of.year + 2)
    ]
    for label, claims in (("Liquidity", [liquidity]), ("Maturity schedule", window)):
        if gap := _observation_gap(claims, as_of, published):
            return f"{label} {gap}"
    stated = [liquidity, *window]
    scopes = {
        (claim.perimeter, claim.qualifiers)
        for claim in stated
        if claim.perimeter or claim.qualifiers
    }
    ep, lp = perimeters
    scopes.update((perimeter, frozenset()) for perimeter in (ep, lp) if perimeter is not None)
    if len(scopes) > 1 or (ep is None) != (lp is None):
        return "Liquidity and maturity entity perimeters or qualifications do not match"
    return None


def _observation_gap(claims: Sequence[_BasisClaims], cutoff: date, published: bool) -> str | None:
    for claim in claims:
        if claim.gap:
            return claim.gap
        if published and claim.perimeter is None:
            return "has no proven entity perimeter"
        if published and claim.as_of is None:
            return "has no explicit observation date"
        if claim.as_of not in (None, cutoff):
            return "observation date does not match as_of"
    return None


def _annual_amounts(
    bars: Sequence[MaturityBar], year: int, unit: str
) -> tuple[list[Decimal], str | None]:
    if any(b.amount is not None and b.amount < 0 for b in bars):
        return [], "Negative maturity amount"
    amounts, norm_liq = [], _unit(unit)
    if norm_liq is None or norm_liq[0] not in ISO_4217 or not norm_liq[1]:
        return [], "Liquidity currency/unit not supplied"
    for yr in (year + 1, year + 2):
        yb = [b for b in bars if b.year == yr]
        if not yb:
            return [], f"Missing maturity schedule for {yr}"
        for b in yb:
            if b.amount is None:
                return [], f"Incomplete maturity for {yr}: {b.gap_reason}"
            if _unit(b.unit) != norm_liq:
                return [], "Currency/unit mismatch between liquidity and maturities"
            amounts.append(b.amount)
    return amounts, None


def _liquidity(sections: SectionsArg, as_of: date | None) -> _Liquidity:
    table = _tbl(sections, _LIQ_CHART) or ([], {}, [])
    _, idx, rows = table
    dated = (
        (end, row)
        for row in rows
        if (end := _period_end(_c(row, idx, "period"), actual_only=True))
        and (as_of is None or end <= as_of)
    )
    end, row = max(dated, key=lambda pair: pair[0], default=(None, []))
    period = _c(row, idx, "period")
    parsed = parse_period(period)
    explicit = (
        end if parsed and parsed.span == "date" and parsed.period_class < PeriodClass.PF else None
    )
    cash = _dec(_c(row, idx, "cash"))
    undrawn = _dec(_c(row, idx, "undrawn committed facilities"))
    unit = _c(row, idx, "reporting unit", "unit")
    total = (
        None if cash is None or undrawn is None else _arithmetic([cash, undrawn]).add(cash, undrawn)
    )
    return _Liquidity(
        total,
        unit if _unit(unit) is not None else None,
        end,
        period,
        cash,
        undrawn,
        _maturity_basis(row, table, _chart_basis(sections, _LIQ_CHART), explicit),
    )


def _liquidity_operands(
    liquidity: _Liquidity, schedule: Sequence[tuple[MaturityBar, _RiskBasis]]
) -> tuple[_LiquidityOperand, ...]:
    e = liquidity.evidence
    operands = [
        _LiquidityOperand(metric, value, liquidity.unit or "", liquidity.period, e.basis, e.source)
        for metric, value in (
            ("Cash", liquidity.cash),
            ("Undrawn committed facilities", liquidity.undrawn),
        )
        if value is not None
    ]
    if liquidity.end is not None:
        years = (liquidity.end.year + 1, liquidity.end.year + 2)
        operands.extend(
            _LiquidityOperand(
                "Scheduled maturity",
                bar.amount,
                bar.unit,
                bar.period,
                basis.basis,
                basis.source,
                bar.seniority,
            )
            for bar, basis in schedule
            if bar.year in years and bar.amount is not None
        )
    return tuple(operands)


def extract_maturities_and_liquidity(
    *,
    markdown: str | None = None,
    sections: SectionsArg = None,
    as_of: date | None = None,
    entity_perimeter: str | None = None,
    liquidity_perimeter: str | None = None,
) -> MaturityLiquidityProfile:
    sec, schedule, stacked = _sec(markdown, sections), [], False
    if (t := _tbl(sec, _MAT_CHART)) is not None:
        _, idx, rows = t
        chart = _chart_basis(sec, _MAT_CHART)
        rd = [(r, _c(r, idx, *_SEN_COLS), _c(r, idx, "debt maturing", "amount")) for r in rows]
        amts = [_dec(ac) for _, _, ac in rd]
        sup = [s for (_, s, _), a in zip(rd, amts, strict=True) if a is not None]
        stacked = bool(sup) and all(_gap(s) is None for s in sup)
        for (r, s, ac), a in zip(rd, amts, strict=True):
            per, u = _c(r, idx, "period"), _c(r, idx, "reporting unit", "unit")
            gap = None if a is not None else (_gap(ac) or ac)
            year = int(match[1]) if (match := _ANNUAL.fullmatch(per)) else None
            bar = MaturityBar(per, year, a, u, s if stacked and a is not None else None, gap)
            schedule.append((bar, _maturity_basis(r, t, chart)))
    schedule.sort(key=lambda pair: _period_end(pair[0].period) or date.max)
    liquidity = _liquidity(sec, as_of)
    ep, lp = _perimeter_key(entity_perimeter), _perimeter_key(liquidity_perimeter)
    # Structured sections are the published Coverage handoff. Standalone Markdown callers can
    # also supply an explicit perimeter pair for fixtures and older source tables.
    exact, cgap = _cov_24m(schedule, as_of, liquidity, (ep, lp), published=sections is not None)
    ratio = analytics._rounded(exact) if exact is not None else None
    fraction = analytics._fraction_trace(exact) if exact is not None else None
    status = (
        "withheld" if cgap else ("No maturities due within 24M" if ratio is None else "computed")
    )
    note = None if stacked else "Seniority split not supplied"
    operands = _liquidity_operands(liquidity, schedule) if cgap is None else ()
    bars = tuple(bar for bar, _ in schedule)
    return MaturityLiquidityProfile(
        bars,
        stacked,
        note,
        liquidity.total,
        liquidity.unit,
        ratio,
        status,
        cgap,
        operands,
        fraction,
    )


def _covenant_gap(raw: str, field: str) -> str:
    return raw if _COV_DISCLOSURE.match(raw) else field


def _cov_row(row: Sequence[str], idx: Mapping[str, int], fin_lev: Decimal | None) -> CovenantTest:
    name, dr = _c(row, idx, "test"), _c(row, idx, "direction").casefold()
    d: Literal["max", "min"] | None = (
        "max" if dr in _DIR_MAX else ("min" if dr in _DIR_MIN else None)
    )
    u, td_raw = _c(row, idx, "reporting unit", "unit"), _c(row, idx, "test date")
    tr, cr, hr = (_c(row, idx, field) for field in ("threshold", "current", "headroom"))
    th, cu, hd = (_dec(raw, _COV_DEC, u) for raw in (tr, cr, hr))
    wr = _c(row, idx, "waiver status", "waiver")
    td, wv = (None if _gap(v) or _COV_DISCLOSURE.match(v) else v for v in (td_raw, wr))
    ar = _c(row, idx, "applies").casefold()
    ap = True if ar in _T_APP else (False if ar in _F_APP else None)
    missing = [
        m
        for val, m in (
            (d, "direction"),
            (th, _covenant_gap(tr, "threshold")),
            (cu, _gap(cr) or _covenant_gap(cr, "current")),
            (None if _gap(u) else u, "unit"),
            (td, _covenant_gap(td_raw, "test_date")),
            (wv, _covenant_gap(wr, "waiver_status")),
        )
        if val is None
    ]
    if hr and hd is None:
        missing.append(_gap(hr) or f"Unreadable or unit-mismatched headroom: {hr}")
    if ap is not True:
        missing.append("does not apply" if ap is False else "applies")
    mk = fin_lev if "leverage" in name.casefold() else None
    lbl = "not the tested ratio" if mk is not None else None
    gap = "; ".join(missing) or None
    return CovenantTest(name, d, th, cu, hd, u, td, wv, ap, not missing, gap, mk, lbl)


def extract_covenants(
    *,
    markdown: str | None = None,
    sections: SectionsArg = None,
    financial_leverage: Decimal | None = None,
) -> CovenantProfile:
    _, idx, rows = _tbl(_sec(markdown, sections), "Chart data: covenant headroom") or ([], {}, [])
    return CovenantProfile(tuple(_cov_row(r, idx, financial_leverage) for r in rows))


def _match_fulc(scen: str, fulcra: Mapping[str, str]) -> str | None:
    key = scen.strip().casefold()
    if key in fulcra:
        return fulcra[key]
    pat = re.compile(rf"^{re.escape(key)}\b")
    hits = [v for s, v in fulcra.items() if pat.match(s)]
    return hits[0] if len(hits) == 1 else None


def extract_recovery(
    *, markdown: str | None = None, sections: SectionsArg = None
) -> RecoveryProfile:
    sec = _sec(markdown, sections)
    chart = _tbl(sec, "Chart data: recovery by class")
    if (t := chart or _tbl(sec, "Recovery by class")) is None:
        return RecoveryProfile({})
    fulcra: dict[str, str] = {}
    if (cov := _tbl(sec, "Coverage data")) is not None:
        fulcra = {
            m.group(1).strip().casefold(): val
            for r in cov[2]
            if (m := _FULCRUM_RE.fullmatch(_c(r, cov[1], "field")))
            and _gap(val := _c(r, cov[1], "value")) is None
        }
    if (t6 := _tbl(sec, "T4E.6", _FULCRUM_COLS, _FULCRUM_SCENARIO, code=True)) is not None:
        for r in t6[2]:
            sc = _c(r, t6[1], *_FULCRUM_SCENARIO)
            fl = _c(r, t6[1], *_FULCRUM_COLS)
            if sc and _gap(fl) is None:
                fulcra[sc.casefold()] = fl
    _, idx, rows = t
    is_chart = chart is not None
    grp_t: dict[str, list[RecoveryClass]] = {}
    for r in rows:
        scen, cls_name = _c(r, idx, "scenario"), _c(r, idx, "class")
        if _gap(scen):
            continue
        unit = _c(r, idx, "reporting unit", "unit")
        pr = _c(r, idx, "recovery %" if is_chart else "recovery")
        pct = _dec(pr, _LEAD_DEC) if is_chart else _dec(pr.removesuffix("%").rstrip())
        gap = None if pct is not None else (_gap(pr) or pr or "Unreadable %")
        if not is_chart and unit not in {"", "%"}:
            pct, gap = None, f"Recovery unit is not %: {unit}"
        elif pct is not None and not (0 <= pct <= 100):
            pct, gap = None, "Recovery % outside [0, 100]"
        clm = _dec(_c(r, idx, "claim")) if is_chart else None
        amt = _dec(_c(r, idx, "recovery")) if is_chart else None
        fulc = _match_fulc(scen, fulcra)
        is_f = fulc is not None and cls_name.casefold() == fulc.casefold()
        grp_t.setdefault(scen, []).append(
            RecoveryClass(cls_name, pct, clm, amt, unit, is_f, False, gap)
        )
    scens = {s: ScenarioRecovery(s, _match_fulc(s, fulcra), tuple(v)) for s, v in grp_t.items()}
    return RecoveryProfile(scens)


def _scenario_key(value: str) -> str:
    return _SCENARIO_SEP.sub(" — ", value.casefold(), count=1)


def _pick_stress(
    scens: Sequence[str], indexed: Mapping[str, DownsideScenario]
) -> tuple[str, str | None, str | None]:
    """Base column and the module-designated downside column, else a gap reason.

    Legacy path for handoffs without a Designation column. Known weakness: it reads names, so
    TransDigm's s01 and s02 (both "...stress") report "Several scenarios".
    """

    def is_control(column: str) -> bool:
        key = _scenario_key(column)
        info = indexed.get(key)
        return _SCENARIO_SEP.split(key, maxsplit=1)[0] in {"s00", "base", "control"} or (
            info is not None
            and (info.scenario_id.casefold() == "s00" or "control" in info.name.casefold())
        )

    def designated(column: str) -> bool:
        info = indexed.get(_scenario_key(column))
        return any(_DESIGNATED.search(t) for t in (column, info.name if info else ""))

    base = next((c for c in scens if is_control(c)), scens[0])
    named = [c for c in scens if c != base and designated(c)]
    if len(named) == 1:
        return base, named[0], None
    if not named:
        words = "downside, stress, stressed, severe, adverse or worst"
        return base, None, f"No scenario is designated {words} in the handoff"
    return base, None, f"Several scenarios are designated downside: {', '.join(named)}"


def _designated_column(
    row: DownsideScenario,
    scenarios: Sequence[DownsideScenario],
    indexed: Mapping[str, DownsideScenario],
    columns: Sequence[str],
) -> str | None:
    """T2DS.4 column of a designated row: its id first, else its name or label.

    A name or label match is rejected when it equals another row's scenario id, so one row's
    name cannot pull in the column that belongs to a different scenario.
    """
    own = _scenario_key(row.scenario_id)
    if (by_id := next((c for c in columns if _scenario_key(c) == own), None)) is not None:
        return by_id
    other_ids = {_scenario_key(s.scenario_id) for s in scenarios if s is not row}
    return next(
        (
            c
            for c in columns
            if indexed.get(_scenario_key(c)) is row and _scenario_key(c) not in other_ids
        ),
        None,
    )


def _pick_designated(
    scenarios: Sequence[DownsideScenario],
    indexed: Mapping[str, DownsideScenario],
    columns: Sequence[str],
) -> tuple[str, str | None, str | None]:
    """Control and Downside columns from CP-2A's Designation column; no name guessing."""
    picks: list[str] = []
    for label in ("Control", "Downside"):
        found = [s for s in scenarios if (s.designation or "").casefold() == label.casefold()]
        if not found:
            return "", None, f"No scenario is designated {label} in T2DS.1"
        if len(found) > 1:
            ids = ", ".join(s.scenario_id for s in found)
            return "", None, f"Several scenarios are designated {label} in T2DS.1: {ids}"
        column = _designated_column(found[0], scenarios, indexed, columns)
        if column is None:
            return "", None, f"Scenario {found[0].scenario_id} ({label}) has no column in T2DS.4"
        picks.append(column)
    if picks[0] == picks[1]:
        return "", None, f"Control and Downside share T2DS.4 column {picks[0]}"
    return picks[0], picks[1], None


def extract_downside_stress(
    *, markdown: str | None = None, sections: SectionsArg = None
) -> DownsideProfile:
    sec = _sec(markdown, sections)
    scenarios: list[DownsideScenario] = []
    indexed: dict[str, DownsideScenario] = {}
    has_designation = False
    if (t1 := _tbl(sec, "T2DS.1", code=True)) is not None:
        hdrs, idx, rows = t1
        has_designation = "designation" in idx
        eb = next((h for h in hdrs if "ebitda decline" in h.casefold()), "")
        inc = next(
            (h for h in hdrs if "interest increase" in h.casefold().replace(" rate ", " ")), ""
        )
        for r in rows:
            sid, sn = _c(r, idx, "scenario id", "scenario"), _c(r, idx, "name")
            if _gap(sid):
                continue
            full = sid
            if "name" not in idx:
                sid, _, sn = _SCENARIO_SEP.sub(" — ", full, count=1).partition(" — ")
            des = _c(r, idx, "designation") or None
            scenario = DownsideScenario(sid, sn, _c(r, idx, eb), _c(r, idx, inc), des)
            scenarios.append(scenario)
            for key in (full, sid, sn):
                indexed.setdefault(_scenario_key(key), scenario)
    headers, idx, rows = _tbl(sec, "T2DS.4", code=True) or ([], {}, [])
    keys = {_scenario_key(k) for k in idx if _STRESS_HEADER.fullmatch(k)}
    allowed = indexed if t1 is not None else keys
    sc = [headers[pos] for key, pos in idx.items() if key and _scenario_key(key) in allowed]
    dumbbells: list[DownsideDumbbell] = []
    gap_reason: str | None = None
    bc, dc = "", None  # type: str, str | None
    if has_designation:
        bc, dc, gap_reason = _pick_designated(scenarios, indexed, sc)
    elif len(sc) >= 2:
        bc, dc, gap_reason = _pick_stress(sc, indexed)
    if dc is not None:
        for r in rows:
            br, dr = _c(r, idx, bc), _c(r, idx, dc)
            bv, dv = _dec(br, _LEAD_DEC), _dec(dr, _LEAD_DEC)
            gaps = "; ".join(_gap(raw) or raw for raw, v in ((br, bv), (dr, dv)) if v is None)
            met = _c(r, idx, "metric") or r[0]
            dumbbells.append(DownsideDumbbell(met, bc, dc, bv, dv, gaps or None))
    return DownsideProfile(tuple(scenarios), tuple(dumbbells), gap_reason)
