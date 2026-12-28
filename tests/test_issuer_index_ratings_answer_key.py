"""Answer key for `react_frontend.coverage_market.issuer_index_ratings` (S5-Q16, lead
coordinator's ruling), the sibling of `issuer_sectors`.

`issuer_index_ratings(snapshot, identities)` returns one entry per identity key (the same keys as
`issuer_sectors`, from the same single match): `{"indexRating": text}` when every matched row that
supplies a Ratings text gives the same text (compared after trimming surrounding spaces),
`{"ratingReason": "instruments rated differently"}` when the texts differ, else `{}` (no row
supplies a text, unmatched issuer, no desk, no book read). No composite, no scale mapping.

Expected values are literals; the fixtures are the RV reply answer key's.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta
from pathlib import Path
from typing import Any

from rv_book_workbook import build_rv_book
from test_rv_reply_answer_key import KESTREL, Clock, _desk, _identities, _snapshot

# With the alias the RV reply key uses, two issuers reach one borrower and both go unmatched, so
# every test here snapshots with `alias=False`: Kestrel by name, Northbridge with no row.
LINE_17 = 15  # data row index of Kestrel's telecoms line 17 (the sheet's row 17 less the header)
LINE_18 = 16
DIFFER = {"ratingReason": "instruments rated differently"}
MAPPING = [{"tab": "telecoms", "l1": "Communications", "l2": "Telecommunications"}]


def _rated(tmp_path: Path, first: Any, second: Any) -> dict[str, dict[str, str]]:
    from react_frontend.coverage_market import issuer_index_ratings

    tmp_path.mkdir(parents=True, exist_ok=True)
    edits = {"telecoms": {(LINE_17, "Ratings"): first, (LINE_18, "Ratings"): second}}
    desk, _ = _desk(tmp_path, Clock(), edits=edits)
    return issuer_index_ratings(_snapshot(desk, alias=False), _identities())


def test_kestrels_two_rows_with_the_same_text_give_that_text(tmp_path: Path) -> None:
    from react_frontend.coverage_market import issuer_index_ratings

    desk, _ = _desk(tmp_path, Clock())  # lines 17 and 18 both read "Ba3 / BB-"
    snapshot = _snapshot(desk, alias=False)
    rows = snapshot.book.tab("telecoms").rows
    assert [rows[i].values["Rating"].value for i in (LINE_17, LINE_18)] == ["Ba3 / BB-"] * 2
    found = issuer_index_ratings(snapshot, _identities())
    assert found["id:kestrel"] == {"indexRating": "Ba3 / BB-"}


def test_surrounding_spaces_are_trimmed_for_the_comparison_and_the_returned_text(
    tmp_path: Path,
) -> None:
    # My reading of "as written": the first supplying row's text in book order, trimmed of
    # surrounding spaces, its case and inner characters kept.
    found = _rated(tmp_path, " Ba3 / BB- ", "Ba3 / BB-")
    assert found["id:kestrel"] == {"indexRating": "Ba3 / BB-"}


def test_the_returned_text_is_trimmed_whichever_row_has_the_spaces(tmp_path: Path) -> None:
    found = _rated(tmp_path, "  Ba3 / BB-", "Ba3 / BB-   ")
    assert found["id:kestrel"] == {"indexRating": "Ba3 / BB-"}


def test_case_is_kept_in_the_returned_text(tmp_path: Path) -> None:
    found = _rated(tmp_path, "ba3 / bb-", "ba3 / bb-")
    assert found["id:kestrel"] == {"indexRating": "ba3 / bb-"}


def test_texts_differing_only_in_case_differ(tmp_path: Path) -> None:
    # The ruling says compare after trimming only, so the comparison is case-sensitive.
    found = _rated(tmp_path, "Ba3 / BB-", "ba3 / bb-")
    assert found["id:kestrel"] == DIFFER


def test_different_texts_give_the_reason(tmp_path: Path) -> None:
    found = _rated(tmp_path, "Ba3 / BB-", "B1 / B+")
    assert found["id:kestrel"] == DIFFER


def test_a_blank_cell_supplies_nothing(tmp_path: Path) -> None:
    found = _rated(tmp_path, None, "Ba3 / BB-")
    assert found["id:kestrel"] == {"indexRating": "Ba3 / BB-"}


def test_a_cell_of_only_spaces_is_blank(tmp_path: Path) -> None:
    found = _rated(tmp_path, "   ", "Ba3 / BB-")
    assert found["id:kestrel"] == {"indexRating": "Ba3 / BB-"}


def test_a_single_row_supplying_a_text_gives_it(tmp_path: Path) -> None:
    found = _rated(tmp_path, "B1 / B+", None)
    assert found["id:kestrel"] == {"indexRating": "B1 / B+"}


def test_every_row_blank_gives_nothing(tmp_path: Path) -> None:
    assert _rated(tmp_path / "none", None, None)["id:kestrel"] == {}
    assert _rated(tmp_path / "spaces", "  ", " ")["id:kestrel"] == {}


def test_an_error_token_supplies_nothing(tmp_path: Path) -> None:
    # My reading of "supplies a text": a cell stored as missing with an error token (`#N/A N/A`)
    # supplies no text, so its row is skipped like a blank and is not a text that differs from
    # "Ba3 / BB-". For the reviewer to check against the ruling.
    mixed = _rated(tmp_path / "mixed", "#N/A N/A", "Ba3 / BB-")
    assert mixed["id:kestrel"] == {"indexRating": "Ba3 / BB-"}
    every = _rated(tmp_path / "every", "#N/A N/A", "#N/A N/A")
    assert every["id:kestrel"] == {}


def test_an_unmatched_issuer_gives_nothing(tmp_path: Path) -> None:
    from deploy_workflow.market_file import MarketIssuer
    from react_frontend.coverage_market import issuer_index_ratings

    desk, _ = _desk(tmp_path, Clock())
    identities = (*_identities(), MarketIssuer("id:nobody", "Nobody Synthetic Holdings"))
    found = issuer_index_ratings(_snapshot(desk, alias=False), identities)
    assert found["id:nobody"] == {}
    assert found["id:kestrel"] == {"indexRating": "Ba3 / BB-"}


def test_with_no_desk_every_key_gets_nothing() -> None:
    from react_frontend.coverage_market import issuer_index_ratings

    assert issuer_index_ratings(None, _identities()) == {"id:northbridge": {}, "id:kestrel": {}}


def test_a_desk_with_no_book_read_gives_every_key_nothing(tmp_path: Path) -> None:
    from react_frontend.coverage_market import issuer_index_ratings
    from react_frontend.market import Options, RvDesk

    book = build_rv_book(tmp_path / "never-read.xlsx")
    desk = RvDesk(tmp_path / "root", Clock())
    desk.configure(Options(str(book), 60, True))  # enabled, never read
    snapshot = desk.snapshot()
    assert snapshot.book is None
    assert issuer_index_ratings(snapshot, _identities()) == {
        "id:northbridge": {},
        "id:kestrel": {},
    }


def test_the_keys_are_those_of_issuer_sectors(tmp_path: Path) -> None:
    from deploy_workflow.market_file import MarketIssuer
    from react_frontend.coverage_market import issuer_index_ratings, issuer_sectors

    desk, _ = _desk(tmp_path, Clock())
    snapshot = _snapshot(desk, alias=False)
    identities = (
        MarketIssuer("id:kestrel", KESTREL),
        MarketIssuer("id:kestrel", "", cik="0000123456"),  # the same key twice
        MarketIssuer("id:nobody", "Nobody Synthetic Holdings"),
    )
    for each in (snapshot, None):
        assert set(issuer_index_ratings(each, identities)) == set(issuer_sectors(each, identities))
    assert set(issuer_index_ratings(snapshot, _identities())) == {"id:northbridge", "id:kestrel"}


def test_an_issuer_bound_by_stored_figis_gets_its_rating_after_its_name_changes(
    tmp_path: Path,
) -> None:
    from deploy_workflow.market_file import MarketIssuer
    from react_frontend.coverage_market import issuer_index_ratings

    clock = Clock()
    desk, book = _desk(tmp_path, clock)
    desk.set_mapping(MAPPING)
    kestrel = (MarketIssuer("id:kestrel", KESTREL),)
    desk.admin_status(kestrel)  # binds Kestrel and stores its FIGIs
    renamed = build_rv_book(
        book.with_name("renamed.xlsx"),
        edits={
            "telecoms": {  # lines 17 and 18 keep their FIGIs and lose the name
                (LINE_17, "Borrower Name"): "Renamed Holdings Inc",
                (LINE_18, "Borrower Name"): "Renamed Holdings Inc",
            }
        },
    )
    renamed.replace(book)
    clock.advance(timedelta(minutes=60))
    desk.refresh_due()
    rows = desk.snapshot().book.tab("telecoms").rows
    assert rows[LINE_17].values["Borrower Name"].value == "Renamed Holdings Inc"
    # Only the single FIGI-first match can find the rows now; no name path reaches them.
    assert issuer_index_ratings(desk.snapshot(), kestrel) == {
        "id:kestrel": {"indexRating": "Ba3 / BB-"}
    }


def test_the_reader_is_pure_and_writes_nothing(tmp_path: Path) -> None:
    from react_frontend.coverage_market import issuer_index_ratings

    desk, _ = _desk(tmp_path, Clock())
    desk.set_mapping(MAPPING)
    desk.admin_status(_identities())  # binds the issuers, so the store holds rows to compare

    def stored() -> tuple[Any, Any]:
        with sqlite3.connect(tmp_path / "root" / "_engine" / "market.sqlite") as conn:
            return (
                conn.execute("SELECT * FROM identifiers ORDER BY issuer, tab, line").fetchall(),
                conn.execute("SELECT * FROM name_inputs ORDER BY issuer").fetchall(),
            )

    before = stored()
    assert before[0], "the fixture must have stored identifiers to compare"
    snapshot = desk.snapshot()
    first = issuer_index_ratings(snapshot, _identities())
    second = issuer_index_ratings(snapshot, _identities())
    assert first == second
    assert first["id:kestrel"] == {"indexRating": "Ba3 / BB-"}
    assert stored() == before
