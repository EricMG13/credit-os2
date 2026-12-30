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
from collections import Counter, defaultdict, deque
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from importlib import import_module
from itertools import product
from urllib.parse import unquote

from deploy_vii.contracts import Coverage, Span
from deploy_vii.preparation import _check_part
from deploy_workflow.sector_rv_refresh import HEADER_SEARCH_ROWS, LOANS_SHEET

INDEX_SHEET = "index & sector rv"
_DESK_FIELDS = r"(peer\s+3y\s+dm|peer\s+basis|dm\s+vs\s+peer|rv\s+signal)"
DESK_HEADER = re.compile(_DESK_FIELDS + r"(?: ?\(bps?\)| bps?)?")
DESK_FIELD_REFERENCE = re.compile(_DESK_FIELDS, re.IGNORECASE)
UNVERIFIED_DESK_HEADERS = (
    "Not shown here: this workbook extract is withheld because desk headers could not be verified."
)
_ADDRESS = re.compile(r"([A-Za-z]{1,3})(0{0,6}[1-9][0-9]{0,6})")
_FORMULA_NOTICE = "Not shown here: formula cells whose sources could not be verified."
type CellRange = tuple[int, int, int, int]
type Cell = tuple[str, str]


@dataclass(frozen=True)
class Omission:
    """The cells of one sheet left out of its page, and the one line that says so (or None)."""

    line: str | None = None
    everything: bool = False
    rows_from: int | None = None
    columns: int = 0
    rows_after: int | None = None
    addresses: frozenset[str] = frozenset()
    ranges: tuple[CellRange, ...] = ()

    def leaves_out(self, address: str) -> bool:
        """Whether the cell at `address` is left out; an address that is not one cell is."""
        if address.upper() in self.addresses:
            return True
        cell = _ADDRESS.fullmatch(address)
        if not (
            self.everything
            or self.rows_from is not None
            or self.rows_after is not None
            or self.ranges
        ):
            return False
        if cell is None or self.everything:
            return True
        column, row = _column(cell[1]), int(cell[2])
        if self.rows_after is not None and row > self.rows_after:
            return True
        if self.rows_from is not None and row >= self.rows_from and column >= self.columns:
            return True
        return any(
            left <= column <= right and top <= row <= bottom
            for left, top, right, bottom in self.ranges
        )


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


def _desk(rows: Mapping[int, Sequence[tuple[int, Span]]]) -> Omission:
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
        return Omission()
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


def _strict_desk(title: str, rows: Mapping[int, Sequence[tuple[int, Span]]]) -> Omission | None:
    headers = [
        [
            (column, match[1])
            for column, span in cells
            if (match := DESK_HEADER.fullmatch(_fold(_heading(span))))
        ]
        for cells in rows.values()
    ]
    columns = [column for heads in headers for column, _ in heads]
    if not columns and not title.startswith(LOANS_SHEET):
        return None
    if not any(len({name for _, name in heads}) == 4 for heads in headers):
        return Omission(UNVERIFIED_DESK_HEADERS, everything=True)
    return Omission(
        "Not shown here: desk-only relative-value columns and every column to their right.",
        rows_from=1,
        columns=min(columns),
    )


def _reference_cells(
    operand: str, sheet: str, titles: Mapping[str, str]
) -> Iterable[tuple[str, str]]:
    qualifier, separator, address = operand.rpartition("!")
    if separator:
        title = qualifier.removeprefix("'").removesuffix("'").replace("''", "'")
        sheet = titles[title.casefold()]
    cells = import_module("openpyxl.utils.cell")
    left, top, right, bottom = cells.range_boundaries(address)
    if None in (left, top, right, bottom):
        raise ValueError("A full column or row is not a bounded cell reference.")
    left, right = sorted((left, right))
    top, bottom = sorted((top, bottom))
    if (right - left + 1) * (bottom - top + 1) > 256:
        raise ValueError("Formula reference exceeds the retained dependency scope.")
    for column, row in product(range(left, right + 1), range(top, bottom + 1)):
        yield sheet, f"{cells.get_column_letter(column)}{row}"


def _formula_inputs(formula: str, sheet: str, titles: Mapping[str, str]) -> set[tuple[str, str]]:
    refs: set[tuple[str, str]] = set()
    if not formula:
        raise ValueError("Missing formula body.")
    tokenizer = import_module("openpyxl.formula.tokenizer")
    try:
        tokens = tokenizer.Tokenizer("=" + formula.removeprefix("=")).items
    except tokenizer.TokenizerError as error:
        raise ValueError("Formula references could not be read.") from error
    for token in tokens:
        if token.type == "FUNC" and token.value.upper().endswith(("INDIRECT(", "OFFSET(")):
            raise ValueError("Formula reference cannot be resolved without calculation.")
        if token.type == "OPERAND" and token.subtype == "RANGE":
            refs.update(_reference_cells(token.value, sheet, titles))
    return refs


def _formula_xml(raw: str) -> tuple[str, CellRange | None]:
    try:
        try:
            parser = import_module("defusedxml.ElementTree")
        except ModuleNotFoundError as error:
            if error.name != "defusedxml":
                raise
            # Runtime-only installs ship openpyxl. Apply the workbook XML checks first.
            data = raw.encode("utf-8")
            _check_part(data)
            formula = import_module("openpyxl.xml.functions").fromstring(data)
        else:
            formula = parser.fromstring(raw, forbid_dtd=True)
    except (SyntaxError, ValueError):
        return "", None
    ref = formula.attrib.get("ref")
    if ref and formula.attrib.get("t") in ("array", "dataTable"):
        try:
            left, top, right, bottom = import_module("openpyxl.utils.cell").range_boundaries(ref)
            if None not in (left, top, right, bottom):
                return formula.text or "", (
                    min(left, right),
                    min(top, bottom),
                    max(left, right),
                    max(top, bottom),
                )
        except ValueError:
            pass
        # An invalid spill range cannot safely identify which cached cells to retain.
        return "", (1, 1, 16384, 1048576)
    return (formula.text or "").strip(), None


def _sheet_formulas(
    sheets: Sequence[str], spans: Sequence[Span]
) -> dict[Cell, tuple[str, CellRange | None]]:
    covered = frozenset(sheets)
    formulas = {}
    for span in spans:
        sheet, _, address = span.locator.partition("!")
        if sheet in covered and span.formula is not None:
            formulas[sheet, address.upper()] = _formula_xml(span.formula)
    return formulas


def _formula_graph(
    omissions: Mapping[str, Omission],
    titles: Mapping[str, str],
    formulas: Mapping[Cell, tuple[str, CellRange | None]],
) -> tuple[dict[str, dict[str, list[Cell]]], dict[Cell, CellRange], set[Cell]]:
    spills = {cell: spill for cell, (_, spill) in formulas.items() if spill is not None}
    spill_sheets = {sheet for sheet, _ in spills}
    dependents: dict[str, dict[str, list[Cell]]] = defaultdict(lambda: defaultdict(list))
    withheld: set[Cell] = set()
    for cell, (formula, _) in formulas.items():
        sheet, address = cell
        if sheet in omissions and omissions[sheet].leaves_out(address):
            withheld.add(cell)
            continue
        try:
            refs = _formula_inputs(formula.strip(), sheet, titles)
        except (ValueError, KeyError):
            # An unresolvable reference might read desk cells. Its cache cannot be released.
            withheld.add(cell)
            continue
        for target, ref in refs:
            if target in omissions and omissions[target].leaves_out(ref):
                withheld.add(cell)
            elif target in spill_sheets or (target, ref) in formulas:
                dependents[target][ref].append(cell)
    return dependents, spills, withheld


def _omit_formula_dependents(
    omissions: dict[str, Omission], sheets: Sequence[str], spans: Sequence[Span]
) -> dict[str, Omission]:
    names = [unquote(sheet.removeprefix("sheet:")).casefold() for sheet in sheets]
    counts = Counter(names)
    # Leave ambiguous names unresolved so references to them are withheld.
    titles = {name: sheet for name, sheet in zip(names, sheets, strict=True) if counts[name] == 1}
    dependents, spills, withheld = _formula_graph(omissions, titles, _sheet_formulas(sheets, spans))
    pending = deque(withheld)
    while pending:
        sheet, address = pending.popleft()
        refs = dependents[sheet]
        if (spill := spills.get((sheet, address))) is not None:
            # Trace existing references; a spill may cover the entire Excel grid.
            area = Omission(ranges=(spill,))
            links = [ref for ref in refs if ref == address or area.leaves_out(ref)]
        else:
            links = [address]
        for ref in links:
            for dependent in refs.pop(ref, ()):
                if dependent not in withheld:
                    withheld.add(dependent)
                    pending.append(dependent)
    by_sheet: dict[str, set[str]] = defaultdict(set)
    ranges: dict[str, list[CellRange]] = defaultdict(list)
    for sheet, address in sorted(withheld):
        by_sheet[sheet].add(address)
        if (spill := spills.get((sheet, address))) is not None:
            ranges[sheet].append(spill)
    for sheet, addresses in by_sheet.items():
        prior = omissions.get(sheet, Omission())
        line = f"{prior.line}\n{_FORMULA_NOTICE}" if prior.line else _FORMULA_NOTICE
        omissions[sheet] = replace(
            prior, line=line, addresses=frozenset(addresses), ranges=tuple(ranges[sheet])
        )
    return omissions


def _strict_omissions(sheets: Sequence[str], spans: Sequence[Span]) -> dict[str, Omission]:
    by_sheet: dict[str, list[Span]] = defaultdict(list)
    for span in spans:
        by_sheet[span.locator.partition("!")[0]].append(span)
    found = {}
    for sheet in sheets:
        if (omission := _strict_desk(_title(sheet), _rows(by_sheet[sheet]))) is not None:
            if omission.everything:
                return dict.fromkeys(sheets, omission)
            found[sheet] = omission
    if not found:
        return {}
    for sheet in sheets:
        if _title(sheet) == INDEX_SHEET and sheet not in found:
            found[sheet] = _index(_rows(by_sheet[sheet]))
    return _omit_formula_dependents(found, sheets, spans)


def omitted_cells(
    coverage: Iterable[Coverage], spans: Sequence[Span], *, strict_iq: bool = False
) -> dict[str, Omission]:
    """Per sheet locator of a `Loans` book, what its page leaves out; empty for any other book."""
    sheets = [item.locator for item in coverage]
    if strict_iq:
        return _strict_omissions(sheets, spans)
    if not any(_title(sheet) == LOANS_SHEET for sheet in sheets):
        return {}
    found: dict[str, Omission] = {}
    for sheet in sheets:
        title = _title(sheet)
        if title not in {LOANS_SHEET, INDEX_SHEET}:
            continue
        rows = _rows(span for span in spans if span.locator.partition("!")[0] == sheet)
        found[sheet] = _desk(rows) if title == LOANS_SHEET else _index(rows)
    return found
