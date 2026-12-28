"""The operating-expense bridge: a known zero amortization counts; it reconciles exactly.

Synthetic book; scope: `expense_composition.opex_composition`. Outflows read negative.
"""

from decimal import Decimal

from test_cash_bridge import CASH_LINE
from test_cash_bridge import book as cash_book

from deploy_vii.expense_composition import opex_composition
from deploy_vii.financial_contracts import FinancialBook, Observation, StatementLine

LABELS = {
    "gp": "Gross profit",
    "sga": "Selling and administrative expenses",
    "am": "Amortization of intangible assets",
    "ebit": "Income from operations",
}


def opex_book(gp: str, sga: str, am: str, ebit: str) -> FinancialBook:
    amounts = {"gp": gp, "sga": sga, "am": am, "ebit": ebit}
    lines = tuple(
        StatementLine(
            line_id=f"IS.{key}",
            statement="IS",
            item_id=f"is_{key}",
            label=LABELS[key],
            period_id="fy-2024",
            display_priority=1,
            line_kind="detail",
            value=Observation(
                observation_id=f"fy-2024.IS.{key}",
                status="known",
                amount=Decimal(amounts[key]),
                citations=(CASH_LINE,),
            ),
        )
        for key in LABELS
    )
    return cash_book("fy-2024").model_copy(update={"statement_lines": lines})


def test_a_known_zero_amortization_is_not_a_missing_one():
    cell = opex_composition(opex_book("100", "30", "0", "70"), "fy-2024")
    assert cell is not None and cell.value == Decimal(-30)


def test_a_reconciling_bridge_states_both_expenses_as_an_outflow():
    cell = opex_composition(opex_book("100", "30", "10", "60"), "fy-2024")
    assert cell is not None and cell.value == Decimal(-40)


def test_an_unreconciled_bridge_is_withheld():
    assert opex_composition(opex_book("100", "30", "10", "61"), "fy-2024") is None
