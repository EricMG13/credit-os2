"""Answer key AK-V1..V8 of `docs/superpowers/specs/2026-12-14-rv-sheet-update.md` section 6: the
desk's updated RV sheet (`rv_v4_min`). Expected values are the spec's literals. The builder MUST NOT
edit them."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from rv_book_workbook import build_rv_book, v3_book, v4_book

from deploy_workflow.market_file import MarketFileError
from deploy_workflow.rv_book import RvBookRead, RvValue, assign_tranche_identities, read_rv_book
from deploy_workflow.rv_dimensions import row_ratings

READ_AT = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)
GROUP = "Group Relative Value table not read: it depends on the sheet's filters"
NO_INDEX_CURRENCY = (
    "Currency: USD for every row of Index & Sector RV "
    "(ruled for the whole book; that sheet has no Currency column)"
)
DASH = RvValue(None, token="-")


def _read(tmp_path: Path, **options: Any) -> RvBookRead:
    return read_rv_book(v4_book(tmp_path / "rv_v4_min.xlsx", **options), read_at=READ_AT)


def test_ak_v1_the_fixture_parses_as_loans_v3_with_exactly_six_notices(tmp_path: Path) -> None:
    book = _read(tmp_path)
    assert book.schema_version == "loans_v3"
    loans = book.tab("Loans")
    assert (loans.tab_kind, len(loans.rows), loans.rows[0].line) == ("loans", 6, 6)
    assert len(book.tab("Index & Sector RV").index_statistics[0].rows) == 4
    assert len(book.notices) == 6
    assert set(book.notices) == {
        "Currency blank, read as USD: Loans row 11",
        "Sheet label (Loans!B2): 2026-12-14",
        "Currency other than USD: Loans row 10 (EUR)",
        GROUP,
        "Index rows not read (Members 0): Other Utility",
        NO_INDEX_CURRENCY,
    }


def test_ak_v2_the_rating_pair_joins_into_one_rating(tmp_path: Path) -> None:
    book = _read(tmp_path)
    rows = book.tab("Loans").rows
    ratings = [rows[i].values["Rating"] for i in (0, 1, 4, 5)]
    assert ratings == [RvValue("B2 / -"), RvValue("B1 / B+"), DASH, RvValue("- / B")]
    assert [row_ratings(r) for r in ratings] == [
        [("Moody's", "B2", None)],
        [("Moody's", "B1", None), ("S&P", "B+", None)],
        [],
        [("S&P", "B", None)],
    ]
    assert book.tab("Loans").headers["Rating"] == "Moody's Rating / S&P Rating"


def test_ak_v2_a_curly_apostrophe_in_the_moodys_header_is_the_same_pair(tmp_path: Path) -> None:
    curly = {"Moody's Rating": "Moody\u2019s Rating"}
    loans = _read(tmp_path, rename=curly).tab("Loans")
    assert loans.rows[0].values["Rating"] == RvValue("B2 / -")
    assert loans.headers["Rating"] == "Moody\u2019s Rating / S&P Rating"


def test_ak_v2_near_miss_a_combined_ratings_column_reads_as_before(tmp_path: Path) -> None:
    book = read_rv_book(v3_book(tmp_path / "v3.xlsx"), read_at=READ_AT)
    assert book.tab("Loans").rows[0].values["Rating"] == RvValue("B2 / B")


@pytest.mark.parametrize(
    ("options", "text"),
    [
        ({"drop": ("S&P Rating",)}, "header changed: missing S&P Rating"),
        ({"drop": ("Moody's Rating",)}, "header changed: missing Moody's Rating"),
        ({"drop": ("Moody's Rating", "S&P Rating")}, "header changed: missing Rating"),
        (
            {"add": {"Ratings": "B2 / B"}},
            (
                "header changed: repeated Rating (a combined column beside "
                "Moody's Rating or S&P Rating)"
            ),
        ),
    ],
)
def test_ak_v3_a_broken_rating_header_is_refused_with_its_exact_text(
    tmp_path: Path, options: dict[str, Any], text: str
) -> None:
    with pytest.raises(MarketFileError) as refused:
        _read(tmp_path, **options)
    assert str(refused.value) == f"RV book Loans: {text}."


def test_ak_v4_a_lone_dash_is_a_dash_token_and_other_dash_text_is_kept(tmp_path: Path) -> None:
    first, second = _read(tmp_path).tab("Loans").rows[:2]
    for name in ("Sponsor", "Core Business Description", "Loan Type", "Δ6M"):
        assert first.values[name] == DASH
    assert second.values["Core Business Description"] == RvValue("Coatings - EMEA")


def test_ak_v4_near_miss_the_legacy_reader_keeps_a_dash_as_text(tmp_path: Path) -> None:
    edits = {"telecoms": {(0, "Core Business Description"): "-"}}
    book = read_rv_book(build_rv_book(tmp_path / "legacy.xlsx", edits=edits), read_at=READ_AT)
    assert book.tab("telecoms").rows[0].values["Core Business Description"] == RvValue("-")


def test_the_legacy_reader_does_not_alias_private_slash_public(tmp_path: Path) -> None:
    rename = {"telecoms": {"Public/Private": "Private / Public"}}
    book = read_rv_book(build_rv_book(tmp_path / "legacy.xlsx", rename=rename), read_at=READ_AT)
    assert book.tab("telecoms").result == "header changed: missing Public/Private"
    assert book.tab("software").result == "rows"


def test_ak_v5_two_loans_with_dash_identifiers_stay_unresolved_and_distinct(
    tmp_path: Path,
) -> None:
    identities = assign_tranche_identities(_read(tmp_path).tab("Loans").rows)[2:4]
    assert [i.kind for i in identities] == ["unresolved_ephemeral"] * 2
    assert identities[0].key != identities[1].key
    assert [i.reason for i in identities] == [None, None]


def test_ak_v6_aliases_and_new_columns_read_under_their_canonical_names(tmp_path: Path) -> None:
    loans = _read(tmp_path).tab("Loans")
    text = {"Base Rate": "TSFR3M", "Public/Private": "Private", "Loan Name": "SYN1 TL B 1L USD"}
    text |= {"Domiciled": "US", "Peer Basis": "Sector+Rtg (11)", "RV Signal": "RICH"}
    figures = {"OID": Decimal("98.25"), "Peer 3Y DM": Decimal(460), "DM vs Peer": Decimal(-120)}
    expected = {k: RvValue(v) for k, v in (text | figures).items()}
    expected["Issue Date"] = RvValue(date(2026, 5, 5))
    assert {k: loans.rows[0].values[k] for k in expected} == expected
    assert loans.rows[1].values["Sponsor"] == RvValue("Syn Capital")
    unread = ("Market", "Mid Px", "Bid-Ask (pts)", "Yrs to Mat", "Px vs Issue")
    for name in (*unread, "Helper 1", "Peer Count", "Peer Median"):
        assert all(name not in row.values for row in loans.rows)
    written = {"Base Rate": "Base Rate Index", "Public/Private": "Private / Public"}
    written |= {"OID": "Issue Px", "DM vs Peer": "DM vs Peer (bp)"}
    assert {k: loans.headers[k] for k in written} == written


def test_ak_v7_the_index_block_keeps_members_and_drops_empty_and_zero_member_rows(
    tmp_path: Path,
) -> None:
    (block,) = _read(tmp_path).tab("Index & Sector RV").index_statistics
    assert [row["Index"].value for row in block.rows] == [
        "Global Leveraged Loan Index",
        "USD Leveraged Loan Index",
        "BBG US Leveraged Loan Index: Ba",
        "No Id Index",
    ]
    first, last = block.rows[0], block.rows[3]
    assert first["Bucket"] == RvValue("Global Loans")
    assert first["Members"] == RvValue(Decimal(1500))
    assert first["Currency"] == RvValue("USD")
    assert "Index ID" not in last or not last["Index ID"].supplied
    assert last["3Y DM"] == RvValue(Decimal(310))
    assert "Members" in block.columns and not {"YTW", "Spread"} & set(block.columns)


MANY_EUR = (
    "Currency other than USD: Loans rows 6 (EUR), 7 (EUR), 8 (EUR), 9 (EUR), 10 (EUR) and 2 more"
)


MANY_BLANK = "Currency blank, read as USD: Loans rows 6, 7, 8, 9, 10 and 1 more"


@pytest.mark.parametrize(
    ("currency", "count", "expected"),
    [
        ("EUR", 7, [MANY_EUR, NO_INDEX_CURRENCY]),
        ("usd ", 6, [NO_INDEX_CURRENCY]),
        ("-", 6, [MANY_BLANK, NO_INDEX_CURRENCY]),
    ],
)
def test_ak_v8_other_currencies_are_listed_five_at_a_time_and_usd_is_any_case(
    tmp_path: Path, currency: str, count: int, expected: list[str]
) -> None:
    notices = _read(tmp_path, edits={0: {"Currency": currency}}, count=count).notices
    assert sorted(n for n in notices if n.startswith("Currency")) == sorted(expected)


def test_ak_v8_currency_is_read_as_written_and_blank_reads_as_usd(tmp_path: Path) -> None:
    rows = _read(tmp_path).tab("Loans").rows
    assert [rows[i].values["Currency"].value for i in (0, 4, 5)] == ["USD", "EUR", "USD"]
