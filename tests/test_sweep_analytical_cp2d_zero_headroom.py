"""CP-2D-GAP-01 does not say resources exceed minimum cash by 0 (ANALYTICAL-Q-026)."""

from datetime import date
from decimal import Decimal as D

from deploy_workflow.owners import cp2d


def _op(amount: int) -> cp2d.Operand:
    return cp2d.Operand("known", D(amount), "P", None)


def _gap_claim(cash: int) -> str:
    values = dict.fromkeys(cp2d.Operands.__dataclass_fields__)
    values.update(
        cfo=_op(100),
        investing=_op(-60),
        financing=_op(-10),
        net_debt_issuance=_op(-20),
        cash_bs=_op(cash),
        total_debt_bs=_op(300),
        rcf_commitment=_op(0),
        rcf_drawn=_op(0),
        facilities=(
            cp2d.Facility("A", "A", "USD", D(100), date(2026, 12, 31), None, None, None, "P"),
            cp2d.Facility("B", "B", "USD", D(200), date(2027, 6, 30), None, None, D(40), "P"),
        ),
    )
    o = cp2d.Operands(**values)
    b = cp2d.compose_bridge(
        operands=o, horizon_months=12, minimum_cash=D(10), balance_date=date(2025, 12, 31)
    )
    tables = (
        cp2d._sources_and_uses(o, b),
        cp2d._position(o, b),
        cp2d._runway_table(b),
        cp2d._wall_table(b),
        cp2d._funding_table(o, b),
    )
    return next(c.text for c in cp2d._claims(o, b, tables) if c.claim_id == "CP-2D-GAP-01")


def test_zero_headroom_says_resources_equal_minimum_cash() -> None:
    assert _gap_claim(100) == (
        "Resources at the horizon end equal the assumed minimum cash; no funding gap arises."
    )


def test_positive_headroom_sentence_unchanged() -> None:
    text = _gap_claim(120)
    assert text.startswith("Resources at the horizon end exceed the assumed minimum cash by ")
    assert text.endswith("; no funding gap arises.")
