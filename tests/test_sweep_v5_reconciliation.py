"""Reconciliation sign, tolerance boundary, FY completeness, derived days, opening day.

Synthetic figures; no issuer evidence. Expected values are written by hand: the difference is
calculated minus stated (the explanation text compares the calculation with the report), and a
difference of exactly half a unit in the printed place is within tolerance.
"""

from datetime import date
from decimal import Decimal

from test_financial_reconciliation_pf import CITE, book, period

from deploy_vii.facility_fx import FacilityNormalization
from deploy_vii.financial_adapter import _periods
from deploy_vii.financial_periods import PeriodConstruction
from deploy_vii.financial_reconciliation import ReconciliationTerm, _check, _year
from deploy_vii.model.frame import Column
from deploy_vii.model.periods import _Spec
from deploy_vii.period_reconciliation import PeriodTerm, _compare
from deploy_vii.statement_history import _opening
from deploy_vii.statement_output import StatementCell


def _term(amount: str, *, printed: str | None = None) -> ReconciliationTerm:
    # `printed`: the issuer's own figure of a converted amount, whose places set the tolerance.
    note = (
        FacilityNormalization.model_construct(original_amount=Decimal(printed)) if printed else None
    )
    return ReconciliationTerm(
        label="t", observation_id="o", original_amount=Decimal(printed or amount),
        amount=Decimal(amount), citations=(CITE,), normalization=note,
    )  # fmt: skip


def _pterm(amount: str) -> PeriodTerm:
    return PeriodTerm(
        label="t", value_id=None, amount=Decimal(amount), observation_ids=(), citations=(),
        reason=None,
    )  # fmt: skip


def _recon(stated: str, calculated: str, *, printed: str | None = None):
    comps = (_term(calculated, printed=printed),)
    return _check(period("fy-2024"), "FY_QUARTERS", "m", _term(stated), comps, "f")


def _period_check(stated: str, calculated: str):
    node = PeriodConstruction.model_construct(construction_id="c1")
    return _compare(node, "FY_QUARTERS", "m", _pterm(stated), (_pterm(calculated),), "f",
                    printed=(Decimal(100),))  # fmt: skip


def test_reconciliation_difference_is_calculated_minus_stated():
    assert _recon("100", "103").difference == Decimal(3)
    assert _period_check("100", "103").difference == Decimal(3)


def test_a_difference_of_exactly_the_tolerance_passes():
    check = _recon("100", "100.5", printed="100")
    assert (check.difference, check.tolerance, check.status) == (
        Decimal("0.5"), Decimal("0.5"), "PASS",
    )  # fmt: skip
    pcheck = _period_check("100", "100.5")
    assert (pcheck.difference, pcheck.tolerance, pcheck.status) == (
        Decimal("0.5"), Decimal("0.5"), "PASS",
    )  # fmt: skip


def test_three_quarters_spanning_the_year_are_not_four_quarters():
    fy = period("fy-2024")
    spans = ((1, date(2024, 1, 1), date(2024, 3, 31)), (2, date(2024, 4, 1), date(2024, 6, 30)),
             (3, date(2024, 7, 1), date(2024, 12, 31)))  # fmt: skip
    quarters = tuple(
        fy.model_copy(update={"period_id": f"q{n}-2024", "period_type": "QUARTER",
                              "fiscal_quarter": n, "start_date": s, "end_date": e})
        for n, s, e in spans
    )  # fmt: skip
    checks = _year(book(periods=(fy, *quarters)), fy)
    assert checks
    assert {c.explanation for c in checks} == {
        "Four dated discrete quarters do not span the reported FY"
    }


def test_a_period_without_a_day_count_derives_it_inclusively():
    (row,) = _periods(book(periods=(period("fy-2024"),)))
    assert row.day_count == 366  # 2024-01-01 to 2024-12-31 in a leap year


def test_the_opening_balance_of_a_period_is_read_at_the_day_before_it_starts():
    cell = StatementCell.model_construct(
        period_id="fy-2024", observation_id="o", status="known", source_amount=Decimal(7),
        normalized_amount=Decimal(7), value_class="source", limitation=None,
    )  # fmt: skip
    column = Column("FY:fy-2024", "FY", "FY24", "fy-2024", "2024", "2024-12-31", 366, None)
    result = _opening({"fy-2024": cell}, {}, (period("fy-2024"),), _Spec(column, "fy-2024", None))
    assert result.value == Decimal(7)
    assert result.note is None
