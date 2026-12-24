"""The Credit Snapshot Model sheet's projection (CS-6, CS-7, CS-8, CS-R1 to CS-R9).

`project` turns the Model-sheet cells the readers found into the template's sections, one cell per
period for every row, and an "As reported" block. Every figure is `Decimal`; a missing figure is a
gap with a reason, never zero. A written figure is never replaced by a computed one. All
arithmetic goes through `credit_snapshot_trailing`; this module only chooses the operands, in the
order CS-R3 gives, and lists the cells each computed figure used.
"""

from __future__ import annotations

import calendar
import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import ROUND_HALF_EVEN, Context, Decimal, Inexact, InvalidOperation, Overflow
from typing import NamedTuple, Protocol

from deploy_workflow import credit_snapshot as snap
from deploy_workflow import credit_snapshot_template as tpl
from deploy_workflow import credit_snapshot_trailing as tr
from deploy_workflow.owners.cpos_periods import period_of

_LOG = logging.getLogger(__name__)

MODEL = "Model"
AS_REPORTED = "As reported"
DASH = "–"
IS, CF, BS, CM = "Income statement", "Cash flow", "Balance sheet", "Credit metrics"
ASSUMPTIONS = "Assumptions"

# A reason that belongs to the whole row, so a window over it carries it (workings 13.3, item 2).
_ROW_LEVEL = frozenset({tr.NEEDS_SPLIT, tr.STATED_TWICE, tr.NO_ROW})
# The reader's bridge reasons a Model gap keeps verbatim (RC14); `unclassified` reads as CS-R8's.
_READER_REASONS = frozenset(
    {snap.NEEDS_ADD_BACK_IDS, snap.BRIDGE_RECONCILIATION_GAP, snap.BRIDGE_SCOPE_UNKNOWN}
)
_BRIDGE_TOTALS = frozenset({"Structuring EBITDA", "Less unrealised add-backs", "Adj. EBITDA"})
_STATEMENTS = ("T4.4", "T4.5", "T4.6")
_PRO_FORMA = "Pro forma interest and cover"
_PF_COLUMN = "PF LTM"
_SG_A = ("sga", "sg&a")
_COGS = ("COGS", "Cost of sales", "Cost of goods sold")
_EXACT = Context(prec=38, rounding=ROUND_HALF_EVEN, traps=[Inexact, InvalidOperation, Overflow])
# The app model's row label -> the quantity it states (the labels the workbook reader writes).
_APP_KEYS = {
    "Revenue": "revenue",
    "EBITDA": "ebitda",
    "Interest": "interest",
    "Capital expenditure": "capex",
    "Model cash from operations": "cfo",
    "Closing debt (carrying value)": "debt",
    "Closing debt": "debt",
    "Closing cash": "cash",
    "Net debt": "net_debt",
    "Undrawn facility": "undrawn",
    "Accessible liquidity": "liquidity",
    "Cash taxes and working capital, combined": "tax_wc",
    "Cash taxes": "cash_tax",
    "Change in working capital": "working_capital",
}
# A module-written ratio, and the Credit metrics row it may be placed on (CS-R7, first rule).
_APP_RATIOS = {
    "Total leverage (debt / EBITDA)": "Total leverage",
    "Senior secured leverage (secured debt / EBITDA)": "Senior secured leverage",
    "Net leverage (net debt / EBITDA)": "Net leverage",
    "Interest coverage (EBITDA / interest)": "Interest cover",
}
# The T4.9 fixed metrics on reported EBITDA and the Credit metrics row each may be placed on.
_REGISTER_RATIOS = {
    "total debt / ebitda": "Total leverage",
    "net debt / ebitda": "Net leverage",
    "ebitda / cash interest": "Interest cover",
}
_NO_ADJUSTMENTS_TABLE = "the handoff has no T4.17 register"  # the reader's words (absent)
_PERIOD_ROWS = frozenset({"Period start", "Period end"})
_METADATA_ROWS = frozenset({"Period dates"})
# A fixed row's source: its label, the forecast-inputs key naming it, ruled labels, app model key.
_Spec = tuple[str, str | None, tuple[str, ...], str | None]


class _Axis(Protocol):
    periods: tuple[str, ...]

    def label(self, column: str) -> str: ...


class _Op(NamedTuple):
    """One operand: a figure or the reason it is missing, the cells it used and its unit."""

    value: Decimal | str
    used: tuple[str, ...] = ()
    unit: str = ""


@dataclass(frozen=True)
class _Fig:
    kind: str
    text: str
    value: Decimal | None = None
    reason: str | None = None
    used: tuple[str, ...] = ()
    unit: str = ""
    source: snap.SnapshotCell | None = None


@dataclass
class _Group:
    """The cells of one source row, by period, and the unit the row states."""

    label: str
    section: str = ""
    unit: str = ""
    cells: dict[str, list[snap.SnapshotCell]] = field(default_factory=dict)

    @property
    def key(self) -> tuple[str, str]:
        return (self.label, self.section)


@dataclass(frozen=True)
class _AddBack:
    key: str
    label: str
    amount: snap.SnapshotCell | None
    status: str
    unit: str


@dataclass(frozen=True)
class _Entry:
    """One add-back in one period: its amount cell, its classification and its unit; `conflict`
    when the register and the bridge give it two amounts (RC29b)."""

    label: str
    amount: snap.SnapshotCell | None
    status: str
    unit: str
    conflict: bool = False


def _amount(entry: _Entry) -> Decimal | None:
    return _decimal(entry.amount.text) if entry.amount is not None else None


def _found_row(cell: snap.SnapshotCell) -> str:
    """The row as the reader found it: its block, its line and its occurrence key."""
    return f"row:{cell.block}:{cell.row}:{cell.row_key!r}"


def _addback_key(cell: snap.SnapshotCell) -> str:
    """The add-back's id where the reader kept a valid one, else the row it was found as."""
    if cell.row_key is not None and cell.row_key[0]:
        return cell.row_key[0].casefold()
    return _found_row(cell)


@dataclass
class _RegisterRow:
    """One T4.17 row as found: its amounts and classifications by period, and its unit."""

    amounts: dict[str, snap.SnapshotCell] = field(default_factory=dict)
    status: dict[str, str] = field(default_factory=dict)
    unit: str = ""


@dataclass(frozen=True)
class _Bridge:
    opening: Decimal | None
    addbacks: tuple[_AddBack, ...]
    reason: str | None  # the reader's own reason for Adj. EBITDA; None when it computed one
    opening_unit: str = ""


# --- small helpers --------------------------------------------------------------------------------


def _fold(text: str) -> str:
    return " ".join(text.casefold().split())


def _gap(reason: str, unit: str = "") -> _Fig:
    return _Fig(snap.GAP, DASH, reason=reason, unit=unit)


def _computed(value: Decimal, used: tuple[str, ...], unit: str = "") -> _Fig:
    return _Fig(snap.COMPUTED, format(value, "f"), value=value, used=used, unit=unit)


def _decimal(text: str) -> Decimal | None:
    return Decimal(text.replace(",", "")) if snap.figure(text) is not None else None


def _states_nothing(cell: snap.SnapshotCell) -> bool:
    text = _fold(cell.text)
    return (
        cell.kind == snap.GAP
        or text in {"", "–", "-", "—", "n.a.", "n/a", "na"}
        or text.startswith(
            ("not supplied", "not stated", "not applicable", "not calculable", "not in handoff")
        )
    )


def _from_cell(cell: snap.SnapshotCell, unit: str) -> _Fig:
    """The handoff's cell as written, or the gap a cell that states nothing is."""
    if cell.kind == snap.GAP and cell.written and cell.module == "Model output":
        # the module's own stated reason (a forecast value it could not give), with its source
        return _Fig(snap.GAP, DASH, reason=cell.written, unit=unit, source=cell)
    if _states_nothing(cell):
        return _gap(tr.NOT_IN_HANDOFF, unit)
    return _Fig(snap.COPIED, cell.text, value=_decimal(cell.text), unit=unit, source=cell)


def _stated(cells: list[snap.SnapshotCell], unit: str) -> _Fig:
    if len({cell.text for cell in cells}) > 1:
        return _gap(tr.STATED_TWICE, unit)
    return _from_cell(cells[0], unit)


def _ref(section: str, row: str, period: str) -> str:
    return f"{section} > {row} > {period}"


def _op(ref: str, fig: _Fig) -> _Op:
    if fig.kind == snap.GAP:
        return _Op(fig.reason or tr.NOT_IN_HANDOFF, (), fig.unit)
    if fig.value is None:
        return _Op(tr.NOT_EXACT, (), fig.unit)
    return _Op(fig.value, (ref,), fig.unit)


def _unit_key(unit: str) -> str:
    """A unit by the repository's money-unit reading (`US$m` and `USD millions` agree)."""
    parts = snap._money_unit_parts(unit)
    return f"{parts[0]} {parts[1]}" if parts is not None else _fold(unit)


def _unit_text(cell: snap.SnapshotCell | None) -> str:
    """A Unit cell's stated unit; a gap cell or a bare dash states none."""
    if cell is None or cell.kind == snap.GAP:
        return ""
    text = cell.text.strip()
    return "" if text in ("", "-", "\u2013", "\u2014") else text


def _unit_differs(first: str, second: str) -> bool:
    """Two stated units that differ; a blank unit, or `not in handoff`, is unknown, not a clash."""
    unknown = ("", tr.NOT_IN_HANDOFF)
    return first not in unknown and second not in unknown and _unit_key(first) != _unit_key(second)


def _units_clash(first: _Op, second: _Op) -> bool:
    if isinstance(first.value, str) or isinstance(second.value, str):
        return False
    return bool(first.unit and second.unit and _unit_key(first.unit) != _unit_key(second.unit))


def _calc(
    function: Callable[[tr.Figure, tr.Figure], Decimal | str], first: _Op, second: _Op
) -> _Fig:
    if _units_clash(first, second):
        return _gap(tr.UNITS)
    result = function(first.value, second.value)
    if isinstance(result, str):
        return _gap(result)
    return _computed(result, first.used + second.used)


def _magnitude(op: _Op) -> _Op:
    return _Op(tr.magnitude(op.value), op.used, op.unit)


def _exact(function: Callable[[Decimal, Decimal], Decimal], values: list[Decimal]) -> Decimal | str:
    total = values[0]
    try:
        for value in values[1:]:
            total = function(total, value)
    except (Inexact, InvalidOperation, Overflow):
        return tr.NOT_EXACT
    return total


def _combine(parts: list[_Op], sign: int, unit: str = "") -> _Fig:
    """The exact sum of the operands (or the first one less the rest, `sign` -1)."""
    for part in parts:
        if isinstance(part.value, str):
            return _gap(part.value)
    values = [part.value for part in parts if not isinstance(part.value, str)]
    if sign < 0:
        result = _exact(_EXACT.subtract, values)
    else:
        result = _exact(_EXACT.add, values)
    used = tuple(ref for part in parts for ref in part.used)
    return _gap(result) if isinstance(result, str) else _computed(result, used, unit)


def _pkey(label: str) -> tuple[str, int, int] | None:
    """`(kind, fiscal year, quarters)` of a period label; a Base or Downside year is SCENARIO."""
    base = label.partition(" / ")[0]
    found = period_of(base)
    if found is not None:
        return found
    word, _, year = base.partition(" FY")
    if word in ("Base", "Downside") and year.isdigit() and len(year) == 4:
        return ("SCENARIO", int(year), 4)
    return None


def _end(key: tuple[str, int, int] | None) -> date | None:
    if key is None or key[0] not in ("QUARTER", "YTD"):
        return None
    month = 3 * key[2]
    return date(key[1], month, calendar.monthrange(key[1], month)[1])


def _earlier(key: tuple[str, int, int] | None) -> tuple[str, int, int] | None:
    if key is None:
        return None
    if key[0] == "SCENARIO":
        return ("FY", key[1] - 1, 4)
    return (key[0], key[1] - 1, key[2])


# --- reading what the readers found ---------------------------------------------------------------


class _Source:
    """The Model-sheet cells the readers found, sorted by what they are."""

    def __init__(self, found: Mapping[tuple[str, str], snap.Block], axis: _Axis) -> None:
        self.found = found
        self.axis = axis
        self.periods = tuple(axis.periods)
        self._known = frozenset(self.periods)
        self.groups: list[tuple[str, _Group]] = []  # statement rows, in the order found
        self._groups: dict[tuple[str, str, str], _Group] = {}
        self.app: dict[str, _Group] = {}
        self.net_debt: _Group | None = None
        self.pro_forma: dict[str, snap.SnapshotCell] = {}
        self.pro_forma_units: dict[str, str] = {}
        self.register: dict[str, _Group] = {}  # T4.9 rows, by folded metric name
        self.ends: dict[str, date] = {}
        for name in ("Financials", "Source financials"):
            block = found.get((MODEL, name))
            for cell in block.cells if block is not None else ():
                self._sort(cell)
        self._read_pro_forma()
        self._read_ends()

    def period(self, cell: snap.SnapshotCell) -> str | None:
        label = self.axis.label(cell.column)
        return label if label in self._known else None

    def add(self, group: _Group, cell: snap.SnapshotCell) -> None:
        if cell.column == "Unit":
            group.unit = group.unit or _unit_text(cell)
        elif (period := self.period(cell)) is not None:
            group.cells.setdefault(period, []).append(cell)

    def _sort(self, cell: snap.SnapshotCell) -> None:
        if cell.module == "Model output":
            if cell.row not in _METADATA_ROWS:
                self.add(self.app.setdefault(cell.row, _Group(cell.row)), cell)
        elif cell.section == "Net debt data":
            if cell.row == "Net debt":
                self.net_debt = self.net_debt or _Group(cell.row, cell.section)
                self.add(self.net_debt, cell)
        elif cell.section is not None and cell.section[:4] in _STATEMENTS:
            self._statement(cell.section[:4], cell)
        elif cell.section is not None and cell.section.startswith("T4.9"):
            self.add(
                self.register.setdefault(_fold(cell.row), _Group(cell.row, cell.section)), cell
            )

    def _statement(self, code: str, cell: snap.SnapshotCell) -> None:
        key = (code, cell.row, cell.section or "")
        group = self._groups.get(key)
        if group is None:
            group = self._groups[key] = _Group(cell.row, cell.section or "")
            self.groups.append((code, group))
        self.add(group, cell)

    def _read_pro_forma(self) -> None:
        block = self.found.get((MODEL, _PRO_FORMA))
        for cell in block.cells if block is not None else ():
            if self.axis.label(cell.column) == _PF_COLUMN:
                self.pro_forma[cell.row] = cell
            elif cell.column == "Reporting unit":
                self.pro_forma_units[cell.row] = _unit_text(cell)

    def _read_ends(self) -> None:
        """The period end dates the handoff's Period table prints, by period label."""
        block = self.found.get((MODEL, "Period dates"))
        for cell in block.cells if block is not None else ():
            try:
                self.ends[cell.row] = date.fromisoformat(cell.text)
            except ValueError:  # no usable printed date: the column falls back (RC28), logged
                _LOG.warning("credit snapshot model: period end %r is not a date", cell.text)

    def statement(self, code: str) -> list[_Group]:
        return [group for kind, group in self.groups if kind == code]

    def app_by_key(self, key: str) -> _Group | None:
        return next(
            (group for label, group in self.app.items() if _APP_KEYS.get(label) == key), None
        )

    def by_row(self, name: str) -> dict[str, _Group]:
        """The period rows of a block, by label; the block's own `Gap` line is not a row."""
        block = self.found.get((MODEL, name))
        rows: dict[str, _Group] = {}
        for cell in block.cells if block is not None else ():
            if cell.row != "Gap":
                self.add(rows.setdefault(cell.row, _Group(cell.row, cell.section or "")), cell)
        return rows

    def attributes(self, name: str) -> dict[str, dict[str, snap.SnapshotCell]]:
        """The non-period columns of a block's rows (an instrument's Type, Principal ...)."""
        block = self.found.get((MODEL, name))
        rows: dict[str, dict[str, snap.SnapshotCell]] = {}
        for cell in block.cells if block is not None else ():
            if cell.row != "Gap" and cell.row not in _PERIOD_ROWS:
                rows.setdefault(cell.row, {})[cell.column] = cell
        return rows

    def _register_rows(self) -> list[_RegisterRow]:
        block = self.found.get((MODEL, "EBITDA adjustments"))
        suffix = " linked realization"
        rows: dict[tuple[str, tuple[str, str, int] | None], _RegisterRow] = {}
        for cell in block.cells if block is not None else ():
            if cell.row in _PERIOD_ROWS or cell.row == "Gap":
                continue
            row = rows.setdefault((cell.row, cell.row_key), _RegisterRow())
            if cell.column.endswith(suffix):
                row.status[self.axis.label(cell.column.removesuffix(suffix))] = cell.text
            elif cell.column == "Unit":
                row.unit = _unit_text(cell)
            elif (period := self.period(cell)) is not None:
                row.amounts[period] = cell
        return list(rows.values())

    def register_addbacks(self) -> dict[str, dict[str, _Entry]]:
        """The T4.17 perioded register (CS-R8 case 3): each add-back, by id and period. A row
        without a valid id, or a second row with an id already taken in the period, keeps the
        row it was found as: no row overwrites another."""
        entries: dict[str, dict[str, _Entry]] = {}
        for row in self._register_rows():
            for period, amount in row.amounts.items():
                key = _addback_key(amount)
                if period in entries.get(key, {}):
                    key = _found_row(amount)
                entries.setdefault(key, {})[period] = _Entry(
                    amount.row, amount, row.status.get(period, ""), row.unit
                )
        return entries

    def bridge(self) -> _Bridge | None:
        rows = self.attributes("EBITDA bridge")
        if not rows:
            return None
        labels = list(rows)
        first = rows[labels[0]].get("Bridge")
        addbacks = []
        for label, cells in rows.items():
            status = cells.get("Add-back status")
            if status is None or label in _BRIDGE_TOTALS or status.text == "not applicable":
                continue
            amount, unit = cells.get("Bridge"), cells.get("Unit")
            key = _addback_key(status)
            addbacks.append(_AddBack(key, label, amount, status.text, _unit_text(unit)))
        total = rows.get("Adj. EBITDA", {}).get("Bridge")
        reason = total.text if total is not None and total.kind == snap.GAP else None
        opening = _decimal(first.text) if first is not None and first.kind != snap.GAP else None
        opening_unit = _unit_text(rows[labels[0]].get("Unit"))
        return _Bridge(opening, tuple(addbacks), reason, opening_unit)


# --- the projection -------------------------------------------------------------------------------


class _Builder:
    def __init__(self, source: _Source, named: Mapping[str, tuple[str, str]]) -> None:
        self.src = source
        self.named = named
        self.periods = source.periods
        self.rows: dict[tuple[str, str], dict[str, _Fig]] = {}
        self.issuer: dict[tuple[str, str], list[str]] = {}
        self.lines: dict[tuple[str, str], list[snap.SnapshotCell]] = {}
        self.taken: set[tuple[str, str]] = set()
        self.app_taken: set[str] = set()
        self.reported: dict[str, dict[str, _Fig]] = {}
        self.reported_suffixes: dict[str, str] = {}
        self._segment_metrics: list[tuple[str, str, _Group]] = []
        self.placed: set[tuple[str, str]] = set()  # (written ratio's row, period) shown elsewhere
        self.adjusted_stated, self.case1 = self._adjusted_columns()
        self.named_reported = self._named_is("ebitda", "ebitda (reported)")

    def _adjusted_columns(self) -> tuple[bool, frozenset[str]]:
        """CS-R8 per column (RC27, RC27b): whether Adjusted EBITDA or add-backs are stated, and the
        columns that are case 1 (Adj. EBITDA is reported EBITDA). A column is case 1 only when
        the issuer has no add-backs at all, and Adjusted EBITDA is not stated in that column."""
        groups = [g for g in self.src.statement("T4.4") if _fold(g.label) == "ebitda (adjusted)"]
        figures = {
            p
            for g in groups
            for p, cells in g.cells.items()
            if any(not _states_nothing(c) for c in cells)
        }
        bridge = self.src.bridge()
        if (bridge is not None and bridge.addbacks) or self.src.register_addbacks():
            return True, frozenset()
        if not figures:
            return False, frozenset(self.periods)
        return True, frozenset(p for g in groups for p in g.cells if p not in figures)

    # operands

    def _named_label(self, key: str) -> str | None:
        found = self.named.get(key)
        return found[0] if found is not None else None

    def _named_is(self, key: str, label: str) -> bool:
        found = self._named_label(key)
        return found is not None and _fold(found) == label

    def _own(self, row: tuple[str, str], period: str) -> _Op:
        return _op(_ref(*row, period), self.rows[row][period])

    def _kind(self, period: str) -> str:
        """QUARTER, YTD, FY or SCENARIO; OWN for LTM and PF columns; UNREADABLE otherwise (RC30)."""
        key = _pkey(period)
        if key is not None:
            return key[0]
        return "OWN" if period.startswith(("LTM", "PF", "Prior LTM")) else "UNREADABLE"

    def _end_of(self, period: str) -> date | None:
        """The date the handoff prints for the period, else its fiscal year and quarter (RC28);
        a year-to-date column with none ends with its last quarter (RC28b)."""
        printed = self.src.ends.get(period.partition(" / ")[0])
        if printed is not None:
            return printed
        key = _pkey(period)
        if key is not None and key[0] == "FY":
            return date(key[1], 12, 31)
        if key is not None and key[0] == "YTD":
            quarter = ("QUARTER", key[1], key[2])
            last = next((p for p in self.periods if _pkey(p) == quarter), None)
            if last is not None:
                return self._end_of(last)
        return _end(key)

    def _quarters(self, row: tuple[str, str]) -> list[tuple[tr.Quarter, str]]:
        quarters = []
        for period in self.periods:
            end = self._end_of(period)
            if self._kind(period) == "QUARTER" and end is not None:
                fig = self.rows[row][period]
                value = fig.value if fig.kind != snap.GAP else None
                quarters.append((tr.Quarter(end, value, _unit_key(fig.unit)), period))
        return quarters

    def _carry(self, row: tuple[str, str], periods: list[str], reason: str) -> str:
        for period in periods:
            fig = self.rows[row][period]
            if fig.kind == snap.GAP and fig.reason in _ROW_LEVEL and fig.reason is not None:
                return fig.reason
        return reason

    def _trail(self, row: tuple[str, str], period: str) -> _Op:
        """The flow of the window ending in `period`, or the column's own figure."""
        kind = self._kind(period)
        if kind == "UNREADABLE":
            return _Op(tr.PERIOD_UNREADABLE)
        end = self._end_of(period)
        if kind not in ("QUARTER", "YTD") or end is None:
            return self._own(row, period)
        quarters = self._quarters(row)
        labels = {quarter.end: label for quarter, label in quarters}
        four = tr.window([quarter for quarter, _ in quarters], end)
        recent = sorted((q for q, _ in quarters if q.end <= end), key=lambda q: q.end)[-4:]
        if isinstance(four, tuple):
            total = tr.trailing_sum(four)
            if not isinstance(total, str):
                used = tuple(_ref(*row, labels[quarter.end]) for quarter in four)
                return _Op(total, used, four[0].unit)
            reason = total
        else:
            reason = four
        return _Op(self._carry(row, [labels[q.end] for q in recent], reason))

    def _put(self, section: str, row: str, figs: dict[str, _Fig]) -> dict[str, _Fig]:
        self.rows[(section, row)] = figs
        return figs

    def _issuer(self, section: str, kind: str, label: str) -> None:
        self.issuer.setdefault((section, kind), []).append(label)

    # CS-R3: where a fixed row's figure comes from

    def _steps(self, key: str | None, *labels: str) -> list[tuple[str, ...]]:
        named = self._named_label(key) if key is not None else None
        return [*([(named,)] if named else []), *([labels] if labels else [])]

    def _assemble(self, primary: _Group | None, app: _Group | None) -> dict[str, _Fig]:
        if app is not None:
            self.app_taken.add(app.label)
        if primary is None and app is None:
            return {period: _gap(tr.NO_ROW) for period in self.periods}
        figs: dict[str, _Fig] = {}
        for period in self.periods:
            if primary is not None and primary.cells.get(period):
                figs[period] = _stated(primary.cells[period], primary.unit)
            elif app is not None and app.cells.get(period):
                figs[period] = _stated(app.cells[period], app.unit)
            else:
                figs[period] = _gap(tr.NOT_IN_HANDOFF)
        return figs

    def _match(self, code: str, steps: list[tuple[str, ...]]) -> list[_Group]:
        for step in steps:
            wanted = {_fold(label) for label in step}
            found = [g for g in self.src.statement(code) if _fold(g.label) in wanted]
            if found:
                return found
        return []

    def _pull(
        self, code: str, steps: list[tuple[str, ...]], app_key: str | None = None
    ) -> dict[str, _Fig]:
        everything = self._match(code, steps)
        self.taken.update(group.key for group in everything)
        matched = self._one_per_statement(everything)
        if len(matched) > 1:
            return {period: _gap(tr.STATED_TWICE) for period in self.periods}
        app = self.src.app_by_key(app_key) if app_key is not None else None
        return self._assemble(matched[0] if matched else None, app)

    @staticmethod
    def _one_per_statement(groups: list[_Group]) -> list[_Group]:
        """Two readings of one handoff line (same section, same figures) are one statement
        (RC25); a different second line is another."""
        kept: list[_Group] = []
        seen: set[frozenset[tuple[str, str, str]]] = set()
        for group in groups:
            lines = frozenset(
                (cell.section or "", period, cell.text)
                for period, cells in group.cells.items()
                for cell in cells
            )
            if lines not in seen:
                seen.add(lines)
                kept.append(group)
        return kept

    def _app_only(self, key: str, absent: str, missing: str) -> dict[str, _Fig]:
        app = self.src.app_by_key(key)
        if app is None:
            return {period: _gap(absent) for period in self.periods}
        self.app_taken.add(app.label)
        return {
            period: _stated(app.cells[period], app.unit) if app.cells.get(period) else _gap(missing)
            for period in self.periods
        }

    # Income statement

    def income(self) -> None:
        self._put(IS, "Revenue", self._pull("T4.4", self._steps("revenue", "Revenue"), "revenue"))
        self._yoy(IS, "Revenue", "Revenue YoY")
        self._put(IS, "Cost of sales", self._pull("T4.4", self._steps(None, *_COGS)))
        self._put(IS, "Gross profit", self._pull("T4.4", self._steps(None, "Gross profit")))
        self._yoy(IS, "Gross profit", "Gross profit YoY")
        self._margin(IS, "Gross profit", "Gross profit margin")
        for row, labels in (
            ("Operating expenses", ("Operating expenses", "OPEX")),
            ("EBIT", ("EBIT",)),
            (
                "D&A",
                ("D&A", "Depreciation and amortisation", "Depreciation and amortization"),
            ),
        ):
            self._put(IS, row, self._pull("T4.4", self._steps(None, *labels)))
        self._ebitda()
        self._adjusted()
        self._margin(IS, "Adj. EBITDA", "Adj. EBITDA margin")
        self._yoy(IS, "Adj. EBITDA", "Adj. EBITDA YoY")
        self._segments()

    def _yoy(self, section: str, base: str, row: str) -> None:
        by_key = {key: period for period in self.periods if (key := _pkey(period)) is not None}
        figs = {}
        for period in self.periods:
            earlier = self._year_earlier(period, by_key)
            if earlier is None:
                figs[period] = _gap(tr.NO_YEAR_EARLIER)
                continue
            figs[period] = _calc(
                tr.change, self._own((section, base), period), self._own((section, base), earlier)
            )
        self._put(section, row, figs)

    def _year_earlier(self, period: str, by_key: dict[tuple[str, int, int], str]) -> str | None:
        """The column a YoY compares with (CS-R6): a Base or Downside year takes the same
        scenario's previous year when on the sheet, else the last historic year; LTM takes
        Prior LTM when on the sheet."""
        key = _pkey(period)
        if key is None:
            return "Prior LTM" if period.startswith("LTM") and "Prior LTM" in self.periods else None
        if key[0] == "SCENARIO":
            same = f"{period.partition(' FY')[0]} FY{key[1] - 1}"
            if same in self.periods:
                return same
        return by_key.get(_earlier(key) or ("", 0, 0))

    def _margin(self, section: str, base: str, row: str) -> None:
        self._put(
            section,
            row,
            {
                period: _calc(
                    tr.ratio, self._own((section, base), period), self._own((IS, "Revenue"), period)
                )
                for period in self.periods
            },
        )

    def _ebitda(self) -> None:
        reported = self._named_is("ebitda", "ebitda (reported)")
        adjusted = self._named_is("ebitda", "ebitda (adjusted)")
        ebitda = self._pull(
            "T4.4", self._steps(None, "EBITDA (Reported)"), "ebitda" if reported else None
        )
        self._put(IS, "EBITDA", ebitda)
        steps = self._steps(None, "EBITDA (Adjusted)")
        stated = self._pull("T4.4", steps, "ebitda" if adjusted else None)
        reported_as_structuring = self._copy_of((IS, "EBITDA"))
        self._put(
            IS,
            "Structuring EBITDA",
            {p: reported_as_structuring[p] if p in self.case1 else stated[p] for p in self.periods},
        )

    def _copy_of(self, row: tuple[str, str]) -> dict[str, _Fig]:
        """The figures of `row` as computed cells that name it, gaps keeping their reason."""
        figs = {}
        for period in self.periods:
            op = self._own(row, period)
            fig = self.rows[row][period]
            figs[period] = (
                _gap(op.value, fig.unit)
                if isinstance(op.value, str)
                else _computed(op.value, op.used, fig.unit)
            )
        return figs

    def _bridge_period(self, bridge: _Bridge | None) -> str | None:
        if bridge is None or bridge.opening is None:
            return None
        ebitda = self.rows[(IS, "EBITDA")]
        found = [
            period
            for period in self.periods
            if self._kind(period) == "FY" and ebitda[period].value == bridge.opening
        ]
        return found[0] if len(found) == 1 else None

    def _entries(self, bridge: _Bridge | None, period: str | None) -> dict[str, dict[str, _Entry]]:
        """Every add-back by id and period: the chart bridge's (in its period), then the perioded
        register's (CS-R8 case 3). An id both give is one add-back, the bridge's amount, flagged
        when the register's differs (RC29b)."""
        entries: dict[str, dict[str, _Entry]] = {}
        if bridge is not None and period is not None:
            for addback in bridge.addbacks:
                entry = _Entry(addback.label, addback.amount, addback.status, addback.unit)
                entries.setdefault(addback.key, {})[period] = entry
        for key, by_period in self.src.register_addbacks().items():
            for p, entry in by_period.items():
                have = entries.setdefault(key, {}).get(p)
                if have is None:
                    entries[key][p] = entry
                elif _amount(have) != _amount(entry):
                    entries[key][p] = replace(have, conflict=True)
        return self._by_currency(entries)

    def _by_currency(self, entries: dict[str, dict[str, _Entry]]) -> dict[str, dict[str, _Entry]]:
        """RC2b: an add-back whose periods are stated in different units keeps the latest
        period's unit on its own row and each other unit on a row of its own, so no row mixes
        currencies unmarked."""
        split: dict[str, dict[str, _Entry]] = {}
        for key, by_period in entries.items():
            known = [p for p in self.periods if p in by_period and by_period[p].unit]
            latest = _unit_key(by_period[known[-1]].unit) if known else ""
            for p in self.periods:
                if p not in by_period:
                    continue
                unit = _unit_key(by_period[p].unit) if by_period[p].unit else latest
                split.setdefault(key if unit == latest else f"{key}|{unit}", {})[p] = by_period[p]
        return split

    def _adjusted(self) -> None:
        bridge = self.src.bridge() if self.adjusted_stated else None
        period = self._bridge_period(bridge)
        entries = self._entries(bridge, period) if self.adjusted_stated else {}
        self._adjustments_gap()
        display = self._addback_rows(entries)
        reported = self._copy_of((IS, "EBITDA"))
        adjustments: dict[str, _Fig] = {}
        adjusted: dict[str, _Fig] = {}
        for p in self.periods:
            if p in self.case1:
                adjustments[p], adjusted[p] = _gap(tr.NO_ADD_BACKS), reported[p]
                continue
            reason = self._split_reason(p, p == period, bridge, entries)
            if reason is not None:
                adjustments[p], adjusted[p] = _gap(reason), _gap(reason)
            else:
                adjustments[p], adjusted[p] = self._figures(p, entries, display)
        self._put(IS, "Adjustments", adjustments)
        self._put(IS, "Adj. EBITDA", adjusted)
        self._put(CF, "Adj. EBITDA", dict(adjusted))

    def _adjustments_gap(self) -> None:
        """A T4.17 table the handoff has but the reader refused keeps its one-sentence gap line
        after the add-back rows, as an unreadable Operating KPIs table does (AGENTS.md: a gap
        stays explicit). A handoff without a T4.17 register (the reader's `has no`) has nothing
        to say, and the key draws no line for it."""
        block = self.src.found.get((MODEL, "EBITDA adjustments"))
        lines = [
            c
            for c in (block.cells if block is not None else ())
            if c.row == "Gap" and c.written != _NO_ADJUSTMENTS_TABLE
        ]
        if lines:
            self.lines[(IS, "unrealised add-back")] = [
                replace(cell, sheet=MODEL, block=IS) for cell in lines
            ]

    def _addback_rows(self, entries: dict[str, dict[str, _Entry]]) -> dict[str, str]:
        """The add-back rows, realised first, then the unrealised, then those classified neither
        way (RC10); a row's group is the first classification its periods give, its name the
        first wording (the bridge's)."""
        shown: dict[str, str] = {}
        groups: dict[str, list[str]] = {"realised": [], "unrealised": [], "": []}
        for key, by_period in entries.items():
            kinds = [by_period[p].status for p in self.periods if p in by_period]
            groups[next((k for k in kinds if k in ("realised", "unrealised")), "")].append(key)
        order = [
            (key, status, kind)
            for status, kind in (
                ("realised", "realised add-back"),
                ("unrealised", "unrealised add-back"),
                ("", "unrealised add-back"),
            )
            for key in groups[status]
        ]
        # an add-back kept apart for its unit comes after the others, so the others keep the names
        for key, status, kind in sorted(order, key=lambda o: "|" in o[0]):
            suffix = "" if status else " (unclassified)"
            label = next(iter(entries[key].values())).label
            shown[key] = self._unique(IS, f"{label}{suffix}", "add-back")
            figs = {p: _gap(tr.NEEDS_SPLIT) for p in self.periods}
            for p, entry in entries[key].items():
                amount = entry.amount
                figs[p] = _from_cell(amount, entry.unit) if amount else _gap(tr.NOT_IN_HANDOFF)
            self._put(IS, shown[key], figs)
            self._issuer(IS, kind, shown[key])
        return shown

    def _split_reason(
        self,
        period: str,
        bridge_period: bool,
        bridge: _Bridge | None,
        entries: dict[str, dict[str, _Entry]],
    ) -> str | None:
        """Why Adj. EBITDA is unknown in this column (CS-R8), or None when it can be computed."""
        here = [by_period[period] for by_period in entries.values() if period in by_period]
        if bridge_period and bridge is not None and self._opening_clash(bridge, period):
            return tr.UNITS
        if bridge_period and bridge is not None and bridge.reason is not None:
            return bridge.reason if bridge.reason in _READER_REASONS else tr.NEEDS_SPLIT
        if any(e.status not in ("realised", "unrealised") for e in here):
            return tr.NEEDS_SPLIT
        if not here:
            return None if bridge_period else tr.NEEDS_SPLIT
        if any(e.conflict for e in here):
            return snap.BRIDGE_RECONCILIATION_GAP
        return self._reconciliation(period, here)

    def _opening_clash(self, bridge: _Bridge, period: str) -> bool:
        """CS-R7: the bridge's opening EBITDA is stated in another unit than the Model's row."""
        unit = self.rows[(IS, "EBITDA")][period].unit
        return _unit_differs(bridge.opening_unit, unit)

    def _reconciliation(self, period: str, here: list[_Entry]) -> str | None:
        """Reported EBITDA plus every add-back must equal Structuring EBITDA (CS-R8, RC29b)."""
        reported = self.rows[(IS, "EBITDA")][period].value
        structuring = self.rows[(IS, "Structuring EBITDA")][period].value
        amounts = [_amount(e) for e in here]
        unit = self.rows[(IS, "Structuring EBITDA")][period].unit
        if any(_unit_differs(e.unit, unit) for e in here):
            return tr.UNITS
        if reported is None or structuring is None or any(a is None for a in amounts):
            return tr.NEEDS_SPLIT
        total = _exact(_EXACT.add, [reported, *(a for a in amounts if a is not None)])
        if isinstance(total, str) or total != structuring:
            return snap.BRIDGE_RECONCILIATION_GAP
        return None

    def _figures(
        self, period: str, entries: dict[str, dict[str, _Entry]], display: dict[str, str]
    ) -> tuple[_Fig, _Fig]:
        """Adjustments and Adj. EBITDA of a column where every add-back is classified (CS-R7)."""

        def of(status: str) -> list[_Op]:
            return [
                self._own((IS, display[key]), period)
                for key, by_period in entries.items()
                if period in by_period and by_period[period].status == status
            ]

        realised = of("realised")
        adjustments = _combine(realised, 1) if realised else _gap(tr.NO_ADD_BACKS)
        base = self._own((IS, "Structuring EBITDA"), period)
        unit = self.rows[(IS, "Structuring EBITDA")][period].unit
        if any(_unit_differs(base.unit, op.unit) for op in (*realised, *of("unrealised"))):
            return _gap(tr.UNITS), _gap(tr.UNITS)
        return adjustments, _combine([base, *of("unrealised")], -1, unit)

    def _fixed_labels(self, section: str) -> set[str]:
        return {
            row.label
            for template in tpl.MODEL_SECTIONS
            if template.title == section
            for row in template.rows
            if row.label is not None
        }

    def _unique(self, section: str, label: str, kind: str) -> str:
        """An issuer row's display: its own name, or with its kind in brackets when a fixed row
        or another issuer row of the section already has that name (RC22)."""
        fixed = self._fixed_labels(section)
        taken = fixed | {
            name for (title, _), names in self.issuer.items() if title == section for name in names
        }
        shown = f"{label} ({kind})" if label in fixed else label
        base, number = shown, 1
        while shown in taken:  # a repeated caption: the second is `name (2)`
            number += 1
            shown = f"{base} ({number})"
        return shown

    def _segments(self) -> None:
        for label, group in self.src.by_row("Segment data").items():
            name, separator, metric = label.partition(" · ")
            if separator and not metric.casefold().startswith(("revenue", "sales")):
                self._segment_metrics.append((f"{name} {metric}", f" {metric}", group))
                continue
            shown = self._unique(IS, name, "segment")
            self._put(IS, shown, self._plain(group))
            self._issuer(IS, "segment", shown)
            growth = self._unique(IS, f"{shown} YoY", "segment")
            self._yoy(IS, shown, growth)
            self._issuer(IS, "segment", growth)

    def _plain(self, group: _Group | None) -> dict[str, _Fig]:
        """A row of issuer figures as written; a period it does not state is `not in handoff`."""
        return {
            period: _stated(group.cells[period], group.unit)
            if group is not None and group.cells.get(period)
            else _gap(tr.NOT_IN_HANDOFF)
            for period in self.periods
        }

    # Cash flow

    def cash_flow(self) -> None:
        interest = self._pull("T4.5", self._steps("interest", "Cash Interest Paid"), "interest")
        self._put(CF, "Cash interest", self._with_pro_forma(interest, "Pro forma interest"))
        statement: tuple[_Spec, ...] = (
            ("Leases", None, ("Leases", "Lease payments"), None),
            ("Cash taxes", "taxes", ("Cash taxes paid", "Cash Taxes Paid"), "cash_tax"),
            ("Other", None, ("Other",), None),
            ("FFO", None, ("FFO",), None),
            ("Change in working capital", "wc", (), "working_capital"),
        )
        for row, key, labels, app in statement:
            self._put(CF, row, self._pull("T4.5", self._steps(key, *labels), app))
        self._put(
            CF,
            "Cash taxes and working capital, combined",
            self._app_only("tax_wc", tr.NO_ROW, tr.NOT_IN_HANDOFF),
        )
        rest: tuple[_Spec, ...] = (
            ("CFO", None, ("Net Cash from Operating Activities",), "cfo"),
            ("Capex and intangibles", "capex", (), "capex"),
            ("FCF", "fcf", (), None),
            ("Acquisitions", None, ("Acquisitions",), None),
            (
                "Debt issued (repaid)",
                None,
                ("Debt issuance and repayment", "Net debt issued (repaid)"),
                None,
            ),
            (
                "Equity issued (repurchased)",
                None,
                ("Equity issuance and buyback", "Net equity issued (repurchased)"),
                None,
            ),
            ("Dividends", None, ("Dividends",), None),
            ("Net cash flow", None, ("Net Cash Change",), None),
        )
        for row, key, labels, app in rest:
            self._put(CF, row, self._pull("T4.5", self._steps(key, *labels), app))

    def _with_pro_forma(self, figs: dict[str, _Fig], label: str) -> dict[str, _Fig]:
        cell = self.src.pro_forma.get(label)
        if cell is None or _PF_COLUMN not in figs:
            return figs
        if figs[_PF_COLUMN].kind == snap.GAP:
            unit = self.src.pro_forma_units.get(label, "")
            figs = {**figs, _PF_COLUMN: _from_cell(cell, unit)}
        return figs

    # Balance sheet

    def balance_sheet(self) -> None:
        self._put(BS, "Cash", self._pull("T4.6", self._steps("cash", "Cash & Equivalents"), "cash"))
        self._put(BS, "Total debt", self._pull("T4.6", self._steps("debt", "Total Debt"), "debt"))
        self._put(BS, "Undrawn revolver", self._app_only("undrawn", tr.NO_MODEL, tr.NO_MODEL))
        self._put(BS, "Liquidity", self._app_only("liquidity", tr.NO_MODEL, tr.NO_MODEL))
        instruments = self.src.attributes("Debt instruments")
        revolvers = [n for n, cells in instruments.items() if self._is_revolver(cells)]
        self._put(BS, "Revolver size", self._revolver(instruments, revolvers, "Commitment"))
        self._put(BS, "Revolver margin", self._revolver(instruments, revolvers, "Coupon or Margin"))
        self._facilities(instruments)
        for row, labels in (
            ("Finance leases", ("Finance leases", "Finance lease liabilities")),
            ("Secured debt", ("Senior Secured Debt", "Senior debt", "Secured debt")),
            ("Unsecured debt", ("Senior Unsecured Debt", "Unsecured debt")),
        ):
            self._put(BS, row, self._pull("T4.6", self._steps(None, *labels)))
        self._put(
            BS, "Net debt", self._assemble(self.src.net_debt, self.src.app_by_key("net_debt"))
        )
        for name, ruled in (
            ("Net receivables", ("Trade Receivables", "Net receivables")),
            ("Inventories", ("Inventories",)),
            ("Payables", ("Trade Payables", "Payables")),
        ):
            self._put(BS, name, self._pull("T4.6", self._steps(None, *ruled)))

    @staticmethod
    def _is_revolver(cells: dict[str, snap.SnapshotCell]) -> bool:
        kind = cells.get("Type")
        return kind is not None and _fold(kind.text) == "revolver"

    def _balance_column(self) -> str | None:
        """The facility column (RC23b): the column of any kind whose end is the latest printed (or
        fallback) end, the instrument table being at the latest balance date; at equal dates the
        fiscal year, then the year to date, then the quarter."""
        rank = {"FY": 2, "YTD": 1, "QUARTER": 0}
        found = [
            (end, rank[self._kind(p)], p)
            for p in self.periods
            if self._kind(p) in rank and (end := self._end_of(p)) is not None
        ]
        return max(found)[2] if found else None

    def _latest_only(self, cell: snap.SnapshotCell | None) -> dict[str, _Fig]:
        figs = {period: _gap(tr.LATEST_ONLY) for period in self.periods}
        latest = self._balance_column()
        if latest is not None:
            figs[latest] = _from_cell(cell, "") if cell is not None else _gap(tr.NOT_IN_HANDOFF)
        return figs

    def _revolver(
        self, instruments: dict[str, dict[str, snap.SnapshotCell]], names: list[str], column: str
    ) -> dict[str, _Fig]:
        if not names:
            return {period: _gap(tr.NO_ROW) for period in self.periods}
        if len(names) > 1:
            return {period: _gap(tr.STATED_TWICE) for period in self.periods}
        return self._latest_only(instruments[names[0]].get(column))

    def _facilities(self, instruments: dict[str, dict[str, snap.SnapshotCell]]) -> None:
        for name, cells in instruments.items():
            shown = self._unique(BS, name, "facility")
            self._put(BS, shown, self._latest_only(cells.get("Principal")))
            self._issuer(BS, "facility", shown)

    # Credit metrics

    def credit_metrics(self) -> None:
        self._reported_statements()
        self._ltm("LTM Adj. EBITDA", (IS, "Adj. EBITDA"))
        ltm = (CM, "LTM Adj. EBITDA")
        self._leverage("Senior secured leverage", ltm, self._secured)
        self._leverage("Total leverage", ltm, self._debt)
        self._leverage("Net leverage", ltm, self._net)
        self._cover("Interest cover", ltm)
        self._flows()
        self._kpis()
        self._ltm("LTM Structuring EBITDA", (IS, "Structuring EBITDA"))
        memo = (CM, "LTM Structuring EBITDA")
        self._leverage("Total leverage on Structuring EBITDA", memo, self._debt)
        self._leverage("Net leverage on Structuring EBITDA", memo, self._net)
        self._cover("Interest cover on Structuring EBITDA", memo)
        self._multiple("Total-debt Structuring multiple", (IS, "Structuring EBITDA"))
        self._multiple("Total-debt Multiple", (IS, "Adj. EBITDA"))
        self._reported_remaining()

    def _ltm(self, row: str, base: tuple[str, str]) -> None:
        figs = {}
        for period in self.periods:
            op = self._trail(base, period)
            own_unit = self.rows[base][period].unit
            if op.unit and own_unit and _unit_key(op.unit) != _unit_key(own_unit):
                figs[period] = _gap(tr.UNITS)
                continue
            unit = own_unit or op.unit
            figs[period] = (
                _gap(op.value) if isinstance(op.value, str) else _computed(op.value, op.used, unit)
            )
        self._put(CM, row, figs)

    def _secured(self, period: str) -> _Op:
        return self._own((BS, "Secured debt"), period)

    def _debt(self, period: str) -> _Op:
        return self._own((BS, "Total debt"), period)

    def _net(self, period: str) -> _Op:
        """The written net debt where the column has it, else Total debt less Cash."""
        written = self.rows[(BS, "Net debt")][period]
        if written.kind == snap.COPIED and written.value is not None:
            return self._own((BS, "Net debt"), period)
        debt, cash = self._debt(period), self._own((BS, "Cash"), period)
        if _units_clash(debt, cash):
            return _Op(tr.UNITS)
        fig = _combine([debt, cash], -1, debt.unit)
        if fig.value is None:
            return _Op(fig.reason or tr.NOT_EXACT, (), debt.unit)
        return _Op(fig.value, fig.used, debt.unit)

    def _leverage(self, row: str, ltm: tuple[str, str], numerator: Callable[[str], _Op]) -> None:
        figs = {}
        for period in self.periods:
            figs[period] = _calc(tr.ratio, numerator(period), self._own(ltm, period))
        self._put(CM, row, self._written(row, figs))

    def _cover(self, row: str, ltm: tuple[str, str]) -> None:
        figs = {}
        for period in self.periods:
            interest = _magnitude(self._trail((CF, "Cash interest"), period))
            figs[period] = _calc(tr.ratio, self._own(ltm, period), interest)
        self._put(CM, row, self._written(row, figs))

    def _written(self, row: str, figs: dict[str, _Fig]) -> dict[str, _Fig]:
        """A written ratio is placed only where it is on Adj. EBITDA's own base (CS-R8) and beats
        the computed one (CS-R7): the register's reported-basis metrics, the app model's ratio on
        the EBITDA the forecast inputs name, and the pro forma cover."""
        placed = dict(figs)
        drawn: set[str] = set()
        for key, group in self.src.register.items():
            if _REGISTER_RATIOS.get(key) == row:
                drawn |= self._place(placed, key, group)
        if self.named_reported:
            for label, group in self.src.app.items():
                if _APP_RATIOS.get(label) == row:
                    self._place(placed, label, group, app=True, keep=drawn)
        return self._written_pro_forma(row, placed)

    def _place(
        self,
        figs: dict[str, _Fig],
        source: str,
        group: _Group,
        app: bool = False,
        keep: set[str] | None = None,
    ) -> set[str]:
        """Put the figures of `group` on the row where they are drawn: a column where Adj. EBITDA
        is reported EBITDA and that is not a part-year one (RC21b). Only a drawn cell counts as
        placed (RC21c); the app's gaps in such a column are computed over, so they count too.
        A column in `keep` (the register drew it, CS-R3) is left to that figure; the app's cell
        there stays unplaced and is shown under As reported. Returns the columns drawn."""
        drawn: set[str] = set()
        for period, cells in group.cells.items():
            if period not in self.case1:
                continue
            fig = _stated(cells, group.unit)
            if fig.kind == snap.COPIED and fig.value is not None:
                if self._kind(period) in ("FY", "OWN", "SCENARIO") and period not in (keep or ()):
                    figs[period] = fig
                    self.placed.add((source, period))
                    drawn.add(period)
            elif app and fig.kind == snap.GAP:
                self.placed.add((source, period))
        return drawn

    def _written_pro_forma(self, row: str, figs: dict[str, _Fig]) -> dict[str, _Fig]:
        cell = self.src.pro_forma.get("Pro forma interest cover")
        if row != "Interest cover" or cell is None or _PF_COLUMN not in figs:
            return figs
        fig = _from_cell(cell, "")
        if _PF_COLUMN not in self.case1 or fig.kind != snap.COPIED:
            return figs
        self.placed.add(("Pro forma interest cover", _PF_COLUMN))
        return {**figs, _PF_COLUMN: fig}

    def _flows(self) -> None:
        revenue = (IS, "Revenue")
        self._put(
            CM,
            "FCF to debt",
            {p: _calc(tr.ratio, self._trail((CF, "FCF"), p), self._debt(p)) for p in self.periods},
        )
        self._put(
            CM,
            "SG&A to revenue",
            {
                p: _calc(tr.ratio, _magnitude(self._reported_op(_SG_A, p)), self._own(revenue, p))
                for p in self.periods
            },
        )
        self._put(
            CM,
            "D&A to revenue",
            {
                p: _calc(tr.ratio, _magnitude(self._own((IS, "D&A"), p)), self._own(revenue, p))
                for p in self.periods
            },
        )
        self._put(CM, "DSO", self._days((BS, "Net receivables"), revenue, False))
        self._put(CM, "DSI", self._days((BS, "Inventories"), (IS, "Cost of sales"), True))
        self._put(CM, "DPO", self._days((BS, "Payables"), (IS, "Cost of sales"), True))
        self._put(CM, "Cash tax rate", self._cash_tax_rate())
        self._put(
            CM,
            "Capex to revenue",
            {
                p: _calc(
                    tr.ratio,
                    _magnitude(self._own((CF, "Capex and intangibles"), p)),
                    self._own(revenue, p),
                )
                for p in self.periods
            },
        )

    def _days(
        self, balance: tuple[str, str], flow: tuple[str, str], by_magnitude: bool
    ) -> dict[str, _Fig]:
        figs = {}
        for period in self.periods:
            trailing = self._trail(flow, period)
            figs[period] = _calc(
                tr.days,
                self._own(balance, period),
                _magnitude(trailing) if by_magnitude else trailing,
            )
        return figs

    def _cash_tax_rate(self) -> dict[str, _Fig]:
        """No definition is ruled; a row of that name the handoff writes is shown as written."""
        for code in _STATEMENTS:
            if self._match(code, [("Cash tax rate",)]):
                return self._pull(code, [("Cash tax rate",)])
        return {period: _gap(tr.NO_DEFINITION) for period in self.periods}

    def _multiple(self, row: str, base: tuple[str, str]) -> None:
        figs = {}
        for period in self.periods:
            if not period.startswith("LTM"):
                figs[period] = _gap(tr.LTM_ONLY)
            else:
                figs[period] = _calc(tr.ratio, self._debt(period), self._own(base, period))
        self._put(CM, row, figs)

    def _kpis(self) -> None:
        rows = self.src.by_row("Operating KPIs")
        for label, group in rows.items():
            shown = self._unique(CM, label, "KPI")
            self._put(CM, shown, self._plain(group))
            self._issuer(CM, "operating KPI", shown)
        if rows:
            return
        block = self.src.found.get((MODEL, "Operating KPIs"))
        gap_lines = [c for c in block.cells if c.row == "Gap"] if block is not None else []
        self.lines[(CM, "operating KPI")] = [
            replace(cell, sheet=MODEL, block=CM) for cell in gap_lines
        ]

    # As reported (CS-R4)

    def _reported_op(self, labels: tuple[str, ...], period: str) -> _Op:
        found = [row for row in self.reported if _fold(row) in labels]
        if not found:
            return _Op(tr.NO_ROW)
        if len(found) > 1:
            return _Op(tr.STATED_TWICE)
        fig = self.reported[found[0]].get(period)
        return _op(_ref(AS_REPORTED, found[0], period), fig) if fig else _Op(tr.NOT_IN_HANDOFF)

    def _reported_statements(self) -> None:
        """Every statement row no fixed row took, once, as written (CS-R4)."""
        for _, group in self.src.groups:
            if group.key not in self.taken and group.cells:
                self._as_reported(group.label, group)

    def _reported_remaining(self) -> None:
        """The register's other rows, the segment metrics, the app's rows and the pro forma cover
        that nothing placed (CS-R4, RC21)."""
        for key, group in self.src.register.items():
            self._as_reported(group.label, group, key)
        for label, suffix, group in self._segment_metrics:
            self.reported_suffixes[label] = suffix
            self._as_reported(label, group)
        for label, group in self.src.app.items():
            if label not in self.app_taken and group.cells:
                self._as_reported(label, group, label)
        pro_forma = self.src.pro_forma.get("Pro forma interest cover")
        if pro_forma is not None and ("Pro forma interest cover", _PF_COLUMN) not in self.placed:
            self.reported["Pro forma interest cover"] = {_PF_COLUMN: _from_cell(pro_forma, "")}

    def _as_reported(self, label: str, group: _Group, source: str | None = None) -> None:
        figs: dict[str, _Fig] = {}
        for period, cells in group.cells.items():
            if source is not None and (source, period) in self.placed:
                continue
            fig = _stated(cells, group.unit)
            if fig.kind == snap.GAP and fig.reason != tr.STATED_TWICE:
                reason = cells[0].written or (
                    cells[0].text if cells[0].kind != snap.GAP and len(cells[0].text) > 1 else None
                )
                fig = _gap(reason or tr.NOT_IN_HANDOFF, group.unit)
            figs[period] = fig
        if figs:
            self.reported[label] = figs

    # assumptions

    def assumptions(self) -> None:
        for label, group in self.src.by_row(ASSUMPTIONS).items():
            if group.cells:
                shown = self._unique(ASSUMPTIONS, label, "driver")
                self._put(ASSUMPTIONS, shown, self._plain(group))
                self._issuer(ASSUMPTIONS, "driver", shown)

    # output

    def blocks(self) -> tuple[snap.Block, ...]:
        blocks = []
        for section in tpl.MODEL_SECTIONS:
            cells: list[snap.SnapshotCell] = []
            for row in section.rows:
                cells += self._row_cells(section.title, row)
            if cells:
                blocks.append(snap.Block(MODEL, section.title, tuple(cells)))
        reported = [
            self._cell(AS_REPORTED, label, period, fig, self.reported_suffixes.get(label, ""))
            for label, figs in self.reported.items()
            for period, fig in figs.items()
        ]
        if reported:
            blocks.append(snap.Block(MODEL, AS_REPORTED, tuple(reported)))
        return tuple(blocks)

    def _row_cells(self, title: str, row: tpl.ModelRow) -> list[snap.SnapshotCell]:
        if row.issuer is None:
            labels = [row.label] if row.label is not None else []
        else:
            labels = self.issuer.get((title, row.issuer), [])
        cells = [
            self._cell(title, label, period, self.rows[(title, label)][period])
            for label in labels
            for period in self.periods
        ]
        if row.issuer is not None:
            cells += self.lines.get((title, row.issuer), [])
        return cells

    @staticmethod
    def _cell(
        section: str, row: str, period: str, fig: _Fig, suffix: str = ""
    ) -> snap.SnapshotCell:
        if fig.kind == snap.GAP:
            source = fig.source
            return snap.SnapshotCell(
                MODEL,
                section,
                row,
                period,
                snap.GAP,
                DASH,
                module=source.module if source else None,
                section=source.section if source else None,
                line=source.line if source else None,
                written=fig.reason,
                row_suffix=(source.row_suffix if source else "") or suffix,
            )
        if fig.kind == snap.COMPUTED:
            written = "; ".join(fig.used)
            return snap.SnapshotCell(
                MODEL, section, row, period, snap.COMPUTED, fig.text, written=written
            )
        source = fig.source
        return snap.SnapshotCell(
            MODEL,
            section,
            row,
            period,
            source.kind
            if source is not None and source.kind in (snap.COPIED, snap.COMPUTED)
            else snap.COPIED,
            fig.text,
            module=source.module if source else None,
            section=source.section if source else None,
            line=source.line if source else None,
            written=source.written if source else None,
            number_format=source.number_format if source else None,
            row_suffix=(source.row_suffix if source else "") or suffix,
        )


def project(
    found: Mapping[tuple[str, str], snap.Block],
    axis: _Axis,
    named_operands: Mapping[str, tuple[str, str]],
    classifications: Mapping[str, object],
) -> tuple[snap.Block, ...]:
    """The Model sheet's sections (template order), then "As reported".

    `found` holds the Model-sheet blocks the readers gave; `named_operands` maps the quantities the
    handoff's forecast inputs name to (row label, period); `classifications` is the snapshot's
    add-back classification, which the bridge's status cells in `found` already apply.
    """
    del classifications
    builder = _Builder(_Source(found, axis), named_operands)
    builder.income()
    builder.cash_flow()
    builder.balance_sheet()
    builder.credit_metrics()
    builder.assumptions()
    return builder.blocks()
