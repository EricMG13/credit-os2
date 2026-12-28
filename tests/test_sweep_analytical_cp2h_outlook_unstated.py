"""Two page rows whose outlooks are both Not stated are not compared as Same (ANALYTICAL-Q-035)."""

from decimal import Decimal as D

import pytest

from deploy_workflow.owners import cp2h as h


def _cell(outlooks: tuple[str, str], source: str):
    reg = tuple(
        h.RegisterRow(n, "Senior", "X", o, "2025-01-01", 3, "l", source)
        for n, o in zip(("Alder", "Brook"), outlooks, strict=True)
    )
    b, ids = h._Book("0" * 64), {"Alder": "r1", "Brook": "r2"}
    for r in reg:
        i = ids[r.agency]
        b.text(("T2R.2", i, "agency"), "A", r.agency)
        b.text(("T2R.2", i, "outlook"), "O", r.outlook)
        b.number(("T2R.2", i, "position"), "P", D(r.position), "n", "f", period="p", source=True)
    h._divergence(b, h.RatingsSource(reg, (), "2025-01-05", "x"), ids)
    return b.by_id["T2R.8.p01.outlook_match"].fact


@pytest.mark.parametrize("outlooks", [("Not stated", "Not stated"), ("Stable", "Not stated")])
def test_unstated_page_outlook_is_not_compared(outlooks: tuple[str, str]) -> None:
    fact = _cell(outlooks, "s")
    assert fact.text != "Same"
    assert fact.text != "Different"
    assert "An outlook is not stated for " in (fact.text or "") or fact.status == "not_applicable"


def test_stated_equal_outlooks_still_same() -> None:
    assert _cell(("Stable", "stable "), "s").text == "Same"
