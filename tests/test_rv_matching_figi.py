"""FIGI-first matching cases the answer key does not cover (S4 task T3b, ruling O-14).

Rows are built directly; expected values are written out, not computed by production code."""

from __future__ import annotations

import random

import pytest

from deploy_workflow.rv_book import RvRow, RvValue
from deploy_workflow.rv_matching import (
    TWO_RV_ISSUERS,
    Alias,
    IssuerMatch,
    RvIssuer,
    match_issuers,
)
from react_frontend.market import _identifier_rows, _stored_figis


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


# --- C-S4-H1: a stored FIGI identifies the issuer's Borrower Name, not only its rows ------------

_NOT_A_FIGI = [RvValue(None), RvValue(None, "#N/A N/A")]  # a blank cell, an error token


def _tranche(line: int, figi: RvValue, borrower: str) -> RvRow:
    return RvRow("t", line, {"FIGI": figi, "Borrower Name": RvValue(borrower)})


def _kestrel_rows(blank: RvValue) -> list[RvRow]:
    return [
        _tranche(2, RvValue("F1"), "Kestrel"),  # the stored FIGI's row
        _tranche(3, blank, "Kestrel"),  # a blank or #N/A FIGI
        _tranche(4, RvValue("F9"), "Kestrel"),  # a new tranche, a new FIGI
        _tranche(5, RvValue("F5"), "Other"),  # another borrower
    ]


@pytest.mark.parametrize("blank", _NOT_A_FIGI)
def test_a_stored_figi_matches_every_row_of_its_borrower_name(blank: RvValue):  # C-S4-H1
    stored = {"k": frozenset({"F1"})}
    issuers = [RvIssuer("k", ("Nobody",))]
    result = match_issuers(_kestrel_rows(blank), issuers, [], {}, stored=stored)
    match = result.issuers["k"]
    assert (match.matched_by, _lines(match), match.reason) == ("figi", [2, 3, 4], None)
    assert result.unmatched_borrowers == ("Other",)


def test_the_matched_rows_identifiers_are_as_read_blank_ones_included():  # C-S4-H1
    stored = {"k": frozenset({"F1"})}
    rows = _kestrel_rows(RvValue(None, "#N/A N/A"))
    match = match_issuers(rows, [RvIssuer("k", ("Nobody",))], [], {}, stored=stored).issuers["k"]
    figis = [figi for _bloomberg, figi in match.identifiers]
    assert figis == [RvValue("F1"), RvValue(None, "#N/A N/A"), RvValue("F9")]


def test_stored_figi_rows_carrying_two_borrower_names_match_two_issuers():  # C-S4-H1
    stored = {"k": frozenset({"F1", "F5"})}
    rows = _kestrel_rows(RvValue(None))  # a blank row of Kestrel does not change the answer
    result = match_issuers(rows, [RvIssuer("k", ("Kestrel",))], [], {}, stored=stored)
    match = result.issuers["k"]
    assert (match.matched_by, match.rows, match.reason) == (None, (), "matches two issuers")
    assert result.unmatched == ("k",)


def test_a_row_whose_figi_is_stored_for_another_issuer_is_not_taken():  # C-S4-H1
    rows = [_tranche(2, RvValue("F1"), "Kestrel"), _tranche(3, RvValue("F9"), "Kestrel")]
    issuers = [RvIssuer("a", ("Nobody",)), RvIssuer("b", ("Nobody Else",))]
    stored = {"a": frozenset({"F1"}), "b": frozenset({"F9"})}
    result = match_issuers(rows, issuers, [], {}, stored=stored)
    assert [(k, result.issuers[k].matched_by, _lines(result.issuers[k])) for k in "ab"] == [
        ("a", "figi", [2]),
        ("b", "figi", [3]),
    ]


def test_a_blank_row_both_issuers_reach_leaves_both_matching_two_issuers():  # C-S4-H1
    # The blank row belongs to the Borrower Name both issuers are bound to: the closure and claim
    # rules (C-S4-P7e) leave the whole of both issuers unmatched, not just the shared row.
    rows = [
        _tranche(2, RvValue("F1"), "Kestrel"),
        _tranche(3, RvValue(None), "Kestrel"),
        _tranche(4, RvValue("F9"), "Kestrel"),
    ]
    issuers = [RvIssuer("a", ("Nobody",)), RvIssuer("b", ("Nobody Else",))]
    stored = {"a": frozenset({"F1"}), "b": frozenset({"F9"})}
    result = match_issuers(rows, issuers, [], {}, stored=stored)
    for key in "ab":
        match = result.issuers[key]
        assert (match.matched_by, match.rows, match.reason) == (None, (), "matches two issuers")


def test_with_no_stored_figi_row_in_the_read_the_name_steps_decide():  # C-S4-H1
    rows = _kestrel_rows(RvValue(None))
    gone = {"by": frozenset({"GONE"})}  # a stored FIGI that no row of this read carries
    named = match_issuers(rows, [RvIssuer("by", ("Kestrel",))], [], {}, stored=gone).issuers["by"]
    assert (named.matched_by, _lines(named), named.reason) == ("borrower name", [2, 3, 4], None)
    gone = {"no": frozenset({"GONE"})}
    lost = match_issuers(rows, [RvIssuer("no", ("Nobody",))], [], {}, stored=gone).issuers["no"]
    assert (lost.matched_by, lost.rows, lost.reason) == (None, (), "no RV book row")


# --- C-S4-H1a: one rule for every step, so a second read gives the first read's answer ----------


def _gamma_rows(second_figi: str) -> list[RvRow]:
    def row(line: int, borrower: str, figi: str, company: str | None = None) -> RvRow:
        values = {"Borrower Name": RvValue(borrower), "FIGI": RvValue(figi)}
        if company is not None:
            values["Company"] = RvValue(company)
        return RvRow("t", line, values)

    return [row(2, "Gamma", "F1", "Beta"), row(3, "Gamma", second_figi), row(4, "Alpha", "F2")]


def _two_reads(rows: list[RvRow]) -> tuple[IssuerMatch, IssuerMatch]:
    """Beta's match on the first read, then on the read after its FIGI F1 was stored."""
    issuers = [RvIssuer("beta", ("Beta",))]
    first = match_issuers(rows, issuers, [], {}).issuers["beta"]
    stored = {"beta": frozenset({"F1"})}
    return first, match_issuers(rows, issuers, [], {}, stored=stored).issuers["beta"]


def test_a_company_match_taking_part_of_a_borrower_name_reads_the_same_twice():
    # The company step widens to Gamma's rows 2 and 3; row 3's F2 reaches Alpha's row 4.
    for match in _two_reads(_gamma_rows("F2")):
        assert (match.matched_by, match.rows, match.reason) == (None, (), "matches two issuers")


def test_a_company_match_takes_the_whole_borrower_name_on_the_first_read():
    first, second = _two_reads(_gamma_rows("F9"))
    assert (first.matched_by, _lines(first), first.reason) == ("company", [2, 3], None)
    assert (second.matched_by, _lines(second), second.reason) == ("figi", [2, 3], None)
    assert (first.rows, first.identifiers, first.sector) == (
        second.rows,
        second.identifiers,
        second.sector,
    )


_NAMES = ("Alpha", "Beta", "Gamma")
_Held = frozenset[tuple[str, str, int, str | None, str | None]]


def _random_book(rng: random.Random) -> list[RvRow]:
    rows = []
    for line in range(2, 2 + rng.randint(2, 6)):
        values = {
            "Borrower Name": RvValue(rng.choice((*_NAMES, None))),
            "Company": RvValue(rng.choice((*_NAMES, None))),
            "Bloomberg": RvValue(f"B{line}"),
            "FIGI": RvValue(rng.choice(("F1", "F2", "F3", "F4", None))),
        }
        rows.append(RvRow("t", line, values))
    return rows


def _write_cycle(
    rows: list[RvRow], issuers: list[RvIssuer], aliases: list[Alias], state: _Held
) -> tuple[tuple[tuple[str, str | None], ...], _Held]:
    """One desk read at the pure level (`RvDesk._matched`): match with the stored identifiers,
    then keep the matched rows' identifiers and those of an issuer left unmatched as sharing."""
    held = [
        {"issuer": r[0], "tab": r[1], "line": r[2], "bloomberg": r[3], "figi": r[4]} for r in state
    ]
    found = match_issuers(rows, issuers, aliases, {}, _stored_figis(held))
    sharing = {
        key
        for key, match in found.issuers.items()
        if match.matched_by is None and match.reason == TWO_RV_ISSUERS
    }
    kept = frozenset(_identifier_rows(found) | {r for r in state if r[0] in sharing})
    return tuple((key, found.issuers[key].reason) for key in found.unmatched), kept


def _holds_a_figi_twice(state: _Held) -> bool:
    holders: dict[str, set[str]] = {}
    for issuer, _tab, _line, _bloomberg, figi in state:
        if figi is not None:
            holders.setdefault(figi, set()).add(issuer)
    return any(len(issuers) > 1 for issuers in holders.values())


@pytest.mark.parametrize("seed", [7, 11])
def test_a_second_read_of_the_same_book_leaves_the_unmatched_list_as_it_was(seed: int):
    rng = random.Random(seed)
    flips: list[int] = []
    double_held: list[int] = []
    for case in range(1000):
        issuers = [RvIssuer(f"k{n}", (n,)) for n in rng.sample(_NAMES, rng.randint(1, 3))]
        aliases = [Alias(rng.choice(_NAMES), rng.choice(_NAMES))] if rng.random() < 0.3 else []
        state: _Held = frozenset()
        for _ in range(3):  # a short history of books
            state = _write_cycle(_random_book(rng), issuers, aliases, state)[1]
        book = _random_book(rng)
        first, after_first = _write_cycle(book, issuers, aliases, state)
        second, after_second = _write_cycle(book, issuers, aliases, after_first)
        if first != second:
            flips.append(case)
        if (
            _holds_a_figi_twice(state)
            or _holds_a_figi_twice(after_first)
            or _holds_a_figi_twice(after_second)
        ):
            double_held.append(case)
    assert flips == []
    assert double_held == []
