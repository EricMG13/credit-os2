"""Test-time builder of the synthetic RV book workbook (S4 answer keys).

One sheet per `tests/fixtures/market-data/*.csv` (title = file stem, sorted by file name), the
header row as written, numbers as numeric cells, a `dd-Mon-yy` maturity as a real date cell
(number format `dd-mmm-yy`, year 20yy), every dirty token as written (`#N/A N/A` and
`#N/A Field Not Applicable` as text, `#NAME?` as an error-typed cell, as Excel writes it).

The builder writes only to the path it is given and never reads production code: an expected
value is never computed by it.

Conventions (rows and headers):
- `data_row_index` counts data rows from 0 (0 is the sheet's row 2).
- Headers in `extra_columns` keys' inner dicts and in `edits` keys are the CSV's own text,
  before any `rename`; `rename` is applied last, to the header row of the table.
"""

from __future__ import annotations

import csv
import re
import zipfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from functools import partial
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from openpyxl import Workbook
from openpyxl.cell.cell import ERROR_CODES
from openpyxl.utils import get_column_letter
from openpyxl.utils.datetime import to_excel

FIXTURES = Path(__file__).parent / "fixtures" / "market-data"
DATE_FORMAT = "dd-mmm-yy"
LAYOUT_OPTIONS = ("stack_block", "side_block")
_PLAIN = re.compile(r"-?\d+(?:\.\d+)?")
_MATURITY = re.compile(r"\d{2}-[A-Za-z]{3}-\d{2}")
_CELL = re.compile(r'<c r="([A-Z]+[0-9]+)"((?: [A-Za-z]+="[^"]*")*)(?:/>|>.*?</c>)', re.DOTALL)

Cells = dict[tuple[int, int], Any]


@dataclass(frozen=True)
class Formula:
    """A formula cell: its text and the value saved with it (a str, number or date; a str that is
    an Excel error code is saved as an error-typed value)."""

    text: str
    saved: Any


@dataclass(frozen=True)
class Num:
    """A number written with exactly this lexeme (openpyxl would round a float to 16 digits)."""

    text: str

    @property
    def value(self) -> int | float:
        return float(self.text) if "." in self.text else int(self.text)


def csv_table(stem: str) -> list[list[str]]:
    """The fixture `<stem>.csv` as written: the header row, then the data rows."""
    with (FIXTURES / f"{stem}.csv").open(encoding="utf-8", newline="") as handle:
        return [list(row) for row in csv.reader(handle)]


def stems() -> list[str]:
    """The fixture stems in file-name order, the order of the workbook's sheets."""
    return [path.stem for path in sorted(FIXTURES.glob("*.csv"), key=lambda path: path.name)]


def _typed(text: str) -> Any:
    if text == "":
        return None
    if _MATURITY.fullmatch(text):
        return datetime.strptime(text, "%d-%b-%y").date()
    if _PLAIN.fullmatch(text):
        return Num(text)
    return text


def _table_cells(stem: str) -> tuple[Cells, int, int]:
    """The sheet's cells by (row, column) and its data row count and column count."""
    rows = csv_table(stem)
    cells: Cells = {}
    for number, row in enumerate(rows, 1):
        for column, text in enumerate(row, 1):
            value = text if number == 1 else _typed(text)
            if value is not None:
                cells[number, column] = value
    return cells, len(rows) - 1, len(rows[0])


def _norm(value: Any) -> Any:
    """A plain int or float given by a test becomes a `Num` with its shortest lexeme."""
    if isinstance(value, int | float) and not isinstance(value, bool):
        return Num(repr(value))
    return value


def _wrap(value: Any) -> Formula:
    if isinstance(value, date):
        serial = int(to_excel(value))
        return Formula(f"{serial}+0", value)
    if isinstance(value, str):
        return Formula('"' + value.replace('"', '""') + '"&""', value)
    return Formula(f"{value.text if isinstance(value, Num) else value}+0", value)


def _place(cells: Cells, block: Cells, *, row: int, column: int) -> None:
    for (r, c), value in block.items():
        cells[r - 1 + row, c - 1 + column] = value


def _with_options(
    stem: str, cells: Cells, size: tuple[int, int], options: Mapping[str, Any]
) -> Cells:
    """The table's `cells` with its stacked and side blocks placed. The table spans `size` =
    (data rows, columns)."""
    rows, width = size
    out = dict(cells)
    stack = options.get("stack_block", {})
    side = options.get("side_block", {})
    if stem in stack:
        block_stem, gap = stack[stem]
        block, _, _ = _table_cells(block_stem)
        _place(out, block, row=rows + 2 + gap, column=1)
    if stem in side:
        block, _, _ = _table_cells(side[stem])
        _place(out, block, row=1, column=width + 2)
    return out


def _edit_table(
    cells: Cells,
    width: int,
    extra: Mapping[str, Mapping[int, Any]] | None,
    edits: Mapping[tuple[int, str], Any] | None,
) -> tuple[Cells, int, dict[str, int]]:
    """Apply `extra_columns` (appended right of the table) and `edits`; return the new cells, the
    table's width and the header columns."""
    named = {cells[1, column]: column for column in range(1, width + 1)}
    for header, by_row in (extra or {}).items():
        width += 1
        named[header] = width
        cells[1, width] = header
        for index, value in by_row.items():
            cells[index + 2, width] = _norm(value)
    for (index, header), value in (edits or {}).items():
        if header not in named:
            raise KeyError(f"no column {header!r}")
        cells[index + 2, named[header]] = _norm(value)
    return cells, width, named


def build_rv_book(
    path: Path,
    *,
    formula_sheets: Sequence[str] = (),
    rename: Mapping[str, Mapping[str, str]] | None = None,
    extra_columns: Mapping[str, Mapping[str, Mapping[int, Any]]] | None = None,
    edits: Mapping[str, Mapping[tuple[int, str], Any]] | None = None,
    **layout: Any,
) -> Path:
    """Build the workbook at `path` (a path under the test's tmp_path) and return it.

    `formula_sheets`: every data cell of those tables is rewritten as a formula carrying its saved
    value. `rename={sheet: {old: new}}`: renamed headers. `extra_columns={sheet: {header:
    {data_row_index: value}}}`: columns appended to a table. `edits={sheet: {(data_row_index,
    header): value}}`: overwritten cells; a value may be a `Formula`, or the text `#NAME?` (an
    error-typed cell). `layout`: `stack_block={sheet: (block_sheet, gap_rows)}` places the block's
    rows under the table after 0 or 1 blank rows; `side_block={sheet: block_sheet}` places it
    right of the table after one blank column, its header on the table's header row.
    """
    unknown = set(layout) - set(LAYOUT_OPTIONS)
    if unknown:
        raise TypeError(f"unknown layout options {sorted(unknown)}")
    workbook = Workbook()
    workbook.remove(workbook.active)
    patches: dict[int, dict[str, Formula | Num]] = {}
    for index, stem in enumerate(stems(), 1):
        cells, rows, width = _table_cells(stem)
        cells, width, headers = _edit_table(
            cells, width, (extra_columns or {}).get(stem), (edits or {}).get(stem)
        )
        for old, new in (rename or {}).get(stem, {}).items():
            cells[1, headers[old]] = new
        marked = {
            (r, c): _wrap(v)
            for (r, c), v in cells.items()
            if stem in formula_sheets and 2 <= r <= rows + 1 and not isinstance(v, Formula)
        }
        cells.update(marked)
        cells = _with_options(stem, cells, (rows, width), layout)
        sheet = workbook.create_sheet(stem)
        for (r, c), value in cells.items():
            _write(sheet, r, c, value, patches.setdefault(index, {}))
    workbook.save(str(path))
    _patch(path, patches)
    return path


def _write(
    sheet: Any, row: int, column: int, value: Any, patches: dict[str, Formula | Num]
) -> None:
    shown = value.saved if isinstance(value, Formula) else value
    cell = sheet.cell(
        row=row, column=column, value=shown.value if isinstance(shown, Num) else shown
    )
    if isinstance(shown, date):
        cell.number_format = DATE_FORMAT
    if isinstance(value, Formula | Num):
        patches[f"{get_column_letter(column)}{row}"] = value


def _formula_cell(ref: str, attrs: str, formula: Formula) -> str:
    kept = re.sub(r' t="[^"]*"', "", attrs)
    saved = formula.saved
    if isinstance(saved, str):
        kind = "e" if saved in ERROR_CODES else "str"
        value = escape(saved)
    elif isinstance(saved, date):
        kind, value = "n", str(int(to_excel(saved)))
    else:
        kind, value = "n", saved.text if isinstance(saved, Num) else repr(saved)
    return f'<c r="{ref}"{kept} t="{kind}"><f>{escape(formula.text)}</f><v>{value}</v></c>'


def _patch(path: Path, patches: Mapping[int, Mapping[str, Formula | Num]]) -> None:
    """Rewrite the saved workbook: a formula cell as `<f>` with its saved `<v>`, a number with
    exactly its lexeme."""
    members = {f"xl/worksheets/sheet{index}.xml": found for index, found in patches.items()}
    with zipfile.ZipFile(path) as source:
        parts = {item: source.read(item.filename) for item in source.infolist()}
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as target:
        for item, data in parts.items():
            found = members.get(item.filename)
            if found:
                text = data.decode("utf-8")
                text = _CELL.sub(partial(_swap, found), text)
                data = text.encode("utf-8")
            target.writestr(item, data)


def _swap(patches: Mapping[str, Formula | Num], match: re.Match[str]) -> str:
    patch = patches.get(match.group(1))
    if patch is None:
        return match.group(0)
    if isinstance(patch, Num):
        return re.sub(r"<v>[^<]*</v>", f"<v>{patch.text}</v>", match.group(0))
    return _formula_cell(match.group(1), match.group(2), patch)
