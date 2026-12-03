"""CP-2G base operands: CP-1 stores the four outflows negative; the model holds them positive."""

from decimal import Decimal as D

from deploy_vii.contracts import Fact
from deploy_workflow.owners import cp2g as g
from deploy_workflow.owners.period_basis import DEFAULT_BASIS as BASIS

# CP-1 T4.10 amounts in millions; hand-set so no two differ by sign alone.
CP1 = {
    "revenue": "1000", "ebitda": "300", "cash_interest": "-40", "cash_taxes": "-20",
    "working_capital_change": "-10", "capex": "-30", "fcf": "200", "total_debt": "1000",
    "cash_closing": "50", "undrawn_rcf": "100",
}  # fmt: skip


def _facts() -> list[Fact]:
    return [
        Fact(
            fact_id=f"T4.10.x.{m}", label=f"{BASIS.ltm_column} · {m}", table_id="T4.10",
            row_id="x", field=m, unit="MILLIONS", currency=BASIS.currency, scale=D(1000000),
            period=BASIS.ltm_period, value_class="source", amount=D(CP1.get(m, "1")),
        )
        for m in g.CP1_METRICS
    ]  # fmt: skip


def test_outflows_are_positive_magnitudes_and_other_operands_keep_their_sign() -> None:
    ops = g.Operands.from_cp1(_facts(), BASIS)
    got = {k: v.amount for k, v in ops.items()}
    assert got == {
        "revenue": D(1000), "ebitda": D(300), "interest": D(40), "taxes": D(20),
        "wc": D(10), "capex": D(30), "fcf": D(200), "debt": D(1000),
        "cash": D(50), "undrawn": D(100),
    }  # fmt: skip


def test_base_year_cash_flow_is_composed_from_the_positive_outflows() -> None:
    """By hand: 300 - 40 - 20 - 10 = 230 cash flow, less capex 30 = 200 free cash flow."""
    cfo, fcf = g._a25(g.Operands.from_cp1(_facts(), BASIS), BASIS)
    assert (cfo.amount, fcf.amount) == (D(230), D(200))
