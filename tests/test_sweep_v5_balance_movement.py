"""Balance movement validation reports each broken bridge as an issue, never plugs it (V5-F20).

Synthetic book from test_balance_movement_quantity; no issuer evidence.
"""

from decimal import Decimal

from deploy_vii.balance_movement import balance_movement_issues
from deploy_vii.financial_contracts import BalanceMovement, FinancialBook, Observation
from tests.test_balance_movement_quantity import CITE, NONE, book


def _bridge(base: FinancialBook, **update: object) -> FinancialBook:
    bridge = base.balance_movement_bridges[0].model_copy(update=update)
    return base.model_copy(update={"balance_movement_bridges": (bridge,)})


def _movement(movement_id: str, label: str, period_id: str) -> BalanceMovement:
    return BalanceMovement(
        movement_id=movement_id,
        label=label,
        period_id=period_id,
        role="capital_transaction",
        value=Observation(
            observation_id=f"{movement_id}.{period_id}",
            status="known",
            amount=Decimal(5),
            citations=(CITE,),
        ),
    )


def test_a_movement_referenced_twice_in_one_bridge_is_an_issue():
    assert balance_movement_issues(
        _bridge(book("other:reserve", "monetary"), movement_ids=("m1", "m1"))
    ) == ("Duplicate movement reference: b1",)


def test_a_populated_bridge_cannot_say_not_applicable():
    assert balance_movement_issues(_bridge(book("other:reserve", "monetary"), disclosure=NONE)) == (
        "Balance movement disclosure contradicts populated bridge: b1",
    )


def test_a_movement_outside_every_bridge_is_an_issue():
    base = book("other:reserve", "monetary")
    extra = base.model_copy(
        update={
            "balance_movements": (*base.balance_movements, _movement("m2", "Buyback", "fy-2025"))
        }
    )
    assert balance_movement_issues(extra) == (
        "Balance movements require an explicit bridge assignment",
    )


def test_one_movement_id_with_a_changed_label_is_an_issue():
    base = book("other:reserve", "monetary")
    other_bridge = base.balance_movement_bridges[0].model_copy(
        update={"bridge_id": "b0", "period_id": "fy-2024"}
    )
    changed = base.model_copy(
        update={
            "balance_movements": (_movement("m1", "Placement", "fy-2024"), *base.balance_movements),
            "balance_movement_bridges": (other_bridge, *base.balance_movement_bridges),
        }
    )
    assert balance_movement_issues(changed) == (
        "Changed balance movement definition requires a new ID: m1",
    )
