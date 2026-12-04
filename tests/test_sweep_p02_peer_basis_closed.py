"""Basis line allowlist (Q-12): besides the run's currency and "amounts in millions" pair, a clause
may only be empty or one of "ifrs", "net", "peers", "unaudited" (letter case folded); any other
could state another currency or scale, so the line fails closed (AGENTS.md: preserve units and
currency). Expected outcomes come from that rule, not from production code."""

import pytest

from deploy_vii.contracts import Source, Span
from deploy_workflow.owners import cp1c, cp1d

ROWS = [
    "Issuer Co  2025-09-30  200.0  50.0  150.0  10.0  30.0",
    "Peer A  2025-09-30  100.0  20.0  80.0  5.0  10.0",
]
REFUSED = [
    "MEUR", "TEUR", "kEUR", "MSEK", "TSEK", "KSEK", "TUSD", "in eur", "in gbp", "in 1,000s",
    "in 1000s", "x1000", "in k", "in M", "in trillions", "tn", "lakhs", "Korean won", "naira",
    "ＥＵＲ", "thouſands", "thou­sands", "EUR thousands", "in thousands",
    "bn", "€", "peers converted to USD at period-end rates", "12m LTM",
    "rounded to the nearest million",
]  # fmt: skip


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


def _bridge(suffix: str) -> cp1d.Bridge | None:
    page = "\n".join(
        [
            f"Basis: FY2025; USD; amounts in millions{suffix}",
            cp1d._HEADER,
            "Run-rate saving  Saving  Proposed  12.5",
        ]
    )
    return cp1d.parse_bridge([page], "Basis: FY2025", "USD")


@pytest.mark.parametrize("clause", REFUSED)
def test_cp1c_unlisted_clause_is_refused(clause: str) -> None:
    with pytest.raises(cp1c.PeerTableError, match="Peer table not found"):
        _read(f"Basis: USD; amounts in millions; {clause}")


@pytest.mark.parametrize("clause", REFUSED)
def test_cp1d_unlisted_clause_is_refused(clause: str) -> None:
    assert _bridge(f"; {clause}") is None


@pytest.mark.parametrize(
    "basis",
    [
        "Basis: USD; amounts in millions",
        "Basis: USD; amounts in millions.",
        "Basis: peers; USD; amounts in millions",
        "Basis: net; USD; amounts in millions",
        "Basis: IFRS; USD; amounts in millions; unaudited",
    ],
)
def test_cp1c_listed_clauses_are_accepted(basis: str) -> None:
    sheet = _read(basis)
    assert sheet is not None
    assert (sheet.currency, sheet.unit, sheet.scale) == ("USD", "MILLIONS", 1_000_000)


@pytest.mark.parametrize("suffix", ["", "; net", "; Net.", "; unaudited; ifrs;"])
def test_cp1d_listed_clauses_still_parse(suffix: str) -> None:
    bridge = _bridge(suffix)
    assert bridge is not None
    assert len(bridge.items) == 1


def test_qualifier_words_agree() -> None:
    assert (
        cp1c.BASIS_QUALIFIERS == cp1d._BASIS_QUALIFIERS == {"", "ifrs", "net", "peers", "unaudited"}
    )
