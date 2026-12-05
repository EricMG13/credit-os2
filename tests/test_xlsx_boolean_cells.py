"""A TRUE/FALSE cell (`t="b"`, stored 1 or 0) is never read as a number (D-ENG1-010): every
reader of a workbook cell takes it as the word Excel shows. Every workbook here is SYNTHETIC;
expected values are literals written by hand. Offline only."""

from __future__ import annotations

import io
import zipfile
from datetime import UTC, date, datetime

from openpyxl import Workbook  # type: ignore[import-untyped]

from deploy_vii.inputs import portfolio_export as pe
from deploy_vii.inputs.rv_quotes import COLUMNS, validate_rv_bytes
from deploy_workflow import credit_snapshot as snapshot
from deploy_workflow import reference_portfolios as rp
from deploy_workflow.rv_book import ISSUER_HEADERS, RvValue, parse_rv_book
from tools import synthetic_portfolio_exports as synth

AT = datetime(2026, 6, 27, 9, 0, tzinfo=UTC)


def book(title: str, rows: list[list[object]]) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = title
    for row in rows:
        sheet.append(row)
    out = io.BytesIO()
    workbook.save(out)
    return out.getvalue()


def test_a_true_bid_in_the_export_is_reported_by_column_and_row_and_prices_nothing():
    # The clean export's first holding (sheet row 2, par 20,000,000, bid 99.5, ask 100.5) with
    # its bid set to TRUE. Read as 1, its mid would be 50.75; instead it has no price, and the
    # other six keep theirs: 100,000,000 - 20,000,000 at mid 100 = 80,000,000.
    spec = synth.clean()
    row = list(spec.holdings[0])
    row[synth.HOLDING_HEADER.index("Bid")] = True
    spec.holdings[0] = row
    report = pe.validate_export(synth.files(spec), run_date=date(2025, 3, 31))
    named = [(i.file, i.sheet, i.cell, i.problem) for i in report.issues if i.cell == "Bid"]
    assert named == [
        (
            synth.HOLDINGS,
            "Holdings",
            "Bid",
            "Bid cannot be read as a number or date with its unit on row 2; not coerced",
        )
    ]
    assert "positions with no price: 1, par 20,000,000" in report.recomputed
    assert "market value at mid of the 6 priced positions: 80,000,000" in report.recomputed


def test_the_rv_book_keeps_a_boolean_in_a_numeric_column_as_its_word():
    sample = {"Company": "Acme", "Borrower Name": "Acme Holdings Inc", "Bid": True, "Ask": False}
    header = ["Bloomberg ID" if name == "Bloomberg" else name for name in ISSUER_HEADERS]
    raw = book("tab", [header, [sample.get(name) for name in header]])
    row = parse_rv_book(raw, read_at=AT).tab("tab").rows[0]
    assert row.values["Bid"] == RvValue(None, token="TRUE")
    assert row.values["Ask"] == RvValue(None, token="FALSE")


def test_a_portfolio_workbook_does_not_take_a_boolean_for_a_figure():
    raw = book("Holdings", [["Name", "Par", "Bid", "Ask", "Rating"], ["Aster", 5, True, 99, "B2"]])
    portfolio = rp.read_portfolio_files({"mine.xlsx": raw}, name="mine", stored_at=AT)
    (position,) = portfolio.positions
    assert position.bid is None
    assert "unreadable:bid" in position.flags


def saved_formula(raw: bytes, address: str) -> bytes:
    """`raw` with the boolean cell at `address` turned into a formula that saved TRUE."""
    plain = f'<c r="{address}" t="b"><v>1</v></c>'
    formula = f'<c r="{address}" t="b"><f>1=1</f><v>1</v></c>'
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw)) as source, zipfile.ZipFile(out, "w") as target:
        for name in source.namelist():
            data = source.read(name)
            if name == "xl/worksheets/sheet1.xml":
                assert plain.encode() in data
                data = data.replace(plain.encode(), formula.encode())
            target.writestr(name, data)
    return out.getvalue()


def test_a_formula_that_saved_a_boolean_reads_as_its_word_where_saved_values_are_read():
    raw = saved_formula(book("tab", [["h"], [True]]), "A2")
    with pe.reading(cached_formulas=True):
        rows = pe.sheet_rows(raw, "tab")
    assert rows is not None
    cell = rows[1][1][0]
    assert (cell.text, cell.numeric, cell.formula) == ("TRUE", False, True)


def test_the_credit_snapshot_market_sheet_reads_a_boolean_as_its_word():
    raw = book("RV", [["Company", "FIGI", "Bloomberg ID", "Margin"], ["Acme", "F", "B", True]])
    ((tab, rows),) = snapshot._source_rows(raw)
    sheet = snapshot.market_sheet("rv.xlsx", "0" * 64, rows, tab=tab)
    assert sheet is not None
    assert sheet.rows[0].cells["Margin"] == "TRUE"


def test_rv_quotes_refuses_a_boolean_level_naming_the_cell():
    # The template's columns, price in G; TRUE is stored as 1, a price above zero.
    quote = {
        "provider": "Dealer A",
        "as_of": "2026-10-30",
        "issuer": "Example Issuer",
        "facility_id": "TLB-2030",
        "instrument": "Term Loan B due 2030",
        "quote_kind": "observed",
        "price": True,
        "currency": "USD",
    }
    raw = book("rv_quotes", [list(COLUMNS), [quote.get(name) for name in COLUMNS]])
    result = validate_rv_bytes("quotes.xlsx", raw)
    cell = f"{'ABCDEFGHIJKLMNOP'[COLUMNS.index('price')]}2"
    assert [(i.cell, i.problem) for i in result.issues] == [(cell, "price 'TRUE' is not a number")]
