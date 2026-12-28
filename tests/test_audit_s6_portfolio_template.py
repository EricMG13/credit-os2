"""E-ST-09: a workbook with the portfolio template's sheet set is read from its Holdings_Detail.
Expected values are read from the workbooks' cells with openpyxl here, not from the reader. Every
file is SYNTHETIC. Offline only."""

from __future__ import annotations

import io
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from openpyxl import load_workbook  # type: ignore[import-untyped]

from deploy_workflow import reference_portfolios as rp

ROOT = Path(__file__).resolve().parent.parent
BOOKS = [ROOT / "docs/templates/portfolio.template.xlsx", ROOT / "proof/northbridge-portfolio.xlsx"]
AT = datetime(2026, 12, 4, 9, 0, tzinfo=UTC)


def read(raw: bytes, name: str = "book.xlsx") -> rp.Portfolio:
    return rp.read_portfolio_files({name: raw}, name="mine", stored_at=AT)


def saved(book) -> bytes:
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def cells(path: Path) -> tuple[list[tuple], str]:
    book = load_workbook(path, data_only=True)
    rows = [r for r in book["Holdings_Detail"].iter_rows(min_row=2, values_only=True) if r[0]]
    return rows, book["Exposure_Summary"]["D2"].value


@pytest.mark.parametrize("path", BOOKS, ids=lambda p: p.name)
def test_the_template_is_read_from_holdings_detail_exactly(path):
    rows, as_of = cells(path)
    found = read(path.read_bytes(), path.name)
    assert len(found.positions) == len(rows)
    assert found.as_of == date.fromisoformat(as_of)
    assert found.limits  # Compliance_Monitor, the template's own sheet
    for position, row in zip(found.positions, rows, strict=True):
        issuer, instrument, _, par, market_value, pct_nav, rating = row[:7]
        assert position.borrower == issuer
        assert position.instrument == instrument
        assert position.par == Decimal(str(par))
        assert position.market_value == Decimal(str(market_value))
        assert position.weight == Decimal(str(pct_nav))
        assert position.rating == rating


def test_blank_is_missing_and_zero_is_zero():
    book = load_workbook(BOOKS[0])
    sheet = book["Holdings_Detail"]
    sheet["D2"].value = None  # par blank
    sheet["E2"].value = 0  # market value zero
    sheet["D3"].value = 0
    found = read(saved(book))
    assert found.positions[0].par is None
    assert found.positions[0].market_value == Decimal(0)
    assert found.positions[1].par == Decimal(0)


def test_a_workbook_without_the_templates_sheet_set_keeps_todays_refusal():
    book = load_workbook(BOOKS[0])
    del book["Compliance_Monitor"]
    with pytest.raises(rp.PortfolioFileError, match="no column for a weight, par or market value"):
        read(saved(book))


def without_mandate_date() -> object:
    book = load_workbook(BOOKS[0])
    for row in book["Mandate"].iter_rows(min_row=2):
        if row[1].value == "as_of":
            row[1].value = "reporting_note"
            row[2].value = "n/a"
    return book


def test_the_as_of_date_falls_back_to_the_exposure_summary():
    found = read(saved(without_mandate_date()))
    assert found.as_of == date(2026, 5, 29)


def test_exposure_summary_dates_that_differ_give_no_as_of_date():
    book = without_mandate_date()
    book["Exposure_Summary"]["D3"].value = "2026-05-28"
    assert read(saved(book)).as_of is None


def test_a_later_exposure_summary_row_that_differs_is_noticed():
    book = without_mandate_date()
    book["Exposure_Summary"]["D4"].value = "2026-04-30"
    assert read(saved(book)).as_of is None


def test_exposure_summary_without_an_as_of_column_gives_no_date():
    book = without_mandate_date()
    book["Exposure_Summary"]["D1"].value = "metric_date"
    assert read(saved(book)).as_of is None


def test_the_first_exposure_summary_row_that_differs_is_noticed():
    book = without_mandate_date()
    book["Exposure_Summary"]["D2"].value = "2026-04-30"
    assert read(saved(book)).as_of is None


def read_all(files: dict[str, bytes]) -> rp.Portfolio:
    return rp.read_portfolio_files(files, name="mine", stored_at=AT)


def test_two_portfolio_workbooks_in_one_read_are_refused_not_mixed():
    files = {path.name: path.read_bytes() for path in BOOKS}
    names = ", ".join(sorted(files))
    message = f"These files hold more than one portfolio: {names}. Read one portfolio at a time."
    with pytest.raises(rp.PortfolioFileError) as refused:
        read_all(files)
    assert str(refused.value) == message


@pytest.mark.parametrize(
    ("path", "count", "as_of"), [(BOOKS[0], 5, date(2026, 5, 29)), (BOOKS[1], 3, date(2025, 3, 31))]
)
def test_each_workbook_alone_still_reads(path, count, as_of):
    found = read_all({path.name: path.read_bytes()})
    assert (len(found.positions), found.as_of) == (count, as_of)
    assert len(found.positions) == len(cells(path)[0])


def test_the_mandate_as_of_wins_over_the_exposure_summary():
    book = load_workbook(BOOKS[0])
    book["Mandate"]["C14"].value = "2026-04-30"
    assert book["Mandate"]["B14"].value == "as_of"
    assert read(saved(book)).as_of == date(2026, 4, 30)  # Exposure_Summary says 2026-05-29


def reason(found: rp.Portfolio) -> str:
    return " ".join(found.findings)


def test_a_blank_exposure_summary_column_gives_no_as_of_date_with_the_reason():
    book = without_mandate_date()
    sheet = book["Exposure_Summary"]
    for row in range(2, sheet.max_row + 1):
        sheet.cell(row=row, column=4).value = None
    found = read(saved(book))
    assert found.as_of is None
    assert "no as-of date" in reason(found).lower()


def test_an_unreadable_exposure_summary_date_gives_no_as_of_date_with_the_reason():
    book = without_mandate_date()
    book["Exposure_Summary"]["D3"].value = "end of May"
    found = read(saved(book))
    assert found.as_of is None
    assert "end of May is not a date" in reason(found)


def test_differing_exposure_summary_dates_give_the_reason():
    book = without_mandate_date()
    book["Exposure_Summary"]["D3"].value = "2026-05-28"
    assert "more than one as-of date" in reason(read(saved(book)))


def test_a_template_whose_holdings_detail_has_no_header_is_refused():
    book = load_workbook(BOOKS[0])
    sheet = book["Holdings_Detail"]
    sheet.delete_rows(1)
    for row in sheet.iter_rows():
        for cell in row:
            if isinstance(cell.value, str):
                cell.value = "x"
    with pytest.raises(rp.PortfolioFileError, match="has no header row naming a holding"):
        read(saved(book))


def test_an_ambiguous_exposure_summary_date_gives_no_as_of_date_with_the_reason():
    book = without_mandate_date()
    book["Exposure_Summary"]["D3"].value = "03/04/2026"  # day first or month first
    found = read(saved(book))
    assert found.as_of is None
    assert "no as-of date is read" in reason(found)


def test_a_workbook_without_holdings_detail_is_not_a_template():
    book = load_workbook(BOOKS[0])
    del book["Holdings_Detail"]
    with pytest.raises(rp.PortfolioFileError) as refused:
        read(saved(book))
    assert "Holdings_Detail" not in str(refused.value)


def test_blank_rows_between_the_templates_positions_do_not_end_the_holdings():
    path = BOOKS[0]
    rows, _ = cells(path)
    book = load_workbook(path)
    sheet = book["Holdings_Detail"]
    sheet.insert_rows(4, amount=2)  # two blank rows between the second and third positions
    sheet.insert_rows(7, amount=2)  # and two more further down
    raw = saved(book)
    shifted = [
        r
        for r in load_workbook(io.BytesIO(raw), data_only=True)["Holdings_Detail"].iter_rows(
            min_row=2, values_only=True
        )
        if r[0]
    ]
    assert len(shifted) == len(rows) >= 4
    found = read(raw)
    assert len(found.positions) == len(shifted)
    for position, row in zip(found.positions, shifted, strict=True):
        assert position.par == Decimal(str(row[3]))
        assert position.market_value == Decimal(str(row[4]))
        assert position.weight == Decimal(str(row[5]))
    assert "Below the holdings table" not in reason(found)


@pytest.mark.parametrize("cell", ["K7", "K10", "K3"])
def test_cells_right_of_the_templates_last_header_are_not_read(cell):
    path = BOOKS[0]
    rows, _ = cells(path)
    book = load_workbook(path)
    book["Holdings_Detail"][cell] = "checked"  # right of the last header (J `maturity`)
    found = read(saved(book))
    assert len(found.positions) == len(rows) == 5
    assert [p.borrower for p in found.positions] == [r[0] for r in rows]
    if cell == "K3":
        position, row = found.positions[1], rows[1]
        assert position.par == Decimal(str(row[3]))
        assert position.market_value == Decimal(str(row[4]))
        assert position.weight == Decimal(str(row[5]))
    assert "Below the holdings table" not in reason(found)
