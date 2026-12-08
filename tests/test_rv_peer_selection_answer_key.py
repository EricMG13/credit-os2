"""Answer key AK-P1..P6, P9..P11 (spec 2026-12-07 section 4.5), values written from the spec."""

from __future__ import annotations

import random
from datetime import date

from rv_peer_rows import anchor, book, loan

from deploy_workflow.rv_book import RvRow
from deploy_workflow.rv_peer_selection import Selection, select_peers

L2 = "same level 2 sector (Industrial Services)"
L1 = "same level 1 sector (Industrials)"
INSUFFICIENT = "Insufficient peers: 2 peer issuers found, three are needed"


def _without(*ids: str) -> list[RvRow]:
    return [anchor(), *(r for r in book() if r.values["Bloomberg"].value not in ids)]


def _run(rows: list[RvRow], mode: str = "auto", mine: tuple[str, ...] = ()) -> Selection:
    return select_peers(rows, [rows[0]], mode, mine)  # type: ignore[arg-type]


def _list(sel: Selection) -> list[tuple[str, str]]:
    return [(p.id, p.role) for p in sel.peers]


def _forty() -> list[RvRow]:
    return [anchor(), *(loan(10 + i, f"Issuer {i:02d}", f"I{i:02d}") for i in range(40))]


def test_ak_p1_table() -> None:
    sel = _run(_without())
    assert _list(sel) == [("FIR2", "peer"), ("ALD", "peer"), ("BIR", "peer")]
    assert (sel.label, sel.step, sel.anchor_id) == (L2, 1, "NB1")
    assert dict(sel.excluded) == {
        "own": 2, "maturity": 1, "rating": 1, "seniority": 1, "no measure": 1,
        "bid under 80": 1, "base rate": 1, "other tranche of the same issuer": 1,
    }  # fmt: skip
    assert sel.insufficient is None and sel.not_selected is None


def test_ak_p2_level_one_fallback() -> None:
    sel = _run(_without("BIR"))
    assert _list(sel) == [("FIR2", "peer"), ("ALD", "peer"), ("GAL", "peer")]
    assert (sel.label, sel.step) == (L1, 2)


def test_ak_p3_insufficient() -> None:
    sel = _run(_without("BIR", "GAL"))
    assert sel.peers == () and sel.insufficient == INSUFFICIENT and sel.label is None


def test_ak_p4_limit() -> None:
    sel = _run(_forty())
    assert [p.id for p in sel.peers] == [f"I{i:02d}" for i in range(30)]
    assert sel.not_selected == "10 qualifying issuers not selected (limit 30)"


def test_ak_p5_no_moodys() -> None:
    rows = _without()
    rows[0] = anchor(Rating="NR / B")
    sel = _run(rows)
    assert sel.peers == () and sel.insufficient is None
    assert sel.no_anchor_reason == "The anchor loan has no Moody's rating on the scale"


def test_ak_p6_picked() -> None:
    sel = _run(_without(), "picked", ("ELM", "IVY"))
    assert _list(sel) == [("ELM", "picked"), ("IVY", "picked")]
    assert sel.label == "picked by the analyst" and sel.insufficient is None


def test_ak_p9_shuffled_rows_same_selection() -> None:
    rows = _without()
    first = select_peers(rows, [rows[0]], "auto", ())
    shuffled = rows[:]
    random.Random(7).shuffle(shuffled)
    assert select_peers(shuffled, [rows[0]], "auto", ()) == first


def test_ak_p10_added_first() -> None:
    sel = _run(_without(), mine=("ELM",))
    assert _list(sel) == [("ELM", "added"), ("FIR2", "peer"), ("ALD", "peer"), ("BIR", "peer")]


def test_ak_p11_added_with_insufficient() -> None:
    sel = _run(_without("BIR", "GAL"), mine=("ELM",))
    assert _list(sel) == [("ELM", "added")] and sel.insufficient == INSUFFICIENT


def test_added_counts_toward_limit_and_absent_is_reported() -> None:
    sel = _run(_forty(), mine=("I39", "NOPE", "NB1", "I39"))
    assert len(sel.peers) == 30 and sel.peers[0].id == "I39" and sel.absent == ("NOPE",)
    assert sel.not_selected == "10 qualifying issuers not selected (limit 30)"


def test_boundaries() -> None:
    """The window is inclusive at both ends; the FIGI counts as an id; no id is no candidate."""
    rows = [
        anchor(),
        loan(10, "Lo", "LO", Maturity=date(2029, 6, 30)),
        loan(11, "Hi", "HI", Maturity=date(2033, 6, 30), Rating="B1 / B"),
        loan(12, "Early", "EA", Maturity=date(2029, 6, 29)),
        loan(13, "Far", "FA", Rating="Ba3 / B"),
        loan(14, "Fig", None, FIGI="BBG000000001"),
        loan(15, "NoId", None),
    ]
    sel = _run(rows)
    assert [p.id for p in sel.peers] == ["BBG000000001", "LO", "HI"]
    assert dict(sel.excluded) == {"own": 1, "maturity": 1, "rating": 1, "no durable identity": 1}


def test_shared_bloomberg_id_is_not_durable() -> None:
    rows = [anchor(), loan(10, "One", "SAME"), loan(11, "Two", "SAME")]
    sel = _run(rows)
    assert dict(sel.excluded) == {"own": 1, "no durable identity": 2}
