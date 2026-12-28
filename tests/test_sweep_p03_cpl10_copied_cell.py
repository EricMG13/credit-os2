"""CP-L10 copies a CP-1 cell without a removed write-only field (P03-R-019 fix round 1)."""

from decimal import Decimal

from deploy_vii.contracts import Fact
from deploy_workflow.owners import cpl10


def test_copied_cell_keeps_fact_and_has_no_lineage() -> None:
    cp1 = Fact(
        fact_id="cp1.ebitda",
        label="EBITDA",
        amount=Decimal(1_250_000_000),
        unit="MILLIONS",
        currency="USD",
        scale=Decimal(1_000_000),
        period="2026-Q1",
    )
    cells = cpl10._Cells("TL10.2", "ebitda", {}, "USD")
    cells.copied("from_value", "EBITDA · Starting value", cp1, cpl10.TOPICS[0])
    cell = cells.cells[0]
    assert cell.fact.fact_id == "TL10.2.ebitda.from_value"
    assert (cell.fact.amount, cell.fact.period, cell.fact.currency) == (
        Decimal(1_250_000_000),
        "2026-Q1",
        "USD",
    )
    assert cell.derives_from == ()
