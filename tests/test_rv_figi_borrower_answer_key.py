"""Answer key for C-S4-H1 at desk and reply level (refines C-O14, FIGI-first matching).

A FIGI stored for an issuer identifies the issuer's Borrower Name: the issuer matches every row of
that Borrower Name, a blank or `#N/A` FIGI and a new tranche's new FIGI included. The readers
(`market_reply` instruments, `issuer_sectors`, `issuer_index_ratings`) use that same match.

Binding choice (decision (ii)): when a read holds none of an issuer's stored FIGIs, the issuer goes
through the name steps as an unbound issuer, and the next admin GET replaces its binding by what
that match stores (the matched rows' FIGIs as read, none when a row's FIGI is blank, nothing when
the name matches no row). A binding is not kept for FIGIs that have not been seen.

Kestrel Ridge Finco Inc is telecoms lines 17 and 18 (`tests/test_rv_reply_answer_key.py`). Line 18's
Sub-Sector and Ratings are edited in every book here, so a reply built from line 17 alone differs
from one built from both rows. Expected values are literals.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from rv_book_workbook import build_rv_book
from test_rv_reply_answer_key import (
    KESTREL,
    KESTREL_SECTOR,
    Clock,
    _desk,
    _reply,
    _snapshot,
)

LINE_17, LINE_18 = 15, 16  # data-row indexes of telecoms lines 17 and 18
FIGI_17, FIGI_18 = "SYN01884PBNZ", "SYN01XC2X70H"
BLOOMBERG_17, BLOOMBERG_18 = "SYN8256223", "SYN6321352"
NEW_FIGI = "SYNNEWFIGI01"
STAMP = "2026-12-01T12:00:00+00:00"
LATER = "2026-12-01T13:00:00+00:00"
SECOND_SECTOR = {**KESTREL_SECTOR, "l3": None}  # line 18 says Satellite, line 17 says Cable
SHARED = {  # what makes the two rows differ, so a one-row match is told from a two-row one
    "telecoms": {(LINE_18, "Sub-Sector"): "Satellite", (LINE_18, "Ratings"): "B1 / B+"}
}


def _edits(cells: dict[tuple[int, str], Any]) -> dict[str, dict[tuple[int, str], Any]]:
    return {"telecoms": {**SHARED["telecoms"], **cells}}


def _identities() -> tuple[Any, ...]:
    from deploy_workflow.market_file import MarketIssuer

    return (MarketIssuer("id:kestrel", KESTREL),)


def _bound_desk(tmp_path: Path) -> tuple[Any, Path, Clock]:
    """A desk that has read the book with both FIGIs, and an admin GET has bound Kestrel."""
    clock = Clock()
    desk, book = _desk(tmp_path, clock, edits=_edits({}))
    desk.admin_status(_identities())
    assert _stored(tmp_path) == [
        ("id:kestrel", "telecoms", 17, BLOOMBERG_17, FIGI_17, STAMP),
        ("id:kestrel", "telecoms", 18, BLOOMBERG_18, FIGI_18, STAMP),
    ]
    return desk, book, clock


def _read_again(
    desk: Any, book: Path, clock: Clock, name: str, cells: dict[tuple[int, str], Any] | None = None
) -> None:
    build_rv_book(book.with_name(name), edits=_edits(cells or {})).replace(book)
    clock.advance(timedelta(minutes=60))
    desk.refresh_due()


def _stored(tmp_path: Path) -> list[Any]:
    with sqlite3.connect(tmp_path / "root" / "_engine" / "market.sqlite") as conn:
        return conn.execute("SELECT * FROM identifiers ORDER BY issuer, tab, line").fetchall()


def _sent(desk: Any) -> dict[int, Any]:
    """Kestrel's instruments in the Coverage reply: line -> its FIGI token."""
    reply = _reply(_snapshot(desk, alias=False), _identities())
    assert reply["matched"] in ([], ["id:kestrel"])
    return {i["line"]: i["rv"]["FIGI"] for i in reply["instruments"] if i["issuer"] == "id:kestrel"}


def _status(desk: Any) -> dict[str, Any]:
    status = desk.admin_status(_identities())
    assert status["unmatched"] == []
    assert KESTREL not in status["unmatched_borrowers"]
    return status


def _readers(desk: Any) -> tuple[Any, Any]:
    from react_frontend.coverage_market import issuer_index_ratings, issuer_sectors

    snapshot = _snapshot(desk, alias=False)
    sector = issuer_sectors(snapshot, _identities())["id:kestrel"]
    return sector, issuer_index_ratings(snapshot, _identities())["id:kestrel"]


def _index_ratings_exist() -> bool:
    import react_frontend.coverage_market as module

    return hasattr(module, "issuer_index_ratings")


def _readers_agree_on_both_rows(desk: Any) -> None:
    from react_frontend.coverage_market import issuer_sectors

    sector = issuer_sectors(_snapshot(desk, alias=False), _identities())["id:kestrel"]
    assert sector == SECOND_SECTOR  # l3 None: the two rows differ in Sub-Sector
    if not _index_ratings_exist():
        # issuer_index_ratings is not on this base (S5-Q16 builds it): its half of this check
        # runs once the function exists.
        return
    _, rating = _readers(desk)
    assert rating == {"ratingReason": "instruments rated differently"}  # Ba3 / BB- and B1 / B+


# --- Probe 2: a bound issuer's FIGI cell becomes #N/A on one row ----------------------------------


def test_a_bound_rows_figi_turning_to_na_keeps_the_row_matched(tmp_path: Path) -> None:
    desk, book, clock = _bound_desk(tmp_path)
    _read_again(desk, book, clock, "na.xlsx", {(LINE_18, "FIGI"): "#N/A N/A"})
    assert sorted(_sent(desk)) == [17, 18]  # before any admin GET
    _status(desk)
    sent = _sent(desk)
    assert sorted(sent) == [17, 18]
    assert sent[17] == {"text": FIGI_17, "kind": "text"}
    assert sent[18] == {"missing": True, "token": "#N/A N/A"}
    _readers_agree_on_both_rows(desk)
    _status(desk)  # a second GET changes nothing
    assert sorted(_sent(desk)) == [17, 18]
    assert _stored(tmp_path) == [
        ("id:kestrel", "telecoms", 17, BLOOMBERG_17, FIGI_17, LATER),
        ("id:kestrel", "telecoms", 18, BLOOMBERG_18, None, LATER),
    ]


# --- Probe 1: a bound issuer's row gets a new FIGI (a new tranche) --------------------------------


def test_a_new_tranche_with_a_new_figi_stays_the_issuers(tmp_path: Path) -> None:
    desk, book, clock = _bound_desk(tmp_path)
    _read_again(desk, book, clock, "new.xlsx", {(LINE_18, "FIGI"): NEW_FIGI})
    new = {"text": NEW_FIGI, "kind": "text"}
    assert _sent(desk) == {17: {"text": FIGI_17, "kind": "text"}, 18: new}
    for _ in range(2):  # further admin GETs
        _status(desk)
        assert _sent(desk) == {17: {"text": FIGI_17, "kind": "text"}, 18: new}
    _readers_agree_on_both_rows(desk)
    assert [row[1:5] for row in _stored(tmp_path)] == [
        ("telecoms", 17, BLOOMBERG_17, FIGI_17),
        ("telecoms", 18, BLOOMBERG_18, NEW_FIGI),
    ]


def test_the_new_figi_is_bound_by_the_next_admin_get(tmp_path: Path) -> None:
    desk, book, clock = _bound_desk(tmp_path)
    _read_again(desk, book, clock, "new.xlsx", {(LINE_18, "FIGI"): NEW_FIGI})
    _status(desk)
    # Line 17 now loses its FIGI: the new tranche's FIGI, stored by the GET above, still binds.
    both = {(LINE_18, "FIGI"): NEW_FIGI, (LINE_17, "FIGI"): None}
    _read_again(desk, book, clock, "new17.xlsx", both)
    _status(desk)
    assert sorted(_sent(desk)) == [17, 18]


# --- The readers use the same match ---------------------------------------------------------------


@pytest.mark.parametrize("change", [{(LINE_18, "FIGI"): "#N/A N/A"}, {(LINE_18, "FIGI"): NEW_FIGI}])
def test_the_sector_reader_matches_both_rows(tmp_path: Path, change: dict[Any, Any]) -> None:
    desk, book, clock = _bound_desk(tmp_path)
    _read_again(desk, book, clock, "changed.xlsx", change)
    desk.admin_status(_identities())
    _readers_agree_on_both_rows(desk)


@pytest.mark.skipif(
    not _index_ratings_exist(), reason="issuer_index_ratings is not built on this base (S5-Q16)"
)
@pytest.mark.parametrize("change", [{(LINE_18, "FIGI"): "#N/A N/A"}, {(LINE_18, "FIGI"): NEW_FIGI}])
def test_the_index_rating_reader_matches_both_rows(tmp_path: Path, change: dict[Any, Any]) -> None:
    desk, book, clock = _bound_desk(tmp_path)
    _read_again(desk, book, clock, "changed.xlsx", change)
    desk.admin_status(_identities())
    _, rating = _readers(desk)
    assert rating == {"ratingReason": "instruments rated differently"}


# --- Decision (ii): no stored-FIGI row in the read ------------------------------------------------


def test_with_every_figi_blank_the_name_matches_and_the_binding_is_what_the_name_stored(
    tmp_path: Path,
) -> None:
    desk, book, clock = _bound_desk(tmp_path)
    blank = {(LINE_17, "FIGI"): "#N/A N/A", (LINE_18, "FIGI"): "#N/A N/A"}
    _read_again(desk, book, clock, "blank.xlsx", blank)
    _status(desk)
    assert sorted(_sent(desk)) == [17, 18]  # matched by Borrower Name, as an unbound issuer
    assert [row[3:5] for row in _stored(tmp_path)] == [(BLOOMBERG_17, None), (BLOOMBERG_18, None)]
    _read_again(desk, book, clock, "back.xlsx")  # the FIGIs return
    _status(desk)
    assert sorted(_sent(desk)) == [17, 18]
    assert [row[3:5] for row in _stored(tmp_path)] == [  # the name match bound them again
        (BLOOMBERG_17, FIGI_17),
        (BLOOMBERG_18, FIGI_18),
    ]


def test_a_renamed_borrower_with_every_figi_blank_loses_the_binding_for_good(
    tmp_path: Path,
) -> None:
    desk, book, clock = _bound_desk(tmp_path)
    gone = {
        (LINE_17, "FIGI"): "#N/A N/A",
        (LINE_18, "FIGI"): "#N/A N/A",
        (LINE_17, "Borrower Name"): "Renamed Holdings Inc",
        (LINE_18, "Borrower Name"): "Renamed Holdings Inc",
    }
    _read_again(desk, book, clock, "gone.xlsx", gone)
    status = desk.admin_status(_identities())
    assert [(u["issuer"], u["reason"]) for u in status["unmatched"]] == [
        ("id:kestrel", "no RV book row")
    ]
    assert _stored(tmp_path) == []  # the match stored nothing: the binding is replaced by it
    renamed = {
        (LINE_17, "Borrower Name"): "Renamed Holdings Inc",
        (LINE_18, "Borrower Name"): "Renamed Holdings Inc",
    }
    _read_again(desk, book, clock, "returned.xlsx", renamed)  # the FIGIs return
    status = desk.admin_status(_identities())
    assert [u["issuer"] for u in status["unmatched"]] == ["id:kestrel"]  # not rebound
    assert _sent(desk) == {}
