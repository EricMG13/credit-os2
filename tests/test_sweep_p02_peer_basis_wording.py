"""Basis line: any other stated scale or currency clause refuses, in cp1c and cp1d (AGENTS.md:
preserve units and currency). Expected outcomes come from the rule: a line that states a second
currency or scale is not the run's USD millions basis."""

import pytest

from deploy_vii.contracts import Source, Span
from deploy_workflow.owners import cp1c, cp1d

ROWS = [
    "Issuer Co  2025-09-30  200.0  50.0  150.0  10.0  30.0",
    "Peer A  2025-09-30  100.0  20.0  80.0  5.0  10.0",
]
LATER = [
    "EUR thousands",
    "in thousands",
    "thousands",
    "USD thousands",
    "bn",
    "in billions",
    "000s",
    "€",
    "£m",
    "(EUR)",
    "EUR,",
    "euros",
    "figures in EUR",
    "all amounts in thousands",
    "amounts  in thousands",
    "amounts\tin thousands",
    "amounts in thousands",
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


@pytest.mark.parametrize("later", LATER)
def test_cp1c_later_scale_or_currency_clause_is_refused(later: str) -> None:
    with pytest.raises(cp1c.PeerTableError, match="Peer table not found"):
        _read(f"Basis: USD; amounts in millions; {later}")


@pytest.mark.parametrize(
    "basis",
    [
        "Basis: IFRS; USD; amounts in millions; unaudited",
        "Basis: peers; USD; amounts in millions",
        "Basis: net; USD; amounts in millions",
    ],
)
def test_cp1c_clean_basis_line_is_accepted(basis: str) -> None:
    sheet = _read(basis)
    assert sheet is not None
    assert (sheet.currency, sheet.unit, sheet.scale) == ("USD", "MILLIONS", 1_000_000)


def _bridge(suffix: str) -> cp1d.Bridge | None:
    page = "\n".join(
        [
            f"Basis: FY2025; USD; amounts in millions{suffix}",
            cp1d._HEADER,
            "Run-rate saving  Saving  Proposed  12.5",
        ]
    )
    return cp1d.parse_bridge([page], "Basis: FY2025", "USD")


@pytest.mark.parametrize("later", ["in thousands", "EUR thousands", "€", "bn"])
def test_cp1d_later_scale_or_currency_clause_is_refused(later: str) -> None:
    assert _bridge(f"; {later}") is None


def test_cp1d_clean_bridge_line_still_parses() -> None:
    bridge = _bridge("")
    assert bridge is not None
    assert len(bridge.items) == 1
