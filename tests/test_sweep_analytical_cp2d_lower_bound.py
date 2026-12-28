"""CP-2D writes the cash-only lower-bound limitation for a known headroom only (Q-033)."""

from datetime import date
from decimal import Decimal as D

import pytest

from deploy_workflow.owners import cp2d

LOWER_BOUND = "shown as a lower bound"


def _op(amount: int) -> cp2d.Operand:
    return cp2d.Operand("known", D(amount), "P", None)


def _limitations(*, cfo: cp2d.Operand, minimum: D | None) -> list[str]:
    values = dict.fromkeys(cp2d.Operands.__dataclass_fields__)
    values.update(
        cfo=cfo,
        investing=_op(-60),
        financing=_op(-10),
        net_debt_issuance=_op(-20),
        cash_bs=_op(120),
        total_debt_bs=_op(300),
        rcf_commitment=cp2d.Operand("missing", None, None, "CP-1 missing"),
        rcf_drawn=_op(0),
        facilities=(
            cp2d.Facility("A", "A", "USD", D(100), date(2026, 12, 31), None, None, None, "P"),
        ),
    )
    o = cp2d.Operands(**values)
    b = cp2d.compose_bridge(
        operands=o, horizon_months=12, minimum_cash=minimum, balance_date=date(2025, 12, 31)
    )
    return list(cp2d.own_limitations(operands=o, bridge=b))


def test_lower_bound_written_when_headroom_is_known() -> None:
    assert any(LOWER_BOUND in x for x in _limitations(cfo=_op(100), minimum=D(10)))


@pytest.mark.parametrize(
    ("cfo", "minimum"),
    [
        (cp2d.Operand("conflicting", None, None, "CP-1 conflicting"), D(10)),
        (_op(100), None),
    ],
)
def test_no_lower_bound_when_headroom_is_a_gap(cfo: cp2d.Operand, minimum: D | None) -> None:
    assert not any(LOWER_BOUND in x for x in _limitations(cfo=cfo, minimum=minimum))
