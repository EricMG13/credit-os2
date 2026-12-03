"""Peer basis readers and the TDR.6 basis review hold a figure to its span (S16 A02/C02, F13).

Expected values are literal: "bn" is billions, a pound sign is GBP, "US$" is USD, "12-month" is
twelve months, and a span stating two bases never confirms the one declared.
"""

from datetime import date

import pytest

from deploy_vii.contracts import Citation
from deploy_workflow.research import peer_basis, peers

SHA = "0" * 64
BASE = "Revenue USD 100 millions, twelve months to 2025-12-31"
OTHER = "another period length"


def _fig(operand: str = "revenue", currency: str = "USD") -> peers.LocatedFigure:
    cite = Citation(source_id="ev-1", source_sha256=SHA, locator="p1", quote="100")
    return peers.LocatedFigure(
        peer_id="p",
        operand=operand,
        unit="millions",
        currency=currency,
        period_end="2025-12-31",
        citation=cite,
    )


def _case(text: str, expected: set[str], operand: str = "revenue", basis: tuple[str, ...] = ()):
    return (text, list(basis), operand, expected)


CASES = [
    _case(BASE, set()),
    _case(BASE.replace("millions", "billions"), {peers.UNSTATED_SCALE}),
    _case(BASE.replace("millions", "millions and billions"), {peers.UNSTATED_SCALE}),
    _case(BASE.replace("USD", "GBP"), {peers.UNSTATED_CURRENCY}),
    _case(BASE.replace("USD", "USD and EUR"), {peers.UNSTATED_CURRENCY}),
    _case(BASE.replace("twelve", "three"), {peers.UNSTATED_LENGTH}),
    _case(BASE.replace("twelve", "three").replace("Revenue", "Debt"), set(), "debt"),
    _case(BASE.replace("12-31", "09-30"), {peers.UNSTATED_END}),
    _case(BASE + " and 2025-09-30", {peers.UNSTATED_END}),
    _case("Revenue 100", set(), basis=("Basis: USD millions, twelve months to 2025-12-31",)),
    _case(
        "Revenue 100",
        {peers.UNSTATED_CURRENCY},
        basis=("Basis: EUR millions, twelve months to 2025-12-31",),
    ),
]


@pytest.mark.parametrize(("text", "basis", "operand", "expected"), CASES)
def test_basis_issues(text: str, basis: list[str], operand: str, expected: set[str]) -> None:
    found = peers._basis_issues("w", _fig(operand), text, basis)
    assert {i.text for i in found} == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("£5", {"GBP"}),
        ("€5", {"EUR"}),
        ("US$5", {"USD"}),
        ("in AMD", {"AMD"}),
        ("AMD reported", set()),
    ],
)
def test_currencies(text: str, expected: set[str]) -> None:
    assert peer_basis.currencies(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("USD 5bn", {"billions"}),
        ("5 billion", {"billions"}),
        ("5 million", {"millions"}),
        ("USD 5 mn", {"millions"}),
        ("in thousands", {"thousands"}),
    ],
)
def test_scales(text: str, expected: set[str]) -> None:
    assert peer_basis.scales(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("12-month", {"twelve months"}),
        ("twelve months", {"twelve months"}),
        ("LTM", {"twelve months"}),
        ("nine months", {OTHER}),
        ("first quarter", {OTHER}),
        ("half-year", {OTHER}),
        ("12 months, quarterly", {"twelve months", OTHER}),
    ],
)
def test_period_lengths(text: str, expected: set[str]) -> None:
    assert peer_basis.period_lengths(text) == expected


def test_stated_span_takes_precedence_over_basis() -> None:
    assert peer_basis.stated(peer_basis.scales, "5 billion", ["Basis: millions"]) == {"billions"}
    assert peer_basis.stated(peer_basis.scales, "5", ["Basis: millions"]) == {"millions"}
    assert peer_basis.period_ends("31 December 2025") == {date(2025, 12, 31)}
