"""The TDR.6 amount cell and located-figure checks (F12, F13; AGENTS.md: exact amounts, missing
versus zero, currency, periods; cutoff rule: a period ending on the cutoff is usable)."""

from datetime import date
from decimal import Decimal

import pytest

from deploy_vii.contracts import Citation
from deploy_workflow.research import peers

SHA = "0" * 64
CUTOFF = date(2025, 12, 31)


def _fig(quote: str = "100.5", end: str = "2025-12-31", currency: str = "GBP"):
    cite = Citation(source_id="ev-1", source_sha256=SHA, locator="p1", quote=quote)
    return peers.LocatedFigure(
        peer_id="p",
        operand="revenue",
        unit="millions",
        currency=currency,
        period_end=end,
        citation=cite,
    )


def test_period_ending_on_the_cutoff_gives_an_amount_in_its_own_currency() -> None:
    cell = peers._amount_cell("p.revenue", _fig(), CUTOFF)
    assert cell.status == "known"
    assert cell.amount == Decimal("100.5")
    assert cell.currency == "GBP"
    assert cell.period == "Twelve months to 2025-12-31"


def test_period_after_the_cutoff_gives_no_amount() -> None:
    cell = peers._amount_cell("p.revenue", _fig(end="2026-01-01"), CUTOFF)
    assert (cell.status, cell.amount, cell.limitation) == (
        "missing",
        None,
        "period end after the cutoff",
    )


@pytest.mark.parametrize(
    ("quote", "text", "end", "expected"),
    [
        ("100", "Revenue 1100 millions", "2025-12-31", {peers.CUT_FIGURE}),
        ("2025", "Revenue 2025 millions", "2025-12-31", {peers.A_YEAR}),
        ("100", "Revenue 100 millions", "2025-12-31", set()),
    ],
)
def test_cut_and_year_quotes_are_refused(
    quote: str, text: str, end: str, expected: set[str]
) -> None:
    found = peers._cut_figure_issues("w", _fig(quote, end), text)
    assert {i.text for i in found} == expected


def test_a_non_iso_currency_code_is_refused() -> None:
    pack = peers.PeerPack(candidates=(), observations=(), figures=(_fig(currency="ZZZ"),))
    texts = {i.text for i in peers._figure_issues(pack, set(), ())}
    assert peers.NOT_A_CODE in texts
    pack = peers.PeerPack(candidates=(), observations=(), figures=(_fig(currency="GBP"),))
    assert peers.NOT_A_CODE not in {i.text for i in peers._figure_issues(pack, set(), ())}
