"""Answer key AK-V1..V8 of `docs/superpowers/specs/2026-12-14-rv-sheet-update.md` section 6: the
desk's updated RV sheet (`rv_v4_min`). Expected values are the spec's literals. The builder MUST NOT
edit them."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from openpyxl import load_workbook
from rv_book_workbook import (
    build_rv_book,
    index_sheet,
    index_v4_sheet,
    loan_row,
    loans_sheet,
    loans_v4_sheet,
    v3_book,
    v4_book,
    write_sheets,
)

from deploy_workflow import rv_book
from deploy_workflow.market_file import MarketFileError
from deploy_workflow.rv_book import (
    RvBookRead,
    RvValue,
    assign_tranche_identities,
    read_rv_book,
)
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


def _read_index(tmp_path: Path, index: list[list[Any]], **loans_options: Any) -> RvBookRead:
    sheets = {"Loans": loans_v4_sheet(**loans_options), "Index & Sector RV": index}
    return read_rv_book(write_sheets(tmp_path / "rv_v4_index.xlsx", sheets), read_at=READ_AT)


@pytest.mark.parametrize(
    ("moodys", "sp", "expected"),
    [(None, None, RvValue(None)), (None, "-", DASH), ("-", None, DASH), ("-", "-", DASH)],
)
def test_ak_v2_a_rating_with_no_text_in_either_half_is_empty_or_a_dash_token(
    tmp_path: Path, moodys: str | None, sp: str | None, expected: RvValue
) -> None:
    edits = {1: {"Moody's Rating": moodys, "S&P Rating": sp}}
    assert _read(tmp_path, edits=edits).tab("Loans").rows[0].values["Rating"] == expected


@pytest.mark.parametrize(
    ("currency", "count", "expected"),
    [
        ("EUR", 2, "Currency other than USD: Loans rows 6 (EUR), 7 (EUR)"),
        (
            "EUR",
            5,
            "Currency other than USD: Loans rows 6 (EUR), 7 (EUR), 8 (EUR), 9 (EUR), 10 (EUR)",
        ),
        ("-", 2, "Currency blank, read as USD: Loans rows 6, 7"),
        ("-", 5, "Currency blank, read as USD: Loans rows 6, 7, 8, 9, 10"),
    ],
)
def test_ak_v9_two_and_five_rows_are_all_named_with_no_more_suffix(
    tmp_path: Path, currency: str, count: int, expected: str
) -> None:
    edits: dict[int, dict[str, Any]] = {0: {"Currency": "USD"}}
    edits |= {n: {"Currency": currency} for n in range(1, count + 1)}
    notices = _read(tmp_path, edits=edits).notices
    assert [n for n in notices if n.startswith("Currency ")] == [expected]


def test_ak_v7_two_zero_member_rows_give_one_notice_naming_both_in_sheet_order(
    tmp_path: Path,
) -> None:
    index = index_v4_sheet()
    index[7][4] = 0  # USD Leveraged Loan Index: Members 0
    book = _read_index(tmp_path, index)
    zero = [n for n in book.notices if n.startswith("Index rows not read")]
    assert zero == ["Index rows not read (Members 0): USD Leveraged Loan Index, Other Utility"]
    (block,) = book.tab("Index & Sector RV").index_statistics
    assert [row["Index"].value for row in block.rows] == [
        "Global Leveraged Loan Index",
        "BBG US Leveraged Loan Index: Ba",
        "No Id Index",
    ]


def test_ak_v7_text_left_of_an_index_table_does_not_keep_a_section_row(tmp_path: Path) -> None:
    """The table starts at column E; column B holds text on the section rows and a blank column
    separates it from the table, so it is outside the header's span."""
    index = [[None, None, None, *row] if row else row for row in index_v4_sheet()]
    for number, left in ((9, "Left text"), (11, "Other left"), (14, "Source left")):
        index[number - 1][1] = left
    (block,) = _read_index(tmp_path, index).tab("Index & Sector RV").index_statistics
    assert [row["Index"].value for row in block.rows] == [
        "Global Leveraged Loan Index",
        "USD Leveraged Loan Index",
        "BBG US Leveraged Loan Index: Ba",
        "No Id Index",
    ]


@pytest.mark.parametrize("loans_have_currency", [True, False])
def test_ak_v8_an_index_table_with_its_own_currency_header_is_read_as_written(
    tmp_path: Path, loans_have_currency: bool
) -> None:
    index = index_v4_sheet()
    index[5].append("Currency")
    index[6].append("USD")
    index[7].append("EUR")
    drop = () if loans_have_currency else ("Currency",)
    book = _read_index(tmp_path, index, drop=drop)
    (block,) = book.tab("Index & Sector RV").index_statistics
    assert [block.rows[i]["Currency"].value for i in (0, 1)] == ["USD", "EUR"]
    assert block.headers["Currency"] == "Currency"
    notices = [n for n in book.notices if n.startswith("Currency:")]
    loans_notice = (
        "Currency: USD for every row of Loans "
        "(ruled for the whole book; that sheet has no Currency column)"
    )
    assert notices == ([] if loans_have_currency else [loans_notice])


def test_a_read_loans_tab_carries_the_read_time_and_an_index_only_tab_none(
    tmp_path: Path,
) -> None:
    """`TabRead.rows_read_at` is the read the rows came from: an index-only tab has no rows."""
    book = _read(tmp_path)
    assert book.read_at == READ_AT
    assert book.tab("Loans").rows_read_at == READ_AT
    assert book.tab("Index & Sector RV").rows_read_at is None


def test_repeated_ignored_tab_notices_survive_the_one_currency_notice(tmp_path: Path) -> None:
    """V8/V10: when no read sheet has a Currency column only the currency notices collapse; two
    ignored tabs that clean to the same title keep one notice each."""
    sheets = {
        "Loans": loans_sheet([loan_row(i) for i in range(3)]),
        "Index & Sector RV": index_sheet(),
        "Notes 1": [["x"]],
        "Notes\u00a01": [["x"]],
    }
    path = write_sheets(tmp_path / "ignored_twice.xlsx", sheets)
    assert list(load_workbook(path).sheetnames) == list(sheets)
    notices = read_rv_book(path, read_at=READ_AT).notices
    assert notices.count("Ignored tab: Notes 1") == 2
    assert (
        notices.count(
            "Currency: USD for every row (ruled for the whole book; "
            "the sheet has no Currency column)"
        )
        == 1
    )


@pytest.mark.parametrize("name", ["Mid 3Y DM", "Peer 3Y DM", "DM vs Peer"])
def test_a_percent_formatted_desk_figure_is_refused_with_its_text_as_shown(
    tmp_path: Path, name: str
) -> None:
    """V1/C9: the three desk figure columns refuse a percent format as `Mid 3Y DM` does."""
    path = v4_book(tmp_path / "rv_v4_pct.xlsx")
    workbook = load_workbook(path)
    sheet = workbook["Loans"]
    written = "DM vs Peer (bp)" if name == "DM vs Peer" else name
    column = next(c.column for c in sheet[5] if c.value == written)
    cell = sheet.cell(row=6, column=column, value=-0.012)
    cell.number_format = "0.0%"
    workbook.save(path)
    first = read_rv_book(path, read_at=READ_AT).tab("Loans").rows[0]
    assert first.values[name] == RvValue(None, token="-1.2%")


def test_the_index_sheet_has_no_rating_half_columns(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """V1 shows only in the headers `_v2_headers` receives: no code reads a half there."""
    index = index_v4_sheet()
    index[5] += ["Moody's Rating", "S&P Rating"]
    index[6] += ["B2", "B"]
    seen: list[set[str]] = []
    real = rv_book._v2_headers

    def spy(headers: list[Any], *, explicit_index: bool) -> list[Any]:
        seen.extend({name for _, name, _ in h.columns} for h in headers)
        return real(headers, explicit_index=explicit_index)  # type: ignore[no-any-return]

    monkeypatch.setattr(rv_book, "_v2_headers", spy)
    _read_index(tmp_path, index)
    assert seen and all("Index" in names for names in seen)
    found = {"Moody's Rating", "S&P Rating"} & set().union(*seen)
    assert found == set()


@pytest.mark.parametrize("length", [32000, 20])
def test_a_currency_notice_quotes_the_first_20_characters_and_the_value_is_whole(
    tmp_path: Path, length: int
) -> None:
    text = ("ABCDEFGHIJ" * 3200)[:length]
    book = _read(tmp_path, edits={1: {"Currency": text}})
    assert book.tab("Loans").rows[0].values["Currency"] == RvValue(text)
    quoted = "ABCDEFGHIJABCDEFGHIJ"
    assert f"Currency other than USD: Loans rows 6 ({quoted}), 10 (EUR)" in book.notices
