"""Answer key AK-T1..T5 of `docs/superpowers/specs/2026-12-14-rv-sheet-update.md` sections 4
and 6: the run text of an RV book with a `Loans` sheet (`_workbook_pages`). Expected values are
the spec's literals; the fixture `rv_v4_min` is built here from literals, every name and figure
invented. Implementer MUST NOT edit expected values."""

from __future__ import annotations

import hashlib
import io
import re
import zipfile
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import pytest
from openpyxl import load_workbook
from openpyxl.comments import Comment
from openpyxl.styles import PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.utils.cell import column_index_from_string, coordinate_from_string
from rv_book_workbook import Formula, _patch, write_sheets

from deploy_vii.preparation import xlsx_content
from deploy_workflow.model import handoff

Cells = dict[str, Any]
HEADERS = [
    *("Desk Sector", "Company", "Borrower Name", "Core Business Description", "Industry"),
    *("Sector", "Sub-Group", "Domiciled", "Sponsor", "Private / Public", "Bloomberg ID", "FIGI"),
    *("Loan Type", "Loan Name", "Ranking", "Moody's Rating", "S&P Rating", "Currency"),
    *("Size ($Mn)", "Margin", "Base Rate Index", "Maturity", "Bid", "Ask", "Issue Px"),
    *("Δ 1D", "Δ 1W", "Δ 1M", "Δ 3M", "Δ 6M", "Δ 1YR", "Δ YTD", "Mid YTM", "Mid 3Y DM", "Mid Px"),
    *("Bid-Ask (pts)", "Yrs to Mat", "Issue Date", "Market", "Px vs Issue", "Peer 3Y DM"),
    *("Peer Basis", "DM vs Peer (bp)", "RV Signal"),
]
INDEX_HEADERS = [
    *("Index", "Bucket / Filter", "Index ID", "Members", "Market Value ($Bn)", "Avg Price"),
    *("Spread", "Δ 1D", "Δ 1W", "Δ 1M", "Δ 3M", "Δ 6M", "Δ 1YR", "Δ YTD", "YTW", "YTM", "3Y DM"),
]
NOTES = [
    (
        "Workbook values are raw stored lexemes, not Excel display values. Formula caches may be "
        "absent or stale; no recalculation. Charts, drawings and embedded objects require separate "
        "visual review."
    ),
    "Workbook date system: 1900; date serials are retained without conversion.",
]
DESK_LINE = (
    "Not shown here: the desk sheet's own relative-value columns (Peer 3Y DM, Peer Basis, "
    "DM vs Peer (bp), RV Signal) and every column to their right."
)
TABLE_LINE = "Not shown here: every row below row 14 (below the Index Statistics table)."
NO_TABLE_LINE = "Not shown here: this sheet (no Index Statistics table found)."
COMMENTS = [("L", "AS6", "desk note"), ("L", "C6", "kept note"), ("I", "B18", "screener note")]
AP = 42  # column index of AP: column A is blank, so B is 2 and the 44 headers end at AS


def _base(n: int) -> dict[str, Any]:
    cells = {
        "Desk Sector": "Chemicals", "Company": f"Syn {n}", "Borrower Name": f"Syn {n} Holdco LLC",
        "Core Business Description": "-", "Industry": "Basic Materials", "Sector": "Chemicals",
        "Sub-Group": "Chemicals-Specialty", "Domiciled": "US", "Sponsor": "-",
        "Private / Public": "Private", "Bloomberg ID": f"BL9900{n}", "FIGI": f"BBG0SYNTH00{n}",
        "Loan Type": "-", "Loan Name": f"SYN{n} TL B 1L USD", "Ranking": "1L Gtd Sr. Secd",
        "Moody's Rating": "B2", "S&P Rating": "-", "Currency": "USD", "Size ($Mn)": 432,
        "Margin": 310, "Base Rate Index": "TSFR3M", "Maturity": date(2031, 11, 15), "Bid": 98.25,
        "Ask": 99.25, "Issue Px": 98.25, "Δ 1D": 0, "Δ 1W": 0, "Δ 1M": 0, "Δ 3M": 0, "Δ 6M": "-",
        "Δ 1YR": "-", "Δ YTD": "-", "Mid YTM": 8.11, "Mid 3Y DM": 340, "Mid Px": 98.75,
        "Bid-Ask (pts)": 1, "Yrs to Mat": 4.9, "Issue Date": date(2026, 5, 5),
        "Market": "Secondary",
        "Px vs Issue": 0.5, "Peer 3Y DM": 460, "Peer Basis": "Sector+Rtg (11)",
        "DM vs Peer (bp)": -120, "RV Signal": "RICH",
    }  # fmt: skip
    changes: dict[int, dict[str, Any]] = {
        2: {
            "Moody's Rating": "B1", "S&P Rating": "B+", "Loan Type": "B1", "Sponsor": "Syn Capital",
            "Private / Public": "SYN2 US", "Core Business Description": "Coatings - EMEA",
            "Peer 3Y DM": 210, "DM vs Peer (bp)": 130, "RV Signal": "CHEAP",
        },
        3: {"FIGI": "-", "Bloomberg ID": "-"},
        4: {"FIGI": "-", "Bloomberg ID": "-"},
        5: {
            "Currency": "EUR", "Base Rate Index": "EUR003M", "Moody's Rating": "-",
            "S&P Rating": "-",
        },
        6: {
            "Moody's Rating": None, "S&P Rating": "B", "Loan Name": "-", "Loan Type": "B",
            "Currency": "-", "Peer 3Y DM": "-", "Peer Basis": "-", "DM vs Peer (bp)": "-",
            "RV Signal": "-",
        },
    }  # fmt: skip
    return {**cells, **changes.get(n, {})}


def _address(column: int, row: int) -> str:
    return f"{get_column_letter(column)}{row}"


def loans_cells() -> Cells:
    cells: Cells = {"B1": "Date", "B2": date(2026, 12, 14), "C2": "Colour key"}
    cells |= {"D2": "RICH vs peers", "B3": "LEVERAGED LOANS", "B4": "ISSUER"}
    cells |= {"AP4": "RELATIVE VALUE (vs peers)", "AT5": "Helper 1", "AV5": "Peer Count"}
    cells["AW5"] = "Peer Median"
    for column, header in enumerate(HEADERS, 2):
        cells[_address(column, 5)] = header
    for n in range(1, 7):
        for column, header in enumerate(HEADERS, 2):
            if (value := _base(n)[header]) is not None:
                cells[_address(column, n + 5)] = value
        cells |= {f"AT{n + 5}": 7, f"AV{n + 5}": 11, f"AW{n + 5}": 460}
    return cells


def index_cells() -> Cells:
    cells: Cells = {"B1": "Date", "B2": date(2026, 12, 14), "B5": "Index Statistics"}
    zeros = [0] * 7
    rows: dict[int, list[Any]] = {
        6: INDEX_HEADERS,
        7: ["Global Leveraged Loan Index", "Global Loans", "GLOAN", 1500, 1700, 95.5, 480]
        + [*zeros, 9.1, 8.9, 500],
        8: ["USD Leveraged Loan Index", "All USD Loans", "LOAN", 1100, 1300, 95.25, 470]
        + [*zeros, 9.2, 9, 490],
        9: ["Quality"],
        10: ["BBG US Leveraged Loan Index: Ba", "Ba", "I38940US", 300, 350, 99, 230]
        + [*zeros, 6.5, 6.4, 240],
        11: ["Industry", *["-"] * 16],
        12: ["Other Utility", None, "I39247US", *[0] * 14],
        13: ["No Id Index", "Custom", None, None, 3.1, 98, 300, *zeros, 8.1, 8, 310],
        14: ["Source: Bloomberg US Leveraged Loan Index"],
        16: ["Loan Screener"],
        17: ["Company", "Loan Name", "Sector", "Moody's", "Ranking", "Market", "Bid", "Mid YTM"]
        + ["3Y DM", "Peer 3Y DM", "DM vs Peer", "RV Signal"],
        18: ["Syn 2", "SYN2 TL B 1L USD", "Chemicals", "B1", "1L", "Secondary", 98.25, 8.11]
        + [340, 210, 130, "CHEAP"],
        20: ["Group Relative Value"],
        21: ["Group", "# Cheap", "# Rich", "Avg DM vs Peer", "vs Bench"],
        22: ["Chemicals", 3, 1, 42, -12],
    }
    for row, values in rows.items():
        for column, value in enumerate(values, 2):
            if value is not None:
                cells[_address(column, row)] = value
    return cells


def _grid(cells: Cells) -> list[list[Any]]:
    rows = max(coordinate_from_string(a)[1] for a in cells)
    grid: list[list[Any]] = [[] for _ in range(rows)]
    for address, value in cells.items():
        letters, row = coordinate_from_string(address)
        column = column_index_from_string(letters)
        grid[row - 1] += [None] * (column - len(grid[row - 1]))
        grid[row - 1][column - 1] = value
    return grid


def build(
    tmp: Path,
    *,
    titles: tuple[str, str] = ("Loans", "Index & Sector RV"),
    cells: tuple[Cells, Cells] | None = None,
    comments: list[tuple[str, str, str]] = COMMENTS,
    formulas: dict[str, Formula] | None = None,
) -> bytes:
    path = tmp / "rv_v4_min.xlsx"
    loans, index = titles
    pair = cells or (loans_cells(), index_cells())
    write_sheets(path, {loans: _grid(pair[0]), index: _grid(pair[1])})
    book = load_workbook(path)
    book[index]["B15"].fill = PatternFill("solid", fgColor="FFFF00")
    for role, address, text in comments:
        book[loans if role == "L" else index][address].comment = Comment(text, "Desk")
    book.save(path)
    if formulas:
        _patch(path, {1: formulas})
    return path.read_bytes()


def page_cells(page: str) -> Cells:
    """Address to label of every cell shown on a page."""
    found = {}
    for line in page.splitlines():
        for part in line.split(" | "):
            if match := re.match(r"([A-Z]+\d+)=", part):
                found[match[1]] = part
    return found


def split(address: str) -> tuple[int, int]:
    letters, row = coordinate_from_string(address)
    return column_index_from_string(letters), row


def first_cell_line(lines: list[str]) -> int:
    return next(i for i, line in enumerate(lines) if re.match(r"[A-Z]+\d+=", line))


def comment_text(pages: list[str]) -> str:
    return "\n".join(page for page in pages if page.startswith("Cell comments"))


def rezip(raw: bytes, prefix: str, edit: Callable[[str], str]) -> bytes:
    """The same book with `edit` applied to the text of every part whose name starts `prefix`."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as target, zipfile.ZipFile(io.BytesIO(raw)) as source:
        for item in source.infolist():
            data = source.read(item.filename)
            if item.filename.startswith(prefix):
                data = edit(data.decode("utf-8")).encode("utf-8")
            target.writestr(item, data)
    return out.getvalue()


def damaged(raw: bytes) -> bytes:
    """The same book with each sheet's comments relationship removed."""
    return rezip(
        raw,
        "xl/worksheets/_rels/",
        lambda t: re.sub(r'<Relationship\b[^>]*/comments"[^>]*/>', "", t),
    )


@pytest.fixture
def raw(tmp_path: Path) -> bytes:
    return build(tmp_path)


def test_fixture_loans_row_5_is_as_intended(raw: bytes, tmp_path: Path) -> None:
    sheet = load_workbook(tmp_path / "rv_v4_min.xlsx")["Loans"]
    assert len(HEADERS) == 44
    assert [sheet.cell(5, c).value for c in (2, 41, 42, 43, 44, 45, 46, 47, 48, 49)] == [
        "Desk Sector", "Px vs Issue", "Peer 3Y DM", "Peer Basis", "DM vs Peer (bp)", "RV Signal",
        "Helper 1", None, "Peer Count", "Peer Median",
    ]  # fmt: skip
    assert [sheet[a].value for a in ("AO5", "AP5", "AS5", "AW5", "AP4", "AO6")] == [
        "Px vs Issue", "Peer 3Y DM", "RV Signal", "Peer Median", "RELATIVE VALUE (vs peers)", 0.5,
    ]  # fmt: skip


def test_ak_t1_desk_columns_are_left_out_of_the_loans_page(raw: bytes) -> None:
    page = handoff._workbook_pages(raw)[0]
    shown = page_cells(page)
    assert [a for a in shown if split(a)[0] >= AP and split(a)[1] >= 5] == []
    for text in ("'Sector+Rtg (11)'", "='RICH'", "='CHEAP'"):
        assert text not in page
    assert shown["D2"] == "D2='RICH vs peers'" and shown["AO6"] == "AO6=0.5"
    assert shown["AP4"] == "AP4='RELATIVE VALUE (vs peers)'"
    kept = [a for a in loans_cells() if split(a)[0] < AP and split(a)[1] >= 5]
    assert [a for a in kept if a not in shown] == []
    lines = page.split("\n")
    assert lines[1 : 1 + len(NOTES)] == NOTES and lines[1 + len(NOTES)] == DESK_LINE
    assert lines.count(DESK_LINE) == 1 and first_cell_line(lines) == 2 + len(NOTES)


def test_ak_t1_a_trimmed_and_casefolded_loans_title_is_a_loans_book(tmp_path: Path) -> None:
    page = handoff._workbook_pages(build(tmp_path, titles=(" LOANS ", "Index & Sector RV")))[0]
    assert DESK_LINE in page.split("\n")
    assert [a for a in page_cells(page) if split(a)[0] >= AP and split(a)[1] >= 5] == []


def test_ak_t2_rows_below_the_index_table_are_left_out(raw: bytes) -> None:
    page = handoff._workbook_pages(raw)[1]
    shown = page_cells(page)
    assert shown["B14"] == "B14='Source: Bloomberg US Leveraged Loan Index'"
    assert {split(a)[1] for a in shown} >= set(range(5, 15))
    assert [a for a in shown if split(a)[1] > 14] == []
    for text in ("Loan Screener", "Group Relative Value", "B18=", "B22="):
        assert text not in page
    lines = page.split("\n")
    assert lines.count(TABLE_LINE) == 1 and lines[1 + len(NOTES)] == TABLE_LINE
    assert first_cell_line(lines) == 2 + len(NOTES)


def test_ak_t2_row_15_is_a_stored_styled_empty_cell(raw: bytes) -> None:
    spans = xlsx_content(raw).spans
    found = [s for s in spans if unquote(s.locator).endswith("Index & Sector RV!B15")]
    assert len(found) == 1 and found[0].text == ""


def test_ak_t3_formula_text_and_cache_in_desk_columns_are_not_shown(tmp_path: Path) -> None:
    caches = ["RICH", "CHEAP", "RICH", "RICH", "RICH", "-"]
    formulas = {
        f"AS{row}": Formula(f'IF(AR{row}<0,"ZQ-RICH","ZQ-CHEAP")', cache)
        for row, cache in zip(range(6, 12), caches, strict=True)
    }
    page = handoff._workbook_pages(build(tmp_path, formulas=formulas))[0]
    assert "AS6=" not in page and "ZQ" not in page and "cache=" not in page
    assert [a for a in page_cells(page) if split(a)[0] >= AP and split(a)[1] >= 5] == []
    assert DESK_LINE in page.split("\n")


def test_ak_t3_a_formula_header_is_still_a_desk_header(tmp_path: Path) -> None:
    cells = {a: v for a, v in loans_cells().items() if a not in {"AP5", "AQ5", "AR5", "AS5"}}
    formulas = {"AS5": Formula('"RV Signal"', "RV Signal")}
    loans = {**cells, "AS5": "RV Signal"}
    page = handoff._workbook_pages(
        build(tmp_path, cells=(loans, index_cells()), formulas=formulas)
    )[0]
    shown = page_cells(page)
    assert [a for a in shown if split(a)[0] >= split("AS5")[0] and split(a)[1] >= 5] == []
    assert "AP6" in shown and "AO6" in shown
    line = "Not shown here: the desk sheet's own relative-value columns (RV Signal) and every "
    assert line + "column to their right." in page.split("\n")


def test_ak_t4_a_book_without_a_loans_sheet_is_shown_whole(tmp_path: Path) -> None:
    raw = build(tmp_path, titles=("Loans (old)", "Index & Sector RV"))
    pages = handoff._workbook_pages(raw)
    assert "Not shown here" not in "\n".join(pages)
    for page, cells in ((pages[0], loans_cells()), (pages[1], index_cells())):
        assert [a for a in cells if a not in page_cells(page)] == []
    for _, address, text in COMMENTS:
        assert text in comment_text(pages), address


def test_ak_t4_an_index_sheet_without_index_id_shows_only_its_heading(tmp_path: Path) -> None:
    cells = {**index_cells(), "D6": "Id"}
    page = handoff._workbook_pages(build(tmp_path, cells=(loans_cells(), cells)))[1]
    assert [line for line in page.split("\n") if line] == [
        "Sheet Index & Sector RV", *NOTES, NO_TABLE_LINE,
    ]  # fmt: skip


def test_ak_t4_a_loans_sheet_without_desk_headers_is_unchanged(tmp_path: Path) -> None:
    cells = {a: v for a, v in loans_cells().items() if split(a)[0] < AP}
    page = handoff._workbook_pages(build(tmp_path, cells=(cells, index_cells())))[0]
    assert "Not shown here" not in page
    assert [a for a in cells if a not in page_cells(page)] == []


def test_ak_t5_comments_on_left_out_cells_are_left_out(raw: bytes) -> None:
    pages = handoff._workbook_pages(raw)
    text = comment_text(pages)
    assert "kept note" in text and "desk note" not in text and "screener note" not in text
    assert "Loans C6 by Desk: 'kept note'" in text.split("\n")


def test_ak_t5_a_comment_on_a_left_out_cell_without_a_value_is_left_out(tmp_path: Path) -> None:
    comments = [*COMMENTS, ("L", "AU8", "blank cell note")]
    text = comment_text(handoff._workbook_pages(build(tmp_path, comments=comments)))
    assert "kept note" in text and "blank cell note" not in text


def test_ak_t5_a_loans_book_shows_no_comment_of_an_unresolvable_sheet(tmp_path: Path) -> None:
    loans_pages = handoff._workbook_pages(damaged(build(tmp_path)))
    assert comment_text(loans_pages) == ""


def test_ak_t5_another_book_shows_unresolvable_comments_by_part_name(tmp_path: Path) -> None:
    plain = build(tmp_path, titles=("Loans (old)", "Index & Sector RV"))
    lines = comment_text(handoff._workbook_pages(damaged(plain))).split("\n")
    for text in ("desk note", "kept note", "screener note"):
        assert any(line.endswith(f"by Desk: '{text}'") for line in lines)
    assert not [line for line in lines if line.startswith(("Loans", "Index"))]


def test_ak_t5_a_comment_below_an_empty_table_end_is_left_out(tmp_path: Path) -> None:
    rows = {a: v for a, v in index_cells().items() if split(a)[1] <= 14}
    pages = handoff._workbook_pages(build(tmp_path, cells=(loans_cells(), rows)))
    text = comment_text(pages)
    assert "kept note" in text and "screener note" not in text
    assert "Not shown here" not in pages[1]


def test_ak_t1_wrapped_desk_headers_give_one_exact_line(tmp_path: Path) -> None:
    cells = {**loans_cells(), "AP5": "Peer 3Y\nDM", "AR5": "DM vs Peer\n(bp)"}
    page = handoff._workbook_pages(build(tmp_path, cells=(cells, index_cells())))[0]
    assert page.split("\n").count(DESK_LINE) == 1
    assert page.count("Not shown here") == 1
    assert [a for a in page_cells(page) if split(a)[0] >= AP and split(a)[1] >= 5] == []


LOANS_ONLY = [c for c in COMMENTS if c[0] == "L"]


def desk_header(row: int) -> Cells:
    """A desk header row at `row` (AP to AS) and one data row under it, with invented values."""
    cells: Cells = {"B1": "Date", "B2": date(2026, 12, 14), f"B{row}": "Desk Sector"}
    cells |= {f"AO{row}": "Px vs Issue", f"B{row + 1}": "Chemicals", f"AO{row + 1}": 0.5}
    for column, header in enumerate(HEADERS[-4:], AP):
        cells[_address(column, row)] = header
        cells[_address(column, row + 1)] = f"v{column}"
    return cells


def index_table(row: int) -> Cells:
    """An index table whose header is on `row`, two data rows, and a note two rows below."""
    cells: Cells = {"B1": "Date", "B2": date(2026, 12, 14)}
    for column, header in enumerate(INDEX_HEADERS, 2):
        cells[_address(column, row)] = header
    cells |= {f"B{row + 1}": "Global Leveraged Loan Index", f"D{row + 1}": "GLOAN"}
    cells |= {f"B{row + 2}": "USD Leveraged Loan Index", f"D{row + 2}": "LOAN"}
    cells[f"B{row + 4}"] = "Source: below the table"
    return cells


def test_ak_t2_no_index_table_in_the_first_50_sheet_rows_leaves_the_sheet_out(
    tmp_path: Path,
) -> None:
    moved = {
        _address(column_index_from_string(coordinate_from_string(a)[0]), split(a)[1] - 15): v
        for a, v in index_cells().items()
        if 16 <= split(a)[1] <= 22
    }
    late = {_address(column, 60): header for column, header in enumerate(INDEX_HEADERS, 2)}
    cells = {**moved, **late}
    page = handoff._workbook_pages(
        build(tmp_path, cells=(loans_cells(), cells), comments=LOANS_ONLY)
    )[1]
    assert [line for line in page.split("\n") if line] == [
        "Sheet Index & Sector RV", *NOTES, NO_TABLE_LINE,
    ]  # fmt: skip


def test_ak_t3_a_desk_header_beyond_sheet_row_50_is_not_found(tmp_path: Path) -> None:
    cells = {a: v for a, v in loans_cells().items() if split(a)[0] < AP}
    cells |= {"AS55": "RV Signal", "AS56": "RICH"}
    page = handoff._workbook_pages(
        build(tmp_path, cells=(cells, index_cells()), comments=LOANS_ONLY)
    )[0]
    assert "Not shown here" not in page
    assert [a for a in cells if a not in page_cells(page)] == []


def test_ak_t3_a_desk_header_on_sheet_row_50_is_found(tmp_path: Path) -> None:
    page = handoff._workbook_pages(
        build(tmp_path, cells=(desk_header(50), index_cells()), comments=LOANS_ONLY)
    )[0]
    assert "Not shown here: the desk sheet's own relative-value columns (" in page
    assert [a for a in page_cells(page) if split(a)[0] >= AP and split(a)[1] >= 50] == []
    assert "AO51" in page_cells(page)


def test_ak_t3_a_desk_header_on_sheet_row_51_is_not_found(tmp_path: Path) -> None:
    page = handoff._workbook_pages(
        build(tmp_path, cells=(desk_header(51), index_cells()), comments=LOANS_ONLY)
    )[0]
    assert "Not shown here" not in page
    assert "AS51" in page_cells(page) and "AS52" in page_cells(page)


def test_ak_t3_an_index_header_on_sheet_row_50_is_found(tmp_path: Path) -> None:
    page = handoff._workbook_pages(
        build(tmp_path, cells=(loans_cells(), index_table(50)), comments=LOANS_ONLY)
    )[1]
    shown = page_cells(page)
    assert {"B50", "B51", "B52"} <= set(shown) and "B54" not in shown
    assert "Not shown here: every row below row 52 (below the Index Statistics table)." in page


def test_ak_t3_an_index_header_on_sheet_row_51_is_not_found(tmp_path: Path) -> None:
    page = handoff._workbook_pages(
        build(tmp_path, cells=(loans_cells(), index_table(51)), comments=LOANS_ONLY)
    )[1]
    assert [line for line in page.split("\n") if line] == [
        "Sheet Index & Sector RV", *NOTES, NO_TABLE_LINE,
    ]  # fmt: skip


def test_ak_t5_a_comment_on_row_0_is_left_out(tmp_path: Path) -> None:
    raw = rezip(build(tmp_path), "xl/comments", lambda t: t.replace('ref="AS6"', 'ref="AS0"'))
    assert b'ref="AS0"' in zipfile.ZipFile(io.BytesIO(raw)).read("xl/comments/comment1.xml")
    text = comment_text(handoff._workbook_pages(raw))
    assert "kept note" in text and "desk note" not in text


def test_ak_t3_a_zero_padded_desk_cell_reference_is_still_a_desk_column(tmp_path: Path) -> None:
    def pad(text: str) -> str:
        return text.replace('r="AP5"', 'r="AP05"').replace('r="AP6"', 'r="AP06"')

    raw = rezip(build(tmp_path), "xl/worksheets/sheet1.xml", pad)
    sheet = zipfile.ZipFile(io.BytesIO(raw)).read("xl/worksheets/sheet1.xml").decode("utf-8")
    assert 'r="AP05"' in sheet and 'r="AP06"' in sheet
    assert 'r="AP5"' not in sheet and 'r="AP6"' not in sheet
    page = handoff._workbook_pages(raw)[0]
    shown = page_cells(page)
    assert page.split("\n").count(DESK_LINE) == 1
    assert [a for a in shown if split(a)[0] >= AP and split(a)[1] >= 5] == []
    assert "AO6" in shown


def test_ak_t2_the_line_names_the_last_row_of_a_two_row_run(tmp_path: Path) -> None:
    cells: Cells = {_address(c, 6): header for c, header in enumerate(INDEX_HEADERS, 2)}
    cells |= {"B7": "Global Leveraged Loan Index", "D7": "GLOAN", "B10": "Source: below"}
    page = handoff._workbook_pages(
        build(tmp_path, cells=(loans_cells(), cells), comments=LOANS_ONLY)
    )[1]
    shown = page_cells(page)
    assert {"B6", "B7"} <= set(shown) and [a for a in shown if split(a)[1] > 7] == []
    assert "Not shown here: every row below row 7 (below the Index Statistics table)." in page


def test_ak_t2_a_header_row_of_only_index_and_index_id_is_a_table(tmp_path: Path) -> None:
    cells: Cells = {"B6": "Index", "D6": "Index ID", "B7": "Global Loans", "D7": "GLOAN"}
    cells |= {"B8": "USD Loans", "D8": "LOAN", "B11": "Source: below"}
    page = handoff._workbook_pages(
        build(tmp_path, cells=(loans_cells(), cells), comments=LOANS_ONLY)
    )[1]
    shown = page_cells(page)
    assert {"B6", "D6", "B7", "B8"} <= set(shown) and [a for a in shown if split(a)[1] > 8] == []
    assert "Not shown here: every row below row 8 (below the Index Statistics table)." in page
    assert NO_TABLE_LINE not in page


def test_ak_t3_a_sheet_before_loans_does_not_stop_the_later_pages(tmp_path: Path) -> None:
    notes: Cells = {"A1": "Memo", "B2": "Prepared by desk", "C9": 12, "D20": "Last line"}
    path = tmp_path / "rv_three.xlsx"
    write_sheets(
        path,
        {
            "Notes": _grid(notes),
            "Loans": _grid(loans_cells()),
            "Index & Sector RV": _grid(index_cells()),
        },
    )
    pages = handoff._workbook_pages(path.read_bytes())
    assert "Not shown here" not in pages[0]
    assert set(page_cells(pages[0])) == set(notes)
    assert DESK_LINE in pages[1].split("\n")
    assert [a for a in page_cells(pages[1]) if split(a)[0] >= AP and split(a)[1] >= 5] == []
    assert TABLE_LINE in pages[2].split("\n")
    assert [a for a in page_cells(pages[2]) if split(a)[1] > 14] == []


def desk_line(*names: str) -> str:
    return (
        "Not shown here: the desk sheet's own relative-value columns ("
        + ", ".join(names)
        + ") and every column to their right."
    )


def loans_page(tmp: Path, cells: Cells) -> str:
    return handoff._workbook_pages(build(tmp, cells=(cells, index_cells())))[0]


def cut_from(page: str, address: str) -> list[str]:
    column, row = split(address)
    return [a for a in page_cells(page) if split(a)[0] >= column and split(a)[1] >= row]


@pytest.mark.parametrize("key", ["C2", "AS4", "AX2"])
def test_ak_t2_a_key_cell_above_the_header_does_not_move_the_cut(tmp_path: Path, key: str) -> None:
    page = loans_page(tmp_path, {**loans_cells(), key: "RV Signal"})
    shown = page_cells(page)
    assert [a for a in shown if split(a)[0] >= AP and split(a)[1] >= 5] == []
    assert page.split("\n").count(DESK_LINE) == 1 and page.count("Not shown here") == 1
    assert key in shown and "B2" in shown and "C6" in shown and "AO6" in shown


@pytest.mark.parametrize(
    ("key", "names"),
    [("RV Signal", "RV Signal"), ("DM vs Peer (bps)", "DM vs Peer (bps), RV Signal")],
)
def test_ak_t2_a_tie_cuts_from_the_first_row_and_leftmost_header(
    tmp_path: Path, key: str, names: str
) -> None:
    cells = {a: v for a, v in loans_cells().items() if a not in {"AP5", "AQ5", "AR5"}}
    page = loans_page(tmp_path, {**cells, "AX2": key})
    assert desk_line(names) in page.split("\n") and page.count("Not shown here") == 1
    shown = page_cells(page)
    assert cut_from(page, "AS2") == []
    assert "AP4" in shown and "AP6" in shown


@pytest.mark.parametrize(
    ("address", "header", "names"),
    [
        ("AR5", "DM vs Peer (bps)", "Peer 3Y DM, Peer Basis, DM vs Peer (bps), RV Signal"),
        ("AP5", "Peer 3Y DM (bp)", "Peer 3Y DM (bp), Peer Basis, DM vs Peer (bp), RV Signal"),
        ("AP5", "Peer 3Y DM bps", "Peer 3Y DM bps, Peer Basis, DM vs Peer (bp), RV Signal"),
        ("AQ5", "Basis", "Peer 3Y DM, DM vs Peer (bp), RV Signal"),
    ],
)
def test_ak_t1_a_unit_word_or_a_renamed_header_still_cuts(
    tmp_path: Path, address: str, header: str, names: str
) -> None:
    page = loans_page(tmp_path, {**loans_cells(), address: header})
    assert page.split("\n").count(desk_line(names)) == 1 and page.count("Not shown here") == 1
    assert cut_from(page, "AP5") == [] and "AO6" in page_cells(page)


def test_ak_t1_a_near_miss_text_is_not_a_desk_header(tmp_path: Path) -> None:
    cells = {a: v for a, v in loans_cells().items() if split(a)[0] < AP}
    cells["C2"] = "RV Signal notes for desk"
    page = loans_page(tmp_path, cells)
    assert "Not shown here" not in page
    assert [a for a in cells if a not in page_cells(page)] == []


# sha256 of the ordinary v4 Loans page text, taken from 876c4fdcf before the rule was tightened
LOANS_PAGE_SHA256 = "259336ef4fce83274aad9b0562b45fc8036d8379b580a0502d24751cdb484e4a"


def test_ak_t1_the_ordinary_loans_page_text_is_unchanged(raw: bytes) -> None:
    digest = hashlib.sha256(handoff._workbook_pages(raw)[0].encode()).hexdigest()
    assert digest == LOANS_PAGE_SHA256
