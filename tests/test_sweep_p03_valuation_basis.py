"""P03-R-011: valuation_basis code strings are wrapped and a duplicate parameter is gone."""

import inspect
from decimal import Decimal
from pathlib import Path

from deploy_workflow.context import IssuerMarket
from deploy_workflow.owners import valuation_basis as vb

SOURCE = Path(vb.__file__)


def _stats(n: int, median: str | None) -> vb.SetStats:
    m = None if median is None else Decimal(median)
    return vb.SetStats(n, n, m, m, m, None if m is None else 0)


def test_texts_are_unchanged() -> None:
    assert vb._limit_reason("0.00", "below", Decimal("0.01")) == (
        "the selected multiple 0.00 is below the 0.01 limit of the CP-4C field; "
        "no multiple is selected"
    )
    assert vb._auto(_stats(3, "7.5"), _stats(3, "6"), Decimal(10)).reason == (
        "auto: public comps, 3 admitted of 3 required (12-month window)"
    )
    assert vb._auto(_stats(2, None), _stats(4, "6"), Decimal(10)).reason == (
        "auto: precedents, 4 admitted of 3 required (36-month window)"
    )
    market = IssuerMarket(
        market_cap_m="900",
        net_debt_m="100",
        ev_m="",
        ebitda_basis="LTM",
        as_of="2026-01-01",
        source="s",
    )
    assert vb._issuer_ev(market)[1] == ("enterprise value 1000.0 (market cap 900 plus net debt 100")


def test_median_selection_takes_the_basis_once() -> None:
    sel = vb._median_selection(vb.PUBLIC, _stats(3, "7"), "public comps", 12, None)
    assert (sel.requested, sel.selected_basis) == (vb.PUBLIC, vb.PUBLIC)
    assert "requested" not in inspect.signature(vb._median_selection).parameters


def test_string_lines_fit_the_limit() -> None:
    long = [
        n
        for n, line in enumerate(SOURCE.read_text().splitlines(), 1)
        if len(line) > 100
        and line.lstrip().startswith(('return f"', 'reason = f"', 'f"enterprise'))
    ]
    assert long == []
