"""Loans rows built from literals for the peer-selection tests (spec 2026-12-07 section 4.5)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from deploy_workflow.rv_book import RvRow, RvValue

_BASE: dict[str, object] = {
    "Ranking": "1L",
    "Rating": "B2 / B",
    "Maturity": date(2031, 6, 30),
    "Industry": "Industrials",
    "Sector": "Industrial Services",
    "Base Rate": "SOFR",
    "Size": Decimal(500),
    "Bid": Decimal(99),
    "Ask": Decimal("99.5"),
    "Mid 3Y DM": Decimal(350),
}


def loan(line: int, company: str, bbg: str | None, **over: object) -> RvRow:
    """A row on the `Loans` tab; `over` replaces a column, None leaves it blank."""
    values = {"Company": company, "Borrower Name": company, "Bloomberg": bbg, **_BASE, **over}
    return RvRow(
        "Loans",
        line,
        {k: RvValue(v) for k, v in values.items() if v is not None},  # type: ignore[arg-type]
    )


def anchor(**over: object) -> RvRow:
    kw: dict[str, object] = {
        "Size": Decimal(1000), "Bid": Decimal("99.25"), "Ask": Decimal("99.75"),
        "Mid 3Y DM": Decimal(340),
    }  # fmt: skip
    return loan(2, "Northbridge Holdings LLC", "NB1", **{**kw, **over})


def book() -> list[RvRow]:
    """The section 4.5 table: the anchor's second tranche and the eleven candidates."""
    d = date
    return [
        loan(3, "Northbridge Holdings LLC", "NB2", Size=Decimal(400)),
        loan(4, "Alder Industrial", "ALD", Rating="B1 / B", Maturity=d(2030, 3, 31)),
        loan(5, "Birch Services", "BIR", Rating="B3 / B-", Maturity=d(2033, 6, 30)),
        loan(6, "Cedar Logistics", "CED", Maturity=d(2033, 7, 1)),
        loan(7, "Dunmore", "DUN", Rating="Ba3 / BB-"),
        loan(8, "Elm Co", "ELM", Ranking="2L"),
        loan(9, "Fir Group", "FIR1", Size=Decimal(500), Maturity=d(2031, 12, 31)),
        loan(10, "Fir Group", "FIR2", Size=Decimal(750), Maturity=d(2031, 12, 31)),
        loan(11, "Gale", "GAL", Sector="Industrial Products"),
        loan(12, "Hale", "HAL", **{"Mid 3Y DM": None}),
        loan(13, "Ivy", "IVY", Bid=Decimal("78.5")),
        loan(14, "Juno", "JUN", **{"Base Rate": "EURIBOR"}),
    ]
