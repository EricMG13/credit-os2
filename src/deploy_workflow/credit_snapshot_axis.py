"""Pure Model axis and projection of the Credit Snapshot: period groups, row units, the figures no
template row takes, latest balances, and the typed forecast inputs of the interactive report.

It draws nothing. `project_snapshot_model` is the public adapter; `credit_snapshot_workbook` still
reaches the helpers here until it is retired (slice R1).
"""

from __future__ import annotations

import logging
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Literal, NamedTuple

from deploy_workflow import credit_snapshot as snap
from deploy_workflow import credit_snapshot_formulas as fx
from deploy_workflow import credit_snapshot_model as pm
from deploy_workflow import credit_snapshot_template as tpl
from deploy_workflow import handoff_delivery as hd
from deploy_workflow.credit_snapshot_model_blocks import (
    _ORDINALS,
    ADJUSTMENTS,
    ASSUMPTIONS,
    BRIDGE,
    DEBT_FACILITIES,
    FINANCIALS,
    GAP_LINE_ROW,
    MODEL,
    OPERATING_KPIS,
    SEGMENTS,
    _blocks,
    _bound_forecast,
    _by_row,
    _forecast_unit_caption,
    _forecast_years,
    _is_gap_line,
    _json_object,
    _model_period_key,
    _model_periods,
    _ModelAxis,
)
from deploy_workflow.owners import cpos_forecast
from deploy_workflow.owners.cp2g import DRIVERS
from deploy_workflow.owners.cpos_periods import period_of

_LOG = logging.getLogger(__name__)

HEADER_NAME, GROUP_ROW, PERIOD_ROW, UNIT_ROW, CORNER = "Header", "Group", "Period", "Unit", "Corner"
DRAWN_COLUMNS = frozenset({"Bridge", "Principal"})  # old columns whose figure is a drawn cell now
_MAX_EXPONENT = 40  # beyond it a fixed-point driver is not a figure, and may not fit in memory
MIXED_CURRENCY = "mixed currency"  # the label of a row stated in more than one currency
GAP_LINE_SECTIONS = {  # a reader's block whose absence is one sentence -> the section drawing it
    SEGMENTS: "Income statement",
    ADJUSTMENTS: "Income statement",
    BRIDGE: "Income statement",
    OPERATING_KPIS: "Credit metrics",
}
_FINANCIALS_LINES = {  # the table a Financials gap line names -> the section drawing it
    "Income statement": "Income statement",
    "Cash flow statement": "Cash flow",
    "Balance sheet": "Balance sheet",
    "Net debt data": "Balance sheet",
    "Calculation register": "Credit metrics",
}
_SCALE_WORDS = {"m": "m", "bn": "bn", "k": "k", "units": ""}
_CURRENCY_TEXT = re.compile(r"[A-Z]{3}")
_STATES_NOTHING = (
    "not supplied",
    "not stated",
    "not applicable",
    "not calculable",
    "not in handoff",
)
_ROW_NOTE = re.compile(r" \((?:facility|KPI)\)$")
_PERIOD_TABLE = ("Period", "Start", "End")
_Origin = tuple[str, str]  # a reader's (block, row)


def _base_row(cell: snap.SnapshotCell) -> str:
    if cell.row_suffix and cell.row.endswith(cell.row_suffix):
        return cell.row[: -len(cell.row_suffix)]
    return cell.row


def _is_context(column: str) -> bool:
    """A reader's Model column that is not a period: its text describes the row."""
    return _model_period_key(column) is None or column.endswith("linked realization")


@dataclass(frozen=True)
class _Legacy:
    """The Model cells the readers found, indexed to trace a projected cell to its source: by
    handoff line and period, by row name and period; and by row, for the text written about it."""

    by_line: dict[tuple[str | None, str | None, int, str], list[tuple[_Origin, snap.SnapshotCell]]]
    by_name: dict[tuple[str, str], tuple[_Origin, snap.SnapshotCell]]
    rows: dict[str, list[_Origin]]
    cells: dict[_Origin, list[snap.SnapshotCell]]


def _fold_name(row: str) -> str:
    return " ".join(row.casefold().split())


def _folded_row(row: str) -> str:
    return _ROW_NOTE.sub("", row).replace(" · ", " ")


def _legacy_index(found: Mapping[tuple[str, str], snap.Block], axis: _ModelAxis) -> _Legacy:
    index = _Legacy({}, {}, {}, {})
    for (sheet, name), block in found.items():
        if sheet != MODEL:
            continue
        for cell in block.cells:
            origin = (name, cell.row)
            index.cells.setdefault(origin, []).append(cell)
            same = index.rows.setdefault(_folded_row(cell.row), [])
            if origin not in same:
                same.append(origin)
            if _is_context(cell.column):
                continue
            label = axis.label(cell.column)
            index.by_name.setdefault((cell.row, label), (origin, cell))
            if cell.line is not None:
                key = (cell.module, cell.section, cell.line, label)
                index.by_line.setdefault(key, []).append((origin, cell))
    return index


_TEMPLATE_BY_APP_KEY = {
    "revenue": "Revenue",
    "ebitda": "EBITDA",
    "interest": "Cash interest",
    "capex": "Capex and intangibles",
    "cfo": "CFO",
    "debt": "Total debt",
    "cash": "Cash",
    "net_debt": "Net debt",
    "undrawn": "Undrawn revolver",
    "liquidity": "Liquidity",
    "tax_wc": "Cash taxes and working capital, combined",
}
_APP_ROW_TARGETS: dict[str, str] = {
    **{
        label: _TEMPLATE_BY_APP_KEY[key]
        for label, key in pm._APP_KEYS.items()
        if key in _TEMPLATE_BY_APP_KEY
    },
    **pm._APP_RATIOS,
}
_APP_ALIASES: dict[str, tuple[str, ...]] = {
    target: tuple(
        label for label, mapped in _APP_ROW_TARGETS.items() if mapped == target and label != target
    )
    for target in set(_APP_ROW_TARGETS.values())
}


def _app_twin(
    index: _Legacy, cell: snap.SnapshotCell, expected_unit: str | None = None
) -> tuple[_Origin, snap.SnapshotCell] | None:
    """Match a projected `Model output` cell to its legacy alias row when units agree."""
    for alias in _APP_ALIASES.get(cell.row, ()):
        found = index.by_name.get((alias, cell.column))
        if found is None or found[1].module != "Model output" or found[1].text != cell.text:
            continue
        if expected_unit is not None:
            alias_unit = _row_unit(index, found[0])
            if alias_unit is not None and _unit_key(alias_unit.text) != _unit_key(expected_unit):
                continue
        return found
    return None


def _twin(
    index: _Legacy, cell: snap.SnapshotCell, expected_unit: str | None = None
) -> tuple[_Origin, snap.SnapshotCell] | None:
    """The reader's cell a projected copied cell was taken from: the cell of the same handoff
    line and period, else of the same name and period (including legacy Model output row names
    whose unit agrees), and in both the same text."""
    if cell.line is not None:
        base = _base_row(cell)
        key = (cell.module, cell.section, cell.line, cell.column)
        matches = [entry for entry in index.by_line.get(key, ()) if entry[1].text == cell.text]
        if matches:
            return next((entry for entry in matches if entry[1].row == base), matches[0])
    found = index.by_name.get((cell.row, cell.column))
    if (
        found is not None
        and found[1].text == cell.text
        and (cell.module is None or found[1].module == cell.module)
    ):
        return found
    if cell.module == "Model output":
        return _app_twin(index, cell, expected_unit)
    return None


def _named_operands(snapshot: snap.Snapshot) -> dict[str, tuple[str, str]]:
    """The base operands CP-1's forecast inputs name with an amount: key -> (row, period header).
    A handoff with no inputs block names none (an earlier shape, not a failure); a block that
    cannot be read is logged and names none, so the fixed rows fall back to their ruled labels."""
    raw = snapshot.model_handoffs.get("CP-1")
    if raw is None:
        return {}
    text = raw.decode("utf-8", errors="replace")
    if not any(line.strip() == cpos_forecast.HEADING for line in text.splitlines()):
        return {}
    try:
        inputs = cpos_forecast.parse(text, text, "CP-1")
    except ValueError as error:
        _LOG.warning("credit snapshot: Model: the forecast inputs could not be read: %s", error)
        return {}
    return {
        key: (operand.row, operand.header)
        for key, operand in inputs.base.items()
        if operand.amount is not None and operand.row
    }


def _period_table_dates(snapshot: snap.Snapshot) -> dict[str, snap.SnapshotCell]:
    """Each period CP-1's Period table dates: `start to end` as written, with the table's section
    and the row's line."""
    raw = snapshot.model_handoffs.get("CP-1")
    found: dict[str, snap.SnapshotCell] = {}
    if raw is None:
        return found
    inside = False
    for number, line in enumerate(raw.decode("utf-8", errors="replace").splitlines(), 1):
        parts = [c.strip() for c in line.strip().strip("|").split("|")] if "|" in line else []
        inside = (tuple(parts) == _PERIOD_TABLE) or (inside and bool(parts))
        if inside and len(parts) == len(_PERIOD_TABLE) and parts[0] != _PERIOD_TABLE[0]:
            text = f"{parts[1]} to {parts[2]}"
            cell = snap.SnapshotCell(
                MODEL, HEADER_NAME, PERIOD_ROW, parts[0], snap.COPIED, text, "CP-1", "Period dates"
            )
            found.setdefault(parts[0], replace(cell, line=number))
    return found


def _register_dates(index: _Legacy, axis: _ModelAxis) -> dict[str, snap.SnapshotCell]:
    """Each period the T4.14 register dates: `start to end`, with the register's section and the
    line of the start date."""
    found: dict[str, dict[str, snap.SnapshotCell]] = {}
    for (_, row), cells in index.cells.items():
        for cell in cells if row in ("Period start", "Period end") else ():
            if cell.kind == snap.COPIED and not _is_context(cell.column):
                found.setdefault(axis.label(cell.column), {}).setdefault(row, cell)
    dated = {}
    for label, parts in found.items():
        if len(parts) == 2:
            start, end = parts["Period start"], parts["Period end"]
            text = f"{start.text} to {end.text}"
            dated[label] = replace(start, sheet=MODEL, block=HEADER_NAME, row=PERIOD_ROW, text=text)
    return dated


@dataclass(frozen=True)
class _ColumnTable:
    """Figures the readers found in columns that are not periods (an instrument's attributes, a
    bridge step's amount): one row per reader's row, one column per attribute."""

    name: str
    columns: tuple[str, ...]
    rows: tuple[tuple[str, dict[str, snap.SnapshotCell]], ...]


def _unit_key(unit: str) -> str:
    """A unit by the repository's money-unit reading (`US$m` and `USD millions` agree, RC24)."""
    parts = snap._money_unit_parts(unit)
    return f"{parts[0]} {parts[1]}" if parts is not None else " ".join(unit.casefold().split())


def _is_unit_text(text: str) -> bool:
    """Whether raw unit text states a unit rather than a missing-unit placeholder."""
    folded = text.strip().casefold()
    return bool(folded) and not folded.startswith(("unit not", "not "))


def _is_unit(cell: snap.SnapshotCell) -> bool:
    """A reader's unit cell that states a unit: never a gap and never a reason it is missing."""
    return cell.kind != snap.GAP and _is_unit_text(cell.text)


def _suffix(
    unit: snap.SnapshotCell | None, context: Sequence[snap.SnapshotCell], corner: str
) -> str:
    """What a row's label says when its currency or unit is not the corner's (RC2, RC2b): the
    currency and scale, `(mixed currency)` for a row stated in more than one."""
    currencies = {
        c.text.strip()
        for c in context
        if (c.column == "Currency" or c.column.endswith(" / currency"))
        and _CURRENCY_TEXT.fullmatch(c.text.strip())
    }
    here = snap._money_unit_parts(corner)
    if len(currencies) > 1:
        return MIXED_CURRENCY
    if unit is not None and _is_unit(unit):
        if _unit_key(unit.text) == _unit_key(corner):
            return ""
        parts = snap._money_unit_parts(unit.text)
        return f"{parts[0]} {_SCALE_WORDS.get(parts[1], parts[1])}".strip() if parts else unit.text
    if len(currencies) == 1 and here is not None and currencies != {here[0]}:
        return f"{currencies.pop()} {_SCALE_WORDS.get(here[1], here[1])}".strip()
    return ""


@dataclass(frozen=True)
class _ModelSheet:
    """What the Model sheet draws: the template's blocks as projected, the header's period items,
    the shared unit and, by (section, row), each row's own unit and the text the handoff wrote
    about it."""

    blocks: tuple[snap.Block, ...]
    axis: _ModelAxis
    periods: dict[str, snap.SnapshotCell]
    unit: snap.SnapshotCell | None
    units: dict[_Origin, snap.SnapshotCell]
    context: dict[_Origin, list[snap.SnapshotCell]]
    legacy: _Legacy
    columns: dict[tuple[str, str, str], str]  # (section, row, period) -> its column as written
    homes: dict[_Origin, _Origin]  # a reader's row -> the template row its figures went to
    grid: dict[tuple[str, str, str], snap.SnapshotCell]  # (section, row, period) -> the cell
    suffixes: dict[_Origin, str]  # a row whose unit or currency is not the corner's -> its suffix
    tables: tuple[_ColumnTable, ...]  # figures found in a column that is not a period
    lines: dict[str, list[snap.SnapshotCell]]  # a section -> the one-sentence gap lines it adds
    folded: dict[tuple[str, str], _Origin]  # (folded row name, period) -> a projected cell
    net_debt_units: Mapping[int, str]  # CP-1 Net debt data line -> its Reporting unit
    statement_units: Mapping[tuple[str, str], str]  # (block, row) -> non-app statement unit

    def mirror(self, cell: snap.SnapshotCell) -> fx.At | None:
        """Where a Snapshot Financials cell is on the Model, or None: the unit and the currency
        are the corner cell when they read the shared unit; any other cell is the projected cell
        of the row its reader's row went to, in the same period, when it reads the same."""
        if cell.column in ("Unit", "Currency"):
            same = self.unit is not None and cell.text == self.unit.text
            return fx.At(MODEL, HEADER_NAME, UNIT_ROW, CORNER) if same else None
        label = self.axis.label(cell.column)
        twin = self.legacy.by_name.get((cell.row, label))
        if twin is None:
            return None
        repeat = self._balance_sheet_repeat(twin[1], label)
        if repeat is not None:
            return fx.At(
                MODEL, "Balance sheet", repeat, self.columns["Balance sheet", repeat, label]
            )
        section, name = self.homes.get(twin[0], (pm.AS_REPORTED, twin[1].row))
        found = self.grid.get((section, name, label))
        if found is None or not self._same_text(found, twin[1]):
            section, name = self.folded.get((_fold_name(twin[1].row), label), ("", ""))
            found = self.grid.get((section, name, label))
        if found is None or not self._same_text(found, twin[1]):
            return None
        return fx.At(MODEL, section, name, self.columns[section, name, label])

    def _balance_sheet_repeat(self, twin: snap.SnapshotCell, label: str) -> str | None:
        """The Balance sheet row a Net debt table cell repeats and the Model shows only there
        (13.3 item 20, RC39): the row name, or None."""
        if twin.section != "Net debt data":
            return None
        target = _NET_DEBT_REPEATS.get(_fold_name(twin.row))
        found = self.grid.get(("Balance sheet", target, label)) if target else None
        if (
            target is None
            or found is None
            or (pm.AS_REPORTED, twin.row, label) in self.grid
            or found.kind != snap.COPIED
            or (value := _decimal(twin.text)) is None
            or _decimal(found.text) != value
        ):
            return None
        return None if _units_clash(self.legacy, twin, found, self.net_debt_units) else target

    @staticmethod
    def _same_text(found: snap.SnapshotCell, twin: snap.SnapshotCell) -> bool:
        """The projected cell reads what the reader's cell did: the same text, or both say there
        is no figure."""
        if found.kind != snap.GAP:
            return found.text == twin.text
        return twin.text.strip() in ("", pm.DASH) or twin.text == found.written


def _statement_row_units(
    index: _Legacy, blocks: Sequence[snap.Block]
) -> dict[tuple[str, str], str]:
    """Each projected row's unit from its non-Model-output statement cells, so an unscaled Model
    output row in another currency/scale is never merged under a mismatched statement unit."""
    units: dict[tuple[str, str], str] = {}
    for block in blocks:
        for cell in block.cells:
            if (
                cell.module in (None, "Model output")
                or cell.kind not in (snap.COPIED, snap.COMPUTED)
                or (block.name, cell.row) in units
            ):
                continue
            twin = _twin(index, cell)
            found = _row_unit(index, twin[0]) if twin is not None else None
            if found is not None:
                units[block.name, cell.row] = found.text
    return units


def _line_matched_origins(
    index: _Legacy,
    name: str,
    lines: set[tuple[str | None, str | None, int]],
) -> list[_Origin]:
    """Origins of the same folded row name that share a handoff line with `lines`."""
    return [
        origin
        for origin in index.rows.get(_folded_row(name), ())
        if any(
            c.line is not None and (c.module, c.section, c.line) in lines
            for c in index.cells.get(origin, ())
        )
    ]


def _row_origins(
    index: _Legacy,
    name: str,
    cells: Sequence[snap.SnapshotCell],
    expected_unit: str | None = None,
) -> list[_Origin]:
    """The reader's rows a projected row stands for: the rows its copied cells were taken from,
    then any row of the same name whose cells share a handoff line with them (for T4.9 notes in
    `Source financials`), else all rows of the same name."""
    found: list[_Origin] = []
    lines = {(c.module, c.section, c.line) for c in cells if c.line is not None}
    for cell in cells:
        twin = (
            _twin(index, cell, expected_unit)
            if cell.module is not None and cell.kind in (snap.COPIED, snap.COMPUTED)
            else None
        )
        if twin is not None and twin[0] not in found:
            found.append(twin[0])
    if not found:
        candidates = list(index.rows.get(_folded_row(name), []))
        return (_line_matched_origins(index, name, lines) or candidates) if lines else candidates
    for origin in _line_matched_origins(index, name, lines):
        if origin not in found:
            found.append(origin)
    return found


@dataclass
class _AsReportedRows:
    """State of rows already held in `As reported`, split by source (`Net debt data` vs others)
    and unit key so unplaced rows from different sources or currencies never merge."""

    held: set[tuple[str, str]]
    non_net_debt_units: dict[str, str]
    net_debt_units: dict[str, str]


def _as_reported_unit_fallback(index: _Legacy, cell: snap.SnapshotCell) -> str | None:
    """Fallback unit for a `GAP`-only `As reported` row missing from `statement_units`."""
    candidates = index.rows.get(_folded_row(cell.row), ())
    if cell.line is not None:
        key = (cell.module, cell.section, cell.line)
        for origin in candidates:
            origin_cells = index.cells.get(origin, ())
            if (
                any(
                    c.line is not None and (c.module, c.section, c.line) == key
                    for c in origin_cells
                )
                and (found := _row_unit(index, origin)) is not None
            ):
                return found.text
    for origin in candidates:
        if any(c.section == "Net debt data" for c in index.cells.get(origin, ())):
            continue
        if (found := _row_unit(index, origin)) is not None:
            return found.text
    return None


def _as_reported_rows(
    index: _Legacy,
    blocks: Sequence[snap.Block],
    statement_units: Mapping[tuple[str, str], str] | None,
) -> _AsReportedRows:
    held: set[tuple[str, str]] = set()
    non_net_debt_units: dict[str, str] = {}
    for block in blocks:
        if block.name != pm.AS_REPORTED:
            continue
        for cell in block.cells:
            held.add((cell.row, cell.column))
            if cell.row in non_net_debt_units:
                continue
            unit = statement_units.get((pm.AS_REPORTED, cell.row)) if statement_units else None
            if unit is None:
                unit = _as_reported_unit_fallback(index, cell)
            non_net_debt_units[cell.row] = _unit_key(unit) if unit else ""
    return _AsReportedRows(held, non_net_debt_units, {})


def _net_debt_unplaced_row(
    cell: snap.SnapshotCell,
    label: str,
    state: _AsReportedRows,
    net_debt_units: Mapping[int, str] | None,
) -> tuple[str, str, str] | None:
    """The `(row, row_suffix, unit_key)` an unplaced `Net debt data` cell uses in `As reported`."""
    per_line = net_debt_units.get(cell.line) if net_debt_units and cell.line is not None else None
    unit_key = _unit_key(per_line) if per_line else ""

    def eligible(target: str) -> bool:
        return (
            (target, label) not in state.held
            and target not in state.non_net_debt_units
            and state.net_debt_units.get(target, unit_key) == unit_key
        )

    if eligible(cell.row):
        return cell.row, "", unit_key
    unit_suffix = f" ({per_line})" if per_line else " (Net debt data)"
    candidate = f"{cell.row}{unit_suffix}"
    if eligible(candidate):
        return candidate, unit_suffix, unit_key
    limit = len(state.held) + len(state.non_net_debt_units) + len(state.net_debt_units) + 3
    for number in range(2, limit):
        suffix = f"{unit_suffix} ({number})"
        numbered = f"{cell.row}{suffix}"
        if eligible(numbered):
            return numbered, suffix, unit_key
    return None


def _other_unplaced_row(
    cell: snap.SnapshotCell,
    label: str,
    state: _AsReportedRows,
    origin_unit: snap.SnapshotCell | None,
) -> tuple[str, str, str] | None:
    """The `(row, row_suffix, unit_key)` an unplaced non-`Net debt data` cell uses."""
    unit_key = _unit_key(origin_unit.text) if origin_unit is not None else ""

    def clash(target: str) -> bool:
        existing = state.non_net_debt_units.get(target)
        return target in state.net_debt_units or (
            bool(existing) and bool(unit_key) and existing != unit_key
        )

    if not clash(cell.row):
        return None if (cell.row, label) in state.held else (cell.row, "", unit_key)
    unit_suffix = (
        f" ({origin_unit.text})"
        if origin_unit is not None
        else f" ({cell.section or cell.module or 'unplaced'})"
    )
    candidate = f"{cell.row}{unit_suffix}"
    if (candidate, label) not in state.held and not clash(candidate):
        return candidate, unit_suffix, unit_key
    limit = len(state.held) + len(state.non_net_debt_units) + len(state.net_debt_units) + 3
    for number in range(2, limit):
        suffix = f"{unit_suffix} ({number})"
        numbered = f"{cell.row}{suffix}"
        if (numbered, label) not in state.held and not clash(numbered):
            return numbered, suffix, unit_key
    return None


def _unplaced_row(
    cell: snap.SnapshotCell,
    label: str,
    state: _AsReportedRows,
    origin_unit: snap.SnapshotCell | None,
    net_debt_units: Mapping[int, str] | None,
) -> tuple[str, str, str] | None:
    """The `(row, row_suffix, unit_key)` an unplaced cell uses in `As reported`, or None."""
    if cell.section == "Net debt data":
        return _net_debt_unplaced_row(cell, label, state, net_debt_units)
    return _other_unplaced_row(cell, label, state, origin_unit)


class _UnitScope(NamedTuple):
    net_debt: Mapping[int, str]
    statements: Mapping[tuple[str, str], str]


def _with_unplaced(
    index: _Legacy,
    axis: _ModelAxis,
    blocks: Sequence[snap.Block],
    units: _UnitScope | None = None,
) -> tuple[snap.Block, ...]:
    """The projected blocks, with each reader's figure that no projected cell stands for put in
    `As reported` as the reader gave it, so no figure the Model had is lost. A figure stands for
    itself when a projected copied cell was taken from it, or `As reported` already holds its row
    and period."""
    statement_units = units.statements if units else None
    net_debt_units = units.net_debt if units else None
    taken = {
        id(twin[1])
        for b in blocks
        for c in b.cells
        if (
            twin := _twin(
                index, c, statement_units.get((b.name, c.row)) if statement_units else None
            )
        )
        is not None
    }
    state = _as_reported_rows(index, blocks, statement_units)
    extra: list[snap.SnapshotCell] = []
    for (name, row), cells in index.cells.items():
        if name == "Period dates" or (name, row) == (FINANCIALS, "Period dates"):
            continue
        origin_unit = _row_unit(index, (name, row))
        for cell in cells:
            label = axis.label(cell.column)
            if _is_context(cell.column) or id(cell) in taken:
                continue
            if _is_placed(index, blocks, cell, label, units):
                continue
            placed = _unplaced_row(cell, label, state, origin_unit, net_debt_units)
            if placed is None:
                continue
            target_row, suffix, unit_key = placed
            extra.append(
                replace(
                    cell,
                    sheet=MODEL,
                    block=pm.AS_REPORTED,
                    row=target_row,
                    row_suffix=f"{cell.row_suffix}{suffix}",
                    column=label,
                )
            )
            state.held.add((target_row, label))
            if cell.section == "Net debt data":
                state.net_debt_units[target_row] = unit_key
            else:
                state.non_net_debt_units.setdefault(target_row, unit_key)
    if not extra:
        return tuple(blocks)
    reported = next((b for b in blocks if b.name == pm.AS_REPORTED), None)
    joined = (*(reported.cells if reported else ()), *extra)
    rest = [b for b in blocks if b.name != pm.AS_REPORTED]
    return (*rest, snap.Block(MODEL, pm.AS_REPORTED, joined))


# 13.3 item 20, RC39: the Net debt table repeats the Balance sheet's total debt and cash; the
# repeat is not a second figure, so the Model shows it once, on the Balance sheet.
_NET_DEBT_REPEATS = {"gross debt": "Total debt", "cash": "Cash"}


def _decimal(text: str) -> Decimal | None:
    """The cell's figure as a Decimal, or None when it is not a plain figure (never zero)."""
    return Decimal(text.replace(",", "")) if snap.figure(text) is not None else None


def _row_unit(index: _Legacy, origin: _Origin) -> snap.SnapshotCell | None:
    """The unit cell the reader gave a row, when it states one."""
    return next(
        (c for c in index.cells.get(origin, []) if c.column == "Unit" and _is_unit(c)), None
    )


def _net_debt_line_units(snapshot: snap.Snapshot) -> dict[int, str]:
    """Each CP-1 `Net debt data` row line's `Reporting unit`, so `_units_clash` still detects
    cross-currency repeats when the reader collapses mixed units into `unit differs by period`."""
    raw = snapshot.model_handoffs.get("CP-1")
    if raw is None:
        return {}
    lines = raw.decode("utf-8", errors="replace").splitlines()
    try:
        headers, body = hd.table(hd.section(lines, "Net debt data"))
    except ValueError:
        return {}
    lowered = [h.casefold() for h in headers]
    if "reporting unit" not in lowered:
        return {}
    unit_col = lowered.index("reporting unit")
    return {
        line: cells[unit_col].strip()
        for line, _, cells in body
        if len(cells) > unit_col and cells[unit_col].strip()
    }


def _units_clash(
    index: _Legacy,
    cell: snap.SnapshotCell,
    found: snap.SnapshotCell,
    net_debt_units: Mapping[int, str] | None = None,
) -> bool:
    """Whether a Net debt table cell and the Balance sheet cell it matches state different units
    (D70: USD millions is not GBP millions with equal digits). A missing unit is not a clash."""
    twin = _twin(index, found)
    theirs = _row_unit(index, twin[0]) if twin else None
    if theirs is None:
        return False
    if cell.section == "Net debt data" and cell.line is not None and net_debt_units:
        per_line = net_debt_units.get(cell.line)
        if per_line:
            return _unit_key(per_line) != _unit_key(theirs.text)
    mine = _row_unit(index, (FINANCIALS, cell.row))
    if mine is not None:
        return _unit_key(mine.text) != _unit_key(theirs.text)
    return any(
        c.column == "Unit" and snap.UNIT_DIFFERS in (c.text, c.written)
        for c in index.cells.get((FINANCIALS, cell.row), ())
    )


def _balance_sheet_repeat(
    index: _Legacy,
    blocks: Sequence[snap.Block],
    cell: snap.SnapshotCell,
    label: str,
    net_debt_units: Mapping[int, str] | None = None,
) -> snap.SnapshotCell | None:
    """The Balance sheet cell a Net debt table's Gross debt or Cash repeats (13.3 item 20, RC39):
    the same period, a copied figure equal as a Decimal, and no clash of units (a missing unit is
    not a clash). None when the figures differ, so the table's own figure stays in As reported."""
    if cell.section != "Net debt data" or cell.kind != snap.COPIED:
        return None
    target = _NET_DEBT_REPEATS.get(_fold_name(cell.row))
    value = _decimal(cell.text)
    if target is None or value is None:
        return None
    for block in blocks:
        if block.name != "Balance sheet":
            continue
        for found in block.cells:
            if (
                found.row != target
                or found.column != label
                or found.kind != snap.COPIED
                or _decimal(found.text) != value
            ):
                continue
            if _units_clash(index, cell, found, net_debt_units):
                return None
            return found
    return None


def _app_placed(
    index: _Legacy,
    found: snap.SnapshotCell,
    cell: snap.SnapshotCell,
    target: str,
    expected_unit: str | None = None,
) -> bool:
    """Whether a projected template cell `found` already represents a legacy Model output cell."""
    if found.row != target:
        return False
    if expected_unit is not None:
        mine = _row_unit(index, (FINANCIALS, cell.row))
        if mine is not None and _unit_key(mine.text) != _unit_key(expected_unit):
            return False
    folded = cell.text.strip().casefold()
    if folded in ("", pm.DASH) or found.text == cell.text:
        return True
    says_nothing = folded in ("-", "—", "n.a.", "n/a", "na") or folded.startswith(_STATES_NOTHING)
    return says_nothing and (found.kind == snap.GAP or cell.row in pm._APP_RATIOS)


def _is_placed(
    index: _Legacy,
    blocks: Sequence[snap.Block],
    cell: snap.SnapshotCell,
    label: str,
    units: _UnitScope | None = None,
) -> bool:
    """Whether a projected cell of the same period reads this reader's cell: from the same handoff
    line, or (for a cell stating no figure) any projected cell of its row name, or the Balance
    sheet cell a Net debt table repeats."""
    net_debt_units = units.net_debt if units else None
    statement_units = units.statements if units else None
    if _balance_sheet_repeat(index, blocks, cell, label, net_debt_units) is not None:
        return True
    target = _APP_ROW_TARGETS.get(cell.row) if cell.module == "Model output" else None
    for block in blocks:
        expected_unit = (
            statement_units.get((block.name, target)) if statement_units and target else None
        )
        for found in block.cells:
            if found.column != label or (
                block.name == pm.AS_REPORTED
                and cell.section == "Net debt data"
                and found.section != "Net debt data"
            ):
                continue
            at = (found.module, found.section, found.line)
            same_line = cell.line is not None and at == (cell.module, cell.section, cell.line)
            if same_line and found.text == cell.text:
                return True
            if found.row == cell.row and cell.text.strip() in ("", pm.DASH):
                return True
            if target is not None and _app_placed(index, found, cell, target, expected_unit):
                return True
            same_name = _fold_name(_folded_row(found.row)) == _fold_name(_folded_row(cell.row))
            if (
                same_name
                and cell.section == "Net debt data"
                and _fold_name(cell.row) in _NET_DEBT_REPEATS
                and found.kind == snap.COPIED
                and _units_clash(index, cell, found, net_debt_units)
            ):
                continue  # D70: another currency's figure is not the one shown
            says_nothing = found.kind == snap.GAP and cell.text.casefold().startswith(
                _STATES_NOTHING
            )
            if same_name and (found.text == cell.text or says_nothing):
                return True  # the template row shows the same text, or the stated one itself
    return False


def _latest_balances(
    index: _Legacy, axis: _ModelAxis, blocks: Sequence[snap.Block]
) -> tuple[snap.Block, ...]:
    """G7, RC23b: a facility the handoff gives a balance for in several periods holds, on its
    Balance sheet row, the balance at the latest period any facility has one; the other periods
    stay in As reported as the handoff wrote them."""
    dated: dict[str, dict[str, snap.SnapshotCell]] = {}
    for (name, row), cells in index.cells.items():
        for c in cells if name == DEBT_FACILITIES else ():
            if c.kind == snap.COPIED and not _is_context(c.column) and snap.figure(c.text):
                dated.setdefault(_fold_name(_folded_row(row)), {})[axis.label(c.column)] = c
    labels = [label for held in dated.values() for label in held if label in axis.periods]
    if not labels:
        return tuple(blocks)
    latest = max(labels, key=axis.periods.index)
    done = []
    for block in blocks:
        cells = []
        for cell in block.cells:
            source = dated.get(_fold_name(_folded_row(cell.row)), {}).get(latest)
            held = block.name == "Balance sheet" and cell.column == latest
            if held and cell.kind == snap.GAP and source is not None:
                cell = replace(
                    cell,
                    kind=snap.COPIED,
                    text=source.text,
                    written=source.written,
                    module=source.module,
                    section=source.section,
                    line=source.line,
                    number_format=source.number_format,
                    row_suffix=source.row_suffix,
                )
            cells.append(cell)
        done.append(replace(block, cells=tuple(cells)))
    return tuple(done)


def _text_twin(index: _Legacy, cell: snap.SnapshotCell) -> tuple[_Origin, snap.SnapshotCell] | None:
    """The reader's cell of the same folded row name and period that states no figure and says
    why in words, for a projected gap cell that has no cell of its own name."""
    wanted = _fold_name(_folded_row(cell.row))
    for (row, label), twin in index.by_name.items():
        same = label == cell.column and _fold_name(_folded_row(row)) == wanted
        if same and twin[1].text.casefold().startswith(_STATES_NOTHING):
            return twin
    return None


def _stated_text(index: _Legacy, cell: snap.SnapshotCell) -> snap.SnapshotCell:
    """An As reported gap the handoff wrote as text (`Not calculable: ...`) as that text, copied
    with its provenance (RC21d); any other gap as it is."""
    twin = index.by_name.get((cell.row, cell.column))
    if twin is None or twin[1].text != cell.written:
        twin = _text_twin(index, cell)
    if twin is None or twin[1].text.strip() in ("", pm.DASH):
        return cell
    source = twin[1]
    return replace(
        cell,
        kind=snap.COPIED,
        text=source.text,
        written=None,
        module=source.module,
        section=source.section,
        line=source.line,
    )


def _with_formats(
    index: _Legacy,
    blocks: Sequence[snap.Block],
    statement_units: Mapping[tuple[str, str], str] | None = None,
) -> tuple[snap.Block, ...]:
    """Each copied cell with the number format its reader's cell had (a percentage stays one)."""
    done: list[snap.Block] = []
    for block in blocks:
        cells = []
        for cell in block.cells:
            twin = (
                _twin(
                    index,
                    cell,
                    statement_units.get((block.name, cell.row)) if statement_units else None,
                )
                if cell.module is not None and cell.kind in (snap.COPIED, snap.COMPUTED)
                else None
            )
            if twin is not None and twin[1].number_format is not None:
                cell = replace(cell, number_format=twin[1].number_format)
            if cell.kind == snap.GAP:
                cell = _stated_text(index, cell)
            cells.append(cell)
        done.append(replace(block, cells=tuple(cells)))
    return tuple(done)


def _is_model_output_only_origin(index: _Legacy, origin: _Origin) -> bool:
    """Whether a legacy row's non-Unit cells all come from `Model output`."""
    non_unit = [c for c in index.cells.get(origin, ()) if c.column != "Unit"]
    return bool(non_unit) and all(c.module == "Model output" for c in non_unit)


def _has_statement_cells(cells: Sequence[snap.SnapshotCell]) -> bool:
    """Whether a projected row holds any copied or computed cell from a non-Model-output source."""
    return any(
        c.module not in (None, "Model output") and c.kind in (snap.COPIED, snap.COMPUTED)
        for c in cells
    )


def _row_context(
    index: _Legacy,
    origins: Sequence[_Origin],
    where: _Origin,
    keys: frozenset[object] = frozenset(),
    *,
    skip_model_output_unit: bool = False,
) -> tuple[snap.SnapshotCell | None, list[snap.SnapshotCell]]:
    """A row's unit (the first the readers gave) and the other text they wrote about it, one per
    column; a second, different text for a column is logged and not listed."""
    unit: snap.SnapshotCell | None = None
    context: dict[str, snap.SnapshotCell] = {}
    for origin in origins:
        if origin[0] == "Period dates" or origin == (FINANCIALS, "Period dates"):
            continue
        skip_unit = skip_model_output_unit and _is_model_output_only_origin(index, origin)
        for cell in index.cells.get(origin, []):
            if not _is_context(cell.column) or cell.column in DRAWN_COLUMNS:
                continue
            if keys and cell.row_key is not None and cell.row_key not in keys:
                continue  # another add-back of the same caption: its text is its own row's
            if cell.column == "Unit":
                if not skip_unit and _is_unit(cell):
                    unit = unit or cell
            elif cell.column not in context:
                context[cell.column] = cell
            elif context[cell.column].text != cell.text:
                _LOG.warning(
                    "Model row %s has two texts for %r; one is not listed", where, cell.column
                )
    return unit, list(context.values())


def _shared_unit(units: Mapping[_Origin, snap.SnapshotCell]) -> snap.SnapshotCell | None:
    """The unit most rows state, counting the template's sections; `As reported` rows only when
    no template row states one."""
    pool = [u for (title, _), u in units.items() if title != pm.AS_REPORTED] or list(units.values())
    counts = Counter(_unit_key(u.text) for u in pool)
    return max(reversed(pool), key=lambda u: counts[_unit_key(u.text)], default=None)


def _add_siblings(
    index: _Legacy, by_block: dict[str, dict[str, dict[str, snap.SnapshotCell]]]
) -> None:
    """A kept figure's unit and status go with it, on its row of the table."""
    for (name, row), cells in index.cells.items():
        if name != DEBT_FACILITIES and row in by_block.get(name, {}):
            for cell in cells:
                if _is_context(cell.column) and cell.kind != snap.GAP:
                    by_block[name][row].setdefault(cell.column, cell)


def _record_table_cell(
    rows: dict[str, dict[str, snap.SnapshotCell]],
    extra: dict[tuple[str, str], list[snap.SnapshotCell]],
    cell: snap.SnapshotCell,
) -> None:
    placed = rows.setdefault(cell.row, {})
    if cell.column in placed:
        _LOG.warning(
            "Model row %r has two values for column %r; the extra kept apart",
            cell.row,
            cell.column,
        )
        extra.setdefault((cell.row, cell.column), []).append(cell)
    else:
        placed[cell.column] = cell


def _split_extra_table_rows(
    rows: dict[str, dict[str, snap.SnapshotCell]],
    extra: Mapping[tuple[str, str], Sequence[snap.SnapshotCell]],
) -> tuple[tuple[str, dict[str, snap.SnapshotCell]], ...]:
    out: list[tuple[str, dict[str, snap.SnapshotCell]]] = []
    by_row: dict[str, list[tuple[str, Sequence[snap.SnapshotCell]]]] = {}
    for (row, column), more in extra.items():
        by_row.setdefault(row, []).append((column, more))
    for row, cells in rows.items():
        out.append((row, cells))
        for column, more in by_row.get(row, ()):
            for number, cell in enumerate(more, start=2):
                ordinal = _ORDINALS.get(number, f"#{number}")
                added = f" ({ordinal} {column} value)"
                label = f"{row}{added}"
                out.append(
                    (
                        label,
                        {column: replace(cell, row=label, row_suffix=f"{cell.row_suffix}{added}")},
                    )
                )
    return tuple(out)


def _column_tables(index: _Legacy, blocks: Sequence[snap.Block]) -> tuple[_ColumnTable, ...]:
    """The figures the readers found in a column that is not a period and no projected cell
    shows: the instrument table's attribute columns always (RC33), any other block's figures
    only when nothing on the Model has them (RC35), so none is lost."""
    shown = {(c.module, c.section, c.line, c.text) for b in blocks for c in b.cells if c.line}
    by_block: dict[str, dict[str, dict[str, snap.SnapshotCell]]] = {}
    extras: dict[str, dict[tuple[str, str], list[snap.SnapshotCell]]] = {}
    for (name, row), cells in index.cells.items():
        if name == "Period dates" or (name, row) == (FINANCIALS, "Period dates"):
            continue
        for cell in cells:
            if not _is_context(cell.column) or cell.column == "Unit" or cell.kind == snap.GAP:
                continue
            at = (cell.module, cell.section, cell.line, cell.text)
            if name in (DEBT_FACILITIES, ASSUMPTIONS):
                keep = cell.module is not None and cell.kind in (snap.COPIED, snap.COMPUTED)
            else:
                keep = snap.figure(cell.text) is not None and at not in shown
            if keep:
                _record_table_cell(by_block.setdefault(name, {}), extras.setdefault(name, {}), cell)
    _add_siblings(index, by_block)
    tables = []
    for name, rows in by_block.items():
        split = _split_extra_table_rows(rows, extras.get(name, {}))
        columns = tuple(dict.fromkeys(c for _, cells in split for c in cells))
        tables.append(_ColumnTable(name, columns, split))
    return tuple(tables)


def _gap_lines(index: _Legacy, blocks: Sequence[snap.Block]) -> dict[str, list[snap.SnapshotCell]]:
    """The one-sentence gap line of each wholly absent table (CS-R2) that the projection does not
    already draw, by the section that holds it."""
    drawn = {c.text for b in blocks for c in b.cells if c.row == GAP_LINE_ROW}
    found: dict[str, list[snap.SnapshotCell]] = {}
    for (name, row), cells in index.cells.items():
        if not row.startswith(GAP_LINE_ROW):
            continue
        for cell in cells:
            section = GAP_LINE_SECTIONS.get(name)
            if section is None and name == FINANCIALS:
                section = next((v for k, v in _FINANCIALS_LINES.items() if k in cell.text), None)
            if section and cell.kind == snap.GAP and cell.text not in drawn:
                found.setdefault(section, []).append(replace(cell, row=name))
    return found


_NAMED_TABLE = re.compile(r"^The (.+?) table could not be read")


def _line_head(line: snap.SnapshotCell, section: str) -> str:
    """RD41a: the head an absent table's gap line stands under: the table it names (the section's
    own title when the line names none)."""
    if line.row == FINANCIALS:
        return next((k for k in _FINANCIALS_LINES if k in line.text), section)
    if line.row == GAP_LINE_ROW:
        named = _NAMED_TABLE.match(line.text)
        return named.group(1) if named else section
    return line.row


def _with_line_sections(
    blocks: Sequence[snap.Block], lines: Mapping[str, list[snap.SnapshotCell]]
) -> tuple[snap.Block, ...]:
    """The blocks, with an empty one for each section that has a gap line and no cell, so the
    line is drawn when no period column holds the section's rows; in the template's order."""
    held = {b.name: b for b in blocks}
    ordered = [
        held.get(s.title) or snap.Block(MODEL, s.title, ())
        for s in tpl.MODEL_SECTIONS
        if s.title in held or s.title in lines
    ]
    return (*ordered, *(b for b in blocks if b.name not in {o.name for o in ordered}))


def _net_debt_as_reported_unit(
    block_name: str,
    name: str,
    cells: Sequence[snap.SnapshotCell],
    net_debt_units: Mapping[int, str],
    unit: snap.SnapshotCell | None,
) -> snap.SnapshotCell | None:
    """Preserve a kept `Net debt data` row's exact line `Reporting unit` on `As reported` when its
    kept figures share one unit (rather than a `T4.6` namesake or `unit differs`)."""
    if (
        block_name != pm.AS_REPORTED
        or not cells
        or any(c.section != "Net debt data" for c in cells)
    ):
        return unit
    valued = [c for c in cells if c.kind in (snap.COPIED, snap.COMPUTED)]
    if not valued or any(c.line is None or c.line not in net_debt_units for c in valued):
        return unit
    found = {
        _unit_key(net_debt_units[c.line]): (net_debt_units[c.line], c)
        for c in valued
        if c.line is not None
    }
    if len(found) != 1:
        return unit
    _, (text, ref) = next(iter(found.items()))
    return snap.SnapshotCell(
        MODEL, block_name, name, "Unit", snap.COPIED, text, ref.module, ref.section, line=ref.line
    )


def _model_sheet(
    snapshot: snap.Snapshot, legacy_blocks: Mapping[tuple[str, str], snap.Block], axis: _ModelAxis
) -> _ModelSheet:
    """Project the readers' Model cells onto the template and gather what the sheet draws."""
    projected = pm.project(
        legacy_blocks, axis, _named_operands(snapshot), snapshot.bridge_classifications
    )
    net_debt_units = _net_debt_line_units(snapshot)
    index = _legacy_index(legacy_blocks, axis)
    statement_units = _statement_row_units(index, projected)
    blocks = _with_formats(
        index,
        _latest_balances(
            index,
            axis,
            _with_unplaced(index, axis, projected, _UnitScope(net_debt_units, statement_units)),
        ),
        statement_units,
    )
    units: dict[_Origin, snap.SnapshotCell] = {}
    context: dict[_Origin, list[snap.SnapshotCell]] = {}
    columns: dict[tuple[str, str, str], str] = {}
    homes: dict[_Origin, _Origin] = {}
    grid: dict[tuple[str, str, str], snap.SnapshotCell] = {}
    folded: dict[tuple[str, str], _Origin] = {}
    undated = {dated: base for base, dated in axis.aliases.items()}
    for block in blocks:
        for cell in block.cells:
            twin = (
                _twin(index, cell, statement_units.get((block.name, cell.row)))
                if cell.module is not None and cell.kind in (snap.COPIED, snap.COMPUTED)
                else None
            )
            written = twin[1].column if twin is not None else None  # RC1, RC37
            written = written or undated.get(cell.column, cell.column)
            columns[block.name, cell.row, cell.column] = written
            grid[block.name, cell.row, cell.column] = cell
            folded.setdefault((_fold_name(cell.row), cell.column), (block.name, cell.row))
            if twin is not None:
                homes.setdefault(twin[0], (block.name, cell.row))
        for name, cells in _by_row(block.cells):
            if _is_gap_line(cells):
                continue
            expected_unit = statement_units.get((block.name, name))
            origins = _row_origins(index, name, cells, expected_unit)
            twins = (
                _twin(index, c, expected_unit)
                for c in cells
                if c.module is not None and c.kind in (snap.COPIED, snap.COMPUTED)
            )
            keys = frozenset(t[1].row_key for t in twins if t is not None and t[1].row_key)
            unit, rest = _row_context(
                index,
                origins,
                (block.name, name),
                keys,
                skip_model_output_unit=_has_statement_cells(cells),
            )
            unit = _net_debt_as_reported_unit(block.name, name, cells, net_debt_units, unit)
            if unit is not None:
                units[block.name, name] = unit
            if rest:
                context[block.name, name] = rest
    dates = {**_register_dates(index, axis), **_period_table_dates(snapshot)}
    stated = {
        axis.label(c.column): c
        for block in (legacy_blocks.get((MODEL, FINANCIALS)),)
        if block is not None
        for c in block.cells
        if c.row == "Period dates" and c.kind == snap.COPIED
    }
    periods: dict[str, snap.SnapshotCell] = {}
    for label in axis.periods:
        found = stated.get(label) or dates.get(label)
        item = found or snap.SnapshotCell(MODEL, HEADER_NAME, PERIOD_ROW, label, snap.COPIED, label)
        periods[label] = replace(item, block=HEADER_NAME, row=PERIOD_ROW)  # its written column
    unit = _shared_unit(units)
    suffixes = {}
    for key in {*units, *context}:
        shared = unit.text if unit is not None else ""
        suffix = _suffix(units.get(key), context.get(key, []), shared)
        if suffix and (key[0] != pm.AS_REPORTED or suffix == MIXED_CURRENCY):
            suffixes[key] = suffix
    tables = _column_tables(index, blocks)
    lines = _gap_lines(index, blocks)
    return _ModelSheet(
        _with_line_sections(blocks, lines),
        axis,
        periods,
        unit,
        units,
        context,
        index,
        columns,
        homes,
        grid,
        suffixes,
        tables,
        lines,
        folded,
        net_debt_units,
        statement_units,
    )


def _row_styles(title: str, names: Sequence[str]) -> dict[str, tuple[str, str]]:
    """Each drawn row's style and caption by the template: a fixed row its own, an issuer row (a
    segment, an add-back, a facility, a KPI, a driver) that of the slot it sits in, which is
    found from the fixed rows around it. An unrealised add-back carries the word in its caption;
    a segment's year-on-year row is a ratio."""
    section = next((s for s in tpl.MODEL_SECTIONS if s.title == title), None)
    if section is None:
        return {name: ("plain", name) for name in names}
    fixed = {row.label: row for row in section.rows if row.label is not None}
    slots = section.rows
    slot = slots[0] if slots and slots[0].issuer is not None else None
    found: dict[str, tuple[str, str]] = {}
    for name in names:
        if name in fixed:
            row = fixed[name]
            found[name] = (row.style, row.display or name)
            at = slots.index(row) + 1
            slot = slots[at] if at < len(slots) and slots[at].issuer is not None else None
        elif slot is None:
            found[name] = ("plain", name)
        elif slot.issuer == "segment" and name.endswith(" YoY"):
            found[name] = ("ratio", "YoY")
        else:
            tag = slot.issuer == "unrealised add-back" and "(unclassified)" not in name
            found[name] = (slot.style, f"{name} (unrealised)" if tag else name)  # RD36: memo
    return found


def _compact_labels(periods: Sequence[str]) -> dict[str, str]:
    """The label header row 2 shows (the 2026-11-30 display ruling): a period without the date
    that follows its ` / `, unless that would make two columns read alike (RC36)."""
    short = {label: label.partition(" / ")[0] for label in periods}
    counts = Counter(short.values())
    return {label: short[label] if counts[short[label]] == 1 else label for label in periods}


def _period_groups(axis: _ModelAxis) -> dict[str, int]:
    """Each period's group number (`MODEL_GROUPS`); a period the sort key cannot place is a
    forecast."""
    found: dict[str, int] = {}
    for label in axis.periods:
        key = _model_period_key(label)
        found[label] = key[0] if key is not None else 7
    return found


# --- The public projection: the typed model of the interactive report -----------------------------

PeriodGroup = Literal["quarterly", "ytd", "historic", "ltm", "pf", "base", "downside"]
EbitdaBasis = Literal["adj_ebitda", "structuring_ebitda", "reported_ebitda"]
DownsideMode = Literal["drivers", "shock", "none"]

# `_period_groups` numbers. A handoff forecast column that names no case (7) has no group of its
# own in the frozen contract: it is read as base, with no `year_index`, and logged.
_GROUP_NAMES: dict[int, PeriodGroup] = {
    0: "quarterly",
    1: "ytd",
    2: "historic",
    3: "ltm",
    4: "pf",
    5: "base",
    6: "downside",
    7: "base",
}
_SCENARIO = re.compile(r"(Base|Downside) FY([0-9]{4})")
_OUTFLOW_ROWS: Mapping[str, tuple[str, ...]] = {
    "interest": ("Cash interest",),
    "capex": ("Capex and intangibles",),
    "tax_wc": ("Cash taxes and working capital, combined", "Cash taxes"),
    "dividends": ("Dividends",),
    "acquisitions": ("Acquisitions",),
}
_AMOUNTS = (
    "revenue",
    "interest",
    "tax_wc",
    "cfo",
    "capex",
    "fcf",
    "closing_debt",
    "closing_cash",
    "undrawn",
    "liquidity",
    "net_debt",
)
_EBITDA_ROWS: Mapping[EbitdaBasis, str] = {
    "adj_ebitda": "Adj. EBITDA",
    "structuring_ebitda": "Structuring EBITDA",
    "reported_ebitda": "EBITDA",
}
_ANCHORS = (  # revenue, closing debt, closing cash, undrawn
    ("Income statement", "Revenue"),
    ("Balance sheet", "Total debt"),
    ("Balance sheet", "Cash"),
    ("Balance sheet", "Undrawn revolver"),
)


@dataclass(frozen=True)
class PeriodColumn:
    id: str
    label: str
    compact_label: str
    group: PeriodGroup
    end_date: str | None
    year_index: int | None


@dataclass(frozen=True)
class ForecastYearBaseline:
    period_id: str
    revenue: str | None
    ebitda: str | None
    interest: str | None
    tax_wc: str | None
    cfo: str | None
    capex: str | None
    fcf: str | None
    closing_debt: str | None
    closing_cash: str | None
    undrawn: str | None
    liquidity: str | None
    net_debt: str | None
    drivers: Mapping[str, str | None]  # exact decimal strings from forecast_exact.json


@dataclass(frozen=True)
class ForecastEngineSpec:
    ebitda_basis: EbitdaBasis
    downside_mode: DownsideMode
    outflow_signs: Mapping[str, Literal[-1, 1]]  # preserved handoff sign per account (CS-R3)
    anchor_period_id: str | None
    anchor_revenue: str | None
    anchor_closing_debt: str | None
    anchor_closing_cash: str | None
    anchor_undrawn: str | None
    base_years: tuple[ForecastYearBaseline, ...]
    downside_years: tuple[ForecastYearBaseline, ...]


@dataclass(frozen=True)
class ProjectedModel:
    unit: str
    periods: tuple[PeriodColumn, ...]
    blocks: tuple[snap.Block, ...]
    cell_written_columns: Mapping[tuple[str, str, str], str]
    row_units: Mapping[tuple[str, str], str]
    row_suffixes: Mapping[tuple[str, str], str]
    period_dates: Mapping[str, str]
    forecast_engine: ForecastEngineSpec


def _short_label(label: str, group: PeriodGroup) -> str | None:
    """`Q3-24`, `9M-25`, `FY24`, `LTM`, `PF`, `FY25E`, `FY25D`; None for a heading of no such
    shape."""
    scenario = _SCENARIO.fullmatch(label)
    if scenario is not None:
        return f"FY{scenario[2][2:]}{'E' if scenario[1] == 'Base' else 'D'}"
    base = label.partition(" / ")[0]
    if group in ("ltm", "pf"):
        return None if base.startswith("Prior") else group.upper()
    period = period_of(base)
    if period is None:
        return None
    kind, year, quarters = period
    short = f"{year % 100:02d}"
    if kind == "FY":
        return f"FY{short}"
    if kind == "YTD":
        return f"{'H1' if quarters == 2 else '9M'}-{short}"
    return f"Q{quarters}-{short}"


def _short_labels(groups: Mapping[str, PeriodGroup]) -> dict[str, str]:
    """Each period's compact label; one that two columns would share, or that has no compact
    form, keeps the Model's header label (RC36)."""
    header = _compact_labels(tuple(groups))
    short = {label: _short_label(label, group) or header[label] for label, group in groups.items()}
    counts = Counter(short.values())
    return {label: text if counts[text] == 1 else header[label] for label, text in short.items()}


def _iso(text: str) -> str | None:
    """`text` when it is an ISO date, else None: a date the source does not state is not derived."""
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        return None


def _end_date(label: str, dated: str) -> str | None:
    """The end of the stated `start to end` text, else the date in a dated heading."""
    return _iso(dated.rpartition(" to ")[2]) or _iso(label.rpartition(" / ")[2])


def _period_columns(sheet: _ModelSheet) -> tuple[PeriodColumn, ...]:
    numbers = _period_groups(sheet.axis)
    short = _short_labels({label: _GROUP_NAMES[number] for label, number in numbers.items()})
    seen: Counter[int] = Counter()
    columns = []
    for label, number in numbers.items():
        year = None
        if number in (5, 6):
            seen[number] += 1
            year = seen[number]
        elif number == 7:
            _LOG.warning("credit snapshot model: forecast column %r names no case", label)
        columns.append(
            PeriodColumn(
                label,
                label,
                short[label],
                _GROUP_NAMES[number],
                _end_date(label, sheet.periods[label].text),
                year,
            )
        )
    return tuple(columns)


def _has_figure(sheet: _ModelSheet, row: str, period: str) -> bool:
    cell = sheet.grid.get(("Income statement", row, period))
    return cell is not None and cell.kind != snap.GAP


def _ebitda_basis(sheet: _ModelSheet, periods: Sequence[PeriodColumn]) -> EbitdaBasis:
    """CS-R8: the measure the columns carry, read from the forecast columns that hold any EBITDA,
    else the actual ones. `Adj. EBITDA` only when every such column has it."""

    def holding(groups: tuple[str, ...]) -> list[str]:
        return [
            p.id
            for p in periods
            if p.group in groups
            and any(_has_figure(sheet, row, p.id) for row in _EBITDA_ROWS.values())
        ]

    probe = holding(("base", "downside")) or holding(("quarterly", "ytd", "historic", "ltm"))
    if probe and all(_has_figure(sheet, "Adj. EBITDA", p) for p in probe):
        return "adj_ebitda"
    if any(_has_figure(sheet, "Structuring EBITDA", p) for p in probe):
        return "structuring_ebitda"
    return "reported_ebitda"


def _plain(text: object) -> str | None:
    """A written plain decimal without its thousands commas; None for anything else, never zero."""
    if not isinstance(text, str) or snap._PLAIN.fullmatch(text) is None:
        return None
    return text.replace(",", "")


def _fixed(value: object) -> str | None:
    """A driver or shock value as a fixed-point decimal, never in scientific notation; None for
    anything but a finite number of a writable size."""
    if not isinstance(value, str):
        return None
    plain = _plain(value)
    if plain is not None:
        return plain
    try:
        number = Decimal(value)
    except InvalidOperation:
        number = None
    if number is None or not number.is_finite() or abs(number.adjusted()) > _MAX_EXPONENT:
        _LOG.warning("credit snapshot model: forecast driver or shock %.40r is not a number", value)
        return None
    return format(number, "f")


def _outflow_signs(blocks: Sequence[snap.Block]) -> dict[str, Literal[-1, 1]]:
    """-1 where the handoff writes a negative figure on the account's Cash flow row (CS-R3)."""
    negative = {
        cell.row
        for block in blocks
        if block.name == "Cash flow"
        for cell in block.cells
        if cell.kind != snap.GAP and (value := _plain(cell.text)) and Decimal(value) < 0
    }
    return {
        account: -1 if negative.intersection(rows) else 1 for account, rows in _OUTFLOW_ROWS.items()
    }


def _driver_values(drivers: Mapping[str, Any], index: int, count: int) -> dict[str, str | None]:
    """The year's value of each driver; None where the driver does not state one per year."""
    found: dict[str, str | None] = {}
    for name in DRIVERS:
        driver = drivers.get(name)
        if not isinstance(driver, dict):
            continue
        values = driver.get("values")
        value = values[index] if isinstance(values, list) and len(values) == count else None
        found[name] = _fixed(value)
    return found


def _mapping(value: object) -> Mapping[str, Any]:
    return value if isinstance(value, dict) else {}


@dataclass(frozen=True)
class _Case:
    """One forecast case as the file states it: its years, drivers and shock values."""

    label: str
    years: Sequence[Mapping[str, Any]]
    drivers: Mapping[str, Any]
    shock: Mapping[str, str | None]


def _downside_case(forecast: Mapping[str, Any]) -> tuple[_Case, DownsideMode]:
    """The case the Downside columns show: the producer's `DOWNSIDE` is its shock, applied over the
    downside drivers if `downside_basis` says so, else the base drivers; `DOWNSIDE_DRIVERS` is
    drivers alone. A null downside driver inherits the base driver."""
    outputs = _mapping(forecast.get("outputs"))
    stated_own = _mapping(forecast.get("downside_drivers"))
    reference = _mapping(forecast.get("reference_drivers"))
    years = _forecast_years(outputs.get("DOWNSIDE"))
    merged = {**reference, **{k: v for k, v in stated_own.items() if v is not None}}
    if not years:
        years = _forecast_years(outputs.get("DOWNSIDE_DRIVERS"))
        return _Case("Downside", years, merged, {}), "drivers" if years else "none"
    if forecast.get("downside_basis") != "downside_drivers":
        stated_own, merged = {}, dict(reference)
    stated = _mapping(forecast.get("downside_shock"))
    shock = {
        name: _fixed(value)
        for name in ("ebitda_decline", "rate_increase")
        if isinstance(value := stated.get(name), str)
    }
    drivers = merged if shock or stated_own else {}
    return _Case("Downside", years, drivers, shock), "shock"


def _baseline(case: _Case, index: int, carries_ebitda: bool) -> ForecastYearBaseline:
    """One year's written amounts; EBITDA only when the file's measure is the basis
    (`_carries_ebitda`), so a figure on another measure is never carried as this one."""
    year = case.years[index]
    period = f"{case.label} FY{year['year']}"
    amounts = {key: _plain(_mapping(year.get(key)).get("amount")) for key in _AMOUNTS}
    ebitda = _plain(_mapping(year.get("ebitda")).get("amount"))
    drivers = _driver_values(case.drivers, index, len(case.years))
    return ForecastYearBaseline(
        period_id=period,
        ebitda=ebitda if carries_ebitda else None,
        drivers={**drivers, **case.shock},
        **amounts,
    )


def _adjusted_is_reported(sheet: _ModelSheet, periods: Sequence[PeriodColumn]) -> bool:
    """Every actual column with reported EBITDA has the same figure as `Adj. EBITDA`."""
    pairs = [
        (
            sheet.grid[("Income statement", "EBITDA", p.id)],
            sheet.grid.get(("Income statement", "Adj. EBITDA", p.id)),
        )
        for p in periods
        if p.group not in ("base", "downside", "pf") and _has_figure(sheet, "EBITDA", p.id)
    ]
    return bool(pairs) and all(
        adjusted is not None and _plain(adjusted.text) == _plain(reported.text)
        for reported, adjusted in pairs
    )


def _carries_ebitda(
    sheet: _ModelSheet,
    periods: Sequence[PeriodColumn],
    basis: EbitdaBasis,
    named: tuple[str, str] | None,
    forecast: Mapping[str, Any],
) -> bool:
    """Whether the forecast's EBITDA is on `basis`: the row the forecast inputs name (CS-R3) is
    that measure. The named rows are read from CP-1; a CP-2G forecast's handoff is not held, so
    its opening EBITDA must also equal that row's figure."""
    if not forecast or named is None:
        return False
    measure = " ".join(named[0].casefold().split())
    matches = (
        (measure == "ebitda (adjusted)" and basis == "structuring_ebitda")
        or (measure == "ebitda (reported)" and basis == "reported_ebitda")
        or (
            measure == "ebitda (reported)"
            and basis == "adj_ebitda"
            and _adjusted_is_reported(sheet, periods)
        )
    )
    if matches and "CP-2G.md" in _mapping(forecast.get("consumed")):
        cell = sheet.grid.get(("Income statement", _EBITDA_ROWS[basis], sheet.axis.label(named[1])))
        opening = _plain(_mapping(_mapping(forecast.get("base")).get("ebitda")).get("amount"))
        written = None if cell is None else _plain(cell.text)
        matches = (
            opening is not None and written is not None and Decimal(opening) == Decimal(written)
        )
    if not matches:
        _LOG.warning("credit snapshot model: forecast EBITDA is not known to be %s", basis)
    return matches


def _anchor_period(
    named: str | None, periods: Sequence[PeriodColumn], sheet: _ModelSheet
) -> str | None:
    """The column feeding forecast year one: the LTM column ending with the period the forecast
    inputs open from, else that period; with none named, the latest LTM, else fiscal year, that
    has revenue."""

    def revenue(period: str) -> bool:
        return _has_figure(sheet, "Revenue", period)

    ltm = [
        p for p in periods if p.group == "ltm" and not p.id.startswith("Prior") and revenue(p.id)
    ]
    opening = next((p for p in periods if p.id == named and revenue(p.id)), None)
    if opening is not None:
        same = [p for p in ltm if p.end_date is not None and p.end_date == opening.end_date]
        return same[-1].id if same else opening.id
    historic = [p for p in periods if p.group == "historic" and revenue(p.id)]
    found = ltm or historic
    return found[-1].id if found else None


def _cell_unit(sheet: _ModelSheet, cell: snap.SnapshotCell) -> str | None:
    """The unit stated for `cell` itself (its own line when that line writes a Unit cell, else its
    legacy origin), or None when unknown."""
    twin = _twin(sheet.legacy, cell)
    if twin is None:
        return None
    origin, source = twin
    if (
        source.section == "Net debt data"
        and source.line is not None
        and source.line in sheet.net_debt_units
    ):
        per_line = sheet.net_debt_units[source.line]
        return per_line if _is_unit_text(per_line) else None
    if source.line is not None:
        line_units = [
            c
            for c in sheet.legacy.cells.get(origin, ())
            if c.column == "Unit"
            and (c.module, c.section, c.line) == (source.module, source.section, source.line)
        ]
        if line_units:
            return next((c.text for c in line_units if _is_unit(c)), None)
    found = _row_unit(sheet.legacy, origin)
    return found.text if found is not None else None


def _anchor_value(
    sheet: _ModelSheet, where: _Origin, period: str, forecast_unit: str | None
) -> str | None:
    """The anchor column's figure; None when the forecast states a unit the row and cell are not
    known to be in (a figure in thousands or with no stated unit must not feed a forecast in
    millions)."""
    cell = sheet.grid.get((*where, period))
    if cell is None or cell.kind == snap.GAP:
        return None
    if forecast_unit is not None:
        unit = sheet.units.get(where)  # the row's own, never the sheet's shared unit
        suffix = sheet.suffixes.get(where)
        wanted = _unit_key(forecast_unit)
        cell_unit = _cell_unit(sheet, cell) if cell.module is not None else None
        if (
            unit is None
            or _unit_key(unit.text) != wanted
            or (cell.module is not None and (cell_unit is None or _unit_key(cell_unit) != wanted))
            or (suffix and (suffix == MIXED_CURRENCY or _unit_key(suffix) != wanted))
        ):
            _LOG.warning("credit snapshot model: anchor %s is not in the forecast's unit", where)
            return None
    return _plain(cell.text)


def _forecast_engine(
    snapshot: snap.Snapshot, sheet: _ModelSheet, periods: Sequence[PeriodColumn]
) -> ForecastEngineSpec:
    calculation = _json_object(snapshot.model_files.get("calculation.json"))
    forecast = _bound_forecast(snapshot, calculation)
    outputs = _mapping(forecast.get("outputs"))
    basis = _ebitda_basis(sheet, periods)
    drivers = _mapping(forecast.get("reference_drivers"))
    base = _Case("Base", _forecast_years(outputs.get("REFERENCE")), drivers, {})
    downside, mode = _downside_case(forecast)
    named = _named_operands(snapshot)
    carries = _carries_ebitda(sheet, periods, basis, named.get("ebitda"), forecast)
    base_years, downside_years = (
        tuple(_baseline(case, i, carries) for i in range(len(case.years)))
        for case in (base, downside)
    )
    opening = named.get("revenue")
    anchor = _anchor_period(sheet.axis.label(opening[1]) if opening else None, periods, sheet)
    caption = (
        _forecast_unit_caption(forecast, snapshot.model_handoffs.get("CP-1")) if forecast else None
    )
    unit = None if not forecast else caption.text if caption is not None else ""
    revenue, debt, cash, undrawn = (
        None if anchor is None else _anchor_value(sheet, where, anchor, unit) for where in _ANCHORS
    )
    return ForecastEngineSpec(
        basis,
        mode,
        _outflow_signs(sheet.blocks),
        anchor,
        revenue,
        debt,
        cash,
        undrawn,
        base_years=base_years,
        downside_years=downside_years,
    )


def project_snapshot_model(snapshot: snap.Snapshot) -> ProjectedModel:
    """The Model of `snapshot` as data: its period columns, projected blocks, per-row units and
    the typed forecast inputs. Cell text is as the readers give it; nothing is drawn."""
    found = _blocks(snapshot)
    axis = _model_periods(found)
    sheet = _model_sheet(
        snapshot, {key: block for key, block in found.items() if key[0] == MODEL}, axis
    )
    periods = _period_columns(sheet)
    return ProjectedModel(
        unit=sheet.unit.text if sheet.unit is not None else "",
        periods=periods,
        blocks=sheet.blocks,
        cell_written_columns=sheet.columns,
        row_units={
            key: unit.text
            for key, unit in sheet.units.items()
            if sheet.suffixes.get(key) != MIXED_CURRENCY
        },
        row_suffixes={key: text for key, text in sheet.suffixes.items() if text},
        period_dates={
            label: item.text for label, item in sheet.periods.items() if item.text != label
        },
        forecast_engine=_forecast_engine(snapshot, sheet, periods),
    )
