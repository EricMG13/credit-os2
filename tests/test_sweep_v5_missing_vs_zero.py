"""A missing value is never read as zero and a gap never carries a value (AGENTS.md; V5-F12, F40).

Expected values are hand-written: a printed dash is None with its raw token kept; a chart fact
without an amount, or a gap carrying one, is refused.
"""

from decimal import Decimal

import pytest

from deploy_vii.contracts import Fact
from deploy_vii.financial_series import _numeric
from deploy_vii.statement_extract import extract_statement_lines

DIMENSIONS = {
    "unit": "MILLIONS",
    "currency": "USD",
    "scale": Decimal(1000000),
    "basis": "IFRS · consolidated group",
}


def _fact(**fields: object) -> Fact:
    # model_construct skips the contract validator: the chart check must hold on its own.
    base = {"fact_id": "F1", "label": "Revenue", "period": "FY2026", "text": None, **DIMENSIONS}
    return Fact.model_construct(**{**base, **fields})


@pytest.mark.parametrize("dash", ["—", "–", "-"])
def test_printed_dash_is_missing_not_zero(dash: str) -> None:
    page = f"                 2026     2025\nRevenue    {dash}    1,234"
    line = extract_statement_lines(page, "p1").lines[0]
    assert line.raw_values == (dash, "1,234")
    assert line.values == (None, Decimal(1234))


def test_known_chart_fact_without_amount_is_refused() -> None:
    with pytest.raises(ValueError, match="Nonfinite or absent chart value: F1"):
        _numeric(_fact(status="known", amount=None), True)


def test_known_chart_fact_with_amount_is_accepted() -> None:
    _numeric(_fact(status="known", amount=Decimal(5)), True)


def test_gap_fact_carrying_an_amount_is_refused() -> None:
    gap = _fact(status="missing", amount=Decimal(0), limitation="Not stated")
    with pytest.raises(ValueError, match="Invalid chart gap: F1"):
        _numeric(gap, True)


def test_gap_fact_without_amount_and_with_limitation_is_accepted() -> None:
    _numeric(_fact(status="missing", amount=None, limitation="Not stated"), True)
