"""Answer key AK-R1..R13 of `docs/superpowers/specs/2026-12-07-last-items.md` section 2.3: the RV
Book v3 layout (`Loans` and `Index & Sector RV`). Expected values are the spec's literals. The
fixtures are synthetic, built in the test from literals: the owner's real header rows are not
available (plan pre-flight S-D2). Implementer MUST NOT edit expected values."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from rv_book_workbook import (
    LOANS_HEADERS,
    build_rv_book,
    loan_row,
    loans_sheet,
    v3_book,
    write_sheets,
)

from deploy_workflow import rv_book
from deploy_workflow.market_file import MarketFileError
from deploy_workflow.rv_book import RvBookRead, RvValue, read_rv_book

READ_AT = datetime(2026, 12, 5, 9, 0, tzinfo=UTC)
USD_NOTICE = (
    "Currency: USD for every row (ruled for the whole book; the sheet has no Currency column)"
)
GROUP_NOTICE = "Group Relative Value table not read: it depends on the sheet's filters"
R7_TEXT = "RV book uses the Universe layout, which is no longer read. Save it in the Loans layout."


def _read(tmp_path: Path, **options: object) -> RvBookRead:
    return read_rv_book(v3_book(tmp_path / "rv_v3_min.xlsx", **options), read_at=READ_AT)


def test_ak_r1_the_fixture_parses_as_loans_v3_with_no_date(tmp_path: Path) -> None:
    book = _read(tmp_path)
    loans = book.tab("Loans")
    assert book.schema_version == "loans_v3"
    assert [t.tab for t in book.tabs if t.rows] == ["Loans"]
    assert (loans.tab_kind, len(loans.rows), loans.rows[0].line) == ("loans", 3, 6)
    assert (book.workbook_as_of_date, book.date_source) == (None, "read_time")
    assert "Sheet label (Loans!B2): 2026-12-04" in book.notices


def test_ak_r2_aliases_read_under_their_canonical_names(tmp_path: Path) -> None:
    values = _read(tmp_path).tab("Loans").rows[0].values
    assert values["Rating"] == RvValue("B2 / B")
    assert values["Size"] == RvValue(Decimal(1000))
    assert values["Base Rate"] == RvValue("SOFR")
    assert values["OID"] == RvValue(Decimal("99.5"))
    assert values["Desk Group"] == RvValue("Industrials")
    assert values["BBG Key"] == RvValue("BL4471234")


def test_ak_r3_index_statistics_block_keeps_bucket_and_market_value(tmp_path: Path) -> None:
    (block,) = _read(tmp_path).tab("Index & Sector RV").index_statistics
    assert len(block.rows) == 4
    first = block.rows[0]
    assert first["Index ID"] == RvValue("I38940US")
    assert first["Bucket"] == RvValue("Ba")
    assert first["Market Value ($Bn)"] == RvValue(Decimal("412.6"))
    assert first["3Y DM"] == RvValue(Decimal(318))
    assert [row["Bucket"].value for row in block.rows] == ["Ba", "Ba/B", "B", "Caa"]


def test_ak_r4_the_group_table_is_not_read_and_its_notice_appears_once(tmp_path: Path) -> None:
    book = _read(tmp_path)
    assert all(tab.sector_averages == () for tab in book.tabs)
    assert book.notices.count(GROUP_NOTICE) == 1


def test_ak_r5_the_header_row_is_found_not_assumed(tmp_path: Path) -> None:
    book = _read(tmp_path, header_row=9)
    assert [r.line for r in book.tab("Loans").rows] == [10, 11, 12]


def test_ak_r6_a_universe_only_workbook_is_refused(tmp_path: Path) -> None:
    headers = ["Company", "Borrower Name", "Ranking", "Rating", "Maturity", "OAS"]
    row = ["Acme", "Acme Corp", "1L Sr. Secd", "B2 / B", date(2030, 1, 15), 425]
    path = write_sheets(tmp_path / "universe.xlsx", {"Universe": [headers, row]})
    with pytest.raises(MarketFileError) as refused:
        read_rv_book(path, read_at=READ_AT)
    assert str(refused.value) == R7_TEXT


def test_r7_two_universe_sheets_get_the_layout_refusal(tmp_path: Path) -> None:
    headers = ["Company", "Borrower Name", "Ranking", "Rating", "Maturity", "OAS"]
    row = ["Acme", "Acme Corp", "1L Sr. Secd", "B2 / B", date(2030, 1, 15), 425]
    sheets = {"Universe": [headers, row], " universe ": [headers, row]}
    path = write_sheets(tmp_path / "two_universe.xlsx", sheets)
    with pytest.raises(MarketFileError) as refused:
        read_rv_book(path, read_at=READ_AT)
    assert str(refused.value) == R7_TEXT


def test_r7_with_both_sheets_loans_is_read_and_universe_is_ignored(tmp_path: Path) -> None:
    sheets = {"Loans": loans_sheet([loan_row(0)]), "Universe": [["Company"], ["Acme"]]}
    book = read_rv_book(write_sheets(tmp_path / "both.xlsx", sheets), read_at=READ_AT)
    assert [t.tab for t in book.tabs] == ["Loans"]
    assert "Ignored tab: Universe" in book.notices


def test_ak_r7_loans_without_a_figi_header_is_refused(tmp_path: Path) -> None:
    head = [h for h in LOANS_HEADERS if h != "FIGI"]
    sheet = {"Loans": [[], [], [], [], head, [None] * len(head)]}
    with pytest.raises(MarketFileError, match="FIGI"):
        read_rv_book(write_sheets(tmp_path / "nofigi.xlsx", sheet), read_at=READ_AT)


def test_a_workbook_with_two_loans_sheets_is_refused(tmp_path: Path) -> None:
    sheets = {"Loans": loans_sheet([loan_row(0)]), " loans ": loans_sheet([loan_row(1)])}
    with pytest.raises(MarketFileError, match="more than one"):
        read_rv_book(write_sheets(tmp_path / "two.xlsx", sheets), read_at=READ_AT)


def test_an_index_sheet_without_an_index_table_is_refused(tmp_path: Path) -> None:
    sheets = {"Loans": loans_sheet([loan_row(0)]), "Index & Sector RV": [["Group", "Rating"]]}
    with pytest.raises(MarketFileError, match="no valid index table"):
        read_rv_book(write_sheets(tmp_path / "noindex.xlsx", sheets), read_at=READ_AT)


def test_ak_r8_the_legacy_book_is_still_read_as_legacy(tmp_path: Path) -> None:
    book = read_rv_book(build_rv_book(tmp_path / "legacy.xlsx"), read_at=READ_AT)
    assert book.schema_version == "legacy_multitab_v1"


def test_ak_r9_a_stored_v2_book_loads_and_the_next_v3_read_replaces_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from react_frontend.market import Desk, Options

    old = rv_book.RvRow("Universe", 3, {"Borrower Name": RvValue("Old Co")})
    stored_tab = rv_book.TabRead(
        "Universe", "read", (old,), {}, False, READ_AT, (), (), (), rv_book.TAB_KIND_UNIVERSE
    )
    v2 = RvBookRead(
        READ_AT, (stored_tab,), rv_book.SCHEMA_TWO_TAB_V2, date(2026, 12, 5), "header", ()
    )
    path = v3_book(tmp_path / "rv_v3_min.xlsx")
    clock = [READ_AT]
    with closing(Desk(tmp_path, clock=lambda: clock[0])) as desk:
        desk.configure(Options(path=str(path), interval_minutes=15, enabled=True))
        with monkeypatch.context() as patch:
            patch.setattr(rv_book, "read_rv_book", lambda _p, *, read_at: v2)
            desk.refresh_due()
    with closing(Desk(tmp_path, clock=lambda: clock[0])) as desk:  # a fresh desk decodes the store
        stored = desk.snapshot().book
        assert stored is not None and (stored.schema_version, stored.tabs[0].tab_kind) == (
            "two_tab_v2",
            "universe",
        )
        assert len(stored.rows()) == 1
        clock[0] += timedelta(hours=1)
        desk.refresh_due()
        book = desk.snapshot().book
    assert book is not None and book.schema_version == "loans_v3"
    assert [t.tab for t in book.tabs if t.rows] == ["Loans"] and len(book.rows()) == 3
    assert not any(t.kept for t in book.tabs)


def test_ak_r10_the_launcher_matches_a_borrower_of_the_fixture(tmp_path: Path) -> None:
    from react_frontend.market_match import match_issuer_suggestion

    reply = match_issuer_suggestion(_read(tmp_path), name="Synth 1 Holdco LLC")
    assert reply["matchState"] == "unique"
    assert [loan["figi"]["text"] for loan in reply["loans"]] == ["SYNFIGI00001"]


def test_ak_r11_a_1560_row_by_32_column_loans_sheet_is_parsed(tmp_path: Path) -> None:
    pad = [f"Spare {n}" for n in range(32 - len(LOANS_HEADERS))]
    rows = [[*loan_row(i), *[f"spare {n}" for n in range(len(pad))]] for i in range(1560)]
    sheet = loans_sheet(rows)
    sheet[4] = [*LOANS_HEADERS, *pad]
    path = write_sheets(tmp_path / "big.xlsx", {"Loans": sheet})
    assert len(sheet[4]) == 32
    assert len(read_rv_book(path, read_at=READ_AT).tab("Loans").rows) == 1560


def test_ak_r12_bid_and_ask_of_row_6_give_a_half_point_spread(tmp_path: Path) -> None:
    from react_frontend.coverage_engine import analytics

    values = _read(tmp_path).tab("Loans").rows[0].values
    bid, ask = values["Bid"].value, values["Ask"].value
    assert (bid, ask) == (Decimal("99.25"), Decimal("99.75"))
    assert isinstance(bid, Decimal) and isinstance(ask, Decimal)
    assert analytics.bid_ask_spread(bid, ask) == Decimal("0.5")


def test_ak_r13_currency_is_usd_with_one_notice_and_the_stored_bid_delta_is_half_a_point(
    tmp_path: Path,
) -> None:
    """No `Asset Class` and no `Currency` header. The recommendation-instrument half is
    `tests/test_live_builder.py::test_ak_r13_loans_tab_row_with_a_loan_type_is_a_loan`."""
    from react_frontend.market_history import ensure_history_schema, record_snapshot, stored_delta

    assert "Asset Class" not in LOANS_HEADERS and "Currency" not in LOANS_HEADERS
    days = (READ_AT, READ_AT + timedelta(days=1))
    books = [
        read_rv_book(v3_book(tmp_path / f"day{n}.xlsx", [loan_row(0, Bid=bid)]), read_at=when)
        for n, (when, bid) in enumerate(zip(days, (99.25, 99.75), strict=True))
    ]
    row = books[0].tab("Loans").rows[0]
    assert row.values["Loan Type"] == RvValue("TLB") and row.values["Currency"] == RvValue("USD")
    assert books[0].notices.count(USD_NOTICE) == 1
    with closing(sqlite3.connect(tmp_path / "market.sqlite")) as db, db:
        ensure_history_schema(db)
        for book in books:
            assert record_snapshot(db, book)
        delta = stored_delta(
            db,
            tranche_key="figi:SYNFIGI00000",
            measure="Bid",
            latest_date=days[1].date(),
            target_date=days[0].date(),
            window_days=7,
        )
    assert (delta.value, delta.currency, delta.gap_reason) == (Decimal("0.50"), "USD", None)
