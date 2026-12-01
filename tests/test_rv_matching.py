"""Own tests for rv_matching: ambiguity, shared names, not-supplied names, precedence."""

from __future__ import annotations

from deploy_workflow.rv_book import RvRow, RvValue
from deploy_workflow.rv_matching import Alias, RvIssuer, match_issuers


def _row(line: int, borrower: str | None, company: str | None, tab: str = "t") -> RvRow:
    return RvRow(
        tab,
        line,
        {
            "Borrower Name": RvValue(borrower),
            "Company": RvValue(company),
            "Bloomberg": RvValue(f"B{line}"),
            "FIGI": RvValue(f"F{line}"),
        },
    )


def test_two_borrowers_under_one_company_match_two_issuers():
    rows = [_row(2, "Alpha Finco", "Alpha"), _row(3, "Alpha Holdco", "Alpha")]
    result = match_issuers(rows, [RvIssuer("a", ("Alpha",))], [], {})
    match = result.issuers["a"]
    assert (match.matched_by, match.reason, match.rows) == (None, "matches two issuers", ())
    assert result.unmatched == ("a",)
    assert result.unmatched_borrowers == ("Alpha Finco", "Alpha Holdco")


def test_two_aliases_for_one_name_pointing_at_two_borrowers_match_two_issuers():
    rows = [_row(2, "One", None), _row(3, "Two", None)]
    aliases = [Alias("Name", "One"), Alias("name", "Two")]
    match = match_issuers(rows, [RvIssuer("a", ("Name",))], aliases, {}).issuers["a"]
    assert (match.matched_by, match.reason) == (None, "matches two issuers")


def test_two_distinct_keys_with_one_name_share_it():
    rows = [_row(2, "Same", None)]
    issuers = [RvIssuer("a", ("Same",)), RvIssuer("b", (" same ",))]
    result = match_issuers(rows, issuers, [], {})
    assert [result.issuers[k].reason for k in "ab"] == ["two issuers share this name"] * 2
    assert result.unmatched == ("a", "b")
    assert result.unmatched_borrowers == ("Same",)


def test_one_key_with_several_names_is_one_issuer():
    rows = [_row(2, "Alpha", None)]
    issuers = [RvIssuer("a", ("Alpha", "alpha", "Alpha Signal"))]
    result = match_issuers(rows, issuers, [], {})
    assert result.issuers["a"].matched_by == "borrower name"
    assert result.issuers["a"].reason is None
    assert result.unmatched == () and result.unmatched_borrowers == ()


def test_a_not_supplied_borrower_name_and_company_never_match():
    rows = [_row(2, None, None), _row(3, "", "  ")]
    aliases = [Alias("x", "")]
    result = match_issuers(rows, [RvIssuer("a", ("",)), RvIssuer("b", ("x",))], aliases, {})
    assert result.unmatched == ("a", "b")
    assert {m.reason for m in result.issuers.values()} == {"no RV book row"}
    assert result.unmatched_borrowers == ()


def test_company_only_row_matches_at_the_company_step():
    rows = [_row(2, None, "Alpha")]
    match = match_issuers(rows, [RvIssuer("a", ("Alpha",))], [], {}).issuers["a"]
    assert match.matched_by == "company" and len(match.rows) == 1
    assert match.identifiers == ((RvValue("B2"), RvValue("F2")),)


def test_rows_with_differing_sectors_are_unclassified():
    rows = [_row(2, "Alpha", None, "telecoms"), _row(3, "Alpha", None, "software")]
    mapping = {"telecoms": ("Communications", "Media"), "software": ("Technology", "Software")}
    match = match_issuers(rows, [RvIssuer("a", ("Alpha",))], [], mapping).issuers["a"]
    assert match.matched_by == "borrower name" and len(match.rows) == 2
    assert (match.sector.l1, match.reason) == ("Unclassified", "sectors differ")


def test_unmatched_borrowers_keep_first_written_form_in_order():
    rows = [
        _row(2, "Zed Co", None),
        _row(3, "Alpha", None),
        _row(4, "ZED CO", None),
        _row(5, "Beta", None),
        _row(6, None, "Orphan"),
    ]
    result = match_issuers(rows, [RvIssuer("a", ("alpha",))], [], {})
    assert result.unmatched_borrowers == ("Zed Co", "Beta")


def test_borrower_name_beats_company_beats_alias():
    rows = [_row(2, "Alpha", "Other"), _row(3, "Beta", "Alpha"), _row(4, "Gamma", None)]
    aliases = [Alias("Alpha", "Gamma")]
    issuer = [RvIssuer("a", ("Alpha",))]
    first = match_issuers(rows, issuer, aliases, {}).issuers["a"]
    assert (first.matched_by, [r.line for r in first.rows]) == ("borrower name", [2])
    second = match_issuers(rows[1:], issuer, aliases, {}).issuers["a"]
    assert (second.matched_by, [r.line for r in second.rows]) == ("company", [3])
    third = match_issuers(rows[2:], issuer, aliases, {}).issuers["a"]
    assert (third.matched_by, [r.line for r in third.rows]) == ("alias", [4])
