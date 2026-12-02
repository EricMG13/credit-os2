"""Round-4 defects of the workbook budget (`WorkbookBudget`), one probe each at small scale:
H2 elements built by one chunk before they are charged, M1 text pieces undercharged, M2 a
long-formula book refused with the memory message instead of the cell-count message, and
M3 invalid UTF-8 escaping as `ParseError` instead of a `ValueError`."""

from __future__ import annotations

import io
import tracemalloc
import zipfile
from collections.abc import Callable
from xml.etree import ElementTree as ET

import pytest
from openpyxl import Workbook

from deploy_vii import preparation
from deploy_vii.preparation import xlsx_content
from tests.test_preparation_caps import workbook

SLACK = 1024 * 1024


def traced(call: Callable[[], object]) -> tuple[int, BaseException | None]:
    tracemalloc.start()
    try:
        call()
        error: BaseException | None = None
    except Exception as caught:  # noqa: BLE001 - returned for the test to assert on
        error = caught
    finally:
        peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
    return peak, error


@pytest.mark.parametrize(
    ("item", "count"), [("<a/>", 75_000), ("<a b=''/>", 33_000), ("<a>", 60_000)]
)
def test_elements_built_after_one_large_token_are_charged_before_they_are_built(
    monkeypatch, item, count
):
    # A 300 KB comment makes expat defer its reparse, so many chunks' elements are built by one
    # feed; the budget must refuse before they are built, not after.
    limit = 8 * 1024 * 1024
    monkeypatch.setattr(preparation, "MAX_WORK_BYTES", limit)
    close = "</x>" if item != "<a>" else ""
    raw = workbook("", tail=f"<x><!--{'c' * 300_000}-->{item * count}{close}")
    peak, error = traced(lambda: xlsx_content(raw))
    assert isinstance(error, ValueError), error
    assert peak <= limit + SLACK, (peak, limit)


@pytest.mark.parametrize("unit", ["\n", "a\n", "\nab", "\nabc", "\nabcdef"])
def test_newline_split_text_is_charged_for_the_pieces_it_makes(monkeypatch, unit):
    budget_bytes = 2 * 1024 * 1024
    monkeypatch.setattr(preparation, "MAX_WORK_BYTES", budget_bytes)
    n = 2_000_000 // (len(unit.encode()) * 15)
    raw = workbook("", tail="<x>" + unit * n + "</x>")
    budget = preparation.WorkbookBudget()
    peak, error = traced(lambda: xlsx_content(raw, budget))
    assert isinstance(error, ValueError), error
    assert peak <= budget_bytes + SLACK, peak


def test_unbudgeted_pieces_are_not_undercharged(monkeypatch):
    monkeypatch.setattr(preparation, "MAX_WORK_BYTES", 2**30)
    raw = workbook("", tail="<x>" + "\n" * 60_000 + "</x>")
    budget = preparation.WorkbookBudget()
    peak, error = traced(lambda: xlsx_content(raw, budget))
    assert error is None, error
    assert peak <= budget.used, (peak, budget.used)


def _formula_book(cells: int, title: str) -> bytes:
    sheet_book = Workbook()
    sheet = sheet_book.active
    sheet.title = title
    for i in range(cells):
        row, column = divmod(i, 10)
        sheet.cell(
            row=row + 1,
            column=column + 1,
            value=f'=BDP("XS{row + 1:010d} Corp","YAS_ISPREAD_TO_GOVT","YAS_BOND_PX",100)',
        )
    buffer = io.BytesIO()
    sheet_book.save(buffer)
    return buffer.getvalue()


def test_a_long_formula_book_over_the_cell_cap_is_refused_with_the_cell_count(monkeypatch):
    monkeypatch.setattr(preparation, "MAX_CELLS", 20_000)
    monkeypatch.setattr(preparation, "MAX_WORK_BYTES", int(768 * 1024 * 1024 / 10))
    raw = _formula_book(20_001, "Sector RV - Investment Grade EU")
    with pytest.raises(ValueError, match=r"cell count .*limit 20,000") as caught:
        xlsx_content(raw)
    assert "20,001" in str(caught.value)


def test_a_book_at_the_cell_cap_is_not_refused_for_its_cell_tags(monkeypatch):
    monkeypatch.setattr(preparation, "MAX_CELLS", 2_000)
    monkeypatch.setattr(preparation, "MAX_WORK_BYTES", int(768 * 1024 * 1024 / 10))
    extraction = xlsx_content(_formula_book(2_000, "Sector RV - Investment Grade EU"))
    assert len(extraction.spans) == 2_000


def test_invalid_utf8_is_a_value_error_without_a_path():
    good = workbook("<row r='1'><c r='A1' t='inlineStr'><is><t>Issuer XX</t></is></c></row>")
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(good)) as source, zipfile.ZipFile(out, "w") as target:
        for name in source.namelist():
            body = source.read(name)
            target.writestr(
                name, body.replace(b"XX", b"\xff\xfe") if name.endswith("sheet1.xml") else body
            )
    with pytest.raises(ValueError, match="could not be parsed") as caught:
        xlsx_content(out.getvalue())
    assert not isinstance(caught.value, ET.ParseError)
    assert isinstance(caught.value.__cause__, ET.ParseError)
