"""What a model may read of the desk's relative-value (RV) book.

In a workbook with a `Loans` sheet, the run text leaves out three things the desk keeps for
itself (D1055, D1071, docs/rulings/2026-12-14-rv-sheet-update.md): the `Loans` sheet's own
relative-value columns (from the fullest desk header row among rows 1 to 50, cut at its leftmost
desk header) and every column to their right, the rows of the `Index & Sector RV`
sheet below its Index Statistics table, and any cell comment on a cell left out. When the rule
cannot find where to cut: a `Loans` sheet with no desk header row has nothing left out, and an
index sheet with no index table header is left out whole.

IQ attachments apply the desk column cut to every row and withhold the entire extract when the
desk columns cannot be identified.

Pure: the input is what `xlsx_content` returned; nothing is read, logged or written. A workbook
with no `Loans` sheet gets an empty mapping and its text is unchanged. In a `Loans` book every
`Loans` and index sheet has an entry, so the mapping itself says the book is one; an entry
with no line is a sheet whose page has nothing to say, though it may still leave out cells
(rows below an index table with nothing under it, so comments there stay out).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from urllib.parse import unquote

from deploy_vii.contracts import Coverage, Span
from deploy_workflow.sector_rv_refresh import HEADER_SEARCH_ROWS, LOANS_SHEET

INDEX_SHEET = "index & sector rv"
_DESK_FIELDS = r"(?:peer 3y dm|peer basis|dm vs peer|rv signal)"
DESK_HEADER = re.compile(_DESK_FIELDS + r"(?: ?\(bps?\)| bps?)?")
DESK_FIELD_REFERENCE = re.compile(_DESK_FIELDS, re.IGNORECASE)
UNVERIFIED_DESK_HEADERS = (
    "Not shown here: this workbook extract is withheld because desk headers could not be verified."
)
_ADDRESS = re.compile(r"([A-Za-z]{1,3})(0{0,6}[1-9][0-9]{0,6})")


@dataclass(frozen=True)
class Omission:
    """The cells of one sheet left out of its page, and the one line that says so (or None)."""

    line: str | None = None
    everything: bool = False
    rows_from: int | None = None
    columns: int = 0
    rows_after: int | None = None

    def leaves_out(self, address: str) -> bool:
        """Whether the cell at `address` is left out; an address that is not one cell is."""
        cell = _ADDRESS.fullmatch(address)
        if not (self.everything or self.rows_from is not None or self.rows_after is not None):
            return False
        if cell is None or self.everything:
            return True
        column, row = _column(cell[1]), int(cell[2])
        if self.rows_after is not None and row > self.rows_after:
            return True
        return self.rows_from is not None and row >= self.rows_from and column >= self.columns


def _column(letters: str) -> int:
    number = 0
    for letter in letters.upper():
        number = number * 26 + ord(letter) - 64
    return number


def shown(span: Span) -> bool:
    """Whether a page shows this span: not metadata, and holding text or a formula."""
    return span.data_type != "metadata" and bool(
        (span.text or "").strip() or (span.formula or "").strip()
    )


def _title(locator: str) -> str:
    return unquote(locator.removeprefix("sheet:")).strip().casefold()


def _heading(span: Span) -> str | None:
    """The text a header cell reads as: a formula's stored cache, else its text."""
    return span.cached_value if span.formula is not None else span.text


def _fold(text: str | None) -> str:
    return " ".join((text or "").casefold().split())


def _rows(spans: Iterable[Span]) -> dict[int, list[tuple[int, Span]]]:
    """The shown cells of one sheet by row number, as (column, span), ascending."""
    rows: dict[int, list[tuple[int, Span]]] = {}
    for span in spans:
        cell = _ADDRESS.fullmatch(span.locator.partition("!")[2])
        if cell is not None and shown(span):
            rows.setdefault(int(cell[2]), []).append((_column(cell[1]), span))
    return {row: sorted(rows[row], key=lambda item: item[0]) for row in sorted(rows)}


def _header_rows(rows: Mapping[int, Sequence[tuple[int, Span]]]) -> list[int]:
    """The rows where a header is looked for: sheet rows 1 to HEADER_SEARCH_ROWS."""
    return [row for row in rows if row <= HEADER_SEARCH_ROWS]


def _desk(rows: Mapping[int, Sequence[tuple[int, Span]]], *, strict_iq: bool) -> Omission:
    found = {
        row: [
            (column, " ".join(str(_heading(span)).split()))
            for column, span in rows[row]
            if DESK_HEADER.fullmatch(_fold(_heading(span)))
        ]
        for row in _header_rows(rows)
    }
    most = max(map(len, found.values()), default=0)
    if not most:
        return Omission(UNVERIFIED_DESK_HEADERS, everything=True) if strict_iq else Omission()
    if strict_iq:
        return Omission(
            "Not shown here: desk-only relative-value columns and every column to their right.",
            rows_from=1,
            columns=min(column for headers in found.values() for column, _ in headers),
        )
    fullest = [row for row, heads in found.items() if len(heads) == most]
    heads = list(dict.fromkeys(head for row in fullest for _, head in found[row]))
    return Omission(
        line=(
            f"Not shown here: the desk sheet's own relative-value columns ({', '.join(heads)}) "
            "and every column to their right."
        ),
        rows_from=fullest[0],
        columns=min(column for row in fullest for column, _ in found[row]),
    )


def _contiguous_span(cols: set[int], start: int) -> tuple[int, int]:
    first = last = start
    while first - 1 in cols:
        first -= 1
    while last + 1 in cols:
        last += 1
    return first, last


def _index(rows: Mapping[int, Sequence[tuple[int, Span]]]) -> Omission:
    numbers = list(rows)
    for row in _header_rows(rows):
        if {"index", "index id"} <= {_fold(_heading(span)) for _, span in rows[row]}:
            start = next(col for col, span in rows[row] if _fold(_heading(span)) == "index")
            first_col, last_col = _contiguous_span({col for col, _ in rows[row]}, start)
            last = row
            while any(first_col <= col <= last_col for col, _ in rows.get(last + 1, ())):
                last += 1
            below = any(number > last for number in numbers)
            return Omission(
                line=(
                    f"Not shown here: every row below row {last} "
                    "(below the Index Statistics table)."
                    if below
                    else None
                ),
                rows_after=last,
            )
    return Omission(
        line="Not shown here: this sheet (no Index Statistics table found).", everything=True
    )


def omitted_cells(
    coverage: Iterable[Coverage], spans: Sequence[Span], *, strict_iq: bool = False
) -> dict[str, Omission]:
    """Per sheet locator of a `Loans` book, what its page leaves out; empty for any other book."""
    sheets = [item.locator for item in coverage]
    if not any(_title(sheet) == LOANS_SHEET for sheet in sheets):
        return {}
    found: dict[str, Omission] = {}
    for sheet in sheets:
        title = _title(sheet)
        if title not in {LOANS_SHEET, INDEX_SHEET}:
            continue
        rows = _rows(span for span in spans if span.locator.partition("!")[0] == sheet)
        omission = _desk(rows, strict_iq=strict_iq) if title == LOANS_SHEET else _index(rows)
        if title == LOANS_SHEET and omission.everything:
            return dict.fromkeys(sheets, omission)
        found[sheet] = omission
    return found
