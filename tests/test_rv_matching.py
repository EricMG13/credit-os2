"""Own tests for rv_matching: ambiguity, shared names, not-supplied names, precedence."""

from __future__ import annotations

import subprocess
import sys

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


def test_matched_rows_keep_input_order_whatever_the_name_order():
    rows = [_row(2, "X", "Bco"), _row(3, "X", "Aco")]
    for names in (("Aco", "Bco"), ("Bco", "Aco")):
        match = match_issuers(rows, [RvIssuer("a", names)], [], {}).issuers["a"]
        assert [r.line for r in match.rows] == [2, 3]
        assert [i[0].value for i in match.identifiers] == ["B2", "B3"]


def test_matched_rows_keep_input_order_under_other_hash_seeds():
    code = (
        "from tests.test_rv_matching import _row\n"
        "from deploy_workflow.rv_matching import RvIssuer, match_issuers\n"
        "rows=[_row(2,'X','Bco'),_row(3,'X','Aco')]\n"
        "m=match_issuers(rows,[RvIssuer('a',('Aco','Bco'))],[],{}).issuers['a']\n"
        "print([r.line for r in m.rows])\n"
    )
    for seed in ("1", "2", "3"):
        done = subprocess.run(
            [sys.executable, "-c", code],
            env={"PYTHONHASHSEED": seed, "PYTHONPATH": ".:src"},
            capture_output=True,
            text=True,
            check=True,
        )
        assert done.stdout.strip() == "[2, 3]"


def _tranche(line: int, l3: str | None, sub_group: str | None) -> RvRow:
    row = _row(line, "Alpha", None, "telecoms")
    values = {**row.values, "Sub-Sector": RvValue(l3), "Sub-Group": RvValue(sub_group)}
    return RvRow(row.tab, row.line, values)


def test_tranches_differing_in_sub_sector_or_sub_group_leave_that_field_empty():
    mapping = {"telecoms": ("Communications", "Media")}
    rows = [_tranche(2, "Wireless", "Same"), _tranche(3, "Cable", "Other")]
    match = match_issuers(rows, [RvIssuer("a", ("Alpha",))], [], mapping).issuers["a"]
    assert (match.sector.l1, match.sector.l2) == ("Communications", "Media")
    assert (match.sector.l3, match.sector.sub_group, match.reason) == (None, None, None)
    same = [_tranche(2, "Wireless", "Same"), _tranche(3, "Wireless", "Same")]
    kept = match_issuers(same, [RvIssuer("a", ("Alpha",))], [], mapping).issuers["a"]
    assert (kept.sector.l3, kept.sector.sub_group) == ("Wireless", "Same")


def test_a_row_without_a_borrower_name_is_not_a_second_rv_issuer():
    rows = [_row(2, None, "A"), _row(3, "A Finco", "A")]
    match = match_issuers(rows, [RvIssuer("a", ("A",))], [], {}).issuers["a"]
    assert match.matched_by == "company" and [r.line for r in match.rows] == [2, 3]
    assert match.reason is None


# --- Rows claimed by two given issuers, at any step (T5a2 fix round 1, item 3) -------------


def _unmatched_two(result, *keys):
    for key in keys:
        assert (result.issuers[key].matched_by, result.issuers[key].reason) == (
            None,
            "matches two issuers",
        )
    assert result.unmatched == keys


def test_one_issuer_by_borrower_name_and_one_by_alias_claiming_the_same_rows_are_both_unmatched():
    rows = [_row(2, "Kestrel", None), _row(3, "Kestrel", None)]
    issuers = [RvIssuer("k1", ("Kestrel",)), RvIssuer("k2", ("Northbridge",))]
    result = match_issuers(rows, issuers, [Alias("Northbridge", "Kestrel")], {})
    _unmatched_two(result, "k1", "k2")
    assert result.unmatched_borrowers == ("Kestrel",)


def test_two_issuers_claiming_one_row_by_company_and_by_borrower_name_are_both_unmatched():
    rows = [_row(2, "Alpha Finco", "Alpha")]
    issuers = [RvIssuer("a", ("Alpha",)), RvIssuer("b", ("Alpha Finco",))]
    _unmatched_two(match_issuers(rows, issuers, [], {}), "a", "b")


def test_a_stored_figi_and_a_name_claiming_the_same_row_leave_both_issuers_unmatched():
    rows = [_row(2, "Alpha", None), _row(3, "Beta", None)]
    issuers = [RvIssuer("a", ("Nobody",)), RvIssuer("b", ("Alpha",))]
    result = match_issuers(rows, issuers, [], {}, stored={"a": frozenset({"F2"})})
    _unmatched_two(result, "a", "b")


def test_issuers_with_their_own_rows_are_unaffected_and_a_third_keeps_its_match():
    rows = [_row(2, "Alpha", None), _row(3, "Beta", None), _row(4, "Gamma", None)]
    issuers = [RvIssuer("a", ("Alpha",)), RvIssuer("b", ("Beta",)), RvIssuer("c", ("Alpha",))]
    result = match_issuers(rows, issuers, [], {})
    assert result.issuers["b"].matched_by == "borrower name"
    assert result.unmatched == ("a", "c")  # a and c share a name (an existing rule)
