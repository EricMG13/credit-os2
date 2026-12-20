"""CP-3D's deterministic math gate: bond yields, YTW, spreads, and break-even default rates
(`deploy_workflow.method_scripts`).

Dual-path pricing engine:
- Path A invokes the verified archived `bond_analytics.py` (`loaded.script.compute`) directly for
  regular semiannual `ACT/365F` coupon-date bonds with zero accrued interest.
- Path B uses an exact `Decimal` dated-cash-flow engine for US HY `30/360`, dated mid-coupon
  settlement with accrued interest, annual compounding, negative yields/benchmarks/spreads, and
  non-calculable break-even boundary cases.

Every required convention (`day_count`, `compounding`, settlement/maturity basis, recovery,
horizon) must be explicitly disclosed per row or in a convention lock block; unstated conventions
or inputs emit explicit `Outcome(..., status="not checked", reason=...)` and are never defaulted.
"""

from __future__ import annotations

import calendar
import re
import types
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal, InvalidOperation, localcontext
from typing import Any, Literal

from deploy_workflow import method_scripts as core
from deploy_workflow.method_scripts import (
    ARCHIVE,
    Loaded,
    Outcome,
    Table,
    Upstream,
    _Claim,
    _judged,
    _label,
    _NotChecked,
    _plain,
    _Where,
    blank,
    register_table,
    said_none,
)

BOND_ANALYTICS = ARCHIVE + "skills/cp-3d-market-implied-risk/scripts/bond_analytics.py"
MAX_PERIODS = 1000
YIELD_STEP = 1e-4  # 1e-4 percentage points = 0.01 bps (bond_analytics.py rounds to 1e-6)
SPREAD_STEP = 0.5  # 0.5 bps minimum step

DayCount = Literal["ACT/365F", "30/360"]
Compounding = Literal["semi-annual", "annual"]
PriceBasis = Literal["clean", "dirty"]

YTM_FORMULA = (
    "YTM solves PV(cashflows, y) = dirty price (clean price + accrued interest) under the stated "
    "day count and compounding"
)
YTW_FORMULA = (
    "YTW = min(YTM, all YTCs across the stated call schedule) under the stated day count and "
    "compounding"
)
YTC_FORMULA = "YTC solves PV(call cashflows, y) = dirty price across the active call schedule"
SPREAD_FORMULA = "Spread (bps) = (YTW - benchmark yield) x 10,000"
BE_ANNUAL_FORMULA = (
    "Annual break-even default = (spread_bps / 10,000) / (1 - recovery) (bond_analytics.py)"
)
BE_CUM_FORMULA = (
    "Cumulative break-even default = 1 - (1 - annual break-even) ** horizon (bond_analytics.py)"
)
_PCT_FORMULAS = {
    "YTM": YTM_FORMULA,
    "YTW": YTW_FORMULA,
    "YTC": YTC_FORMULA,
    "Break-even default (annual)": BE_ANNUAL_FORMULA,
    "Break-even default (cumulative)": BE_CUM_FORMULA,
}

CP3D_NOTE = (
    "Python checks T3E.1, T3E.2 and T3E.5 after you answer with `bond_analytics.py` (plus exact "
    "`30/360`, dated-settlement and signed-spread checks; you cannot run it): YTM, YTW across the "
    "call schedule, spread in bps, and break-even default rates. Disclose conventions explicitly "
    "(per row or `### Convention lock`): `day_count` (`ACT/365F` or `30/360`), `compounding` "
    "(`semi-annual` or `annual`), settlement (`coupon-date` or `YYYY-MM-DD`, with `accrued` if "
    "non-zero), call schedule (`call <date or Ny> @ <price>`), benchmark yield (`%`), and "
    "explicit `recovery` and `horizon` in T3E.5. Unstated conventions or inputs stay `not checked` "
    "(never defaulted); disagreements are sent back for repair.\n\n"
)

_PCT_CAP = (
    r"(\(\s*\d[\d,]*(?:\.\d+)?\s*%\s*\)|\(\s*\d[\d,]*(?:\.\d+)?\s*\)\s*%|"
    r"[-+]?\d[\d,]*(?:\.\d+)?\s*%)"
)
_PCT_TOKEN_RE = re.compile(_PCT_CAP)
_BPS_TOKEN_RE = re.compile(
    r"(\(\s*\d[\d,]*(?:\.\d+)?\s*\)|[-+]?\d[\d,]*(?:\.\d+)?)\s*(?:bps?|bp)\b",
    re.IGNORECASE,
)
_SUPPORTED_DAY_COUNTS: tuple[tuple[re.Pattern[str], DayCount], ...] = (
    (re.compile(r"\b(?:act(?:ual)?/365\s*f(?:ixed)?)\b", re.IGNORECASE), "ACT/365F"),
    (
        re.compile(
            r"(?:\b(?:us|nasd)\s+)?\b30/360(?:\s+(?:us|nasd|bond\s+basis))?\b",
            re.IGNORECASE,
        ),
        "30/360",
    ),
)
_UNSUPPORTED_DAY_COUNT = re.compile(
    r"\b(?:act(?:ual)?/act(?:ual)?|act(?:ual)?/360|30e/360|eurobond\s+30/360|"
    r"act(?:ual)?/365l|act(?:ual)?/365(?!\s*f))\b",
    re.IGNORECASE,
)
_SEMI_ANNUAL_RE = re.compile(r"\b(?:semi[- ]?annual(?:ly)?|s\.a\.)\b", re.IGNORECASE)
_ANNUAL_RE = re.compile(r"(?<!semi-)(?<!semi )\bannual(?:ly)?\b", re.IGNORECASE)
_UNSUPPORTED_COMP = re.compile(r"\b(?:quarterly|monthly|continuous(?:ly)?)\b", re.IGNORECASE)
_SETTLEMENT_KV_RE = re.compile(
    r"\bsettlement(?:\s+(?:date|basis))?\s*[:=]?\s*(\d{4}-\d{2}-\d{2}|coupon[- ]date)\b",
    re.IGNORECASE,
)
_COUPON_DATE_RE = re.compile(r"\bcoupon[- ]date(?:\s+settlement)?\b", re.IGNORECASE)
_ACCRUED_RE = re.compile(
    r"\baccrued(?:\s+interest)?\s*[:=]?\s*([-+]?\d[\d,]*(?:\.\d+)?)\b",
    re.IGNORECASE,
)
_ISO_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
_YEARS_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:years?|yrs?|y)\b", re.IGNORECASE)
_CALL_LEG_RE = re.compile(
    r"(\d{4}-\d{2}-\d{2}|\d+(?:\.\d+)?\s*(?:years?|yrs?|y))\s*(?:@|at)\s*(par|\d+(?:\.\d+)?)\b",
    re.IGNORECASE,
)
_NC_PRICE_RE = re.compile(
    r"\b(?:nc|non[- ]?call)\s*(\d+(?:\.\d+)?)\s*(?:@|at)\s*(par|\d+(?:\.\d+)?)\b",
    re.IGNORECASE,
)
_NC_PERIOD_RE = re.compile(
    r"\b(?:nc\s*\d+|non[- ]?call\s+\d+|non[- ]?callable\s+until\b)",
    re.IGNORECASE,
)
_MAKE_WHOLE_RE = re.compile(r"\b(?:make[- ]?whole|mwc)\b|\bT\s*\+\s*\d+", re.IGNORECASE)
_FLOAT_COUPON_RE = re.compile(
    r"\b(?:sofr|euribor|sonia|libor|estr|tonar|floating|frn|base\s*\+)\b",
    re.IGNORECASE,
)
_OTHER_SPREAD_RE = re.compile(
    r"\b(?:oas|dm|option[- ]adjusted|z[- ]?spread|discount[- ]margin|no\s+flat\s+benchmark)\b",
    re.IGNORECASE,
)
_EXCLUDED_H2_RE = re.compile(
    r"^##\s+(?:\d+[.)]\s*)?(?:gaps|limitations|sources|evidence)\b",
    re.IGNORECASE,
)
_CONV_HEADING_RE = re.compile(
    r"\b(?:convention\s+lock|calculation\s+conventions?|benchmark\s+and\s+calculation\s+lock|"
    r"bond\s+conventions?|pricing\s+conventions?)\b",
    re.IGNORECASE,
)
_TOP_KV_RE = re.compile(
    r"^(?:[-*•]\s*)?(?:day[_ ]?count|compounding|settlement(?:\s+(?:date|basis))?|"
    r"price[_ ]?basis|accrued(?:\s+interest)?)\s*[:=]\s*\S+",
    re.IGNORECASE,
)
_CONV_COL_ALIASES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("day_count", ("day_count", "day count", "daycount")),
    ("compounding", ("compounding", "compounding frequency", "frequency", "freq")),
    ("settlement", ("settlement", "settlement date", "settle date", "settlement basis")),
    ("price_basis", ("price_basis", "price basis")),
    ("accrued", ("accrued", "accrued interest")),
)
_CONV_TABLE_KEYS = frozenset(
    k for _, names in _CONV_COL_ALIASES for k in (_label(n) for n in names)
)


@dataclass(frozen=True)
class BondConvention:
    """Locked bond calculation conventions."""

    day_count: DayCount
    compounding: Compounding
    settlement_date: date | None = None
    price_basis: PriceBasis = "clean"
    accrued_interest: Decimal | None = None

    @property
    def freq(self) -> int:
        return 2 if self.compounding == "semi-annual" else 1


@dataclass(frozen=True)
class _PartialConvention:
    """Parsed convention fields before validation."""

    day_count: DayCount | None = None
    unsupported_day_count: str | None = None
    day_count_conflict: bool = False
    compounding: Compounding | None = None
    unsupported_compounding: str | None = None
    compounding_conflict: bool = False
    settlement_date: date | None = None
    coupon_date_settlement: bool = False
    price_basis: PriceBasis | None = None
    accrued_interest: Decimal | None = None

    def merge(self, override: _PartialConvention, *, doc_level: bool = False) -> _PartialConvention:
        """Merge convention fields; doc-level conflicting values remain unset."""
        has_dc_ovr = bool(override.day_count or override.unsupported_day_count)
        has_comp_ovr = bool(override.compounding or override.unsupported_compounding)
        dc_conflict = override.day_count_conflict or (
            self.day_count_conflict and (doc_level or not has_dc_ovr)
        )
        comp_conflict = override.compounding_conflict or (
            self.compounding_conflict and (doc_level or not has_comp_ovr)
        )
        if doc_level:
            if self.day_count and override.day_count and self.day_count != override.day_count:
                dc_conflict = True
            if (
                self.compounding
                and override.compounding
                and self.compounding != override.compounding
            ):
                comp_conflict = True
        dc = None if dc_conflict else (override.day_count or self.day_count)
        comp = None if comp_conflict else (override.compounding or self.compounding)
        return _PartialConvention(
            day_count=dc,
            unsupported_day_count=(
                override.unsupported_day_count
                if (override.unsupported_day_count or override.day_count)
                else self.unsupported_day_count
            ),
            day_count_conflict=dc_conflict,
            compounding=comp,
            unsupported_compounding=(
                override.unsupported_compounding
                if (override.unsupported_compounding or override.compounding)
                else self.unsupported_compounding
            ),
            compounding_conflict=comp_conflict,
            settlement_date=(
                None
                if override.coupon_date_settlement
                else (override.settlement_date or self.settlement_date)
            ),
            coupon_date_settlement=(
                override.coupon_date_settlement
                or (self.coupon_date_settlement and override.settlement_date is None)
            ),
            price_basis=override.price_basis or self.price_basis,
            accrued_interest=(
                override.accrued_interest
                if override.accrued_interest is not None
                else self.accrued_interest
            ),
        )


@dataclass(frozen=True)
class CallLeg:
    """One fixed call leg in a bond's call schedule."""

    call_price: Decimal
    call_years: Decimal | None = None
    call_date: date | None = None


@dataclass(frozen=True)
class BondSpec:
    """Inputs to deterministic bond analytics."""

    price: Decimal
    coupon: Decimal
    convention: BondConvention
    years_to_maturity: Decimal | None = None
    maturity_date: date | None = None
    call_schedule: tuple[CallLeg, ...] = ()
    benchmark_yield: Decimal | None = None
    recovery: Decimal | None = None
    horizon_years: Decimal | None = None


@dataclass(frozen=True)
class BondAnalyticsResult:
    """Deterministic analytics output across Path A (`bond_analytics.py`) or Path B (`decimal`)."""

    engine: Literal["bond_analytics", "decimal"]
    day_count: DayCount
    compounding: Compounding
    accrued_interest: Decimal
    dirty_price: Decimal
    yield_to_maturity: Decimal | None
    yield_to_worst: Decimal | None
    worst_is_maturity: bool | None
    call_yields: tuple[tuple[str, Decimal | None], ...]
    benchmark_yield: Decimal | None
    spread_bps: Decimal | None
    recovery: Decimal | None
    horizon_years: Decimal | None
    breakeven_annual: Decimal | None
    breakeven_cumulative: Decimal | None
    breakeven_status: Literal["calculated", "not_calculable", "missing_inputs"]
    breakeven_reason: str


@dataclass(frozen=True)
class _ParsedNumber:
    value: Decimal
    places: int
    raw: str


@dataclass(frozen=True)
class _SecurityTerm:
    security_id: str
    coupon: _ParsedNumber
    years_to_maturity: Decimal | None
    maturity_date: date | None
    call_schedule: tuple[CallLeg, ...]
    call_parse_error: str | None
    row_conv: _PartialConvention


@dataclass(frozen=True)
class _SnapshotRow:
    security_id: str
    price: _ParsedNumber | None
    price_error: str | None
    price_basis_hint: PriceBasis | None
    ytm_stated: str | None
    ytw_stated: str | None
    ytc_stated: str | None
    single_yield_stated: str | None
    spread_stated: str | None  # the figure as written, in bps or, if so written, in percent
    spread_in_percent: bool
    spread_cell: str | None
    spread_error: str | None
    benchmark: _ParsedNumber | None
    benchmark_error: str | None
    row_conv: _PartialConvention


@dataclass(frozen=True)
class _SecurityContext:
    term: _SecurityTerm
    snap: _SnapshotRow
    spec: BondSpec
    result: BondAnalyticsResult
    ytm_slack_pct: float
    ytw_slack_pct: float
    ytc_slack_pct: float


@dataclass(frozen=True)
class _BreakevenEval:
    sec_id: str
    implied_cell: str
    is_nc: bool
    ann_cell: str | None
    cum_cell: str | None
    annual: Decimal | None
    cum: Decimal | None
    be_status: Literal["calculated", "not_calculable", "missing_inputs"]
    be_reason: str
    spread_bps: Decimal
    spread_slack_bps: float
    rec_parsed: _ParsedNumber
    horizon: Decimal | None


def _out(
    figure: str,
    register: str,
    row: str,
    status: core.Status,
    **kw: Any,
) -> Outcome:
    return Outcome("CP-3D", BOND_ANALYTICS, figure, register, row, status, **kw)


def _where(figure: str, register: str) -> _Where:
    return _Where("CP-3D", BOND_ANALYTICS, figure, register)


def _nc_t3e2(fig: str, row: str, reason: str, stated: str | None = None) -> Outcome:
    return _out(fig, "T3E.2", row, "not checked", stated=stated, reason=reason)


def _nc_t3e5(row: str, reason: str, stated: str | None = None) -> Outcome:
    return _out("Break-even default", "T3E.5", row, "not checked", stated=stated, reason=reason)


# --- pure Decimal math engine -------------------------------------------------------------------


def year_fraction_30_360(start: date, end: date) -> Decimal:
    """US 30/360 (NASD / Bond Basis) year fraction between two dates."""
    d1 = 30 if start.day == 31 else start.day
    d2 = 30 if (end.day == 31 and d1 == 30) else end.day
    numerator = 360 * (end.year - start.year) + 30 * (end.month - start.month) + (d2 - d1)
    return Decimal(numerator) / Decimal(360)


def year_fraction_act_365f(start: date, end: date) -> Decimal:
    """ACT/365F (Actual/365 Fixed) year fraction between two dates."""
    return Decimal((end - start).days) / Decimal(365)


def _step_back_months(anchor: date, months: int) -> date:
    total = anchor.year * 12 + (anchor.month - 1) - months
    year, month_zero = divmod(total, 12)
    month = month_zero + 1
    day = min(anchor.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def _year_fraction(start: date, end: date, day_count: DayCount) -> Decimal:
    return (
        year_fraction_30_360(start, end)
        if day_count == "30/360"
        else year_fraction_act_365f(start, end)
    )


def _roll_coupon_grid(maturity: date, settlement: date, freq: int) -> tuple[date, list[date]]:
    """Return ``(prev_coupon, future_dates)`` rolled backward from ``maturity``."""
    step = 12 // freq
    future_reversed: list[date] = []
    prev_coupon: date | None = None
    for k in range(MAX_PERIODS + 1):
        coupon_dt = _step_back_months(maturity, k * step)
        if coupon_dt > settlement:
            future_reversed.append(coupon_dt)
        else:
            prev_coupon = coupon_dt
            break
    if prev_coupon is None or not future_reversed:
        raise ValueError(f"schedule exceeds {MAX_PERIODS} coupon periods")
    return prev_coupon, list(reversed(future_reversed))


def _init_dated_grid(
    maturity: date, settlement: date, conv: BondConvention
) -> tuple[date, list[date], Decimal, Decimal]:
    """Return ``(prev_coupon, future_dates, period_yf, w1)`` anchored at ``maturity``."""
    prev_coupon, future_dates = _roll_coupon_grid(maturity, settlement, conv.freq)
    next_coupon = future_dates[0]
    period_yf = _year_fraction(prev_coupon, next_coupon, conv.day_count)
    if period_yf <= 0:
        raise ValueError("non-positive coupon period length")
    w1 = _year_fraction(settlement, next_coupon, conv.day_count) / period_yf
    return prev_coupon, future_dates, period_yf, w1


def dated_schedule(
    coupon: Decimal,
    maturity: date,
    settlement: date,
    *,
    convention: BondConvention | None = None,
    redemption: Decimal = Decimal(100),
) -> tuple[tuple[tuple[Decimal, Decimal], ...], Decimal]:
    """Build backward-rolled dated cashflows ``(w_k, cf_k)`` in coupon periods and accrued."""
    conv = convention or BondConvention("30/360", "semi-annual")
    if coupon < 0 or redemption <= 0 or settlement >= maturity:
        raise ValueError(
            "dated_schedule requires non-negative coupon, positive redemption, "
            "settlement < maturity"
        )
    prev_coupon, future_dates, period_yf, w1 = _init_dated_grid(maturity, settlement, conv)
    per_coupon = coupon / Decimal(conv.freq)
    accrued = (
        Decimal(0)
        if settlement == prev_coupon
        else per_coupon * (_year_fraction(prev_coupon, settlement, conv.day_count) / period_yf)
    )
    n = len(future_dates)
    cashflows = tuple(
        (w1 + Decimal(idx), per_coupon + (redemption if idx == n - 1 else Decimal(0)))
        for idx in range(n)
    )
    return cashflows, accrued


def dated_call_schedule(
    coupon: Decimal,
    maturity: date,
    settlement: date,
    leg: CallLeg,
    convention: BondConvention | None = None,
) -> tuple[tuple[Decimal, Decimal], ...]:
    """Build maturity-anchored dated cashflows ``(w_k, cf_k)`` up to ``leg.call_date``."""
    conv = convention or BondConvention("30/360", "semi-annual")
    call_date = leg.call_date
    if call_date is None or call_date <= settlement or call_date >= maturity or leg.call_price <= 0:
        raise ValueError("dated_call_schedule requires settlement < call_date < maturity")
    prev_coupon, future_dates, _, w1 = _init_dated_grid(maturity, settlement, conv)
    per_coupon = coupon / Decimal(conv.freq)
    grid = [prev_coupon, *future_dates]
    for idx, c_next in enumerate(future_dates):
        if call_date == c_next:
            cfs = [(w1 + Decimal(i), per_coupon) for i in range(idx)]
            cfs.append((w1 + Decimal(idx), per_coupon + leg.call_price))
            return tuple(cfs)
        if call_date < c_next:
            c_prev = grid[idx]
            enc_yf = _year_fraction(c_prev, c_next, conv.day_count)
            if enc_yf <= 0:
                raise ValueError("non-positive enclosing coupon period")
            frac = _year_fraction(c_prev, call_date, conv.day_count) / enc_yf
            w_call = (
                _year_fraction(settlement, call_date, conv.day_count) / enc_yf
                if idx == 0
                else w1 + Decimal(idx - 1) + frac
            )
            cfs = [(w1 + Decimal(i), per_coupon) for i in range(idx)]
            cfs.append((w_call, per_coupon * frac + leg.call_price))
            return tuple(cfs)
    raise ValueError("call_date must precede maturity")


def _horizon_schedule(
    coupon: Decimal,
    years: Decimal,
    freq: int,
    redemption: Decimal = Decimal(100),
) -> tuple[tuple[Decimal, Decimal], ...] | None:
    if years <= 0 or coupon < 0 or redemption <= 0:
        return None
    periods = years * Decimal(freq)
    if periods != periods.to_integral_value():
        return None
    n = int(periods)
    if n <= 0 or n > MAX_PERIODS:
        return None
    per = coupon / Decimal(freq)
    return tuple(
        (Decimal(i), per + (redemption if i == n else Decimal(0))) for i in range(1, n + 1)
    )


def _pv_decimal(rate: Decimal, cashflows: Sequence[tuple[Decimal, Decimal]], freq: int) -> Decimal:
    base = Decimal(1) + rate / Decimal(freq)
    if base <= 0:
        return Decimal("Infinity")
    return sum((cf if w == 0 else cf * (base ** (-w)) for w, cf in cashflows), Decimal(0))


def solve_yield_decimal(
    dirty_price: Decimal,
    cashflows: Sequence[tuple[Decimal, Decimal]],
    *,
    freq: int = 2,
) -> Decimal | None:
    """Solve annualized yield via monotonic ``Decimal`` bisection on ``[-0.95, 10.0]``."""
    if dirty_price <= 0 or not cashflows or freq <= 0:
        return None
    with localcontext() as ctx:
        ctx.prec = 34
        lo, hi = Decimal("-0.95"), Decimal("10.0")
        f_lo = _pv_decimal(lo, cashflows, freq) - dirty_price
        f_hi = _pv_decimal(hi, cashflows, freq) - dirty_price
        if f_lo == 0:
            return lo
        if f_hi == 0:
            return hi
        if f_lo * f_hi > 0:
            return None
        tol = Decimal("1e-13")
        for _ in range(120):
            mid = (lo + hi) / Decimal(2)
            f_mid = _pv_decimal(mid, cashflows, freq) - dirty_price
            if abs(f_mid) <= tol or (hi - lo) <= tol:
                return mid
            if (f_lo > 0 and f_mid > 0) or (f_lo < 0 and f_mid < 0):
                lo, f_lo = mid, f_mid
            else:
                hi = mid
        return (lo + hi) / Decimal(2)


# --- dual-path bond analytics engine ------------------------------------------------------------


def _is_regular_half_year(years: Decimal | None) -> bool:
    if years is None or years <= 0:
        return False
    periods = years * Decimal(2)
    return periods == periods.to_integral_value() and 1 <= int(periods) <= MAX_PERIODS


def _can_use_bond_analytics(spec: BondSpec) -> bool:
    conv = spec.convention
    if conv.day_count != "ACT/365F" or conv.compounding != "semi-annual":
        return False
    if conv.settlement_date is not None or (conv.accrued_interest or Decimal(0)) != 0:
        return False
    if spec.price <= 0 or spec.coupon < 0 or not _is_regular_half_year(spec.years_to_maturity):
        return False
    if spec.horizon_years is not None and spec.horizon_years < 0:
        return False
    if spec.recovery is not None and not Decimal(0) <= spec.recovery <= Decimal(1):
        return False
    return all(
        leg.call_date is None
        and _is_regular_half_year(leg.call_years)
        and leg.call_price > 0
        and spec.years_to_maturity is not None
        and leg.call_years is not None
        and leg.call_years < spec.years_to_maturity
        for leg in spec.call_schedule
    )


def _compute_breakeven(
    spread_bps: Decimal | None,
    recovery: Decimal | None,
    horizon_years: Decimal | None,
) -> tuple[
    Decimal | None,
    Decimal | None,
    Literal["calculated", "not_calculable", "missing_inputs"],
    str,
]:
    if recovery is not None and not Decimal(0) <= recovery <= Decimal(1):
        raise ValueError(f"recovery_assumption {recovery} must be a decimal between 0 and 1")
    if horizon_years is not None and horizon_years < Decimal(0):
        raise ValueError("horizon_years must be nonnegative")
    if spread_bps is None or recovery is None:
        return None, None, "missing_inputs", ""
    if recovery == Decimal(1):
        return (
            None,
            None,
            "not_calculable",
            "100% recovery gives zero LGD; break-even default rate is Not Calculable",
        )
    if spread_bps < Decimal(0):
        return (
            None,
            None,
            "not_calculable",
            "negative spread cannot compensate positive default loss",
        )
    with localcontext() as ctx:
        ctx.prec = 34
        annual = (spread_bps / Decimal(10000)) / (Decimal(1) - recovery)
        if annual > Decimal(1):
            return (
                None,
                None,
                "not_calculable",
                (
                    "spread and recovery imply a break-even default rate outside 0 to 1; "
                    "this probability model does not apply"
                ),
            )
        cum = (
            Decimal(1) - (Decimal(1) - annual) ** horizon_years
            if horizon_years is not None
            else None
        )
        return annual, cum, "calculated", ""


def _dec_or_none(value: float | None) -> Decimal | None:
    return None if value is None else Decimal(str(value))


def _compute_path_a(spec: BondSpec, loaded: Loaded) -> BondAnalyticsResult:
    payload: dict[str, Any] = {
        "convention": {"day_count": "ACT/365F", "compounding": "semi-annual"},
        "price": float(spec.price),
        "coupon": float(spec.coupon),
        "years_to_maturity": float(spec.years_to_maturity or 0),
        "call_schedule": [
            {"years": float(leg.call_years or 0), "price": float(leg.call_price)}
            for leg in spec.call_schedule
        ],
    }
    for key, val in (
        ("benchmark_yield", spec.benchmark_yield),
        ("recovery_assumption", spec.recovery),
        ("horizon_years", spec.horizon_years),
    ):
        if val is not None:
            payload[key] = float(val)

    try:
        res = loaded.script.compute(payload)
        be_status: Literal["calculated", "not_calculable", "missing_inputs"] = (
            "calculated"
            if res.get("breakeven_default_annual") is not None
            else ("not_calculable" if spec.recovery == Decimal(1) else "missing_inputs")
        )
        be_reason = (
            "100% recovery gives zero LGD; break-even default rate is Not Calculable"
            if be_status == "not_calculable"
            else ""
        )
        annual = _dec_or_none(res.get("breakeven_default_annual"))
        cum = _dec_or_none(res.get("breakeven_default_cumulative"))
    except ValueError as exc:
        if "outside 0 to 1" not in str(exc):
            raise
        payload.pop("recovery_assumption", None)
        res = loaded.script.compute(payload)
        annual, cum, be_status, be_reason = _compute_breakeven(
            _dec_or_none(res.get("spread_bps")), spec.recovery, spec.horizon_years
        )

    calls = tuple(
        (f"{leg.call_years}y @ {leg.call_price}", _dec_or_none(c.get("yield")))
        for leg, c in zip(spec.call_schedule, res.get("call_schedule", []), strict=False)
    )
    return BondAnalyticsResult(
        engine="bond_analytics",
        day_count="ACT/365F",
        compounding="semi-annual",
        accrued_interest=Decimal(0),
        dirty_price=spec.price,
        yield_to_maturity=_dec_or_none(res.get("yield_to_maturity")),
        yield_to_worst=_dec_or_none(res.get("yield_to_worst")),
        worst_is_maturity=res.get("worst_is_maturity"),
        call_yields=calls,
        benchmark_yield=spec.benchmark_yield,
        spread_bps=_dec_or_none(res.get("spread_bps")),
        recovery=spec.recovery,
        horizon_years=spec.horizon_years,
        breakeven_annual=annual,
        breakeven_cumulative=cum,
        breakeven_status=be_status,
        breakeven_reason=be_reason,
    )


def _solve_call_leg(
    leg: CallLeg,
    spec: BondSpec,
    dirty_price: Decimal,
    *,
    ytm_periods: int | None = None,
    on_coupon_date: bool = False,
) -> tuple[str, Decimal | None]:
    conv = spec.convention
    if leg.call_date is not None and conv.settlement_date is not None:
        label = f"{leg.call_date.isoformat()} @ {leg.call_price}"
        if spec.maturity_date is None or leg.call_date >= spec.maturity_date:
            return label, None
        cfs = dated_call_schedule(spec.coupon, spec.maturity_date, conv.settlement_date, leg, conv)
        return label, solve_yield_decimal(dirty_price, cfs, freq=conv.freq)
    if leg.call_years is not None:
        label = f"{leg.call_years}y @ {leg.call_price}"
        dated_mismatch = spec.maturity_date is not None and conv.settlement_date is not None
        dated_ok = (
            on_coupon_date
            and dirty_price == spec.price
            and ytm_periods is not None
            and leg.call_years * Decimal(conv.freq) < Decimal(ytm_periods)
        )
        if dated_mismatch and not dated_ok:
            return label, None
        if spec.years_to_maturity is not None and leg.call_years >= spec.years_to_maturity:
            return label, None
        cfs_h = _horizon_schedule(spec.coupon, leg.call_years, conv.freq, redemption=leg.call_price)
        return label, (solve_yield_decimal(dirty_price, cfs_h, freq=conv.freq) if cfs_h else None)
    return f"call @ {leg.call_price}", None


def _compute_path_b(spec: BondSpec) -> BondAnalyticsResult:
    conv = spec.convention
    on_coupon_date = False
    if spec.maturity_date is not None and conv.settlement_date is not None:
        ytm_cfs, computed_accrued = dated_schedule(
            spec.coupon, spec.maturity_date, conv.settlement_date, convention=conv
        )
        on_coupon_date = computed_accrued == Decimal(0)
        accrued = conv.accrued_interest if conv.accrued_interest is not None else computed_accrued
    elif spec.years_to_maturity is not None:
        accrued = conv.accrued_interest or Decimal(0)
        ytm_cfs = _horizon_schedule(spec.coupon, spec.years_to_maturity, conv.freq) or ()
    else:
        accrued = conv.accrued_interest or Decimal(0)
        ytm_cfs = ()

    dirty_price = spec.price if conv.price_basis == "dirty" else spec.price + accrued
    ytm = solve_yield_decimal(dirty_price, ytm_cfs, freq=conv.freq) if ytm_cfs else None
    active_calls = tuple(
        leg
        for leg in spec.call_schedule
        if not (
            conv.settlement_date is not None
            and leg.call_date is not None
            and leg.call_date <= conv.settlement_date
        )
    )
    ytm_len = len(ytm_cfs) if ytm_cfs else None
    call_yields = tuple(
        _solve_call_leg(leg, spec, dirty_price, ytm_periods=ytm_len, on_coupon_date=on_coupon_date)
        for leg in active_calls
    )
    ytw: Decimal | None = None
    worst_is_mat: bool | None = None
    if ytm is not None and all(y is not None for _, y in call_yields):
        ytw = min([ytm, *(y for _, y in call_yields if y is not None)])
        worst_is_mat = ytw == ytm

    spread_bps = (
        (ytw - spec.benchmark_yield) * Decimal(10000)
        if (ytw is not None and spec.benchmark_yield is not None)
        else None
    )
    annual, cum, be_status, be_reason = _compute_breakeven(
        spread_bps, spec.recovery, spec.horizon_years
    )
    return BondAnalyticsResult(
        engine="decimal",
        day_count=conv.day_count,
        compounding=conv.compounding,
        accrued_interest=accrued,
        dirty_price=dirty_price,
        yield_to_maturity=ytm,
        yield_to_worst=ytw,
        worst_is_maturity=worst_is_mat,
        call_yields=call_yields,
        benchmark_yield=spec.benchmark_yield,
        spread_bps=spread_bps,
        recovery=spec.recovery,
        horizon_years=spec.horizon_years,
        breakeven_annual=annual,
        breakeven_cumulative=cum,
        breakeven_status=be_status,
        breakeven_reason=be_reason,
    )


def compute_bond_analytics(spec: BondSpec, loaded: Loaded | None = None) -> BondAnalyticsResult:
    """Compute bond yields, YTW, benchmark spread, and break-even default rates."""
    if loaded is not None and _can_use_bond_analytics(spec):
        return _compute_path_a(spec, loaded)
    return _compute_path_b(spec)


# --- convention & cell parsing ------------------------------------------------------------------


def _parse_iso_date(text: str) -> date | None:
    m = _ISO_DATE_RE.search(text)
    if not m:
        return None
    try:
        return date.fromisoformat(m[1])
    except ValueError:
        return None


def _parse_decimal_token(raw: str) -> _ParsedNumber | None:
    cleaned = _plain(raw).strip()
    if not cleaned:
        return None
    no_pct = cleaned[:-1].strip() if cleaned.endswith("%") else cleaned
    neg = no_pct.startswith("(") and no_pct.endswith(")")
    body = no_pct[1:-1].strip() if neg else no_pct
    body = body.removesuffix("%").strip().replace(",", "")
    if not re.fullmatch(r"[-+]?\d+(?:\.\d+)?", body):
        return None
    try:
        val = Decimal(body)
    except InvalidOperation:
        return None
    if neg:
        val = -val
    places = len(body.partition(".")[2]) if "." in body else 0
    return _ParsedNumber(val, places, cleaned)


def _scan_day_count(plain: str) -> tuple[DayCount | None, str | None, bool]:
    m_bad = _UNSUPPORTED_DAY_COUNT.search(plain)
    masked = _UNSUPPORTED_DAY_COUNT.sub(" ", plain)
    matched = [dc for pattern, dc in _SUPPORTED_DAY_COUNTS if pattern.search(masked)]
    if len(matched) > 1 or (matched and m_bad):
        return None, None, True
    if matched:
        return matched[0], None, False
    return None, (m_bad[0] if m_bad else None), False


def _scan_compounding(plain: str) -> tuple[Compounding | None, str | None, bool]:
    has_semi = bool(_SEMI_ANNUAL_RE.search(plain))
    has_ann = bool(_ANNUAL_RE.search(plain))
    m_bad = _UNSUPPORTED_COMP.search(plain)
    if (has_semi and has_ann) or ((has_semi or has_ann) and m_bad):
        return None, None, True
    if has_semi:
        return "semi-annual", None, False
    if has_ann:
        return "annual", None, False
    return None, (m_bad[0] if m_bad else None), False


def _scan_settlement(plain: str) -> tuple[date | None, bool]:
    m_settle = _SETTLEMENT_KV_RE.search(plain)
    if m_settle:
        token = m_settle[1].casefold()
        return (None, True) if "coupon" in token else (_parse_iso_date(token), False)
    return None, bool(_COUPON_DATE_RE.search(plain))


def _scan_conventions(text: str) -> _PartialConvention:
    plain = _plain(text)
    day_count, unsupported_dc, dc_conflict = _scan_day_count(plain)
    compounding, unsupported_comp, comp_conflict = _scan_compounding(plain)
    settlement_date, coupon_date_settlement = _scan_settlement(plain)

    price_basis: PriceBasis | None = None
    if re.search(r"\bdirty(?:\s+price)?\b", plain, re.IGNORECASE):
        price_basis = "dirty"
    elif re.search(r"\bclean(?:\s+price)?\b", plain, re.IGNORECASE):
        price_basis = "clean"

    m_acc = _ACCRUED_RE.search(plain)
    parsed_acc = _parse_decimal_token(m_acc[1]) if m_acc else None
    return _PartialConvention(
        day_count=day_count,
        unsupported_day_count=unsupported_dc,
        day_count_conflict=dc_conflict,
        compounding=compounding,
        unsupported_compounding=unsupported_comp,
        compounding_conflict=comp_conflict,
        settlement_date=settlement_date,
        coupon_date_settlement=coupon_date_settlement,
        price_basis=price_basis,
        accrued_interest=(parsed_acc.value if parsed_acc is not None else None),
    )


_CONV_IGNORED_COL_RE = re.compile(
    r"(?<![a-z0-9])(?:sources?|notes?|basis|comments?|references?|refs?|citations?|evidence)"
    r"(?![a-z0-9])",
    re.IGNORECASE,
)


def _conv_table_chunks(table: Table) -> list[str]:
    headers = [_label(h) for h in table[0]]
    chunks: list[str] = []
    for row in table[1]:
        paired = [
            f"{h}: {v}"
            for h, v in zip(headers, row, strict=False)
            if h in _CONV_TABLE_KEYS and v.strip()
        ]
        if paired:
            chunks.extend(paired)
            continue
        kept = [
            v.strip()
            for h, v in zip(headers, row, strict=False)
            if v.strip() and not _CONV_IGNORED_COL_RE.search(h)
        ]
        if kept:
            chunks.append(" ".join(kept))
    return chunks


def _doc_conventions(text: str) -> _PartialConvention:
    lines = core._unfenced(text)
    chunks: list[str] = []
    conv_headings: list[str] = []
    in_excluded = False
    in_conv_lock = False
    in_conv_first_block = False
    for line in lines:
        stripped = line.strip()
        if re.match(r"^#{1,2}\s", stripped):
            in_excluded = bool(_EXCLUDED_H2_RE.match(stripped))
            in_conv_lock = not in_excluded and bool(_CONV_HEADING_RE.search(stripped))
            in_conv_first_block = in_conv_lock
            continue
        if re.match(r"^#{3,6}\s", stripped):
            in_conv_lock = not in_excluded and bool(_CONV_HEADING_RE.search(stripped))
            in_conv_first_block = in_conv_lock
            if in_conv_lock:
                conv_headings.append(_plain(re.sub(r"^#{3,6}\s+", "", stripped)))
            continue
        if not stripped:
            in_conv_first_block = False
            continue
        if in_excluded or stripped.startswith("|"):
            continue
        is_bullet_or_kv = bool(
            _TOP_KV_RE.match(_plain(stripped))
            or (in_conv_lock and re.match(r"^[-*•]\s+", stripped))
        )
        if is_bullet_or_kv or in_conv_first_block:
            chunks.append(stripped)

    for heading in dict.fromkeys(conv_headings):
        tbl = core.heading_table(text, heading)
        if not isinstance(tbl, str):
            chunks.extend(_conv_table_chunks(tbl))

    conv = _PartialConvention()
    for chunk in chunks:
        conv = conv.merge(_scan_conventions(chunk), doc_level=True)
    return conv


def _find_col(table: Table, candidates: tuple[str, ...]) -> int | None:
    headers = [_label(h) for h in table[0]]
    for cand in candidates:
        target = _label(cand)
        if target in headers:
            return headers.index(target)
    return None


def _require_col(table: Table, candidates: tuple[str, ...], register: str) -> int:
    idx = _find_col(table, candidates)
    if idx is None:
        raise _NotChecked(f"{register} has no `{candidates[0]}` column")
    return idx


def _norm_sec_id(cell: str) -> str:
    return re.sub(r"\s+", " ", _plain(cell)).strip().casefold()


def _parse_coupon(cell: str, tables: types.ModuleType) -> _ParsedNumber:
    if blank(cell, tables):
        raise _NotChecked("coupon is not stated")
    if _FLOAT_COUPON_RE.search(cell):
        raise _NotChecked(f"coupon `{_plain(cell)}` is floating or variable")
    m = _PCT_TOKEN_RE.search(_plain(cell))
    if not m:
        raise _NotChecked(f"coupon `{_plain(cell)}` has no percentage figure")
    parsed = _parse_decimal_token(m[1])
    if parsed is None or parsed.value < 0:
        raise _NotChecked(f"coupon `{_plain(cell)}` is not a valid non-negative rate")
    return parsed


def _split_top_level(text: str) -> list[str]:
    parts: list[str] = []
    buf: list[str] = []
    depth = 0
    for ch in text:
        if ch == "(":
            depth += 1
        elif ch == ")" and depth > 0:
            depth -= 1
        if depth == 0 and ch in ";,":
            seg = "".join(buf).strip()
            if seg:
                parts.append(seg)
            buf = []
        else:
            buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


def _split_inline_call(seg: str) -> list[str]:
    """Split a single segment like `5.0y NC1 @ 102` at an unparenthesized call keyword."""
    for m in re.finditer(
        r"\s+(?=(?:callable|call\b|nc\s*\d+|non[- ]?call\s+\d+|make[- ]?whole|mwc)\b)",
        seg,
        re.IGNORECASE,
    ):
        if re.search(r"\bnon[- ]?$", seg[: m.start()], re.IGNORECASE):
            continue
        head, tail = seg[: m.start()].strip(), seg[m.start() :].strip()
        if head and tail and head.count("(") == head.count(")"):
            return [head, tail]
    return [seg]


_LEG_GLUE_RE = re.compile(r"(?:call(?:able)?|then|and|or|[/&()\s])*", re.IGNORECASE)


def _split_call_legs(seg: str) -> list[str]:
    """Split a segment holding several `<date|Ny> @ <price>` legs into one segment per leg.

    Only when the text around the legs is nothing but call words, `then`/`and`/`or`, `/`, `&`,
    brackets and whitespace; otherwise the segment is returned whole and parsed as unparsed.
    """
    matches = list(_CALL_LEG_RE.finditer(seg))
    if len(matches) < 2 or _NC_PRICE_RE.search(seg) or _MAKE_WHOLE_RE.search(seg):
        return [seg]
    pos = 0
    for m in matches:
        if not _LEG_GLUE_RE.fullmatch(seg[pos : m.start()]):
            return [seg]
        pos = m.end()
    if not _LEG_GLUE_RE.fullmatch(seg[pos:]):
        return [seg]
    return [m[0] for m in matches]


def _parse_call_segment(seg: str) -> tuple[CallLeg | None, bool, str | None]:
    """Return ``(leg, is_nc_period, err_msg)`` for one non-maturity segment."""
    if _MAKE_WHOLE_RE.search(seg):
        return None, False, "includes make-whole / spread call"
    m_nc = _NC_PRICE_RE.search(seg)
    if m_nc:
        price = Decimal(100) if m_nc[2].casefold() == "par" else Decimal(m_nc[2])
        return CallLeg(call_price=price, call_years=Decimal(m_nc[1])), False, None
    multi_leg = len(_CALL_LEG_RE.findall(seg)) > 1
    m_leg = None if multi_leg else _CALL_LEG_RE.search(seg)
    if m_leg:
        target, raw_p = m_leg[1], m_leg[2]
        price = Decimal(100) if raw_p.casefold() == "par" else Decimal(raw_p)
        c_date = _parse_iso_date(target)
        m_cy = None if c_date is not None else _YEARS_RE.match(target)
        c_years = Decimal(m_cy[1]) if m_cy is not None else None
        return CallLeg(call_price=price, call_years=c_years, call_date=c_date), False, None
    if re.fullmatch(r"(?:non[- ]?callable|no\s+call|bullet)", seg, re.IGNORECASE):
        return None, False, None
    if not multi_leg and _NC_PERIOD_RE.search(seg):
        return None, True, None
    return None, False, f"unparsed call leg `{seg}`"


def _parse_maturity_and_calls(
    cell: str, tables: types.ModuleType
) -> tuple[Decimal | None, date | None, tuple[CallLeg, ...], str | None]:
    if blank(cell, tables):
        raise _NotChecked("maturity/call is not stated")
    plain = _plain(cell)
    segments = [
        leg_seg
        for seg in _split_top_level(plain)
        for sub in _split_inline_call(seg)
        for leg_seg in _split_call_legs(sub)
    ]
    mat_idx = next(
        (i for i, s in enumerate(segments) if re.search(r"\bmatur(?:ity|ing)\b", s, re.IGNORECASE)),
        None,
    )
    if mat_idx is None:
        mat_idx = next(
            (
                i
                for i, s in enumerate(segments)
                if not re.match(
                    r"^(?:callable|call\b|nc\s*\d+|non[- ]?call|make[- ]?whole|mwc)\b",
                    s,
                    re.IGNORECASE,
                )
                and not _CALL_LEG_RE.search(s)
            ),
            0,
        )
    mat_seg = segments[mat_idx]
    mat_date = _parse_iso_date(mat_seg)
    m_yr = _YEARS_RE.search(mat_seg) if mat_date is None else None
    mat_years = Decimal(m_yr[1]) if m_yr else None
    if mat_date is None and mat_years is None:
        raise _NotChecked(f"maturity `{plain}` cannot be parsed as a date or horizon")

    legs: list[CallLeg] = []
    call_err: str | None = None
    has_nc_period = False
    if _MAKE_WHOLE_RE.search(plain):
        call_err = f"call schedule in `{plain}` includes make-whole / spread call"
    for idx, seg in enumerate(segments):
        if idx == mat_idx:
            continue
        leg, is_nc, seg_err = _parse_call_segment(seg)
        if leg is not None:
            legs.append(leg)
        has_nc_period = has_nc_period or is_nc
        if seg_err and call_err is None:
            call_err = f"call schedule in `{plain}` contains an unparsed segment"
    if not legs and (
        has_nc_period or re.search(r"(?<!non-)(?<!non )\bcall(?:able)?\b", mat_seg, re.IGNORECASE)
    ):
        call_err = call_err or f"bond is marked callable (`{plain}`) without a parseable call leg"
    return mat_years, mat_date, tuple(legs), call_err


_QUOTE_TUPLE_RE = re.compile(
    r"\(\s*((?:bid|mid|ask)(?:\s*/\s*(?:bid|mid|ask))+)\s*\)", re.IGNORECASE
)
_QUOTE_WORD_RE = re.compile(r"\b(bid|mid|ask)\b", re.IGNORECASE)
_PRICE_NOISE_RE = re.compile(
    r"\b(?:clean|dirty|eval(?:uated)?|mid|bid|ask|of\s+par|par|price)\b", re.IGNORECASE
)


def _select_price_value(
    parsed: list[_ParsedNumber],
    labels: list[str | None],
    tuple_labels: list[str] | None,
) -> _ParsedNumber | None:
    if tuple_labels:
        if len(tuple_labels) != len(parsed) or any(
            label and label != hint for label, hint in zip(labels, tuple_labels, strict=False)
        ):
            return None
        labels = list(tuple_labels)
    named = [label for label in labels if label]
    if len(parsed) not in (1, 2, 3) or len(set(named)) != len(named):
        return None
    if len(parsed) == 1:
        return parsed[0]
    if "mid" in named:
        return parsed[labels.index("mid")]
    if len(parsed) == 2:
        mid_val = (parsed[0].value + parsed[1].value) / Decimal(2)
        return _ParsedNumber(mid_val, max(parsed[0].places, parsed[1].places), f"{mid_val}")
    return None if named else parsed[1]


def _parse_price_cell(
    cell: str, tables: types.ModuleType
) -> tuple[_ParsedNumber | None, str | None, PriceBasis | None]:
    if blank(cell, tables):
        return None, "price is not stated", None
    plain = _plain(cell)
    basis_hint: PriceBasis | None = (
        "dirty"
        if re.search(r"\bdirty\b", plain, re.IGNORECASE)
        else ("clean" if re.search(r"\bclean\b", plain, re.IGNORECASE) else None)
    )
    m_qt = _QUOTE_TUPLE_RE.search(plain)
    tuple_labels = [w.strip().casefold() for w in m_qt[1].split("/")] if m_qt else None
    stripped = _QUOTE_TUPLE_RE.sub("", plain)
    raw_parts = [p.strip() for p in stripped.split("/") if p.strip()]
    labels: list[str | None] = []
    nums: list[_ParsedNumber | None] = []
    for part in raw_parts:
        m_lbl = _QUOTE_WORD_RE.search(part)
        labels.append(m_lbl[1].casefold() if m_lbl else None)
        clean_p = re.sub(r"\([^)]*[a-zA-Z][^)]*\)", "", part)
        clean_p = re.sub(r"[()%]", "", _PRICE_NOISE_RE.sub("", clean_p)).strip()
        nums.append(_parse_decimal_token(clean_p))
    if not raw_parts or any(n is None for n in nums):
        return None, f"price `{plain}` cannot be parsed", basis_hint
    chosen = _select_price_value([n for n in nums if n is not None], labels, tuple_labels)
    if chosen is None:
        return None, f"price `{plain}` has no unambiguous mid quote", basis_hint
    if chosen.value <= 0:
        return None, f"price `{plain}` must be positive", basis_hint
    return chosen, None, basis_hint


_YIELD_NUM_PAT = (
    r"(?<![\w.])("
    r"\(\s*\d[\d,]*(?:\.\d+)?\s*%\s*\)|"
    r"\(\s*\d[\d,]*(?:\.\d+)?\s*\)\s*%|"
    r"\(\s*\d[\d,]*\.\d+\s*\)|"
    r"[-+]?\d[\d,]*(?:\.\d+\s*%?|\s*%)"
    r")(?![\w.])"
)
_YIELD_PREFIX_SEP_RE = re.compile(
    rf"\b(YTM|YTW|YTC)\s*[:=]\s*{_YIELD_NUM_PAT}",
    re.IGNORECASE,
)
_YIELD_PAREN_SUFFIX_RE = re.compile(
    rf"{_YIELD_NUM_PAT}\s*\(\s*(YTM|YTW|YTC)\s*\)",
    re.IGNORECASE,
)
_YIELD_PREFIX_RE = re.compile(
    rf"\b(YTM|YTW|YTC)\b\s*[:=]?\s*{_YIELD_NUM_PAT}",
    re.IGNORECASE,
)
_YIELD_SUFFIX_RE = re.compile(
    rf"{_YIELD_NUM_PAT}\s+(YTM|YTW|YTC)\b",
    re.IGNORECASE,
)


def _mask_yield_matches(
    text: str,
    pattern: re.Pattern[str],
    found: dict[str, str],
    *,
    label_first: bool,
) -> str:
    def _repl(match: re.Match[str]) -> str:
        lbl = match[1 if label_first else 2].upper()
        val = match[2 if label_first else 1].strip()
        found.setdefault(lbl, val)
        return " " * len(match.group(0))

    return pattern.sub(_repl, text)


def _parse_yield_cell(
    cell: str, tables: types.ModuleType
) -> tuple[str | None, str | None, str | None, str | None]:
    """Extract ``(ytm, ytw, ytc, single_unlabeled)`` yield strings from T3E.2 ``yield``."""
    if blank(cell, tables):
        return None, None, None, None
    plain = _plain(cell)
    found: dict[str, str] = {}
    remainder = _mask_yield_matches(plain, _YIELD_PREFIX_SEP_RE, found, label_first=True)
    remainder = _mask_yield_matches(remainder, _YIELD_PAREN_SUFFIX_RE, found, label_first=False)
    for raw_seg in re.split(r"[;/]|,(?!\d{3}(?:\D|$))", remainder):
        seg = raw_seg.strip()
        if not seg:
            continue
        m_pre = _YIELD_PREFIX_RE.search(seg)
        m_suf = _YIELD_SUFFIX_RE.search(seg)
        if not (m_pre or m_suf):
            continue
        if m_suf and (not m_pre or m_suf.start() < m_pre.start()):
            seg = _mask_yield_matches(seg, _YIELD_SUFFIX_RE, found, label_first=False)
            _mask_yield_matches(seg, _YIELD_PREFIX_RE, found, label_first=True)
        else:
            seg = _mask_yield_matches(seg, _YIELD_PREFIX_RE, found, label_first=True)
            _mask_yield_matches(seg, _YIELD_SUFFIX_RE, found, label_first=False)
    if found:
        return found.get("YTM"), found.get("YTW"), found.get("YTC"), None
    m_single = _PCT_TOKEN_RE.search(plain)
    if m_single:
        return None, None, None, m_single[1].strip()
    return None, None, None, plain


_COUPON_LABEL = r"\bcoupon(?:\s+rate)?\b"
_YIELD_LABEL = r"\b(?:yield(?:ing)?|ytm)\b"
_COUPON_PCT = re.compile(
    rf"{_COUPON_LABEL}\s*[:=]?\s*{_PCT_CAP}|{_PCT_CAP}\s+{_COUPON_LABEL}", re.IGNORECASE
)
_YIELD_PCT = re.compile(
    rf"{_YIELD_LABEL}\s*[:=]?\s*{_PCT_CAP}|{_PCT_CAP}\s+\b(?:yield|ytm)\b", re.IGNORECASE
)
_SELECTED = re.compile(r"\bselected\b", re.IGNORECASE)
_BENCHMARK_GAP = re.compile(
    r"\b(?:unavailable|missing|unknown|not (?:available|supplied|provided|disclosed|observed))\b",
    re.IGNORECASE,
)
_SNAPSHOT_REFERENCE = re.compile(
    r"(?:T3E\.2(?: (?:spread|benchmark|yield))?|[-–—]?)", re.IGNORECASE
)


def _parse_benchmark_yield(
    cell: str, tables: types.ModuleType
) -> tuple[_ParsedNumber | None, str | None]:
    """Select one benchmark yield, preserving absent and unresolved rates separately."""
    if blank(cell, tables):
        return None, None
    text = _plain(cell)
    if not _PCT_TOKEN_RE.search(text):
        return None, None
    clauses = [
        clause
        for clause in re.split(r"[;/|]|,(?!\d{3}\b)", text)
        if not re.search(r"\b(?:not\s+selected|unselected|rejected)\b", clause, re.IGNORECASE)
    ]
    selected = [clause for clause in clauses if _SELECTED.search(clause)]
    scoped = ";".join(selected or clauses)
    if _BENCHMARK_GAP.search(scoped):
        return None, f"benchmark `{text}` states an unavailable yield"
    # Reserve explicitly labelled yields before removing coupons. A label between two rates
    # can otherwise attach to the wrong side ("4% coupon 5% yield" or "yield 5% coupon 4%").
    explicit = [m[1] or m[2] for m in _YIELD_PCT.finditer(scoped)]
    other = _COUPON_PCT.sub(" ", _YIELD_PCT.sub(" ", scoped))
    rates = explicit + _PCT_TOKEN_RE.findall(other)
    if len(rates) == 1 and len(selected) <= 1:
        return _parse_decimal_token(rates[0]), None
    return None, f"benchmark `{text}` does not identify one flat benchmark yield"


def _parse_spread_cell(cell: str, tables: types.ModuleType) -> tuple[str | None, bool, str | None]:
    """The stated spread's figure as written, whether it is written in percent (converting it
    would lose its displayed place), and why it is not read."""
    if blank(cell, tables):
        return None, False, None
    plain = _plain(cell)
    if _OTHER_SPREAD_RE.search(plain):
        return None, False, f"`{plain}` does not state a simple yield-minus-benchmark spread"
    for pattern, in_percent in ((_BPS_TOKEN_RE, False), (_PCT_TOKEN_RE, True)):
        found = pattern.search(plain)
        parsed = _parse_decimal_token(found[1]) if found else None
        if parsed is not None:
            return str(parsed.value), in_percent, None
    return None, False, f"spread `{plain}` cannot be parsed as bps"


def _row_text_conventions(table: Table, row: list[str], cols: Sequence[int]) -> _PartialConvention:
    conv = _PartialConvention()
    for idx in cols:
        if 0 <= idx < len(row):
            conv = conv.merge(_scan_conventions(row[idx]))
    conv_col = _find_col(table, ("convention", "conventions"))
    if conv_col is not None and row[conv_col].strip():
        conv = conv.merge(_scan_conventions(row[conv_col]))
    for prefix, aliases in _CONV_COL_ALIASES:
        c_idx = _find_col(table, aliases)
        if c_idx is not None and row[c_idx].strip():
            conv = conv.merge(_scan_conventions(f"{prefix}: {row[c_idx]}"))
    return conv


# --- tolerance & outcome helpers ----------------------------------------------------------------


def _bounded_half(places: int) -> Decimal:
    return min(Decimal(str(core.half(places))), Decimal("0.05"))


def _yield_slacks_pct(
    spec: BondSpec,
    price_places: int,
    coupon_places: int,
    base: BondAnalyticsResult,
) -> tuple[float, float, float]:
    """Propagate half-ULP rounding of price and coupon onto YTM, YTW, and min call yield."""
    hp, hc = _bounded_half(price_places), _bounded_half(coupon_places)
    hi_res = _compute_path_b(
        replace(spec, price=max(Decimal("0.01"), spec.price - hp), coupon=spec.coupon + hc)
    )
    lo_res = _compute_path_b(
        replace(spec, price=spec.price + hp, coupon=max(Decimal(0), spec.coupon - hc))
    )

    def _max_diff(base_val: Decimal | None, vals: tuple[Decimal | None, ...]) -> float:
        if base_val is None:
            return 0.0
        return float(
            max(
                (abs(v - base_val) * Decimal(100) for v in vals if v is not None),
                default=Decimal(0),
            )
        )

    base_calls = [y for _, y in base.call_yields if y is not None]
    base_ytc = min(base_calls) if base_calls else None
    hi_calls = [y for _, y in hi_res.call_yields if y is not None]
    lo_calls = [y for _, y in lo_res.call_yields if y is not None]
    return (
        _max_diff(base.yield_to_maturity, (hi_res.yield_to_maturity, lo_res.yield_to_maturity)),
        _max_diff(base.yield_to_worst, (hi_res.yield_to_worst, lo_res.yield_to_worst)),
        _max_diff(
            base_ytc, (min(hi_calls) if hi_calls else None, min(lo_calls) if lo_calls else None)
        ),
    )


def _judge_pct(
    target: tuple[str, str, str],
    stated_cell: str,
    recomputed_dec: Decimal,
    slack_pct: float,
    tables: types.ModuleType,
) -> Outcome:
    fig, reg, sec_id = target
    recomputed_pct = float(recomputed_dec * Decimal(100))
    cleaned = _plain(stated_cell).replace("%", "").strip()
    claim = _Claim(
        _where(fig, reg),
        cleaned,
        recomputed_pct,
        YIELD_STEP,
        "%",
        _PCT_FORMULAS[fig],
        slack=slack_pct,
    )
    return replace(_judged(claim, tables), row=sec_id)


def _validate_convention(partial: _PartialConvention, term: _SecurityTerm) -> BondConvention | str:
    sec_id = term.security_id
    err: str | None = None
    if partial.unsupported_day_count is not None:
        err = f"unsupported day_count `{partial.unsupported_day_count}` for {sec_id}"
    elif partial.day_count is None:
        err = (
            f"day_count is not disclosed for {sec_id} "
            "(state `ACT/365F` or `30/360`, never defaulted)"
        )
    elif partial.unsupported_compounding is not None:
        err = f"unsupported compounding `{partial.unsupported_compounding}` for {sec_id}"
    elif partial.compounding is None:
        err = (
            f"compounding is not disclosed for {sec_id} "
            "(state `semi-annual` or `annual`, never defaulted)"
        )
    elif term.maturity_date is not None and partial.settlement_date is None:
        err = (
            f"settlement date is not disclosed for calendar maturity "
            f"{term.maturity_date.isoformat()} ({sec_id})"
        )
    elif (
        partial.settlement_date is not None
        and term.maturity_date is not None
        and partial.settlement_date >= term.maturity_date
    ):
        err = f"settlement date {partial.settlement_date} is not before maturity"
    if err is not None:
        return err
    assert partial.day_count is not None and partial.compounding is not None
    return BondConvention(
        day_count=partial.day_count,
        compounding=partial.compounding,
        settlement_date=partial.settlement_date,
        price_basis=partial.price_basis or "clean",
        accrued_interest=partial.accrued_interest,
    )


# --- table readers & row checks -----------------------------------------------------------------


def _read_t3e1(
    text: str, tables: types.ModuleType
) -> tuple[dict[str, _SecurityTerm], list[Outcome]]:
    table = register_table(text, "T3E.1")
    if isinstance(table, str):
        raise _NotChecked(table)
    id_col = _require_col(table, ("security_id", "security id", "instrument"), "T3E.1")
    cpn_col = _require_col(table, ("coupon",), "T3E.1")
    mat_col = _require_col(table, ("maturity/call", "maturity / call", "maturity"), "T3E.1")
    ts_col = _find_col(table, ("timestamp", "as of", "as-of"))
    scan_cols = (cpn_col, mat_col, ts_col) if ts_col is not None else (cpn_col, mat_col)

    terms: dict[str, _SecurityTerm] = {}
    errors: list[Outcome] = []
    for row in table[1]:
        sec_id = _plain(row[id_col])
        norm = _norm_sec_id(sec_id)
        if not norm:
            continue
        if norm in terms:
            raise _NotChecked(f"T3E.1 has duplicate security_id `{sec_id}`")
        try:
            coupon = _parse_coupon(row[cpn_col], tables)
            mat_y, mat_d, calls, call_err = _parse_maturity_and_calls(row[mat_col], tables)
            row_conv = _row_text_conventions(table, row, scan_cols)
            terms[norm] = _SecurityTerm(sec_id, coupon, mat_y, mat_d, calls, call_err, row_conv)
        except _NotChecked as why:
            errors.append(_out("Terms", "T3E.1", sec_id, "not checked", reason=str(why)))
    return terms, errors


def _read_t3e2(text: str, tables: types.ModuleType) -> dict[str, _SnapshotRow]:
    table = register_table(text, "T3E.2")
    if isinstance(table, str):
        raise _NotChecked(table)
    id_col = _require_col(table, ("security_id", "security id", "instrument"), "T3E.2")
    price_col = _require_col(
        table,
        (
            "bid/mid/ask or evaluated price",
            "evaluated price",
            "bid/mid/ask",
            "price",
            "clean price",
            "dirty price",
        ),
        "T3E.2",
    )
    yield_col = _require_col(table, ("yield",), "T3E.2")
    spread_col = _require_col(table, ("spread/OAS/DM", "spread/oas/dm", "spread"), "T3E.2")
    bench_col = _require_col(table, ("benchmark",), "T3E.2")

    rows: dict[str, _SnapshotRow] = {}
    for row in table[1]:
        sec_id = _plain(row[id_col])
        norm = _norm_sec_id(sec_id)
        if not norm:
            continue
        if norm in rows:
            raise _NotChecked(f"T3E.2 has duplicate security_id `{sec_id}`")
        price, price_err, basis_hint = _parse_price_cell(row[price_col], tables)
        ytm_s, ytw_s, ytc_s, single_y = _parse_yield_cell(row[yield_col], tables)
        bench, bench_error = _parse_benchmark_yield(row[bench_col], tables)
        spread_s, spread_pct, spread_err = _parse_spread_cell(row[spread_col], tables)
        row_conv = _row_text_conventions(table, row, (price_col, yield_col, spread_col, bench_col))
        rows[norm] = _SnapshotRow(
            sec_id,
            price,
            price_err,
            basis_hint,
            ytm_s,
            ytw_s,
            ytc_s,
            single_y,
            spread_s,
            spread_pct,
            _plain(row[spread_col]),
            spread_err,
            bench,
            bench_error,
            row_conv,
        )
    return rows


def _check_t3e2_security(
    term: _SecurityTerm,
    snap: _SnapshotRow,
    doc_conv: _PartialConvention,
    loaded: Loaded,
    tables: types.ModuleType,
) -> tuple[list[Outcome], _SecurityContext | None]:
    merged = doc_conv.merge(term.row_conv).merge(snap.row_conv)
    if snap.price_basis_hint is not None and merged.price_basis is None:
        merged = replace(merged, price_basis=snap.price_basis_hint)
    if snap.price is None:
        return [
            _nc_t3e2("Yield / Spread", snap.security_id, snap.price_error or "price is not stated")
        ], None
    conv_or_err = _validate_convention(merged, term)
    if isinstance(conv_or_err, str):
        return [_nc_t3e2("Convention lock", snap.security_id, conv_or_err)], None

    bench_dec = snap.benchmark.value / Decimal(100) if snap.benchmark is not None else None
    spec = BondSpec(
        price=snap.price.value,
        coupon=term.coupon.value,
        convention=conv_or_err,
        years_to_maturity=term.years_to_maturity,
        maturity_date=term.maturity_date,
        call_schedule=term.call_schedule,
        benchmark_yield=bench_dec,
    )
    try:
        result = compute_bond_analytics(spec, loaded)
    except ValueError as err:
        return [_nc_t3e2("Yield / Spread", snap.security_id, str(err))], None

    if term.call_parse_error is not None:
        result = replace(result, yield_to_worst=None, worst_is_maturity=None, spread_bps=None)
    ytm_s, ytw_s, ytc_s = _yield_slacks_pct(spec, snap.price.places, term.coupon.places, result)
    ctx = _SecurityContext(term, snap, spec, result, ytm_s, ytw_s, ytc_s)
    return _evaluate_t3e2_claims(ctx, tables), ctx


def _eval_ytc_claim(ctx: _SecurityContext, tables: types.ModuleType) -> Outcome | None:
    snap, term, result = ctx.snap, ctx.term, ctx.result
    if snap.ytc_stated is None:
        return None
    if term.call_parse_error is not None:
        return _nc_t3e2("YTC", snap.security_id, term.call_parse_error, snap.ytc_stated)
    if not result.call_yields:
        return _nc_t3e2(
            "YTC", snap.security_id, "bond has no active callable leg to check YTC", snap.ytc_stated
        )
    solved = [y for _, y in result.call_yields if y is not None]
    if len(solved) != len(result.call_yields):
        return _nc_t3e2(
            "YTC",
            snap.security_id,
            "YTC could not be solved across all active call legs",
            snap.ytc_stated,
        )
    return _judge_pct(
        ("YTC", "T3E.2", snap.security_id), snap.ytc_stated, min(solved), ctx.ytc_slack_pct, tables
    )


def _eval_spread_claim(ctx: _SecurityContext, tables: types.ModuleType) -> Outcome | None:
    snap, term, result = ctx.snap, ctx.term, ctx.result
    if snap.spread_error is not None:
        return _nc_t3e2("Spread", snap.security_id, snap.spread_error, snap.spread_cell)
    if snap.spread_stated is None:
        return None
    if result.spread_bps is None:
        reason = (
            term.call_parse_error
            or snap.benchmark_error
            or "T3E.2 states no flat benchmark yield to recompute spread"
        )
        return _nc_t3e2("Spread", snap.security_id, reason, snap.spread_stated)
    bench_half = (
        float(_bounded_half(snap.benchmark.places)) * 100.0 if snap.benchmark is not None else 0.0
    )
    # a percent-stated spread is judged in percent, so its own last place sets the tolerance
    bps, unit = (100.0, "%") if snap.spread_in_percent else (1.0, "bps")
    claim = _Claim(
        _where("Spread", "T3E.2"),
        snap.spread_stated,
        float(result.spread_bps) / bps,
        SPREAD_STEP / bps,
        unit,
        SPREAD_FORMULA,
        slack=(ctx.ytw_slack_pct * 100.0 + bench_half) / bps,
    )
    return replace(_judged(claim, tables), row=snap.security_id)


def _evaluate_t3e2_claims(ctx: _SecurityContext, tables: types.ModuleType) -> list[Outcome]:
    snap, term, result = ctx.snap, ctx.term, ctx.result
    out: list[Outcome] = []
    has_calls = bool(result.call_yields) or term.call_parse_error is not None

    ytm_cell = snap.ytm_stated or (snap.single_yield_stated if not has_calls else None)
    if ytm_cell is not None:
        if result.yield_to_maturity is None:
            out.append(
                _nc_t3e2(
                    "YTM",
                    snap.security_id,
                    "YTM could not be solved from the stated schedule",
                    ytm_cell,
                )
            )
        else:
            out.append(
                _judge_pct(
                    ("YTM", "T3E.2", snap.security_id),
                    ytm_cell,
                    result.yield_to_maturity,
                    ctx.ytm_slack_pct,
                    tables,
                )
            )

    ytw_cell = snap.ytw_stated or (snap.single_yield_stated if has_calls else None)
    if ytw_cell is not None:
        if term.call_parse_error is not None:
            out.append(_nc_t3e2("YTW", snap.security_id, term.call_parse_error, ytw_cell))
        elif result.yield_to_worst is None:
            out.append(
                _nc_t3e2(
                    "YTW",
                    snap.security_id,
                    "YTW could not be solved across all call legs",
                    ytw_cell,
                )
            )
        else:
            out.append(
                _judge_pct(
                    ("YTW", "T3E.2", snap.security_id),
                    ytw_cell,
                    result.yield_to_worst,
                    ctx.ytw_slack_pct,
                    tables,
                )
            )

    for maybe in (_eval_ytc_claim(ctx, tables), _eval_spread_claim(ctx, tables)):
        if maybe is not None:
            out.append(maybe)
    return out


# --- T3E.5 break-even default checks ------------------------------------------------------------


_REC_NUM_PAT = (
    r"(?<![\w.])("
    r"\(\s*\d[\d,]*(?:\.\d+)?\s*%\s*\)|"
    r"\(\s*\d[\d,]*(?:\.\d+)?\s*\)\s*%?|"
    r"[-+]?\d[\d,]*(?:\.\d+)?(?:\s*%)?"
    r")(?![\w.])"
)


def _extract_recovery_token(plain: str) -> tuple[str | None, str | None]:
    m_rec = re.search(
        rf"\b(?:recovery|rec(?:overy)?\s*(?:rate|assumption)?)\s*[:=]?\s*{_REC_NUM_PAT}",
        plain,
        re.IGNORECASE,
    ) or re.search(
        rf"{_REC_NUM_PAT}\s*(?:recovery|rec)\b",
        plain,
        re.IGNORECASE,
    )
    if m_rec:
        return m_rec[1], None
    if re.search(r"\b(?:lgd|loss\s+given\s+default)\b", plain, re.IGNORECASE):
        return None, "recovery assumption not stated directly (only LGD stated)"
    return plain, None


def _parse_recovery(cell: str, tables: types.ModuleType) -> tuple[_ParsedNumber | None, str | None]:
    if blank(cell, tables):
        return None, "states no recovery assumption"
    plain = _plain(cell)
    token, tok_err = _extract_recovery_token(plain)
    if token is None:
        return None, tok_err
    percent = "%" in token
    parsed = _parse_decimal_token(token)
    if parsed is None:
        if percent:
            m_num = _PCT_TOKEN_RE.search(token)
            if (
                m_num
                and not m_num[1].startswith("(")
                and re.search(r"\(\s*$", token[: m_num.start()])
                and ")" not in token[m_num.end() :]
            ):
                m_num = None
        else:
            m_num = re.search(
                (
                    r"(?<![\w.])(\(\s*\d[\d,]*(?:\.\d+)?\s*\)|"
                    r"[-+]?\d[\d,]*(?:\.\d+)?)(?![\w.])"
                ),
                token,
            )
        parsed = _parse_decimal_token(m_num[1]) if m_num else None
    if parsed is None:
        return None, f"recovery `{plain}` cannot be parsed"
    val = parsed.value / Decimal(100) if percent else parsed.value
    places = parsed.places + 2 if percent else parsed.places
    if not Decimal(0) <= val <= Decimal(1):
        msg = (
            f"recovery `{plain}` must be between 0% and 100%"
            if percent
            else f"`{plain}` has no `%` and is outside 0 to 1"
        )
        return None, msg
    return (_ParsedNumber(val, places, plain) if percent else parsed), None


def _parse_horizon(cell: str, tables: types.ModuleType) -> Decimal | None:
    if blank(cell, tables):
        return None
    plain = _plain(cell)
    m = _YEARS_RE.search(plain) or re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*", plain)
    return Decimal(m[1]) if m else None


_ANN_LBL = r"(?:annual(?:ly)?|p\.a\.|per\s+year|per\s+annum|1\s*-?\s*y(?:r|ear)?)"
_CUM_LBL = (
    r"(?:(?:\d+(?:\.\d+)?\s*-?\s*y(?:r|rs|ear|ears)?\s+)?(?:cum(?:ulative)?|total)"
    r"(?:\s*\([^)]*\)|\s+\d+(?:\.\d+)?\s*-?\s*y(?:r|rs|ear|ears)?)?|"
    r"over\s+\d+(?:\.\d+)?\s*-?\s*y(?:r|rs|ear|ears)?)"
)
_BE_QUAL = (
    r"(?:\s+(?:break-?even|default|loss|rate|implied|\d+(?:\.\d+)?\s*-?\s*(?:y|yr|yrs|years?))"
    r"|\s*\([^)%\n]*\))*"
)


def _is_cumulative_only(plain: str, model_cell: str) -> bool:
    combined = f"{plain} {model_cell}".casefold()
    if re.search(rf"(?<![\w.]){_ANN_LBL}(?![\w.])", combined):
        return False
    if "cum" in combined or re.search(r"\btotal\b", combined):
        return True
    for m in re.finditer(
        r"(?<![\w.])(\d+(?:\.\d+)?)\s*-?\s*(?:y|yr|yrs|years?)(?![\w.])",
        combined,
    ):
        if Decimal(m[1]) > Decimal(1):
            return True
    return False


def _parse_breakeven_cell(
    cell: str, model_cell: str, tables: types.ModuleType, *, allow_na: bool = False
) -> tuple[bool, str | None, str | None]:
    """Return ``(is_not_calculable, annual_cell, cumulative_cell)``."""
    plain = _plain(cell)
    if said_none(cell) or (
        allow_na and re.match(r"^(?:n/?a|not\s+applicable)(?:$|[\s:(,;\-—–])", plain, re.IGNORECASE)
    ):
        return True, None, None
    ann: str | None = None
    cum: str | None = None
    m_ann_s = re.search(rf"{_PCT_CAP}\s*\(?\s*{_ANN_LBL}(?!\w)\s*\)?", plain, re.IGNORECASE)
    m_cum_s = re.search(rf"{_PCT_CAP}\s*\(?\s*{_CUM_LBL}(?!\w)\s*\)?", plain, re.IGNORECASE)
    if m_ann_s:
        ann = m_ann_s[1].strip()
    if m_cum_s:
        cum = m_cum_s[1].strip()
    if ann is None:
        m_ann_p = re.search(
            rf"(?<![\w.]){_ANN_LBL}{_BE_QUAL}\s*[:=]?\s*{_PCT_CAP}", plain, re.IGNORECASE
        )
        if m_ann_p:
            ann = m_ann_p[1].strip()
    if cum is None:
        m_cum_p = re.search(
            rf"(?<![\w.]){_CUM_LBL}{_BE_QUAL}\s*[:=]?\s*{_PCT_CAP}", plain, re.IGNORECASE
        )
        if m_cum_p:
            cum = m_cum_p[1].strip()
    if ann or cum:
        return False, ann, cum
    pcts = [m[1].strip() for m in _PCT_TOKEN_RE.finditer(plain)]
    if len(pcts) == 2:
        return False, pcts[0], pcts[1]
    if len(pcts) == 1:
        if _is_cumulative_only(plain, model_cell):
            return False, None, pcts[0]
        return False, pcts[0], None
    return False, None, None


def _resolve_t3e5_spread(
    ctx: _SecurityContext, bench_cell: str, tables: types.ModuleType
) -> tuple[Decimal | None, float, str | None]:
    own_benchmark, error = _parse_benchmark_yield(bench_cell, tables)
    if error:
        return None, 0.0, error
    if own_benchmark is None and not _SNAPSHOT_REFERENCE.fullmatch(_plain(bench_cell).strip()):
        return None, 0.0, f"T3E.5 benchmark `{_plain(bench_cell)}` states no usable yield"
    benchmark = own_benchmark or ctx.snap.benchmark
    if benchmark is not None and ctx.result.yield_to_worst is not None:
        spread = (ctx.result.yield_to_worst - benchmark.value / Decimal(100)) * Decimal(10000)
        slack = (ctx.ytw_slack_pct + float(_bounded_half(benchmark.places))) * 100.0
        return spread, slack, None
    if ctx.snap.benchmark_error:
        return None, 0.0, ctx.snap.benchmark_error
    return (*_stated_spread_bps(ctx.snap), None)


def _stated_spread_bps(snap: _SnapshotRow) -> tuple[Decimal | None, float]:
    """T3E.2's stated spread in bps and the bound its displayed rounding puts on it."""
    if snap.spread_stated is None:
        return None, 0.0
    value = Decimal(snap.spread_stated)
    if not snap.spread_in_percent:
        return value, 0.5
    places = len(snap.spread_stated.partition(".")[2])
    return value * 100, float(_bounded_half(places)) * 100.0


def _judge_t3e5_figures(ev: _BreakevenEval, tables: types.ModuleType) -> list[Outcome]:
    if ev.is_nc:
        if ev.be_status == "not_calculable":
            return [
                _out(
                    "Break-even default",
                    "T3E.5",
                    ev.sec_id,
                    "agreed",
                    stated=ev.implied_cell,
                    recomputed_label="Not Calculable",
                    reason=ev.be_reason,
                )
            ]
        assert ev.annual is not None
        return [
            _out(
                "Break-even default (annual)",
                "T3E.5",
                ev.sec_id,
                "disagreed",
                stated=ev.implied_cell,
                recomputed=round(float(ev.annual * 100), 6),
                unit="%",
                reason=BE_ANNUAL_FORMULA,
            )
        ]

    if ev.be_status == "not_calculable":
        out = [
            _out(
                fig,
                "T3E.5",
                ev.sec_id,
                "disagreed",
                stated=cell,
                recomputed_label="Not Calculable",
                reason=ev.be_reason,
            )
            for fig, cell in (
                ("Break-even default (annual)", ev.ann_cell),
                ("Break-even default (cumulative)", ev.cum_cell),
            )
            if cell is not None
        ]
        return out or [
            _nc_t3e5(
                ev.sec_id, f"T3E.5 cell `{ev.implied_cell}` could not be parsed", ev.implied_cell
            )
        ]

    assert ev.annual is not None
    lgd = float(Decimal(1) - ev.rec_parsed.value)
    rec_half = core.half(ev.rec_parsed.places)
    ann_slack_pct = (
        core.quotient_slack(
            float(ev.spread_bps / Decimal(10000)), ev.spread_slack_bps / 10000.0, lgd, rec_half
        )
        * 100.0
    )
    results: list[Outcome] = []
    if ev.ann_cell is not None:
        results.append(
            _judge_pct(
                ("Break-even default (annual)", "T3E.5", ev.sec_id),
                ev.ann_cell,
                ev.annual,
                ann_slack_pct,
                tables,
            )
        )
    if ev.cum_cell is not None:
        if ev.horizon is None or ev.cum is None:
            results.append(
                _out(
                    "Break-even default (cumulative)",
                    "T3E.5",
                    ev.sec_id,
                    "not checked",
                    stated=ev.cum_cell,
                    reason=(
                        f"T3E.5 states no horizon for {ev.sec_id}; "
                        "cumulative break-even cannot be checked"
                    ),
                )
            )
        else:
            h_f, a_f = float(ev.horizon), float(ev.annual)
            cum_slack_pct = h_f * ((1.0 - a_f) ** max(0.0, h_f - 1.0)) * ann_slack_pct
            results.append(
                _judge_pct(
                    ("Break-even default (cumulative)", "T3E.5", ev.sec_id),
                    ev.cum_cell,
                    ev.cum,
                    cum_slack_pct,
                    tables,
                )
            )
    return results or [
        _nc_t3e5(
            ev.sec_id, f"T3E.5 cell `{ev.implied_cell}` has no percentage figure", ev.implied_cell
        )
    ]


def _check_t3e5_row(
    row: list[str], cols: dict[str, int], ctx: _SecurityContext | None, tables: types.ModuleType
) -> list[Outcome]:
    sec_id = _plain(row[cols["sec"]])
    if ctx is None:
        return [
            _nc_t3e5(sec_id, f"T3E.5 security `{sec_id}` has no priced T3E.1/T3E.2 counterpart")
        ]
    rec_parsed, rec_err = _parse_recovery(row[cols["rec"]], tables)
    if rec_parsed is None:
        msg = (
            f"T3E.5 {rec_err} for {sec_id}; break-even default cannot be checked "
            "without an explicit recovery"
        )
        return [_nc_t3e5(sec_id, msg)]
    spread_bps, spread_slack_bps, benchmark_error = _resolve_t3e5_spread(
        ctx, row[cols["bench"]], tables
    )
    if spread_bps is None:
        msg = f"no spread or benchmark yield available to check break-even default for {sec_id}"
        return [_nc_t3e5(sec_id, benchmark_error or msg)]
    horizon = _parse_horizon(row[cols["horizon"]], tables)
    implied_cell = row[cols["implied"]]
    try:
        annual, cum, be_status, be_reason = _compute_breakeven(
            spread_bps, rec_parsed.value, horizon
        )
    except ValueError as err:
        return [_nc_t3e5(sec_id, str(err))]
    is_nc, ann_cell, cum_cell = _parse_breakeven_cell(
        implied_cell, row[cols["model"]], tables, allow_na=(be_status == "not_calculable")
    )
    if blank(implied_cell, tables) and not is_nc:
        return [
            _nc_t3e5(
                sec_id, f"T3E.5 states no implied break-even figure for {sec_id}", implied_cell
            )
        ]
    ev = _BreakevenEval(
        sec_id,
        implied_cell,
        is_nc,
        ann_cell,
        cum_cell,
        annual,
        cum,
        be_status,
        be_reason,
        spread_bps,
        spread_slack_bps,
        rec_parsed,
        horizon,
    )
    return _judge_t3e5_figures(ev, tables)


def _check_t3e5(
    text: str, contexts: dict[str, _SecurityContext], tables: types.ModuleType
) -> list[Outcome]:
    table = register_table(text, "T3E.5")
    if isinstance(table, str):
        return [_out("Break-even default", "T3E.5", "all", "not checked", reason=table)]
    cols = {
        "sec": _require_col(table, ("security_id", "security id", "instrument"), "T3E.5"),
        "model": _require_col(table, ("model",), "T3E.5"),
        "horizon": _require_col(table, ("horizon",), "T3E.5"),
        "rec": _require_col(table, ("recovery",), "T3E.5"),
        "bench": _require_col(
            table, ("discount/benchmark", "discount / benchmark", "benchmark"), "T3E.5"
        ),
        "implied": _require_col(
            table,
            (
                "implied default/loss/break-even",
                "implied default / loss / break-even",
                "implied default",
            ),
            "T3E.5",
        ),
    }
    outcomes: list[Outcome] = []
    for row in table[1]:
        norm = _norm_sec_id(row[cols["sec"]])
        if norm:
            outcomes.extend(_check_t3e5_row(row, cols, contexts.get(norm), tables))
    return outcomes


def check(text: str, loaded: Loaded, _upstream: Upstream) -> list[Outcome]:
    """Verify CP-3D's T3E.1, T3E.2 and T3E.5 yields, YTW, spreads and break-even default rates."""
    tables = loaded.tables
    t3e1 = register_table(text, "T3E.1")
    t3e2 = register_table(text, "T3E.2")
    if isinstance(t3e1, str) or isinstance(t3e2, str):
        if core.blocked(text):
            return [
                _out(
                    "all", "T3E.1 / T3E.2", "all", "not checked", reason="CP-3D stopped at its gate"
                )
            ]
        reason = t3e1 if isinstance(t3e1, str) else str(t3e2)
        return [_out("all", "T3E.1 / T3E.2", "all", "not checked", reason=reason)]
    try:
        terms, outcomes = _read_t3e1(text, tables)
        snaps = _read_t3e2(text, tables)
    except _NotChecked as why:
        return [_out("all", "T3E.1 / T3E.2", "all", "not checked", reason=str(why))]

    doc_conv = _doc_conventions(text)
    contexts: dict[str, _SecurityContext] = {}
    for norm, snap in snaps.items():
        term = terms.get(norm)
        if term is None:
            outcomes.append(
                _out(
                    "Yield / Spread",
                    "T3E.2",
                    snap.security_id,
                    "not checked",
                    reason=f"T3E.2 security `{snap.security_id}` has no matching T3E.1 row",
                )
            )
            continue
        row_outcomes, ctx = _check_t3e2_security(term, snap, doc_conv, loaded, tables)
        outcomes.extend(row_outcomes)
        if ctx is not None:
            contexts[norm] = ctx
    try:
        outcomes.extend(_check_t3e5(text, contexts, tables))
    except _NotChecked as why:
        outcomes.append(_out("Break-even default", "T3E.5", "all", "not checked", reason=str(why)))
    return outcomes


core.register("CP-3D", BOND_ANALYTICS, check, CP3D_NOTE)
