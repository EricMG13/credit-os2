"""FIGI-first matching cases the answer key does not cover (S4 task T3b, ruling O-14).

Rows are built directly; expected values are written out, not computed by production code."""

from __future__ import annotations

from deploy_workflow.rv_book import RvRow, RvValue
from deploy_workflow.rv_matching import IssuerMatch, RvIssuer, match_issuers


def _row(line: int, figi: str, borrower: str | None) -> RvRow:
    values = {"FIGI": RvValue(figi)}
    if borrower is not None:
        values["Borrower Name"] = RvValue(borrower)
    return RvRow("unmapped tab", line, values)


ROWS = [
    _row(2, "FIGI-A", "Alpha Co"),
    _row(3, "FIGI-B", "Beta Co"),
    _row(4, "FIGI-C", None),
    _row(5, "FIGI-D", "Delta Co"),
]
NOBODY = [RvIssuer("x", ("Nobody",))]


def _lines(match: IssuerMatch) -> list[int]:
    return [row.line for row in match.rows]


def test_a_figi_match_on_a_tab_with_no_mapping_is_unclassified_not_unmatched():
    result = match_issuers(ROWS, NOBODY, [], {}, stored={"x": frozenset({"FIGI-A"})})
    match = result.issuers["x"]
    assert (match.matched_by, _lines(match), match.reason) == ("figi", [2], None)
    assert match.sector.source == "none"


def test_a_figi_stored_under_two_issuers_blocks_both_even_when_one_also_matches_by_name():
    issuers = [RvIssuer("a", ("Alpha Co",)), RvIssuer("b", ("Nobody",))]
    stored = {"a": frozenset({"FIGI-A"}), "b": frozenset({"FIGI-A"})}
    result = match_issuers(ROWS, issuers, [], {}, stored=stored)
    for key in ("a", "b"):
        match = result.issuers[key]
        assert (match.matched_by, match.reason) == (None, "matches two issuers")
    assert result.unmatched == ("a", "b")


def test_unmatched_borrowers_leaves_out_borrowers_matched_by_figi():
    result = match_issuers(ROWS, NOBODY, [], {}, stored={"x": frozenset({"FIGI-B"})})
    assert result.unmatched_borrowers == ("Alpha Co", "Delta Co")


def test_a_stored_figi_whose_row_has_no_borrower_name_still_matches():
    result = match_issuers(ROWS, NOBODY, [], {}, stored={"x": frozenset({"FIGI-C"})})
    match = result.issuers["x"]
    assert (match.matched_by, _lines(match), match.reason) == ("figi", [4], None)
    assert result.unmatched_borrowers == ("Alpha Co", "Beta Co", "Delta Co")


def test_a_stored_key_that_is_not_a_given_issuer_neither_blocks_nor_matches():
    rows = [_row(2, "F1", "Alpha")]
    stored = {"a": frozenset({"F1"}), "gone": frozenset({"F1"})}
    result = match_issuers(rows, [RvIssuer("a", ("Nobody",))], [], {}, stored=stored)
    match = result.issuers["a"]
    assert (match.matched_by, _lines(match), match.reason) == ("figi", [2], None)
    assert result.unmatched_borrowers == ()


def test_figi_comparison_is_exact_text():
    result = match_issuers(ROWS, NOBODY, [], {}, stored={"x": frozenset({"figi-a"})})
    assert result.issuers["x"].matched_by is None


def _named(line: int, figi: str, borrower: str) -> RvRow:
    return RvRow("t", line, {"FIGI": RvValue(figi), "Borrower Name": RvValue(borrower)})


def test_a_stored_figi_of_an_issuer_left_unmatched_is_still_its_claim():
    rows = [_named(2, "F9", "Point"), _named(3, "F1", "Point"), _named(4, "F2", "Ridge")]
    issuers = [RvIssuer("ridge", ("Ridge",)), RvIssuer("point", ("Point",))]
    result = match_issuers(rows, issuers, [], {}, stored={"ridge": frozenset({"F1", "F2"})})
    for key in ("ridge", "point"):
        match = result.issuers[key]
        assert (match.matched_by, match.reason) == (None, "matches two issuers")


def test_a_name_match_whose_figi_is_written_on_another_borrowers_row_matches_two_issuers():
    rows = [_named(2, "F1", "Point"), _named(3, "F1", "Ridge")]
    result = match_issuers(rows, [RvIssuer("point", ("Point",))], [], {})
    match = result.issuers["point"]
    assert (match.matched_by, match.reason) == (None, "matches two issuers")
    assert result.unmatched_borrowers == ("Point", "Ridge")
