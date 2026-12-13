"""CP-2G facility schedule: stated debt-facility terms to a three-year interest and repayment plan.

Pure arithmetic in `cp2g`'s exact context. A facility states either a fixed rate, or a reference
rate (one fraction per forecast year) with a spread and an optional floor. Missing is never zero:
a null amortisation means the facility is not repaid, and every other term is required by its form.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, localcontext
from typing import Annotated, Literal

from pydantic import Field, model_validator

from deploy_vii.contracts import Contract
from deploy_workflow.owners import cp2g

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
        if self.undrawn is None or Decimal(self.undrawn) <= 0:
            raise ValueError(
                f"facility {self.name} expires and must state an undrawn commitment above 0"
            )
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
