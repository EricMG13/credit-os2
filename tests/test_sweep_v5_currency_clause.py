"""Characterisation: monetary dimensions are checked by kind and scale only (book currency)."""

from test_cash_bridge import CASH_LINE, book
from test_sweep_v5_opex_composition import opex_book

from deploy_vii.cash_bridge import cash_bridge_issues
from deploy_vii.expense_composition import opex_composition
from deploy_vii.financial_contracts import StatementQuantity


def quantity(scale: str) -> StatementQuantity:
    return StatementQuantity(kind="monetary", scale=scale, citations=(CASH_LINE,))


def test_a_restricted_cash_line_on_another_scale_is_rejected():
    b = book("fy-2024", "fy-2023", "fy-2024")
    assert cash_bridge_issues(b) == ()
    lines = tuple(
        r.model_copy(update={"quantity": quantity("THOUSANDS")})
        if r.item_id == "restricted_cash"
        else r
        for r in b.statement_lines
    )
    issues = cash_bridge_issues(b.model_copy(update={"statement_lines": lines}))
    assert issues and all("requires book monetary dimensions" in i for i in issues)


def test_an_expense_line_on_another_scale_withholds_the_composition():
    b = opex_book("100", "30", "10", "60")
    assert opex_composition(b, "fy-2024") is not None
    lines = tuple(
        r.model_copy(
            update={"quantity": quantity("THOUSANDS" if r.item_id == "is_sga" else "MILLIONS")}
        )
        for r in b.statement_lines
    )
    assert opex_composition(b.model_copy(update={"statement_lines": lines}), "fy-2024") is None
