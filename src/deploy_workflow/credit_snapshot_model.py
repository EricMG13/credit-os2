"""The Credit Snapshot Model sheet's projection (CS-6, CS-7, CS-8, CS-R1 to CS-R9).

`project` turns the Model-sheet cells the readers found into the template's sections, one cell per
period for every row, and an "As reported" block. Every figure is `Decimal`; a missing figure is a
gap with a reason, never zero. A written figure is never replaced by a computed one. All
arithmetic goes through `credit_snapshot_trailing`; this module only chooses the operands, in the
order CS-R3 gives, and lists the cells each computed figure used.
"""

from __future__ import annotations

import calendar
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import ROUND_HALF_EVEN, Context, Decimal, Inexact, InvalidOperation, Overflow
from typing import NamedTuple, Protocol

from deploy_workflow import credit_snapshot as snap
from deploy_workflow import credit_snapshot_template as tpl
from deploy_workflow import credit_snapshot_trailing as tr
from deploy_workflow.owners.cpos_periods import period_of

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
    "Closing debt (carrying value)": "debt",
    "Closing debt": "debt",
    "Closing cash": "cash",
    "Net debt": "net_debt",
    "Undrawn facility": "undrawn",
    "Accessible liquidity": "liquidity",
    "Cash taxes and working capital, combined": "tax_wc",
}
# A module-written ratio, and the Credit metrics row it may be placed on (CS-R7, first rule).
_APP_RATIOS = {
    "Total leverage (debt / EBITDA)": "Total leverage",
    "Senior secured leverage (secured debt / EBITDA)": "Senior secured leverage",
    "Net leverage (net debt / EBITDA)": "Net leverage",
    "Interest coverage (EBITDA / interest)": "Interest cover",
}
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
    label: str
    amount: snap.SnapshotCell | None
    status: str
    unit: str


@dataclass(frozen=True)
class _Bridge:
    opening: Decimal | None
    addbacks: tuple[_AddBack, ...]
    reason: str | None  # the reader's own reason for Adj. EBITDA; None when it computed one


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
        or text.startswith(("not supplied", "not stated", "not applicable", "not in handoff"))
    )


def _from_cell(cell: snap.SnapshotCell, unit: str) -> _Fig:
    """The handoff's cell as written, or the gap a cell that states nothing is."""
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


def _units_clash(first: _Op, second: _Op) -> bool:
    if isinstance(first.value, str) or isinstance(second.value, str):
        return False
    return bool(first.unit and second.unit and _fold(first.unit) != _fold(second.unit))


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
        for name in ("Financials", "Source financials"):
            block = found.get((MODEL, name))
            for cell in block.cells if block is not None else ():
                self._sort(cell)
        self._read_pro_forma()

    def period(self, cell: snap.SnapshotCell) -> str | None:
        label = self.axis.label(cell.column)
        return label if label in self._known else None

    def add(self, group: _Group, cell: snap.SnapshotCell) -> None:
        if cell.column == "Unit":
            group.unit = group.unit or cell.text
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
            if cell.row != "Gap":
                rows.setdefault(cell.row, {})[cell.column] = cell
        return rows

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
            addbacks.append(_AddBack(label, amount, status.text, unit.text if unit else ""))
        total = rows.get("Adj. EBITDA", {}).get("Bridge")
        reason = total.text if total is not None and total.kind == snap.GAP else None
        opening = _decimal(first.text) if first is not None and first.kind != snap.GAP else None
        return _Bridge(opening, tuple(addbacks), reason)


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
        self._segment_metrics: list[tuple[str, _Group]] = []
        labels = {_fold(group.label) for group in source.statement("T4.4")}
        self.adjusted_stated = "ebitda (adjusted)" in labels
        self.written_ok = not self.adjusted_stated and self._named_is("ebitda", "ebitda (reported)")

    # operands

    def _named_label(self, key: str) -> str | None:
        found = self.named.get(key)
        return found[0] if found is not None else None

    def _named_is(self, key: str, label: str) -> bool:
        found = self._named_label(key)
        return found is not None and _fold(found) == label

    def _own(self, row: tuple[str, str], period: str) -> _Op:
        return _op(_ref(*row, period), self.rows[row][period])

    def _quarters(self, row: tuple[str, str]) -> list[tuple[tr.Quarter, str]]:
        quarters = []
        for period in self.periods:
            key = _pkey(period)
            if key is not None and key[0] == "QUARTER":
                fig = self.rows[row][period]
                value = fig.value if fig.kind != snap.GAP else None
                quarters.append((tr.Quarter(_end(key) or date.min, value, fig.unit), period))
        return quarters

    def _carry(self, row: tuple[str, str], periods: list[str], reason: str) -> str:
        for period in periods:
            fig = self.rows[row][period]
            if fig.kind == snap.GAP and fig.reason in _ROW_LEVEL and fig.reason is not None:
                return fig.reason
        return reason

    def _trail(self, row: tuple[str, str], period: str) -> _Op:
        """The flow of the window ending in `period`, or the column's own figure."""
        end = _end(_pkey(period))
        if end is None:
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
        matched = self._match(code, steps)
        self.taken.update(group.key for group in matched)
        if len(matched) > 1:
            return {period: _gap(tr.STATED_TWICE) for period in self.periods}
        app = self.src.app_by_key(app_key) if app_key is not None else None
        return self._assemble(matched[0] if matched else None, app)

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
        self._put(IS, "Revenue", self._pull("T4.4", self._steps("revenue"), "revenue"))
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
            earlier = by_key.get(_earlier(_pkey(period)) or ("", 0, 0))
            if earlier is None:
                figs[period] = _gap(tr.NO_YEAR_EARLIER)
                continue
            figs[period] = _calc(
                tr.change, self._own((section, base), period), self._own((section, base), earlier)
            )
        self._put(section, row, figs)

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
        if self.adjusted_stated:
            steps = self._steps(None, "EBITDA (Adjusted)")
            self._put(
                IS, "Structuring EBITDA", self._pull("T4.4", steps, "ebitda" if adjusted else None)
            )
        else:
            self._put(IS, "Structuring EBITDA", self._copy_of((IS, "EBITDA")))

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

    def _bridge_period(self, bridge: _Bridge) -> str | None:
        ebitda = self.rows[(IS, "EBITDA")]
        found = [
            period
            for period in self.periods
            if (key := _pkey(period)) is not None
            and key[0] == "FY"
            and bridge.opening is not None
            and ebitda[period].value == bridge.opening
        ]
        return found[0] if len(found) == 1 else None

    def _adjusted(self) -> None:
        bridge = self.src.bridge() if self.adjusted_stated else None
        period = self._bridge_period(bridge) if bridge is not None else None
        split = {p: _gap(tr.NEEDS_SPLIT) for p in self.periods}
        if bridge is None:
            if not self.adjusted_stated:
                self._put(IS, "Adjustments", {p: _gap(tr.NO_ADD_BACKS) for p in self.periods})
                self._put(IS, "Adj. EBITDA", self._copy_of((IS, "EBITDA")))
            else:
                self._put(IS, "Adjustments", dict(split))
                self._put(IS, "Adj. EBITDA", dict(split))
            self._repeat_adjusted()
            return
        self._addback_rows(bridge, period)
        adjustments, adjusted = dict(split), dict(split)
        if period is not None:
            adjustments[period], adjusted[period] = self._bridge_figures(bridge, period)
        self._put(IS, "Adjustments", adjustments)
        self._put(IS, "Adj. EBITDA", adjusted)
        self._repeat_adjusted()

    def _repeat_adjusted(self) -> None:
        self._put(CF, "Adj. EBITDA", dict(self.rows[(IS, "Adj. EBITDA")]))

    def _addback_rows(self, bridge: _Bridge, period: str | None) -> None:
        ordered = sorted(bridge.addbacks, key=lambda a: a.status not in ("realised", "unrealised"))
        ordered = [a for a in ordered if a.status == "realised"] + [
            a for a in ordered if a.status != "realised"
        ]
        for addback in ordered:
            label, kind = addback.label, "unrealised add-back"
            if addback.status == "realised":
                kind = "realised add-back"
            elif addback.status != "unrealised":
                label = f"{addback.label} (unclassified)"
            figs = {p: _gap(tr.NEEDS_SPLIT) for p in self.periods}
            if period is not None and addback.amount is not None:
                figs[period] = _from_cell(addback.amount, addback.unit)
            self._put(IS, label, figs)
            self._issuer(IS, kind, label)

    def _bridge_figures(self, bridge: _Bridge, period: str) -> tuple[_Fig, _Fig]:
        """Adjustments and Adj. EBITDA of the bridge period (CS-R7, CS-R8)."""
        reason = bridge.reason
        if reason is not None:
            reason = reason if reason in _READER_REASONS else tr.NEEDS_SPLIT
        elif any(a.status not in ("realised", "unrealised") for a in bridge.addbacks):
            reason = tr.NEEDS_SPLIT
        if reason is not None:
            return _gap(reason), _gap(reason)
        rows = self.issuer.get((IS, "realised add-back"), [])
        realised = [self._own((IS, label), period) for label in rows]
        adjustments = _combine(realised, 1) if realised else _gap(tr.NO_ADD_BACKS)
        unrealised = [
            self._own((IS, label), period)
            for label in self.issuer.get((IS, "unrealised add-back"), [])
            if not label.endswith(" (unclassified)")
        ]
        base = self._own((IS, "Structuring EBITDA"), period)
        return adjustments, _combine(
            [base, *unrealised], -1, self.rows[(IS, "Structuring EBITDA")][period].unit
        )

    def _segments(self) -> None:
        for label, group in self.src.by_row("Segment data").items():
            name, separator, metric = label.partition(" · ")
            if separator and not metric.casefold().startswith(("revenue", "sales")):
                self._segment_metrics.append((f"{name} {metric}", group))
                continue
            self._put(IS, name, self._plain(group))
            self._yoy(IS, name, f"{name} YoY")
            self._issuer(IS, "segment", name)
            self._issuer(IS, "segment", f"{name} YoY")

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
            ("Cash taxes", "taxes", ("Cash taxes paid", "Cash Taxes Paid"), None),
            ("Other", None, ("Other",), None),
            ("FFO", None, ("FFO",), None),
            ("Change in working capital", "wc", (), None),
        )
        for row, key, labels, app in statement:
            self._put(CF, row, self._pull("T4.5", self._steps(key, *labels), app))
        self._put(
            CF,
            "Cash taxes and working capital, combined",
            self._app_only("tax_wc", tr.NO_ROW, tr.NOT_IN_HANDOFF),
        )
        rest: tuple[_Spec, ...] = (
            ("CFO", None, ("Net Cash from Operating Activities",), None),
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
            figs = {**figs, _PF_COLUMN: _from_cell(cell, "")}
        return figs

    # Balance sheet

    def balance_sheet(self) -> None:
        self._put(BS, "Cash", self._pull("T4.6", self._steps("cash", "Cash & Equivalents"), "cash"))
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
        self._put(BS, "Total debt", self._pull("T4.6", self._steps("debt", "Total Debt"), "debt"))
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

    def _latest_fiscal_year(self) -> str | None:
        years = [
            (key[1], period)
            for period in self.periods
            if (key := _pkey(period)) is not None and key[0] == "FY"
        ]
        return max(years)[1] if years else None

    def _latest_only(self, cell: snap.SnapshotCell | None) -> dict[str, _Fig]:
        figs = {period: _gap(tr.LATEST_ONLY) for period in self.periods}
        latest = self._latest_fiscal_year()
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
            self._put(BS, name, self._latest_only(cells.get("Principal")))
            self._issuer(BS, "facility", name)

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
            unit = self.rows[base][period].unit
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
        """A written ratio is placed only on its own base (CS-R7), and beats a computed one."""
        if not self.written_ok:
            return figs
        placed = dict(figs)
        for label, target in _APP_RATIOS.items():
            group = self.src.app.get(label)
            if target != row or group is None:
                continue
            self.app_taken.add(label)
            for period, cells in group.cells.items():
                fig = _stated(cells, group.unit)
                if fig.kind == snap.COPIED and fig.value is not None:
                    placed[period] = fig
        return self._written_pro_forma(row, placed)

    def _written_pro_forma(self, row: str, figs: dict[str, _Fig]) -> dict[str, _Fig]:
        cell = self.src.pro_forma.get("Pro forma interest cover")
        if row != "Interest cover" or cell is None or _PF_COLUMN not in figs:
            return figs
        fig = _from_cell(cell, "")
        return {**figs, _PF_COLUMN: fig} if fig.kind == snap.COPIED else figs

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
                p: _calc(tr.ratio, self._reported_op(_SG_A, p), self._own(revenue, p))
                for p in self.periods
            },
        )
        self._put(
            CM,
            "D&A to revenue",
            {
                p: _calc(tr.ratio, self._own((IS, "D&A"), p), self._own(revenue, p))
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
            self._put(CM, label, self._plain(group))
            self._issuer(CM, "operating KPI", label)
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
        """The segment metrics, the app's rows and the pro forma cover nothing placed."""
        for label, group in self._segment_metrics:
            self._as_reported(label, group)
        for label, group in self.src.app.items():
            if label not in self.app_taken and group.cells:
                self._as_reported(label, group)
        if "Pro forma interest cover" in self.src.pro_forma and not self.written_ok:
            self._as_reported_cell("Pro forma interest cover", self.src.pro_forma)

    def _as_reported(self, label: str, group: _Group) -> None:
        figs: dict[str, _Fig] = {}
        for period, cells in group.cells.items():
            fig = _stated(cells, group.unit)
            if fig.kind == snap.GAP and cells[0].written:
                fig = _gap(cells[0].written, group.unit)
            figs[period] = fig
        self.reported[label] = figs

    def _as_reported_cell(self, label: str, cells: dict[str, snap.SnapshotCell]) -> None:
        self.reported[label] = {_PF_COLUMN: _from_cell(cells[label], "")}

    # assumptions

    def assumptions(self) -> None:
        for label, group in self.src.by_row(ASSUMPTIONS).items():
            if group.cells:
                self._put(ASSUMPTIONS, label, self._plain(group))
                self._issuer(ASSUMPTIONS, "driver", label)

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
            self._cell(AS_REPORTED, label, period, fig)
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
    def _cell(section: str, row: str, period: str, fig: _Fig) -> snap.SnapshotCell:
        if fig.kind == snap.GAP:
            return snap.SnapshotCell(
                MODEL, section, row, period, snap.GAP, DASH, written=fig.reason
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
            snap.COPIED,
            fig.text,
            module=source.module if source else None,
            section=source.section if source else None,
            line=source.line if source else None,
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
