"""Answer key for FIGI-first matching (S4 task T3b, ruling O-14).

`match_issuers(..., stored=...)` tries the FIGIs stored for an issuer before any name. # C-S4-H1:
a stored FIGI identifies the issuer's Borrower Name, not only its rows: the rows holding a stored
FIGI give one Borrower Name and every row of that Borrower Name (blank, `#N/A` or new FIGI
included) is the match, `matched_by` "figi". The workbook is
built at test time from the fixture CSVs; expected values are copied from them. Production
modules are imported inside the tests. The implementer does not edit this file."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import pytest
from rv_book_workbook import build_rv_book, csv_table

AT = datetime(2026, 6, 27, 9, 0)
MAPPING = {"telecoms": ("Communications", "Telecommunications")}
BORROWER = "Kestrel Ridge Finco Inc"
OTHER_BORROWER = "Kestrel Point Holdco LLC"  # a different telecoms borrower, one row
FIGIS = ("SYN01884PBNZ", "SYN01XC2X70H")  # Kestrel Ridge's two tranches
BLOOMBERG = ("SYN8256223", "SYN6321352")
OTHER_FIGI = "SYN01VSK7VW7"  # Kestrel Point Holdco LLC's row
UNKNOWN_FIGI = "SYN0NOTINBOOK"
UNRELATED = "Northbridge Synthetic Group"


@pytest.fixture(scope="module")
def rows(tmp_path_factory: pytest.TempPathFactory) -> Any:
    from deploy_workflow.rv_book import read_rv_book

    path = build_rv_book(tmp_path_factory.mktemp("figi_matching") / "book.xlsx")
    return read_rv_book(path, read_at=AT).rows()


def _line_of(figi: str) -> int:
    table = csv_table("telecoms")
    column = table[0].index("FIGI")
    lines = [i + 2 for i, line in enumerate(table[1:]) if line[column] == figi]
    assert len(lines) == 1
    return lines[0]


def _lines(match: Any) -> list[tuple[str, int]]:
    return [(row.tab, row.line) for row in match.rows]


def _both_tranches() -> list[tuple[str, int]]:
    return [("telecoms", _line_of(figi)) for figi in FIGIS]


def _run(rows: Any, issuers: list[Any], stored: Any) -> Any:
    from deploy_workflow.rv_matching import match_issuers

    return match_issuers(rows, issuers, [], MAPPING, stored=stored)


def _one(rows: Any, name: str, figis: frozenset[str] | None) -> Any:
    from deploy_workflow.rv_matching import RvIssuer

    stored = None if figis is None else {"nb": figis}
    return _run(rows, [RvIssuer("nb", names=(name,))], stored).issuers["nb"]


def test_a_stored_figi_matches_an_issuer_no_name_matches(rows: Any):
    from deploy_workflow.rv_book import RvValue

    match = _one(rows, UNRELATED, frozenset({FIGIS[0]}))
    assert match.matched_by == "figi"
    assert _lines(match) == _both_tranches()  # C-S4-H1: the whole Borrower Name, not one row
    table = csv_table("telecoms")
    line = table[_line_of(FIGIS[0]) - 1]
    assert (line[table[0].index("Bloomberg ID")], line[table[0].index("FIGI")]) == (
        BLOOMBERG[0],
        FIGIS[0],
    )
    assert match.identifiers == tuple(  # C-S4-H1: both tranches' identifiers
        (RvValue(b), RvValue(f)) for b, f in zip(BLOOMBERG, FIGIS, strict=True)
    )
    assert (match.reason, match.issuer) == (None, "nb")


def test_a_matched_issuer_is_not_listed_unmatched(rows: Any):
    from deploy_workflow.rv_matching import RvIssuer

    result = _run(rows, [RvIssuer("nb", names=(UNRELATED,))], {"nb": frozenset({FIGIS[0]})})
    assert result.unmatched == ()


def test_a_stored_figi_wins_over_a_borrower_name_match(rows: Any):
    match = _one(rows, BORROWER, frozenset({OTHER_FIGI}))
    assert match.matched_by == "figi"
    assert _lines(match) == [("telecoms", _line_of(OTHER_FIGI))]
    assert match.rows[0].values["Borrower Name"].value == OTHER_BORROWER


def test_a_stored_figi_not_in_the_book_falls_through_to_the_names(rows: Any):
    match = _one(rows, BORROWER, frozenset({UNKNOWN_FIGI}))
    assert match.matched_by == "borrower name"
    assert _lines(match) == _both_tranches()
    assert match.reason is None


def test_unknown_stored_figi_and_no_name_leaves_the_issuer_unmatched(rows: Any):
    match = _one(rows, UNRELATED, frozenset({UNKNOWN_FIGI}))
    assert match.matched_by is None and match.rows == ()
    assert match.reason == "no RV book row"


def test_an_unknown_figi_beside_a_known_one_still_matches_by_figi(rows: Any):
    match = _one(rows, UNRELATED, frozenset({UNKNOWN_FIGI, FIGIS[1]}))
    assert match.matched_by == "figi"
    assert _lines(match) == _both_tranches()  # C-S4-H1: FIGIS[1]'s Borrower Name has both rows


def test_one_stored_figi_under_two_app_issuers_leaves_both_unmatched(rows: Any):
    from deploy_workflow.rv_matching import RvIssuer

    issuers = [RvIssuer("a", names=("Alpha Synthetic",)), RvIssuer("b", names=("Beta Synthetic",))]
    stored = {"a": frozenset({FIGIS[0]}), "b": frozenset({FIGIS[0]})}
    result = _run(rows, issuers, stored)
    for key in ("a", "b"):
        match = result.issuers[key]
        assert match.matched_by is None and match.rows == ()
        assert match.reason == "matches two issuers"
    assert result.unmatched == ("a", "b")


def test_stored_figis_on_two_rv_borrowers_leave_the_issuer_unmatched(rows: Any):
    match = _one(rows, UNRELATED, frozenset({FIGIS[0], OTHER_FIGI}))
    assert match.matched_by is None and match.rows == ()
    assert match.reason == "matches two issuers"


def test_both_figis_of_one_borrower_match_both_tranches(rows: Any):
    match = _one(rows, UNRELATED, frozenset(FIGIS))
    assert match.matched_by == "figi"
    assert _lines(match) == _both_tranches()
    assert match.reason is None


def test_the_sector_of_a_figi_match_follows_the_matched_row(rows: Any):
    match = _one(rows, UNRELATED, frozenset({FIGIS[0]}))  # C-S4-H1: both rows, one sector
    assert (match.sector.l1, match.sector.l2) == ("Communications", "Telecommunications")


@pytest.mark.parametrize("stored", [None, {}])
def test_no_stored_figis_gives_the_phase_a_results(rows: Any, stored: Any):
    from deploy_workflow.rv_matching import Alias, RvIssuer

    aliases = [Alias("Kestrel Ridge Finco, Inc.", BORROWER)]
    cases = [
        ("kr", BORROWER, "borrower name", _both_tranches(), None),
        ("co", "Kestrel Ridge", "company", _both_tranches(), None),
        ("al", "Kestrel Ridge Finco, Inc.", "alias", _both_tranches(), None),
        ("no", UNRELATED, None, [], "no RV book row"),
    ]
    from deploy_workflow.rv_matching import match_issuers

    for key, name, by, lines, reason in cases:
        result = match_issuers(
            rows, [RvIssuer(key, names=(name,))], aliases, MAPPING, stored=stored
        )
        match = result.issuers[key]
        assert (match.matched_by, _lines(match), match.reason) == (by, lines, reason)
