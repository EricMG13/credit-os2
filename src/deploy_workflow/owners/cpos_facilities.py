"""CP-2G facility schedule: stated debt-facility terms to a three-year interest and repayment plan.

Pure arithmetic in `cp2g`'s exact context. A facility states either a fixed rate, or a reference
rate (one fraction per forecast year) with a spread and an optional floor. Missing is never zero:
a null amortisation means the facility is not repaid, and every other term is required by its form.
"""

from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, localcontext
from operator import itemgetter
from typing import Annotated, Literal, NotRequired, TypedDict, Unpack

from pydantic import Field, model_validator

from deploy_vii.contracts import Contract
from deploy_workflow.owners import cp2g
from deploy_workflow.valuation_engine import (
    SCHEMA_VERSION,
    ForecastPeriodDto,
    ForecastRunwayDto,
    IntraperiodLiquidityEventDto,
)

PERCENT_PATTERN = r"^[0-9]{1,2}(\.[0-9]{1,4})?$"
Percent = Annotated[str, Field(pattern=PERCENT_PATTERN)]
Span = tuple[date, date]
Triple = tuple[Decimal, Decimal, Decimal]
_CEILINGS = (("fixed_rate_pct", 30), ("spread_pct", 20), ("floor_pct", 10))


class Facility(Contract):
    name: Annotated[str, Field(min_length=1, max_length=120)]
    balance: cp2g.Amount
    fixed_rate_pct: Percent | None
    spread_pct: Percent | None
    floor_pct: Percent | None
    # lax: a Python caller passes the JSON array as a list; the Contract's strict mode wants a tuple
    reference_rate: (
        Annotated[tuple[cp2g.Growth, cp2g.Growth, cp2g.Growth], Field(strict=False)] | None
    )
    annual_amortisation: cp2g.Amount | None
    maturity: Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}$")] | None
    # D659: what happens at `maturity`; None states nothing and the schedule ignores the date.
    treatment: Literal["repaid", "refinanced", "expires"] | None = None
    undrawn: cp2g.Amount | None = None  # the facility's undrawn commitment, when CP-1 states one

    @model_validator(mode="after")
    def _one_rate_form(self) -> "Facility":
        for field, ceiling in _CEILINGS:
            value = getattr(self, field)
            if value is not None and Decimal(value) > ceiling:
                raise ValueError(f"{field} {value} is above {ceiling}")
        floating = (self.reference_rate, self.spread_pct)
        if self.fixed_rate_pct is not None:
            if any(term is not None for term in (*floating, self.floor_pct)):
                raise ValueError("a facility states a fixed rate or a floating one, not both")
        elif self.reference_rate is None or self.spread_pct is None:
            raise ValueError("a facility states a fixed rate, or a reference rate with a spread")
        if self.maturity is not None:
            try:
                date.fromisoformat(self.maturity)
            except ValueError:
                raise ValueError(f"maturity {self.maturity} is not a calendar date") from None
        self._one_treatment()
        if self.name != self.name.strip():
            raise ValueError("facility name must not start or end with whitespace")
        if self.reference_rate is not None:
            for year in range(3):
                with localcontext(cp2g._EXACT):
                    rate = _rate(self, year)
                if not 0 <= rate <= Decimal("0.30"):
                    raise ValueError(
                        f"all-in rate {format(rate, 'f')} in forecast year {year + 1} is outside "
                        "0 to 0.30; reference_rate is a decimal fraction (0.04 is 4%)"
                    )
        return self

    def _one_treatment(self) -> None:
        if self.treatment is None:
            return
        if self.maturity is None:
            raise ValueError(
                f"facility {self.name} states treatment {self.treatment} but no maturity. "
                "Leave it out of `facilities` so its debt stays in base debt."
            )
        if self.treatment != "expires":
            return
        if Decimal(self.balance) != 0:
            raise ValueError(
                f"facility {self.name} expires with a drawn balance {self.balance}: "
                "a drawn facility states repaid or refinanced"
            )


@dataclass(frozen=True)
class FacilityYear:
    opening: Decimal
    rate: Decimal
    interest: Decimal
    repaid: Decimal
    closing: Decimal


@dataclass(frozen=True)
class Schedule:
    rows: tuple[tuple[FacilityYear, FacilityYear, FacilityYear], ...]
    # The undrawn commitments of repaid and expired facilities that are gone in each year (C3).
    removed_undrawn: Triple = (Decimal(0), Decimal(0), Decimal(0))

    def totals(
        self,
    ) -> tuple[tuple[Decimal, Decimal], tuple[Decimal, Decimal], tuple[Decimal, Decimal]]:
        """(interest, repayment) for each forecast year, summed over the facilities."""
        with localcontext(cp2g._EXACT):
            sums = [
                (
                    sum((row[t].interest for row in self.rows), Decimal(0)),
                    sum((row[t].repaid for row in self.rows), Decimal(0)),
                )
                for t in range(3)
            ]
        return sums[0], sums[1], sums[2]


def _rate(facility: Facility, year: int) -> Decimal:
    if facility.fixed_rate_pct is not None:
        return Decimal(facility.fixed_rate_pct) / 100
    assert facility.reference_rate is not None and facility.spread_pct is not None
    reference = Decimal(facility.reference_rate[year])
    if facility.floor_pct is not None:
        reference = max(reference, Decimal(facility.floor_pct) / 100)
    return reference + Decimal(facility.spread_pct) / 100


def year_index(due: date, spans: Sequence[Span]) -> int | None:
    """The first forecast year whose end is on or after `due`; None when it is after the horizon."""
    return next((t for t, (_, end) in enumerate(spans) if due <= end), None)


def _pre_forecast_operands(facility: Facility) -> str:
    affected = []
    if facility.treatment == "repaid" and Decimal(facility.balance) > 0:
        affected.append("`base.debt`")
    if facility.undrawn is not None and Decimal(facility.undrawn) > 0:
        affected.append("`base.undrawn`")
    return " or ".join(affected) or "`base.debt`"


def _maturity_year(facility: Facility, spans: Sequence[Span] | None) -> int | None:
    """Place a repayment or expiry inside the forecast, if it falls within the horizon."""
    if facility.treatment not in ("repaid", "expires") or facility.maturity is None:
        return None
    if not spans:
        raise ValueError(
            f"facility {facility.name} states a treatment: the schedule needs the years"
        )
    due = date.fromisoformat(facility.maturity)
    if due < spans[0][0]:
        affected = _pre_forecast_operands(facility)
        raise ValueError(
            f"CP-2G: facility {facility.name} states `{facility.treatment}` at maturity "
            f"{facility.maturity}, before the first forecast year. Leave it out of `facilities`; "
            f"if {affected} still counts it, state that operand as missing, with that reason."
        )
    return year_index(due, spans)


def _years(
    facility: Facility, repayment_year: int | None
) -> tuple[FacilityYear, FacilityYear, FacilityYear]:
    amortisation = Decimal(facility.annual_amortisation or 0)
    opening = Decimal(facility.balance)
    years: list[FacilityYear] = []
    for t in range(3):
        rate = _rate(facility, t)
        repaid = opening if t == repayment_year else min(amortisation, opening)
        years.append(FacilityYear(opening, rate, opening * rate, repaid, opening - repaid))
        opening -= repaid
    return years[0], years[1], years[2]


def schedule(facilities: Sequence[Facility], spans: Sequence[Span] | None = None) -> Schedule:
    """Schedule interest and repayment in input order, and undrawn removed at each year-end.

    `spans` places the maturity of repaid and expiring facilities, including undrawn removal.
    """
    if spans is not None and len(spans) != 3:
        raise ValueError("the schedule needs three forecast year spans")
    rows = []
    removed = [Decimal(0)] * 3
    with localcontext(cp2g._EXACT):
        for facility in facilities:
            maturity_year = _maturity_year(facility, spans)
            repayment_year = maturity_year if facility.treatment == "repaid" else None
            rows.append(_years(facility, repayment_year))
            if maturity_year is not None and facility.undrawn is not None:
                undrawn = Decimal(facility.undrawn)
                for year in range(maturity_year, 3):
                    removed[year] += undrawn
    return Schedule(tuple(rows), (removed[0], removed[1], removed[2]))


class DatedRunwayInput(TypedDict):
    issuer_id: str
    run_folder: str
    currency: str
    unit: str
    case_name: str
    opening_cash: Decimal
    quarterly_fcf: Sequence[tuple[date, Decimal]]
    dated_capex: Sequence[tuple[date, Decimal]]
    maturities: Sequence[tuple[date, Decimal]]
    revolver_available: Decimal
    revolver_rate: Decimal
    minimum_cash: Decimal


_DatedAmount = tuple[date, Decimal]
_OutflowKind = Literal["capex", "maturity"]
_DatedOutflow = tuple[date, _OutflowKind, Decimal]
_ZERO = Decimal(0)
_FOUR_PLACES = Decimal("0.0001")


@dataclass
class _RunwayBalance:
    cash: Decimal
    drawn: Decimal = _ZERO


def _runway_4dp(value: Decimal) -> Decimal:
    rounded = value.quantize(_FOUR_PLACES)
    return rounded if rounded else rounded.copy_abs()


def _outflow_description(case: DatedRunwayInput, totals: dict[_OutflowKind, Decimal]) -> str:
    currency, unit = case["currency"], case["unit"]
    labels = {"capex": "Capex outflow", "maturity": "Contractual maturity"}
    return " and ".join(
        f"{labels[kind]} of {currency} {_runway_4dp(amount)} {unit}"
        for kind, amount in totals.items()
    )


def _draw_to_minimum(
    case: DatedRunwayInput,
    balance: _RunwayBalance,
    dates: Span,
    description: str,
) -> tuple[Decimal, IntraperiodLiquidityEventDto]:
    due, quarter_end = dates
    minimum = case["minimum_cash"]
    draw = minimum - balance.cash
    balance.drawn += draw
    balance.cash = minimum
    headroom = case["revolver_available"] - balance.drawn
    event = IntraperiodLiquidityEventDto(
        event_date=due.isoformat(),
        quarter_end_date=quarter_end.isoformat(),
        description=description,
        draw_amount=_runway_4dp(draw),
        projected_available_liquidity=_runway_4dp(headroom),
        breaches_minimum=headroom < 0,
        minimum_liquidity_threshold=_runway_4dp(minimum),
    )
    return draw, event


def _runway_period(
    case: DatedRunwayInput,
    balance: _RunwayBalance,
    period: _DatedAmount,
    days: int,
    outflows: deque[_DatedOutflow],
) -> tuple[ForecastPeriodDto, list[IntraperiodLiquidityEventDto]]:
    quarter_end, fcf = period
    minimum = case["minimum_cash"]
    # The prior quarter's drawn balance accrues for the full period, new draws from their dates.
    balance_days = balance.drawn * days
    capex: Decimal | None = None
    events: list[IntraperiodLiquidityEventDto] = []
    while outflows and outflows[0][0] <= quarter_end:
        due = outflows[0][0]
        totals: dict[_OutflowKind, Decimal] = {}
        while outflows and outflows[0][0] == due:
            _, kind, amount = outflows.popleft()
            totals[kind] = totals.get(kind, _ZERO) + amount
        balance.cash -= sum(totals.values(), _ZERO)
        if "capex" in totals:
            capex = (capex or _ZERO) + totals["capex"]
        if balance.cash < minimum:
            draw, event = _draw_to_minimum(
                case, balance, (due, quarter_end), _outflow_description(case, totals)
            )
            balance_days += draw * (quarter_end - due).days
            events.append(event)

    interest = balance_days * case["revolver_rate"] / 365
    balance.cash = balance.cash + fcf - interest
    if balance.cash < minimum:
        _, event = _draw_to_minimum(
            case,
            balance,
            (quarter_end, quarter_end),
            "Quarter-end cash shortfall after FCF and revolver interest",
        )
        events.append(event)
    repayment = min(balance.drawn, max(_ZERO, balance.cash - minimum))
    balance.drawn -= repayment
    balance.cash -= repayment
    available = max(_ZERO, case["revolver_available"] - balance.drawn)
    end_date = quarter_end.isoformat()
    return (
        ForecastPeriodDto(
            period_label=end_date,
            period_end_date=end_date,
            ebitda=None,
            cash_interest=_runway_4dp(interest),
            cash_tax=None,
            working_capital=None,
            tax_wc_legacy=None,
            capex=None if capex is None else _runway_4dp(capex),
            fcf=_runway_4dp(fcf),
            ending_cash=_runway_4dp(balance.cash),
            revolver_drawn=_runway_4dp(balance.drawn),
            revolver_available=_runway_4dp(available),
            total_liquidity=_runway_4dp(balance.cash + available),
            net_leverage=None,
        ),
        events,
    )


def dated_runway(**case: Unpack[DatedRunwayInput]) -> ForecastRunwayDto:
    """Project dated outflows and quarter-end FCF from cash before the first dated outflow.

    Draws are the funding required to meet minimum cash. A draw beyond the commitment marks a
    funding shortfall on its date, and quarter-end undrawn capacity has a floor of zero.
    """
    quarters = sorted(case["quarterly_fcf"], key=itemgetter(0))
    if len({end for end, _ in quarters}) != len(quarters):
        raise ValueError("quarterly_fcf must have distinct quarter ends")

    outflows: list[_DatedOutflow] = [(due, "capex", cost) for due, cost in case["dated_capex"]]
    outflows.extend((due, "maturity", amount) for due, amount in case["maturities"])
    pending = deque(sorted(outflows, key=itemgetter(0)))
    balance = _RunwayBalance(case["opening_cash"])
    periods: list[ForecastPeriodDto] = []
    events: list[IntraperiodLiquidityEventDto] = []
    previous_end: date | None = None
    with localcontext(cp2g._RATIO):
        for quarter in quarters:
            quarter_end, _ = quarter
            days = 0 if previous_end is None else (quarter_end - previous_end).days
            period, draws = _runway_period(case, balance, quarter, days, pending)
            periods.append(period)
            events.extend(draws)
            previous_end = quarter_end
        minimum = _runway_4dp(case["minimum_cash"])

    first_breach_date = next((event.event_date for event in events if event.breaches_minimum), None)
    return ForecastRunwayDto(
        schema_version=SCHEMA_VERSION,
        issuer_id=case["issuer_id"],
        run_folder=case["run_folder"],
        currency=case["currency"],
        unit=case["unit"],
        case_name=case["case_name"],
        periods=tuple(periods),
        intraperiod_events=tuple(events),
        minimum_liquidity=minimum,
        first_breach_date=first_breach_date,
    )


@dataclass(frozen=True)
class UndatedReceipt:
    label: str
    amount: Decimal
    dated: Literal[False] = False
    date: None = None


@dataclass(frozen=True)
class DatedShortfallEvent:
    event_date: str
    cash_before_draw: Decimal
    draw_amount: Decimal
    projected_available_liquidity: Decimal | None
    shortfall_amount: Decimal | None
    breaches_minimum: bool | None


@dataclass(frozen=True)
class DatedLiquidityPeriod:
    period_end_date: str
    ending_cash: Decimal


@dataclass(frozen=True)
class DatedLiquidityResult:
    currency: str
    unit: str
    periods: tuple[DatedLiquidityPeriod, ...]
    events: tuple[DatedShortfallEvent, ...]
    undated_receipts: tuple[UndatedReceipt, ...]
    timing_status: Literal["dated", "missing_timing"]
    revolver_availability_status: Literal["known", "missing"]
    disclosures: tuple[str, ...]

    @property
    def first_breach_date(self) -> str | None:
        return next((event.event_date for event in self.events if event.breaches_minimum), None)

    @property
    def shortfall_amount(self) -> Decimal | None:
        return max(
            (event.shortfall_amount for event in self.events if event.shortfall_amount is not None),
            default=None,
        )

    @property
    def dated_minimum(self) -> DatedShortfallEvent | None:
        def trough(event: DatedShortfallEvent) -> Decimal:
            available = event.projected_available_liquidity
            return event.cash_before_draw if available is None else available

        return min(self.events, key=trough, default=None)


class DatedLiquidityInput(TypedDict):
    currency: str
    unit: str
    opening_cash: Decimal
    quarterly_fcf: Sequence[_DatedAmount]
    dated_capex: Sequence[tuple[date | None, Decimal]]
    maturities: Sequence[tuple[date | None, Decimal]]
    revolver_available: Decimal | None
    revolver_rate: Decimal
    minimum_cash: Decimal
    undated_receipts: NotRequired[Sequence[UndatedReceipt]]


def _required_draw(
    case: DatedLiquidityInput, balance: _RunwayBalance, due: date
) -> tuple[Decimal, DatedShortfallEvent]:
    before = balance.cash
    minimum = case["minimum_cash"]
    draw = minimum - before
    balance.drawn += draw
    balance.cash = minimum
    available = case["revolver_available"]
    headroom = None if available is None else available - balance.drawn
    shortfall = None if headroom is None or headroom >= 0 else _runway_4dp(-headroom)
    return draw, DatedShortfallEvent(
        event_date=due.isoformat(),
        cash_before_draw=_runway_4dp(before),
        draw_amount=_runway_4dp(draw),
        projected_available_liquidity=None if headroom is None else _runway_4dp(headroom),
        shortfall_amount=shortfall,
        breaches_minimum=None if headroom is None else headroom < 0,
    )


def _liquidity_period(
    case: DatedLiquidityInput,
    balance: _RunwayBalance,
    period: _DatedAmount,
    days: int,
    pending: deque[_DatedAmount],
) -> tuple[DatedLiquidityPeriod, list[DatedShortfallEvent]]:
    end, fcf = period
    minimum = case["minimum_cash"]
    balance_days = balance.drawn * days
    events: list[DatedShortfallEvent] = []
    while pending and pending[0][0] <= end:
        due = pending[0][0]
        while pending and pending[0][0] == due:
            balance.cash -= pending.popleft()[1]
        if balance.cash < minimum:
            draw, event = _required_draw(case, balance, due)
            balance_days += draw * (end - due).days
            events.append(event)

    interest_numerator = balance_days * case["revolver_rate"]
    with localcontext(cp2g._RATIO):
        interest = interest_numerator / 365
    balance.cash += fcf - interest
    if balance.cash < minimum:
        _, event = _required_draw(case, balance, end)
        events.append(event)
    repayment = min(balance.drawn, max(_ZERO, balance.cash - minimum))
    balance.drawn -= repayment
    balance.cash -= repayment
    return DatedLiquidityPeriod(end.isoformat(), _runway_4dp(balance.cash)), events


def evaluate_dated_liquidity(**case: Unpack[DatedLiquidityInput]) -> DatedLiquidityResult:
    """Calculate required funding at dated outflows and carry that draw through quarter-end."""
    quarters = sorted(case["quarterly_fcf"], key=itemgetter(0))
    if not quarters or len({end for end, _ in quarters}) != len(quarters):
        raise ValueError("quarterly_fcf must have distinct quarter ends")
    outflows = (*case["dated_capex"], *case["maturities"])
    missing_timing = any(due is None for due, _ in outflows)
    missing_revolver = case["revolver_available"] is None
    disclosures = []
    if missing_timing:
        disclosures.append("Timing is missing for a capex outflow or maturity.")
    if missing_revolver:
        disclosures.append("Revolver availability is missing.")
    pending = deque(
        sorted(((due, amount) for due, amount in outflows if due is not None), key=itemgetter(0))
    )
    periods: list[DatedLiquidityPeriod] = []
    events: list[DatedShortfallEvent] = []
    balance = _RunwayBalance(case["opening_cash"])
    # Keep sums and products exact across the supported amount range. Only the interest ratio
    # uses the model's 38-digit context, matching the browser before presentation rounding.
    with localcontext(cp2g._RATIO) as context:
        context.prec = 160
        previous = quarters[0][0]
        for quarter in () if missing_timing else quarters:
            end, _ = quarter
            period, draws = _liquidity_period(
                case, balance, quarter, (end - previous).days, pending
            )
            periods.append(period)
            events.extend(draws)
            previous = end
        receipts = tuple(
            UndatedReceipt(receipt.label, _runway_4dp(receipt.amount))
            for receipt in case.get("undated_receipts", ())
        )
    if pending and not missing_timing:
        disclosures.append("The FCF schedule ends before all dated outflows.")
    return DatedLiquidityResult(
        case["currency"],
        case["unit"],
        tuple(periods),
        tuple(events),
        receipts,
        "missing_timing" if missing_timing else "dated",
        "missing" if missing_revolver else "known",
        tuple(disclosures),
    )
