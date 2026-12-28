"""Edge behaviour of the D377 selector beyond the answer key: each case pins one rule line of spec
2026-12-07 section 4.2 (found by mutation testing the module)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from rv_peer_rows import anchor, book, loan

from deploy_workflow.rv_book import RvRow
from deploy_workflow.rv_peer_selection import Selection, select_peers


def _run(rows: list[RvRow], mine: tuple[str, ...] = (), mode: str = "auto") -> Selection:
    return select_peers(rows, [rows[0]], mode, mine)  # type: ignore[arg-type]


def _excluded(sel: Selection) -> dict[str, int]:
    return dict(sel.excluded)


def _three(*extra: RvRow) -> list[RvRow]:
    """The anchor, three passing issuers and `extra` rows."""
    return [
        anchor(),
        loan(20, "P1", "P1"),
        loan(21, "P2", "P2"),
        loan(22, "P3", "P3"),
        *extra,
    ]


def test_company_is_the_name_when_borrower_name_is_missing_and_names_fold() -> None:
    own = loan(3, "Northbridge Holdings LLC", "NB2", **{"Borrower Name": None})
    twin = loan(4, "  fir   GROUP ", "F2", Size=Decimal(900))
    rows = _three(own, loan(5, "Fir Group", "F1"), twin)
    sel = _run(rows)
    assert _excluded(sel) == {"own": 1, "other tranche of the same issuer": 1}
    assert [p.id for p in sel.peers] == ["F2", "P1", "P2", "P3"]


def test_non_finite_and_non_date_cells_are_not_stated() -> None:
    rows = _three(
        loan(30, "Inf", "IN", **{"Mid 3Y DM": Decimal("Infinity")}),
        loan(31, "NaN", "NA", Bid=Decimal("NaN")),
        loan(32, "Text", "TX", Maturity="TBD"),
        loan(33, "Blank", "BL", Maturity=None),
    )
    assert _excluded(_run(rows)) == {
        "no measure": 1, "no bid or ask": 1, "no readable maturity": 2,
    }  # fmt: skip


def test_missing_ask_and_missing_moodys() -> None:
    rows = _three(
        loan(30, "NoAsk", "NK", Ask=None),
        loan(31, "NoBid", "NB", Bid=None),
        loan(32, "Err", "ER", Rating="#N/A N/A / B"),
        loan(33, "NR", "NR", Rating="NR / B"),
        loan(34, "NoRating", "NT", Rating=None),
    )
    assert _excluded(_run(rows)) == {"no bid or ask": 2, "no Moody's rating": 3}


def test_leap_day_anchor_window() -> None:
    rows = [
        anchor(Maturity=date(2032, 2, 29)),
        loan(20, "Lo", "LO", Maturity=date(2030, 2, 28)),
        loan(21, "TooEarly", "EA", Maturity=date(2030, 2, 27)),
        loan(22, "Hi", "HI", Maturity=date(2034, 2, 28)),
        loan(23, "TooLate", "LA", Maturity=date(2034, 3, 1)),
        loan(24, "Mid", "MI", Maturity=date(2032, 2, 29)),
    ]
    sel = _run(rows)
    assert [p.id for p in sel.peers] == ["MI", "HI", "LO"]
    assert _excluded(sel) == {"maturity": 2}


def test_bid_floor_is_at_80_inclusive() -> None:
    rows = [
        anchor(Bid=Decimal(80)),
        loan(20, "AtFloor", "AT", Bid=Decimal(80)),
        loan(21, "Under", "UN", Bid=Decimal("79.99")),
        loan(22, "Over", "OV", Bid=Decimal(90)),
    ]
    sel = _run(rows)
    assert _excluded(sel)["bid under 80"] == 1
    assert {p.id for p in sel.peers} == set()  # two issuers pass: not enough
    assert sel.insufficient == "Insufficient peers: 2 peer issuers found, three are needed"
    low = [anchor(Bid=Decimal("79.99")), loan(20, "Low", "LW", Bid=Decimal(50))]
    assert "bid under 80" not in _excluded(_run(low))


def test_anchor_tie_breaks_by_seniority_then_id() -> None:
    first = anchor(Size=Decimal(100), Ranking="2L", Bloomberg="AAA")
    second = loan(3, "Northbridge Holdings LLC", "ZZZ", Size=Decimal(100), Ranking="1L")
    third = loan(4, "Northbridge Holdings LLC", "MMM", Size=Decimal(100), Ranking="1L")
    sel = select_peers([first, second, third], [first, third, second], "auto", ())
    assert sel.anchor_id == "MMM"


def test_representative_tranche_tie_breaks_by_id() -> None:
    rows = _three(loan(32, "Twin", "T2"), loan(33, "Twin", "T1"))
    ids = {p.id for p in _run(rows).peers}
    assert "T1" in ids and "T2" not in ids


def test_anchor_reasons_and_ids() -> None:
    none = select_peers([loan(3, "Other", "OT")], [], "auto", ())
    assert none.anchor_id is None
    assert none.no_anchor_reason == "No issuer row in the RV workbook" and none.peers == ()
    no_day = _run([anchor(Maturity=None), *book()])
    assert no_day.no_anchor_reason == "The anchor loan has no readable maturity"
    no_sector = _run([anchor(Industry=None), *book()])
    assert no_sector.no_anchor_reason == "The anchor loan has no level 1 sector"
    assert _run([anchor(Bloomberg=None)]).anchor_id == ""


def test_no_sector_match_and_repeated_reasons_are_counted() -> None:
    rows = _three(
        loan(30, "Energy", "EN", Industry="Energy", Sector="Oil"),
        loan(31, "Energy2", "E2", Industry="Energy", Sector="Gas"),
        loan(32, "Low1", "L1", Rating="Ba3 / BB-"),
        loan(33, "Low2", "L2", Rating="Ba3 / BB-"),
    )
    sel = _run(rows)
    assert _excluded(sel) == {"other sector": 2, "rating": 2}
    assert [p.id for p in sel.peers] == ["P1", "P2", "P3"]


def test_added_loans_are_counted_and_shaped() -> None:
    rows = _three(loan(23, "P4", "P4"), loan(24, "P5", "P5"))
    sel = _run(rows, ("P2", "NB1", "P4"))
    assert _excluded(sel)["added by the analyst"] == 2
    assert [(p.id, p.role, p.step) for p in sel.peers] == [
        ("P2", "added", 0), ("P4", "added", 0),
        ("P1", "peer", 1), ("P3", "peer", 1), ("P5", "peer", 1),
    ]  # fmt: skip
    assert sel.peers[0].row is rows[2] and sel.mode == "auto"


def test_an_issuer_loan_listed_first_does_not_stop_the_rest() -> None:
    sel = _run(_three(), ("NB1", "P1"))
    assert sel.peers[0].id == "P1" and sel.peers[0].role == "added"


def test_sizes_order_descending_then_id() -> None:
    rows = [
        anchor(),
        loan(20, "Small", "S1", Size=Decimal(100)),
        loan(21, "Big", "B1", Size=Decimal(900)),
        loan(22, "TieB", "T2", Size=Decimal(500)),
        loan(23, "TieA", "T1", Size=Decimal(500)),
    ]
    assert [p.id for p in _run(rows).peers] == ["B1", "T1", "T2", "S1"]


def test_picked_and_anchorless_selections_carry_step_zero() -> None:
    rows = _three()
    picked = _run(rows, ("P1",), "picked")
    assert (picked.step, picked.mode, picked.peers[0].step) == (0, "picked", 0)
    bad = _run([anchor(Rating="NR / B"), *rows[1:]], ("P1",))
    assert (bad.step, bad.mode, bad.peers[0].role) == (0, "auto", "added")


def test_peer_steps_and_the_limit_boundary() -> None:
    sel = _run([anchor(), *(loan(10 + i, f"I{i:02d}", f"I{i:02d}") for i in range(30))])
    assert len(sel.peers) == 30 and sel.not_selected is None
    assert {p.step for p in sel.peers} == {1}
    one_more = _run([anchor(), *(loan(10 + i, f"I{i:02d}", f"I{i:02d}") for i in range(31))])
    assert one_more.not_selected == "1 qualifying issuers not selected (limit 30)"
    other = [loan(10 + i, f"I{i}", f"I{i}", Sector="Other") for i in range(3)]
    fallback = _run([anchor(), *other, loan(30, "Energy", "EN", Industry="Energy", Sector="Oil")])
    assert [p.step for p in fallback.peers] == [2, 2, 2] and fallback.step == 2


def test_borrower_name_not_company_names_the_issuer() -> None:
    """Two brands of one borrower are one issuer; a brand of the issuer's borrower is its own."""
    rows = _three(
        loan(30, "Brand A", "BA", **{"Borrower Name": "Parent Co", "Size": Decimal(900)}),
        loan(31, "Brand B", "BB", **{"Borrower Name": "parent co"}),
        loan(32, "Northbridge Holdings LLC", "NB9", **{"Borrower Name": "Elsewhere Ltd"}),
        loan(33, "Subsidiary", "NB8", **{"Borrower Name": "Northbridge Holdings LLC"}),
    )
    sel = _run(rows)
    assert _excluded(sel) == {"own": 1, "other tranche of the same issuer": 1}
    assert {p.id for p in sel.peers} == {"BA", "P1", "P2", "P3", "NB9"}


def test_last_order_key_is_the_bloomberg_id_not_the_figi() -> None:
    rows = [
        anchor(),
        loan(10, "A Co", "AAA", FIGI="BBGZZZ"),
        loan(11, "B Co", "BBB"),
        loan(12, "C Co", "CCC", Rating="B1 / B"),
    ]
    names = [p.row.values["Company"].value for p in _run(rows).peers]
    assert names == ["A Co", "B Co", "C Co"]


def test_two_rows_sharing_an_id_resolve_to_the_first_in_sheet_order() -> None:
    first, second = loan(10, "First", "DUP"), loan(11, "Second", "DUP")
    sel = _run([anchor(), second, first], ("DUP",))
    assert sel.peers[0].row is first


def test_own_tranches_are_counted_and_ids_order_upper_cased() -> None:
    rows = [
        anchor(),
        loan(3, "Northbridge Holdings LLC", "NB2"),
        loan(4, "Northbridge Holdings LLC", "NB3"),
        loan(10, "Under", "a_1"),
        loan(11, "Letter", "ab"),
        loan(12, "Third", "zz"),
    ]
    sel = _run(rows)
    assert _excluded(sel) == {"own": 2}
    assert [p.row.values["Company"].value for p in sel.peers] == ["Letter", "Under", "Third"]
