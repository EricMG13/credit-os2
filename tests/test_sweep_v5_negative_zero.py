"""An outflow is shown negative; a known zero stays an unsigned zero, never -0."""

from datetime import date
from decimal import Decimal

import pytest

from deploy_vii.contracts import Citation
from deploy_vii.financial_contracts import (
    Disclosure,
    FinancialBook,
    FinancialPeriod,
    Observation,
    StatementLine,
)
from deploy_vii.financial_reconciliation import _term
from deploy_vii.statement_output import _cells
from deploy_vii.statement_validation import outflow_amount

C = Citation(source_id="S1", source_sha256="a" * 64, locator="p.4", quote="Cost of sales")
NONE = Disclosure(status="not_applicable", explanation="Synthetic.", citations=(C,))
PERIOD = FinancialPeriod(
    period_id="fy-2024",
    fiscal_year="2024",
    fiscal_quarter=None,
    period_type="FY",
    start_date=date(2024, 1, 1),
    end_date=date(2024, 12, 31),
    day_count=None,
    audit_status="Synthetic",
    currency="USD",
    unit="MILLIONS",
    accounting_basis="IFRS",
    entity_perimeter="group",
    citations=(C,),
)


def _obs(amount: Decimal | None) -> Observation:
    if amount is None:
        return Observation(
            observation_id="o1", status="missing", amount=None, reason="n/a", citations=(C,)
        )
    return Observation(observation_id="o1", status="known", amount=amount, citations=(C,))


def _cogs_cell(amount: Decimal | None):
    line = StatementLine(
        line_id="IS.cogs",
        statement="IS",
        item_id="cogs",
        label="Cost of sales",
        period_id="fy-2024",
        display_priority=1,
        line_kind="detail",
        value=_obs(amount),
    )
    book = FinancialBook(
        book_id="b",
        entity_perimeter="group",
        accounting_basis="IFRS",
        currency="USD",
        unit="MILLIONS",
        periods=(PERIOD,),
        accounts=(),
        addbacks=(),
        segments=(),
        kpis=(),
        facilities=(),
        pro_forma=(),
        statement_lines=(line,),
        segment_allocation=(),
        addback_disclosure=NONE,
        segment_disclosure=NONE,
    )
    return next(c for c in _cells(book) if c.item_id == "cogs" and c.line_id == "IS.cogs")


def test_outflow_amount_helper() -> None:
    zero = outflow_amount(Decimal("0.00"))
    assert zero == 0
    assert not zero.is_signed()
    assert str(zero) == "0.00"
    assert outflow_amount(Decimal(5)) == Decimal(-5)
    assert outflow_amount(Decimal(-5)) == Decimal(-5)


def test_statement_output_zero_outflow_is_unsigned() -> None:
    cell = _cogs_cell(Decimal(0))
    assert cell.normalized_amount is not None
    assert not cell.normalized_amount.is_signed()
    assert '"normalized_amount":"0"' in cell.model_dump_json(include={"normalized_amount"})


def test_statement_output_nonzero_and_missing_outflow() -> None:
    assert _cogs_cell(Decimal(5)).normalized_amount == Decimal(-5)
    assert _cogs_cell(None).normalized_amount is None


@pytest.mark.parametrize("amount", [Decimal(0), Decimal("0.00")])
def test_reconciliation_term_zero_outflow_is_unsigned(amount: Decimal) -> None:
    term = _term("cogs", _obs(amount), outflow=True)
    assert term.amount is not None
    assert not term.amount.is_signed()


def test_reconciliation_term_nonzero_outflow() -> None:
    term = _term("cogs", _obs(Decimal(5)), outflow=True)
    assert term.amount == Decimal(-5)
