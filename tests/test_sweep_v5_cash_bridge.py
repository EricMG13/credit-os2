"""Cash bridge validation: one mutated book per check, each asserting its exact issue text.

Synthetic books from `test_cash_bridge`; expected strings are the checks' issue texts (CP-1 ruling;
AGENTS.md quantity family and currency). Scope: `cash_bridge_issues`.
"""

from decimal import Decimal
from typing import Any

from deploy_vii.cash_bridge import cash_bridge_issues
from deploy_vii.financial_contracts import (
    Alternative,
    FinancialBook,
    Observation,
    StatementContribution,
    StatementIdentity,
    StatementLine,
    StatementQuantity,
)
from tests.test_cash_bridge import CASH_LINE, book, line

ADJ = "CFS.fx_cash_effect"
WHERE = "b1 restricted_cash 2024-12-31"
DIMS = f"Declared cash scope balance requires book monetary dimensions: {WHERE}"
NOT_DETAIL = f"Cash adjustment requires a source FX/perimeter detail: b1 {ADJ}"


def with_adjustment(adjustment: StatementLine, **extra: Any) -> FinancialBook:
    base = book("fy-2024", "fy-2023", "fy-2024")
    bridge = base.cash_movement_bridges[0].model_copy(
        update={"components": (StatementContribution(line_id=ADJ, coefficient=1),)}
    )
    return base.model_copy(
        update={
            "statement_lines": (*base.statement_lines, adjustment),
            "cash_movement_bridges": (bridge,),
            **extra,
        }
    )


def fx(**update: Any) -> StatementLine:
    return line("fy-2024", "CFS", "fx_cash_effect", "FX effect on cash").model_copy(update=update)


def qty(kind: str, scale: str) -> StatementQuantity:
    return StatementQuantity.model_construct(kind=kind, scale=scale, citations=(CASH_LINE,))


def test_a_monetary_detail_adjustment_in_the_book_unit_has_no_issue():
    assert cash_bridge_issues(with_adjustment(fx())) == ()


def test_an_adjustment_must_be_a_detail_line():
    assert cash_bridge_issues(with_adjustment(fx(line_kind="subtotal"))) == (NOT_DETAIL,)


def test_an_adjustment_must_not_be_an_identity_target():
    identity = StatementIdentity(
        identity_id="i1",
        period_id="fy-2024",
        target_line_id=ADJ,
        components=(StatementContribution(line_id="CFS.closing_cash", coefficient=1),),
        explanation="Synthetic.",
        citations=(CASH_LINE,),
    )
    assert cash_bridge_issues(with_adjustment(fx(), statement_identities=(identity,))) == (
        NOT_DETAIL,
    )


def test_a_thousands_adjustment_in_a_millions_book_is_refused():
    assert cash_bridge_issues(with_adjustment(fx(quantity=qty("monetary", "THOUSANDS")))) == (
        f"Cash adjustment quantity scale differs from book: b1 {ADJ}",
    )


def test_a_share_count_adjustment_is_refused():
    assert cash_bridge_issues(with_adjustment(fx(quantity=qty("shares", "MILLIONS")))) == (
        f"Cash adjustment requires monetary quantity: b1 {ADJ}",
    )


def scope_book(balance: StatementLine) -> FinancialBook:
    base = book("fy-2024", "fy-2023")
    return base.model_copy(update={"statement_lines": (*base.statement_lines, balance)})


def balance(**update: Any) -> StatementLine:
    return line("fy-2024", "BS", "restricted_cash", "Restricted cash").model_copy(update=update)


def test_a_scope_balance_that_is_a_share_count_is_refused():
    assert cash_bridge_issues(scope_book(balance(quantity=qty("shares", "MILLIONS")))) == (DIMS,)


def test_a_scope_balance_in_another_scale_is_refused():
    assert cash_bridge_issues(scope_book(balance(quantity=qty("monetary", "UNITS")))) == (DIMS,)


def test_a_scope_balance_must_be_labelled_restricted():
    assert cash_bridge_issues(scope_book(balance(label="Other balance"))) == (
        f"Declared cash scope balance must be labelled restricted: {WHERE}",
    )


def test_a_conflicting_scope_balance_is_read_not_reported_missing():
    alternatives = tuple(
        Alternative(amount=amount, citations=(CASH_LINE,), explanation="Synthetic.")
        for amount in (Decimal(20), Decimal(21))
    )
    conflict = Observation(
        observation_id="fy-2024.BS.restricted_cash",
        status="conflicting",
        amount=None,
        citations=(),
        reason="Two sources differ.",
        alternatives=alternatives,
    )
    assert cash_bridge_issues(scope_book(balance(value=conflict))) == ()


def test_two_bridges_for_one_period_are_a_duplicate():
    base = book("fy-2024", "fy-2023", "fy-2024")
    second = base.cash_movement_bridges[0].model_copy(update={"bridge_id": "b2"})
    two = base.model_copy(update={"cash_movement_bridges": (*base.cash_movement_bridges, second)})
    assert cash_bridge_issues(two) == ("Duplicate cash movement bridge: b2",)
