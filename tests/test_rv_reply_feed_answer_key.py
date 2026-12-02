"""Answer key K6b for the Coverage reply's existing instrument keys fed from RV rows, and the
Ranking word table (S4 Phase B plan `phase-b-plan.md` section 3.5 "Existing instrument keys, fed
from the RV row at T5b (decision B-L2)", section 5.2 items 4 and 5, section 8 P-6, section 9 B-L2
and B-O2). T5b builds against it; the implementer does not edit it.

It reuses K6's fixture (`tests/test_rv_reply_answer_key.py`: the built book, the desk with its
clock fixed at 2026-12-01 12:00 UTC, the snapshot with the telecoms mapping, `market_reply`) and
the telecoms rows of lines 17 and 18 (Kestrel Ridge Finco Inc). Every expected value is a literal
from the plan or from the fixture CSVs read as specification; none is read from production output.

Readings of the plan that this key fixes (each is listed for the lead coordinator in the report):
- `size` carries the header's unit as written: the fixture's header is "Size ($Mn)", so `$Mn`
  (P-6). A size that is not supplied is `{"missing": true}` and carries no text.
- `maturity` is `{"text": <ISO date>}` and, when blank, `{"text": null, "reason": "maturity not
  stated"}` (the reply's existing form); `tenor` is null then.
- An unknown Ranking word keeps its own group and `seniority`, as written (B-O2, C-B-O2a).
- A rating cell that is an error token is not supplied, so it has no " / " and gives `[]`.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from rv_book_workbook import csv_table
from test_rv_reply_answer_key import (
    Clock,
    _desk,
    _identities,
    _kestrel_instruments,
    _reply,
    _snapshot,
)

ISSUER_SHEETS = ("entertainment", "it-services", "software", "telecoms")
KESTREL_KEY = "id:kestrel"
# Data-row indexes of telecoms lines 17 and 18 (row index = line - 2; line 1 is the header).
LINE_17, LINE_18 = 15, 16
NOT_ON_SCALE = "not on the scale"
NO_MATURITY = "maturity not stated"
# The Ranking words the four issuer sheets write, from the fixture CSVs (see the test below).
# Each word whose seniority group R15-26 names (1L, 2L, secured, unsecured) is asserted.
CLEAR_WORDS = {
    "1L Gtd Sr. Secd": "1L",  # first lien, guaranteed, senior secured
    "1L Sr. Secd": "1L",
    "2L Gtd Sr. Secd": "2L",
    "1L SuperP Sr. Secd": "1L",  # ruled: the leading lien token decides the group
}


def _kestrel(tmp_path: Path, **edits: dict[tuple[int, str], Any]) -> dict[int, dict[str, Any]]:
    """Kestrel's two instruments (telecoms lines 17 and 18) after the given workbook edits."""
    desk, _ = _desk(tmp_path, Clock(), edits=edits or None)
    return _kestrel_instruments(_reply(_snapshot(desk, alias=False)))


def _instruments_of(
    tmp_path: Path, keys_to_names: dict[str, str], **build: Any
) -> list[dict[str, Any]]:
    from deploy_workflow.market_file import MarketIssuer

    desk, _ = _desk(tmp_path, Clock(), **build)
    identities = tuple(MarketIssuer(key, name) for key, name in keys_to_names.items())
    reply = _reply(_snapshot(desk, mapped=False, alias=False), identities)
    return list(reply["instruments"])


# --- 5.2 item 4: the existing keys, fed from the RV row ------------------------------------------


def test_kestrels_line_17_existing_keys_come_from_its_rv_row(tmp_path: Path) -> None:
    item = _kestrel(tmp_path)[17]
    assert item["issuer"] == KESTREL_KEY
    assert item["line"] == 17
    assert item["instrument"] == "B"
    assert item["seniority"] == "1L Gtd Sr. Secd"
    assert item["seniorityGroup"] == "1L"
    assert item["currency"] is None  # the book has none: null always (B-L2, C-S4-T5b-3)
    assert item["maturity"] == {"text": "2027-11-07"}
    assert item["tenor"] == "under 3 years"
    assert item["dm"] == {"text": "252", "unit": "bps"}
    assert item["yield"] == {"text": "6.5", "unit": "%"}
    assert item["size"] == {"text": "3925", "unit": "$Mn"}  # "Size ($Mn)": the header's unit (P-6)
    assert item["price"] == {"missing": True}  # no mid is computed (B-O4)
    assert item["spread"] == {"missing": True, "unit": "bps"}  # Margin is not the spread (B-O4)
    assert item["ratings"] == [
        {"agency": "Moody's", "rating": "Ba3", "date": None},
        {"agency": "S&P", "rating": "BB-", "date": None},
    ]
    assert item["composite"] == "BB-"  # Ba3 and BB- are the same notch
    assert item["compositeBucket"] == "BB"
    assert item.get("unmapped", []) == []


def test_kestrels_line_18_existing_keys_come_from_its_rv_row(tmp_path: Path) -> None:
    item = _kestrel(tmp_path)[18]
    assert item["issuer"] == KESTREL_KEY
    assert item["line"] == 18
    assert item["instrument"] == "FLSO"
    assert item["seniority"] == "1L Gtd Sr. Secd"
    assert item["seniorityGroup"] == "1L"
    assert item["currency"] is None
    assert item["maturity"] == {"text": "2033-01-28"}
    assert item["tenor"] == "over 5 years"
    assert item["dm"] == {"text": "270", "unit": "bps"}
    assert item["yield"] == {"text": "6.5", "unit": "%"}
    assert item["size"] == {"text": "4730", "unit": "$Mn"}
    assert item["price"] == {"missing": True}
    assert item["spread"] == {"missing": True, "unit": "bps"}
    assert [rating["agency"] for rating in item["ratings"]] == ["Moody's", "S&P"]  # no Fitch
    assert (item["composite"], item["compositeBucket"]) == ("BB-", "BB")


def test_the_issuers_rating_is_the_senior_instruments_composite_from_the_market(
    tmp_path: Path,
) -> None:
    desk, _ = _desk(tmp_path, Clock())
    rating = _reply(_snapshot(desk, alias=False))["issuers"][KESTREL_KEY]
    assert (rating["composite"], rating["bucket"], rating["source"]) == ("BB-", "BB", "market")
    # Both rows are 1L; the larger size (4730 against 3925) is the senior one: line 18, FLSO.
    assert rating["instrument"] == "FLSO"
    assert [agency["agency"] for agency in rating["agencies"]] == ["Moody's", "S&P"]


def test_instruments_come_in_book_order_and_unmatched_borrowers_are_not_sent(
    tmp_path: Path,
) -> None:
    # The identities are given in the reverse of book order; the sheets run entertainment,
    # it-services, software, telecoms (file-name order), each in line order.
    found = _instruments_of(
        tmp_path,
        {
            KESTREL_KEY: "Kestrel Ridge Finco Inc",  # telecoms 17, 18
            "id:aurdora": "Aurdora Holdings Inc",  # software 2
            "id:amber": "Amber Bay Lux Sarl",  # entertainment 2, 3, 4
        },
    )
    assert [(item["tab"], item["line"]) for item in found] == [
        ("entertainment", 2),
        ("entertainment", 3),
        ("entertainment", 4),
        ("software", 2),
        ("telecoms", 17),
        ("telecoms", 18),
    ]
    assert {item["issuer"] for item in found} == {KESTREL_KEY, "id:aurdora", "id:amber"}


def test_rows_of_borrowers_matching_no_app_issuer_are_not_sent(tmp_path: Path) -> None:
    desk, _ = _desk(tmp_path, Clock())
    reply = _reply(_snapshot(desk, alias=False), _identities())  # Northbridge has no row, no alias
    assert sorted((item["issuer"], item["line"]) for item in reply["instruments"]) == [
        (KESTREL_KEY, 17),
        (KESTREL_KEY, 18),
    ]  # the 169 other rows of the four sheets belong to no app issuer


# --- 5.2 item 5: the Rating cell split on its one " / " ------------------------------------------


def test_an_error_token_first_half_gives_the_second_half_alone(tmp_path: Path) -> None:
    # Telecoms line 32, Quorseon Lux Sarl: "#N/A N/A / B-".
    found = _instruments_of(tmp_path, {"id:quorseon": "Quorseon Lux Sarl"})
    assert [(item["tab"], item["line"]) for item in found] == [("telecoms", 32)]
    item = found[0]
    assert item["ratings"] == [{"agency": "S&P", "rating": "B-", "date": None}]
    assert item.get("unmapped", []) == []
    assert (item["composite"], item["compositeBucket"]) == ("B-", "B")


def test_wr_nr_gives_both_halves_as_not_on_the_scale_and_the_composite_nr(tmp_path: Path) -> None:
    # Telecoms line 35, Valdois Holdco LLC: "WR / NR".
    found = _instruments_of(tmp_path, {"id:valdois": "Valdois Holdco LLC"})
    assert [(item["tab"], item["line"]) for item in found] == [("telecoms", 35)]
    item = found[0]
    assert item["ratings"] == [
        {"agency": "Moody's", "rating": "WR", "date": None},
        {"agency": "S&P", "rating": "NR", "date": None},
    ]
    assert item["unmapped"] == [
        {"agency": "Moody's", "rating": "WR", "reason": NOT_ON_SCALE},
        {"agency": "S&P", "rating": "NR", "reason": NOT_ON_SCALE},
    ]
    assert (item["composite"], item["compositeBucket"]) == ("NR", "NR")


@pytest.mark.parametrize("cell", ["BB-", "Ba3 / BB- / B", "#N/A N/A"])
def test_a_rating_cell_without_exactly_one_separator_gives_no_ratings(
    tmp_path: Path, cell: str
) -> None:
    item = _kestrel(tmp_path, telecoms={(LINE_17, "Ratings"): cell})[17]
    assert item["ratings"] == []
    assert item.get("unmapped", []) == []
    assert (item["composite"], item["compositeBucket"]) == ("NR", "NR")
    assert item["instrument"] == "B"  # the rest of the row is read as before


# --- 3.5 "Not supplied": the reply's existing missing form ---------------------------------------


def test_a_cell_the_book_does_not_supply_uses_the_missing_form_never_null_empty_or_zero(
    tmp_path: Path,
) -> None:
    item = _kestrel(
        tmp_path,
        telecoms={
            (LINE_17, "Mid YTM"): "#N/A N/A",
            (LINE_17, "Mid 3Y DM"): None,
            (LINE_17, "Size ($Mn)"): "#N/A N/A",
            (LINE_17, "Loan Type"): "#N/A Field Not Applicable",
            (LINE_17, "Ranking"): "#N/A N/A",
            (LINE_17, "Maturity"): None,
        },
    )[17]
    assert item["yield"] == {"missing": True, "unit": "%"}
    assert item["dm"] == {"missing": True, "unit": "bps"}
    assert item["size"] == {"missing": True}  # B-L2 table: no unit when not supplied
    assert item["price"] == {"missing": True}
    assert item["spread"] == {"missing": True, "unit": "bps"}
    assert item["instrument"] == ""
    assert (item["seniority"], item["seniorityGroup"]) == ("", "")
    assert item["currency"] is None
    assert item["maturity"] == {"text": None, "reason": NO_MATURITY}
    assert item["tenor"] is None


def test_a_supplied_zero_is_text_zero_not_missing(tmp_path: Path) -> None:
    item = _kestrel(tmp_path, telecoms={(LINE_18, "Mid 3Y DM"): 0, (LINE_18, "Mid YTM"): 0})[18]
    assert item["dm"] == {"text": "0", "unit": "bps"}
    assert item["yield"] == {"text": "0", "unit": "%"}


# --- B-O2: the Ranking word table ----------------------------------------------------------------


def test_the_fixtures_ranking_words_are_the_ones_this_key_rules_on() -> None:
    """A new Ranking word in the fixtures must be added to the key (asserted or listed)."""
    written: set[str] = set()
    for stem in ISSUER_SHEETS:
        table = csv_table(stem)
        column = table[0].index("Ranking")
        written |= {row[column] for row in table[1:] if row[column]}
    assert written == set(CLEAR_WORDS)


@pytest.mark.parametrize(("word", "group"), sorted(CLEAR_WORDS.items()))
def test_a_ranking_word_maps_to_its_r15_26_seniority_group(
    tmp_path: Path, word: str, group: str
) -> None:
    item = _kestrel(tmp_path, telecoms={(LINE_17, "Ranking"): word})[17]
    assert item["seniority"] == word  # shown as written
    assert item["seniorityGroup"] == group


def test_an_unknown_ranking_word_keeps_its_own_group_as_written(tmp_path: Path) -> None:
    item = _kestrel(tmp_path, telecoms={(LINE_17, "Ranking"): "Zzz Unknown"})[17]
    assert item["seniority"] == "Zzz Unknown"
    assert item["seniorityGroup"] == "Zzz Unknown"


def test_the_word_table_keeps_r15_26s_existing_words(tmp_path: Path) -> None:
    """Words R15-26 already maps (whole text, case-insensitive) keep their group."""
    existing = (
        ("First Lien", "1L"),
        ("2nd lien", "2L"),
        ("Senior Secured", "secured"),
        ("Sr Unsecured", "unsecured"),
    )
    for number, (word, group) in enumerate(existing):
        folder = tmp_path / f"case-{number}"
        folder.mkdir()
        item = _kestrel(folder, telecoms={(LINE_17, "Ranking"): word})[17]
        assert (item["seniority"], item["seniorityGroup"]) == (word, group)
