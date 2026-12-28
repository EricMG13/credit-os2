"""Properties of the D377 selector (spec 2026-12-07 section 4.4): total and stable order, no peer of
the issuer's own name, never over 30, never two tranches of one issuer in the automatic part."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from hypothesis import given, settings
from hypothesis import strategies as st
from rv_peer_rows import anchor, loan

from deploy_workflow.rv_book import RvRow
from deploy_workflow.rv_peer_selection import LIMIT, select_peers

_RATINGS = ["B1 / B", "B2 / B", "B3 / B-", "Ba3 / BB-", "Caa1 / CCC"]
_BASE = date(2031, 6, 30)


@st.composite
def _books(draw: st.DrawFn) -> list[RvRow]:
    """The anchor first, then up to 45 candidate rows over a small pool of issuers, so several
    tranches share an issuer and several rows tie on every sort key but the id."""
    rows = [anchor()]
    for i in range(draw(st.integers(0, 45))):
        issuer = draw(st.integers(0, 14))
        name = "Northbridge Holdings LLC" if issuer == 0 else f"Issuer {issuer}"
        over: dict[str, object] = {
            "Rating": draw(st.sampled_from(_RATINGS)),
            "Maturity": _BASE + timedelta(days=draw(st.integers(-900, 900))),
            "Size": Decimal(draw(st.integers(0, 3))),
            "Sector": draw(st.sampled_from(["Industrial Services", "Industrial Products"])),
            "Ranking": draw(st.sampled_from(["1L", "2L"])),
        }
        rows.append(loan(10 + i, name, f"B{draw(st.integers(0, 60)):02d}", **over))
    return rows


@settings(max_examples=150, deadline=None)
@given(_books(), st.randoms(use_true_random=False), st.lists(st.integers(0, 60), max_size=8))
def test_order_total_stable_and_bounded(rows, rnd, added) -> None:
    mine = tuple(f"B{n:02d}" for n in added)
    first = select_peers(rows, [rows[0]], "auto", mine)
    shuffled = rows[:]
    rnd.shuffle(shuffled)
    assert select_peers(shuffled, [rows[0]], "auto", mine) == first
    assert len(first.peers) <= LIMIT
    ids = [p.id for p in first.peers]
    assert len(ids) == len(set(ids))


@settings(max_examples=150, deadline=None)
@given(_books(), st.lists(st.integers(0, 60), max_size=8))
def test_no_own_name_and_one_tranche_per_automatic_issuer(rows, added) -> None:
    sel = select_peers(rows, [rows[0]], "auto", tuple(f"B{n:02d}" for n in added))
    automatic = [p for p in sel.peers if p.role == "peer"]
    names = [p.row.values["Borrower Name"].value for p in automatic]
    assert len(names) == len(set(names))
    assert all(p.row.values["Borrower Name"].value != "Northbridge Holdings LLC" for p in automatic)
    assert all(p.role == "added" for p in sel.peers[: len(sel.peers) - len(automatic)])


@settings(max_examples=100, deadline=None)
@given(_books(), st.lists(st.integers(0, 60), max_size=40))
def test_picked_is_only_the_picks_up_to_the_limit(rows, picked) -> None:
    sel = select_peers(rows, [rows[0]], "picked", tuple(f"B{n:02d}" for n in picked))
    assert len(sel.peers) <= LIMIT
    assert {p.role for p in sel.peers} <= {"picked"}
