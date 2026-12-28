"""ANALYTICAL-Q-016: a peer balance (debt) is stated as of its date, a flow over twelve months."""

from datetime import date

from deploy_vii.contracts import Citation
from deploy_workflow.research import peers

CUTOFF = date(2025, 12, 31)


def _fig(operand: str) -> peers.LocatedFigure:
    cite = Citation(source_id="ev-1", source_sha256="0" * 64, locator="p1", quote="1200.5")
    return peers.LocatedFigure(
        peer_id="p",
        operand=operand,
        unit="millions",
        currency="USD",
        period_end="2024-12-31",
        citation=cite,
    )


def test_debt_balance_is_as_of_its_date() -> None:
    assert peers._amount_cell("p.debt", _fig("debt"), CUTOFF).period == "As of 2024-12-31"


def test_flow_keeps_twelve_months_label() -> None:
    cell = peers._amount_cell("p.ebitda", _fig("ebitda"), CUTOFF)
    assert cell.period == "Twelve months to 2024-12-31"
