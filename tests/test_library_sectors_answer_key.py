"""Answer key for the Library's sectors (S5 key-phase-b K5 v2). The implementer does not edit this
file.

`library_desk(snapshot)` names the desk's state; `library_sectors(desk, sectors, ratings)` turns
the shared reader's entries (`coverage_market.issuer_sectors`) and the index ratings into the
Library's. The matched cases' input is produced by calling the real `issuer_sectors` on Snapshots
built from hand-built RvRows. Every expected dict is written literally.

Rating cases (S5-Q16 option a) use literal ratings dicts in the ruled shape."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from deploy_vii.bics import BICS
from deploy_workflow.bics_sectors import UNCLASSIFIED
from deploy_workflow.market_file import MarketIssuer
from deploy_workflow.rv_book import BICS_HEADERS, READ, RvBookRead, RvRow, RvValue, TabRead
from deploy_workflow.rv_matching import NO_ROW, SECTORS_DIFFER
from react_frontend.coverage_market import NO_BOOK_READ, issuer_sectors
from react_frontend.library_cards import library_desk, library_sectors
from react_frontend.market import Snapshot

READ_AT = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
MAPPING = {"software": ("Technology", "Software & Tech Services")}
L1_HEADER, L2_HEADER = BICS_HEADERS


def _row(tab: str, line: int, borrower: str, bdp: tuple[str, str] | None = None) -> RvRow:
    values = {"Borrower Name": RvValue(borrower)}
    if bdp is not None:
        values[L1_HEADER] = RvValue(bdp[0])
        values[L2_HEADER] = RvValue(bdp[1])
    return RvRow(tab, line, values)


def _book(rows: list[RvRow]) -> RvBookRead:
    titles = list(dict.fromkeys(row.tab for row in rows))
    tabs = tuple(
        TabRead(
            title,
            READ,
            tuple(row for row in rows if row.tab == title),
            {},
            False,
            READ_AT,
            (),
            (),
        )
        for title in titles
    )
    return RvBookRead(READ_AT, tabs)


def _snapshot(rows: list[RvRow], *, stale: bool = False) -> Snapshot:
    return Snapshot(READ_AT.isoformat(), stale, book=_book(rows), mapping=MAPPING)


def _ids(*keys: str) -> list[MarketIssuer]:
    return [MarketIssuer(f"id:{key}", f"Issuer {key}") for key in keys]


BOOK = [
    _row("telecoms", 2, "Issuer a", ("Communications", "Telecommunications")),
    _row("software", 2, "Issuer b"),
    _row("other", 2, "Issuer c"),
    _row("telecoms", 3, "Issuer d", ("Communications", "Telecommunications")),
    _row("telecoms", 4, "Issuer d", ("Communications", "Media")),
]
KEYS = ("a", "b", "c", "d", "e")
EXPECTED = {
    "id:a": {"sectorL1": "Communications", "sectorL2": "Telecommunications"},
    "id:b": {"sectorL1": "Technology", "sectorL2": "Software & Tech Services"},
    "id:c": {"sectorL1": "Unclassified", "sectorL2": "Unclassified"},
    "id:d": {
        "sectorL1": "Unclassified",
        "sectorL2": "Unclassified",
        "sectorReason": "sectors differ",
    },
    "id:e": {
        "sectorL1": "Unclassified",
        "sectorL2": "Unclassified",
        "sectorReason": "no RV book row",
    },
}


def _drawn(snapshot: Snapshot, desk: Any) -> dict[str, Any]:
    return library_sectors(desk, issuer_sectors(snapshot, _ids(*KEYS)), {})


def test_the_bics_values_used_here_are_in_the_bics_list() -> None:
    assert "Telecommunications" in BICS["Communications"]
    assert "Media" in BICS["Communications"]
    assert "Software & Tech Services" in BICS["Technology"]
    assert (UNCLASSIFIED, SECTORS_DIFFER, NO_ROW) == (
        "Unclassified",
        "sectors differ",
        "no RV book row",
    )


def test_a_configured_desk_draws_every_issuer_with_its_sector() -> None:
    assert _drawn(_snapshot(BOOK), "configured") == {"desk": "configured", "issuers": EXPECTED}


def test_the_bdp_columns_win_and_a_tab_mapping_fills_a_blank() -> None:
    issuers = _drawn(_snapshot(BOOK), "configured")["issuers"]
    assert issuers["id:a"] == {"sectorL1": "Communications", "sectorL2": "Telecommunications"}
    assert issuers["id:b"] == {"sectorL1": "Technology", "sectorL2": "Software & Tech Services"}


def test_held_with_neither_source_is_unclassified_without_a_reason() -> None:
    issuers = _drawn(_snapshot(BOOK), "configured")["issuers"]
    assert issuers["id:c"] == {"sectorL1": "Unclassified", "sectorL2": "Unclassified"}


def test_rows_whose_sectors_differ_are_unclassified_with_the_reason() -> None:
    issuers = _drawn(_snapshot(BOOK), "configured")["issuers"]
    assert issuers["id:d"] == {
        "sectorL1": "Unclassified",
        "sectorL2": "Unclassified",
        "sectorReason": "sectors differ",
    }


def test_an_issuer_not_in_the_book_is_unclassified_with_no_row() -> None:
    issuers = _drawn(_snapshot(BOOK), "configured")["issuers"]
    assert issuers["id:e"] == {
        "sectorL1": "Unclassified",
        "sectorL2": "Unclassified",
        "sectorReason": "no RV book row",
    }


def test_a_configured_desk_with_no_book_read_gives_every_issuer_the_no_book_reason() -> None:
    snapshot = Snapshot(READ_AT.isoformat(), False)
    assert NO_BOOK_READ == "no RV book read"
    assert library_sectors("configured", issuer_sectors(snapshot, _ids("a")), {}) == {
        "desk": "configured",
        "issuers": {
            "id:a": {
                "sectorL1": "Unclassified",
                "sectorL2": "Unclassified",
                "sectorReason": "no RV book read",
            }
        },
    }


def test_not_configured_has_no_issuers_whatever_the_sectors() -> None:
    # C-D3-4: never read / not configured -> no data; the page shows 'not known' with one notice
    assert library_sectors("not configured", issuer_sectors(None, _ids(*KEYS)), {}) == {
        "desk": "not configured",
        "issuers": {},
    }


def test_unreadable_and_never_read_has_no_issuers() -> None:
    # C-D3-4: never read / not configured -> no data; the page shows 'not known' with one notice
    snapshot = Snapshot(None, False)
    assert library_sectors("unreadable", issuer_sectors(snapshot, _ids(*KEYS)), {}) == {
        "desk": "unreadable",
        "issuers": {},
    }


def test_a_stale_book_draws_the_same_entries_as_a_fresh_read() -> None:
    # C-D3-4: unreadable with a last good read -> the last good data, each value drawn with
    # section 6.2's stale mark (the page reads desk 'last good')
    assert _drawn(_snapshot(BOOK, stale=True), "last good") == {
        "desk": "last good",
        "issuers": EXPECTED,
    }


def test_every_issuer_given_appears_and_nothing_else() -> None:
    reply = _drawn(_snapshot(BOOK), "configured")
    assert set(reply) == {"desk", "issuers"}
    assert set(reply["issuers"]) == {"id:a", "id:b", "id:c", "id:d", "id:e"}
    for entry in reply["issuers"].values():
        assert set(entry) <= {"sectorL1", "sectorL2", "sectorReason", "indexRating", "ratingReason"}


def test_library_desk_names_each_state() -> None:
    assert library_desk(None) == "not configured"
    assert library_desk(Snapshot(None, False)) == "unreadable"
    assert library_desk(Snapshot(None, True)) == "unreadable"  # never read wins over stale
    assert library_desk(Snapshot(READ_AT.isoformat(), True)) == "last good"
    assert library_desk(Snapshot(READ_AT.isoformat(), False)) == "configured"
    assert library_desk(_snapshot(BOOK, stale=True)) == "last good"
    assert library_desk(_snapshot(BOOK)) == "configured"


def test_a_classified_l1_with_no_l2_omits_sector_l2() -> None:
    # `issuer_sectors` cannot produce this (a classified row always has an L2), so the reader's
    # entry is written by hand: the one case with a hand-made sectors dict.
    entry = {
        "l1": "Communications",
        "l2": None,
        "l3": None,
        "subGroup": None,
        "source": "bics",
        "reason": None,
        "tab": None,
    }
    assert library_sectors("configured", {"id:x": entry}, {}) == {
        "desk": "configured",
        "issuers": {"id:x": {"sectorL1": "Communications"}},
    }


# --- rating cases (S5-Q16 option a): literal ratings dicts in the ruled shape ---

DIFFERENT = "instruments rated differently"


def test_an_index_rating_is_copied_as_written_with_its_case() -> None:
    ratings = {"id:a": {"indexRating": "BB+"}, "id:b": {"indexRating": "Ba1u"}}
    issuers = library_sectors("configured", issuer_sectors(_snapshot(BOOK), _ids(*KEYS)), ratings)[
        "issuers"
    ]
    assert issuers["id:a"] == {
        "sectorL1": "Communications",
        "sectorL2": "Telecommunications",
        "indexRating": "BB+",
    }
    assert issuers["id:b"] == {
        "sectorL1": "Technology",
        "sectorL2": "Software & Tech Services",
        "indexRating": "Ba1u",
    }


def test_a_rating_reason_is_copied_verbatim() -> None:
    ratings = {"id:a": {"ratingReason": "instruments rated differently"}}
    issuers = library_sectors("configured", issuer_sectors(_snapshot(BOOK), _ids("a")), ratings)[
        "issuers"
    ]
    assert issuers == {
        "id:a": {
            "sectorL1": "Communications",
            "sectorL2": "Telecommunications",
            "ratingReason": "instruments rated differently",
        }
    }
    assert DIFFERENT == "instruments rated differently"


def test_no_rating_entry_adds_no_rating_keys() -> None:
    ratings: dict[str, dict[str, str]] = {"id:a": {}}
    issuers = library_sectors(
        "configured", issuer_sectors(_snapshot(BOOK), _ids("a", "b")), ratings
    )["issuers"]
    assert issuers == {
        "id:a": {"sectorL1": "Communications", "sectorL2": "Telecommunications"},
        "id:b": {"sectorL1": "Technology", "sectorL2": "Software & Tech Services"},
    }


def test_a_rating_entry_with_an_extra_key_copies_only_the_ruled_keys() -> None:
    ratings = {"id:a": {"indexRating": "BB+", "note": "internal"}}
    issuers = library_sectors("configured", issuer_sectors(_snapshot(BOOK), _ids("a")), ratings)[
        "issuers"
    ]
    assert issuers == {
        "id:a": {
            "sectorL1": "Communications",
            "sectorL2": "Telecommunications",
            "indexRating": "BB+",
        }
    }


def test_a_ratings_key_not_in_sectors_is_not_drawn() -> None:
    ratings = {"id:a": {"indexRating": "BB+"}, "id:zzz": {"indexRating": "B1"}}
    issuers = library_sectors("configured", issuer_sectors(_snapshot(BOOK), _ids("a")), ratings)[
        "issuers"
    ]
    assert set(issuers) == {"id:a"}


def test_no_desk_data_is_drawn_whatever_the_ratings_hold() -> None:
    # C-D3-4: never read / not configured -> no data; the page shows 'not known' with one notice
    ratings = {"id:a": {"indexRating": "BB+"}}
    sectors = issuer_sectors(_snapshot(BOOK), _ids("a"))
    assert library_sectors("not configured", sectors, ratings) == {
        "desk": "not configured",
        "issuers": {},
    }
    assert library_sectors("unreadable", sectors, ratings) == {"desk": "unreadable", "issuers": {}}


def test_an_issuer_keeps_both_a_sector_reason_and_a_rating_reason() -> None:
    ratings = {"id:d": {"ratingReason": "instruments rated differently"}}
    issuers = library_sectors("configured", issuer_sectors(_snapshot(BOOK), _ids("d")), ratings)[
        "issuers"
    ]
    assert issuers == {
        "id:d": {
            "sectorL1": "Unclassified",
            "sectorL2": "Unclassified",
            "sectorReason": "sectors differ",
            "ratingReason": "instruments rated differently",
        }
    }


def test_a_last_good_read_draws_its_ratings_like_a_fresh_one() -> None:
    ratings = {"id:a": {"indexRating": "BB+"}}
    reply = library_sectors(
        "last good", issuer_sectors(_snapshot(BOOK, stale=True), _ids("a")), ratings
    )
    assert reply == {
        "desk": "last good",
        "issuers": {
            "id:a": {
                "sectorL1": "Communications",
                "sectorL2": "Telecommunications",
                "indexRating": "BB+",
            }
        },
    }
