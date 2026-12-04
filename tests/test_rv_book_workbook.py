"""Self-test of the test-time RV book builder (tests/rv_book_workbook.py), read back through the
repository's own xlsx reader. It checks the helper, not any S4 production module."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from rv_book_workbook import Formula, build_rv_book, csv_table, stems

from deploy_vii.inputs import portfolio_export as pe


def _rows(path: Path, sheet: str, *, cached: bool = True) -> dict[int, list[pe.Cell]]:
    raw = path.read_bytes()
    with pe.reading(cached_formulas=cached):
        return dict(pe.sheet_rows(raw, sheet, exact=True) or [])


def test_one_sheet_per_csv_in_file_name_order_with_the_header_as_written(tmp_path: Path):
    path = build_rv_book(tmp_path / "book.xlsx")
    raw = path.read_bytes()
    with pe.reading(cached_formulas=True):
        assert tuple(pe.book(raw).sheets) == tuple(stems())
    header = csv_table("software")[0]
    assert [cell.text for cell in _rows(path, "software")[1]] == header


def test_numbers_dates_and_dirty_tokens_are_typed_as_excel_writes_them(tmp_path: Path):
    path = build_rv_book(tmp_path / "book.xlsx")
    first = _rows(path, "software")[2]
    assert (first[11].text, first[11].numeric) == ("2700", True)  # Size
    assert first[13].date_format and first[13].numeric
    assert pe.read_date(first[13]) == date(2028, 2, 14)
    telecoms = csv_table("telecoms")
    column = telecoms[0].index("Δ 1M")
    row = next(i for i, r in enumerate(telecoms) if r[0] == "Amber Forge")
    cell = _rows(path, "telecoms")[row + 1][column]
    assert (cell.text, cell.numeric) == ("#N/A N/A", False)
    healthcare = _rows(path, "healthcare")
    assert any(cell.text == "#NAME?" for cells in healthcare.values() for cell in cells)


def test_a_formula_sheet_carries_formulas_with_their_saved_values(tmp_path: Path):
    plain = build_rv_book(tmp_path / "plain.xlsx")
    path = build_rv_book(tmp_path / "formulas.xlsx", formula_sheets=("software",))
    assert _rows(path, "software") == {
        number: [cell if number == 1 or not cell.text else _as_formula(cell) for cell in cells]
        for number, cells in _rows(plain, "software").items()
    }
    assert b"<f>" in _member(path, "xl/worksheets/sheet10.xml")
    assert b"<f>" not in _member(path, "xl/worksheets/sheet1.xml")


def _as_formula(cell: pe.Cell) -> pe.Cell:
    return pe.Cell(cell.text, cell.numeric, cell.date_format, cell.percent_format, False, True)


def _member(path: Path, name: str) -> bytes:
    import zipfile

    with zipfile.ZipFile(path) as archive:
        return archive.read(name)


def test_an_edited_cell_can_be_an_error_typed_cell_or_a_formula_saving_an_error(tmp_path: Path):
    path = build_rv_book(
        tmp_path / "book.xlsx",
        edits={
            "software": {
                (0, "Δ 1D"): "#NAME?",
                (1, "Δ 1D"): Formula("NA()", "#N/A"),
            }
        },
    )
    sheet = _member(path, "xl/worksheets/sheet10.xml").decode()
    assert '<c r="Q2" t="e"><v>#NAME?</v></c>' in sheet
    assert '<c r="Q3" t="e"><f>NA()</f><v>#N/A</v></c>' in sheet
    rows = _rows(path, "software")
    assert (rows[2][16].text, rows[3][16].text, rows[3][16].formula) == ("#NAME?", "#N/A", True)


def test_rename_and_extra_columns_and_edits(tmp_path: Path):
    path = build_rv_book(
        tmp_path / "book.xlsx",
        rename={"software": {"Mid 3Y DM": "3Y DM"}},
        extra_columns={"software": {"BICS_LEVEL_1_SECTOR_NAME": {0: "Financials"}}},
        edits={"telecoms": {(0, "Bid"): 12.5}},
    )
    software = _rows(path, "software")
    header = [cell.text for cell in software[1]]
    assert header[-2:] == ["3Y DM", "BICS_LEVEL_1_SECTOR_NAME"]
    assert software[2][25].text == "Financials"
    assert len(software[3]) == 25  # blank elsewhere: the row ends at its last cell
    assert _rows(path, "telecoms")[2][14].text == "12.5"


def test_a_stacked_block_sits_under_the_table_after_the_gap(tmp_path: Path):
    for gap in (0, 1):
        path = build_rv_book(
            tmp_path / f"stack{gap}.xlsx",
            stack_block={"software": ("software-ratings-average", gap)},
        )
        rows = _rows(path, "software")
        top = 81 + gap + 1  # the table's last row is 81
        assert [c.text for c in rows[top]][:2] == ["Rating", "# Issuers"]
        assert gap == 0 or 82 not in rows
        assert rows[top + 1][0].text == "Ba2"


def test_a_side_block_sits_right_of_the_table_after_one_blank_column(tmp_path: Path):
    path = build_rv_book(
        tmp_path / "side.xlsx", side_block={"software": "software-ratings-average"}
    )
    rows = _rows(path, "software")
    assert [c.text for c in rows[1]][26:28] == ["Rating", "# Issuers"]
    assert rows[1][25].text == ""
    assert rows[2][26].text == "Ba2"
    assert rows[10][26].text == "WR"
    assert 11 in rows and rows[11][0].text == csv_table("software")[10][0]


def test_a_number_is_stored_with_the_csv_lexeme(tmp_path: Path):
    path = build_rv_book(tmp_path / "book.xlsx")
    table = csv_table("software")
    rows = _rows(path, "software")
    column = table[0].index("Mid YTM")
    for index, line in enumerate(table[1:], 2):
        assert float(rows[index][column].text) == float(line[column])
    assert any(line[column] == "8.3" for line in table[1:])
    assert {rows[i][column].text for i in rows if i > 1} >= {"8.3"}
