"""Answer key for matching an RV book row to an app issuer (S4 brief "Answer key" item 10).

The workbook is built at test time from the fixture CSVs; the issuer is the telecoms "Kestrel
Ridge". Each case is its own `match_issuers` call. Production modules are imported inside the
tests. The implementer does not edit this file."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import pytest
from rv_book_workbook import build_rv_book, csv_table

AT = datetime(2026, 6, 27, 9, 0)
MAPPING = {"telecoms": ("Communications", "Telecommunications")}
BORROWER = "Kestrel Ridge Finco Inc"
BLOOMBERG = ("SYN8256223", "SYN6321352")  # the brief's two Bloomberg IDs
FIGIS = ("SYN01884PBNZ", "SYN01XC2X70H")


@pytest.fixture(scope="module")
def rows(tmp_path_factory: pytest.TempPathFactory) -> Any:
    from deploy_workflow.rv_book import read_rv_book

    path = build_rv_book(tmp_path_factory.mktemp("matching") / "book.xlsx")
    return read_rv_book(path, read_at=AT).rows()


def _match(rows: Any, name: str, aliases: tuple[Any, ...] = ()) -> Any:
    from deploy_workflow.rv_matching import RvIssuer, match_issuers

    result = match_issuers(rows, [RvIssuer("kr", names=(name,))], list(aliases), MAPPING)
    return result, result.issuers["kr"]


def _kestrel_lines() -> list[int]:
    table = csv_table("telecoms")
    column = table[0].index("Borrower Name")
    lines = [i + 2 for i, line in enumerate(table[1:]) if line[column] == BORROWER]
    assert len(lines) == 2
    return lines


def _assert_both_tranches(match: Any) -> None:
    from deploy_workflow.rv_book import RvValue

    assert [(row.tab, row.line) for row in match.rows] == [
        ("telecoms", line) for line in _kestrel_lines()
    ]
    assert match.identifiers == tuple(
        (RvValue(bloomberg), RvValue(figi))
        for bloomberg, figi in zip(BLOOMBERG, FIGIS, strict=True)
    )
    table = csv_table("telecoms")
    for line, bloomberg, figi in zip(_kestrel_lines(), BLOOMBERG, FIGIS, strict=True):
        assert table[line - 1][table[0].index("Bloomberg ID")] == bloomberg
        assert table[line - 1][table[0].index("FIGI")] == figi
    assert (match.sector.l1, match.sector.l2) == ("Communications", "Telecommunications")
    assert (match.reason, match.issuer) == (None, "kr")


@pytest.mark.parametrize("name", [BORROWER, "kestrel ridge finco inc"])
def test_the_borrower_name_matches_in_any_case(rows: Any, name: str):
    result, match = _match(rows, name)
    assert match.matched_by == "borrower name"
    _assert_both_tranches(match)
    assert result.unmatched == ()


def test_the_company_name_matches_when_no_borrower_name_does(rows: Any):
    result, match = _match(rows, "Kestrel Ridge")
    assert match.matched_by == "company"
    _assert_both_tranches(match)
    assert result.unmatched == ()


def test_a_name_that_differs_by_punctuation_matches_nothing(rows: Any):
    result, match = _match(rows, "Kestrel Ridge Finco, Inc.")
    assert match.matched_by is None
    assert match.rows == () and match.identifiers == ()
    assert result.unmatched == ("kr",)


def test_an_alias_binds_that_name_to_the_borrower_name(rows: Any):
    from deploy_workflow.rv_matching import Alias

    alias = Alias("Kestrel Ridge Finco, Inc.", BORROWER)
    result, match = _match(rows, "Kestrel Ridge Finco, Inc.", (alias,))
    assert match.matched_by == "alias"
    _assert_both_tranches(match)
    assert result.unmatched == ()


def test_an_issuer_with_no_row_is_unmatched_and_unclassified(rows: Any):
    from deploy_workflow.bics_sectors import UNCLASSIFIED

    result, match = _match(rows, "Northbridge Synthetic Group")
    assert match.matched_by is None and match.rows == ()
    assert match.sector.l1 == UNCLASSIFIED == "Unclassified"
    assert match.reason == "no RV book row"
    assert "kr" in result.unmatched
