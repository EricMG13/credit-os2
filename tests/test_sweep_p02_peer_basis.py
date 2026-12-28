"""cp1c peer Basis line: a second currency or scale clause is refused (AGENTS.md: preserve units,
currency; cp1d `_states_basis` sibling rule). Expected values come from the rule."""

import pytest

from deploy_vii.contracts import Source, Span
from deploy_workflow.owners import cp1c

ROWS = [
    "Issuer Co  2025-09-30  200.0  50.0  150.0  10.0  30.0",
    "Peer A  2025-09-30  100.0  20.0  80.0  5.0  10.0",
]


def _read(basis: str) -> cp1c.PeerSheet | None:
    text = "\n".join([basis, cp1c.P1_HEADER, *ROWS])
    source = Source(
        source_id="peers",
        name="peers",
        status="ready",
        sha256="a" * 64,
        spans=(Span(locator="page:1", text=text),),
    )
    return cp1c.parse_peer_source(source, issuer_name="Issuer Co", currency="USD")


@pytest.mark.parametrize(
    "basis",
    [
        "Basis: USD; amounts in millions; amounts in thousands",
        "Basis: amounts in thousands; USD; amounts in millions",
        "Basis: USD; amounts in thousands; USD; amounts in millions",
        "Basis: EUR; amounts in thousands; USD; amounts in millions",
        "Basis: USD; amounts in millions; EUR",
        "Basis: EUR; USD; amounts in millions",
    ],
)
def test_second_currency_or_scale_clause_is_refused(basis: str) -> None:
    with pytest.raises(cp1c.PeerTableError, match="Peer table not found"):
        _read(basis)


@pytest.mark.parametrize(
    "basis",
    [
        "Basis: USD; amounts in millions",
        "Basis: peers; USD; amounts in millions",
        "Basis: net; USD; amounts in millions",
    ],
)
def test_clean_basis_line_is_accepted_as_usd_millions(basis: str) -> None:
    sheet = _read(basis)
    assert sheet is not None
    assert (sheet.currency, sheet.unit, sheet.scale) == ("USD", "MILLIONS", 1_000_000)
