"""The typed JSON of the interactive Credit Snapshot report (schema `credit-snapshot-html/1`,
`web/src/snapshot/types.ts`).

It draws what `credit_snapshot.gather` and `credit_snapshot_axis.project_snapshot_model` give. It
adds no analysis. A figure is the run's exact decimal text, and a missing figure is None, never
zero. Run codes, module codes, file names, hashes and addresses stay inside `sources`: every other
string goes through one cleaner (`_Cleaner`) after the sections are built.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from decimal import ROUND_HALF_UP, Decimal, localcontext
from typing import Any

from deploy_workflow import credit_os_chips as chips
from deploy_workflow import credit_snapshot as snap
from deploy_workflow import credit_snapshot_axis as axis_mod
from deploy_workflow import credit_snapshot_template as tpl
from deploy_workflow import drawn_names as dn
from deploy_workflow import recommendation as rec
from deploy_workflow.cp2_scorecard import ASSESSMENTS, FACTORS
from deploy_workflow.credit_snapshot_model_blocks import _by_row, _clean_label, _period_register
from deploy_workflow.method_scripts import scale_of
from deploy_workflow.owners.cpos_cp1_check import asset_type_columns, stated_asset_type
from deploy_workflow.prose_checks import ISO_4217, without_lead_lines

_LOG = logging.getLogger(__name__)

SCHEMA_VERSION = "credit-snapshot-html/1"
GENERATED_NOTE = "Interactive report built from verified run handoffs."
DASH = "–"
NO_VALUATION = (
    "No Valuation: the run states no rating bucket, level or price for the issuer's instruments."
)
NO_SPONSORS = "The run's snapshot does not carry the sponsor names."
_UNNAMED_ROW = "Unnamed row, name on Sources"
_MISSING_KINDS = (snap.GAP, snap.ANALYST, snap.BLANK)
_CURRENCY_SYMBOLS = {
    "USD": "$",
    "GBP": "£",
    "EUR": "€",
    "JPY": "¥",
    "CNY": "CN¥",
    "CAD": "CA$",
    "AUD": "A$",
    "NZD": "NZ$",
    "HKD": "HK$",
    "MXN": "MX$",
    "BRL": "R$",
    "INR": "₹",
    "KRW": "₩",
    "ILS": "₪",
    "TWD": "NT$",
    "VND": "₫",
}
# What may not be drawn outside `sources`: a module code, a file name, a hash, an address, a local
# path, a run code or a gap mark. The run id is checked beside it.
_PROVENANCE = (
    r"CP-\w+|(?<!\.)\b[0-9a-f]{64}\b|\b(?=[0-9a-f]*[a-f])[0-9a-f]{32,}\b"
    r"|https?://\S+|news_pack:|\bweb-[0-9a-f]{6,}\b"
    r"|(?:/Users|/home|/private|/tmp|/var/folders)/[^\s'\"]+|[A-Za-z]:\\[^\s'\"]+"
    r"|\b\d{8}-\d{6}-\d{2}\b|∅"
)
_LEAKS = re.compile(rf"{_PROVENANCE}|{snap._FILE_REFERENCE.pattern}", re.IGNORECASE)
# The issuer's own name may hold a dot-extension look-alike ("Amazon.com, Inc."), nothing else.
_ISSUER_LEAKS = re.compile(_PROVENANCE, re.IGNORECASE)

# --- The T4.18 money units (retained from the retired workbook formulas) ------------------

_DEBT_UNIT_SOURCE = re.compile(r"[\w.-]+\.\w+, pages? \d+(?:[–-]\d+)?|calculation C\d+")
_DEBT_RECONCILIATION_NOTE = (
    "Individual term-tranche carrying values are not allocated; their combined carrying value "
    "is disclosed. The aggregate financing adjustment reconciles principal-equivalent instrument "
    "balances to total carrying-value debt without treating either net proceeds or commitments "
    "as debt."
)
_DEBT_FIXED_RATE_NOTE = (
    "Fixed-rate notes have no scheduled principal payments before maturity; their annual "
    "amortisation is therefore zero. The term facility is shown at aggregate carrying value "
    "because tranche-level carrying values are not stated."
)


def principal_unit(doc: snap._Doc) -> str | None:
    """T4.18 principal is as printed: only its own explicit money declaration sets its scale. The
    declared unit as written; None when the register or its declaration states none."""
    found = _debt_declaration(doc)
    # The retained reconciliation describes carrying-value allocation without changing units.
    if found is None or found[1] not in {"", _DEBT_RECONCILIATION_NOTE}:
        return None
    return _money_unit(r"All money columns below are (.+?)(?: at the annual end)?", found[0])


def debt_heading_unit(doc: snap._Doc) -> str | None:
    """The unit the T4.18 money headings carry: `principal_unit`, or the `All monetary entries in
    this table are` wording when nothing follows it but a retained note known to change no unit
    (any other sentence might). The wider wording heads columns only; % EV still reads
    `principal_unit` via `evShareComparable`."""
    strict = principal_unit(doc)
    found = _debt_declaration(doc)
    kept = {"", _DEBT_RECONCILIATION_NOTE, _DEBT_FIXED_RATE_NOTE}
    if strict is not None or found is None or found[1] not in kept:
        return strict
    return _money_unit(r"All monetary entries in this table are (.+)", found[0])


def _money_unit(pattern: str, sentence: str) -> str | None:
    match = re.fullmatch(pattern, sentence)
    return match[1] if match and snap._money_unit_parts(match[1]) else None


def debt_noted(doc: snap._Doc) -> bool:
    """Whether T4.18 writes any prose besides its table and citation lines, read or not. True also
    when that cannot be told."""
    found = _debt_notes(doc, leads=True)
    return found is None or bool(found[1])


def _debt_declaration(doc: snap._Doc) -> tuple[str, str] | None:
    """The first sentence and the rest of T4.18's one prose line above its table (`Lead:` and
    citation lines aside); None when the register or such a line is not there."""
    found = _debt_notes(doc, leads=False)
    if found is None:
        return None
    start, notes = found
    if len(notes) != 1 or notes[0][0] >= start:
        return None
    sentence, _, rest = notes[0][1].partition(".")
    return sentence, rest.strip()


def _debt_notes(doc: snap._Doc, *, leads: bool) -> tuple[int, list[tuple[int, str]]] | None:
    """Where T4.18's table starts, and the section's (line, text) prose outside it other than
    citation lines, with or without its `Lead:` lines; None when the register cannot be read."""
    try:
        table = doc.register("T4.18")
        section = doc.prose(table.section)
    except (snap._Absent, ValueError):
        return None
    if len(section) > 1000:
        return None
    # The validated table has a header and separator immediately before its first data row.
    start, end = table.rows[0].line - 2, table.rows[-1].line
    notes = []
    for number, text in section if leads else without_lead_lines(section):
        line = text.strip()
        if not line or start <= number <= end:
            continue
        if line.startswith("Basis:") and all(
            _DEBT_UNIT_SOURCE.fullmatch(ref.strip())
            for ref in line.removeprefix("Basis:").split(";")
        ):
            continue
        notes.append((number, line))
    return start, notes


# --- Figures -----------------------------------------------------------------------------------


def _decimal_str(value: Decimal | None) -> str | None:
    """Fixed-point text; `str` would write 1E-7."""
    return None if value is None else format(value, "f")


def _plain_figure(text: str) -> str | None:
    """A cell text that is a plain decimal, without its thousands commas; None for any other."""
    text = text.strip()
    return text.replace(",", "") if snap._PLAIN.fullmatch(text) else None


def _total(values: Sequence[str]) -> str:
    return format(snap._exact_sum([Decimal(value) for value in values]), "f")


def _rounded(value: Decimal, places: str) -> str:
    drawn = value.copy_abs().quantize(Decimal(places), ROUND_HALF_UP)
    text = format(drawn, ",f")
    return f"({text})" if value < 0 and drawn else text


def _as_percent(value: str) -> str:
    text = _rounded(Decimal(value) * 100, "0.1")
    return f"({text[1:-1]}%)" if text.startswith("(") else f"{text}%"


def _as_multiple(value: str) -> str:
    text = _rounded(Decimal(value), "0.01")
    return f"({text[1:-1]}x)" if text.startswith("(") else f"{text}x"


def _as_days(value: str) -> str:
    return _rounded(Decimal(value), "1")


_DRAWN_FORMATS: dict[str, Callable[[str], str]] = {
    tpl.PERCENT_FORMAT: _as_percent,
    tpl.MULTIPLE_FORMAT: _as_multiple,
    tpl.DAYS_FORMAT: _as_days,
}


@dataclass(frozen=True)
class _Money:
    currency: str | None
    scale: str | None  # "m", "bn", "k" or "units"

    @classmethod
    def of(cls, unit: str | None) -> _Money:
        """The money a row's own written unit names; no currency or scale when it writes none."""
        parts = snap._money_unit_parts(unit) if unit else None
        return cls(*parts) if parts else cls(None, None)

    @property
    def symbol(self) -> str | None:
        return None if self.currency is None else _CURRENCY_SYMBOLS.get(self.currency)

    @property
    def suffix(self) -> str:
        return "" if self.scale in (None, "units") else str(self.scale)

    @property
    def label(self) -> str | None:
        if self.currency is None:
            return None
        return f"{self.symbol or self.currency + ' '}{self.suffix}".strip()

    def draw(self, value: str) -> str:
        figure = Decimal(value)
        prefix = self.symbol or (f"{self.currency} " if self.currency else "")
        text = f"{prefix}{format(figure.copy_abs(), ',f')}{self.suffix}"
        return f"({text})" if figure < 0 else text


# --- Provenance --------------------------------------------------------------------------------


@dataclass
class _Traces:
    """`sources.traceById`: one entry per traced value, numbered in the order first drawn."""

    names: Mapping[str, str]
    entries: dict[str, dict[str, Any]] = field(default_factory=dict)
    _cells: dict[snap.SnapshotCell, str] = field(default_factory=dict)

    def add(self, kind: str, state: str, module: str | None = None, **found: Any) -> str:
        trace_id = f"t{len(self.entries) + 1:04d}"
        entry: dict[str, Any] = {
            "state": state,
            "kind": kind,
            "moduleName": self.module_name(module),
            "section": None,
            "line": None,
            "written": None,
            "basis": None,
            "operands": [],
            "reason": None,
            "d666Figures": [],
        }
        unknown = set(found) - set(entry)
        if unknown:
            raise TypeError(f"not a trace field: {sorted(unknown)}")
        self.entries[trace_id] = entry | found
        return trace_id

    def module_name(self, module: str | None) -> str | None:
        if module is None:
            return None
        name = snap._name_of_code(module, self.names)
        return snap.UNNAMED_MODULE if name.upper().startswith("CP-") else name

    def cell(self, cell: snap.SnapshotCell) -> str:
        if cell not in self._cells:
            missing = cell.kind in (snap.GAP, snap.BLANK)
            copied = cell.kind == snap.COPIED
            self._cells[cell] = self.add(
                "gap" if missing else cell.kind,
                "gap" if missing else "source" if copied else "note",
                module=cell.module,
                section=cell.section,
                line=cell.line,
                written=cell.written or (cell.text if copied else None),
                basis=cell.basis,
                reason=cell.text if missing else None,
            )
        return self._cells[cell]

    def gap(self, reason: str) -> str:
        return self.add("gap", "gap", reason=reason)


# --- The snapshot's blocks ---------------------------------------------------------------------


def _text(cell: snap.SnapshotCell | None) -> str | None:
    """A cell's words, or None when it states nothing."""
    if cell is None or cell.kind in _MISSING_KINDS:
        return None
    return None if not cell.text.strip() or snap._stated_gap(cell.text) else cell.text


def _figure_of(cell: snap.SnapshotCell | None) -> str | None:
    text = _text(cell)
    return None if text is None else _plain_figure(text)


_Rows = list[tuple[str, dict[str, snap.SnapshotCell]]]


@dataclass
class _Context:
    snapshot: snap.Snapshot
    model: axis_mod.ProjectedModel
    traces: _Traces
    money: _Money
    blocks: Mapping[tuple[str, str], tuple[snap.SnapshotCell, ...]]
    cleaner: _Cleaner

    def clean(self, value: str) -> str:
        return self.cleaner.text(value)

    def clean_label(self, value: str, extras: Sequence[str] = ()) -> str:
        return self.cleaner.label(value, extras)

    def cells(self, name: str, sheet: str = "Snapshot") -> tuple[snap.SnapshotCell, ...]:
        return self.blocks.get((sheet, name), ())

    def rows(self, name: str, sheet: str = "Snapshot") -> _Rows:
        """The block's rows by column, without its gap line."""
        return [
            (row, {cell.column: cell for cell in cells})
            for row, cells in _by_row(self.cells(name, sheet))
            if row != "Gap"
        ]

    def traced(self, cell: snap.SnapshotCell | None, missing: str) -> dict[str, Any]:
        if cell is None:
            return {"value": None, "traceId": self.traces.gap(missing)}
        return {"value": _text(cell), "traceId": self.traces.cell(cell)}

    def first_trace(self, cells: Sequence[snap.SnapshotCell], missing: str) -> str:
        return self.traces.cell(cells[0]) if cells else self.traces.gap(missing)


# --- Model -------------------------------------------------------------------------------------

_INPUT_ROWS = {
    ("Income statement", "Revenue"),
    ("Cash flow", "Cash interest"),
    ("Cash flow", "Cash taxes and working capital, combined"),
    ("Cash flow", "Capex and intangibles"),
    ("Cash flow", "Acquisitions"),
    ("Cash flow", "Debt issued (repaid)"),
    ("Cash flow", "Dividends"),
    ("Balance sheet", "Cash"),
}
# The fixed template row that closes a run of issuer rows -> the row those rows add up to.
_GROUP_CLOSERS = {
    ("Income statement", "Revenue"): "Revenue",
    ("Income statement", "Adjustments"): "Adjustments",
    ("Income statement", "Structuring EBITDA"): "Structuring EBITDA",
    ("Balance sheet", "Finance leases"): "Total debt",
}


def _group_parents(title: str, names: Sequence[str]) -> dict[str, str]:
    """Each issuer row (a segment, an add-back, a facility) -> the label of its total row."""
    fixed = {r.label for s in tpl.MODEL_SECTIONS if s.title == title for r in s.rows if r.label}
    parents: dict[str, str] = {}
    pending: list[str] = []
    for name in names:
        if name not in fixed:
            pending.append(name)
            continue
        total = _GROUP_CLOSERS.get((title, name))
        if total is not None:
            parents.update(dict.fromkeys(pending, total))
        pending = []
    return parents


def _is_bare_gap(cell: snap.SnapshotCell) -> bool:
    return cell.kind == snap.GAP and cell.text == DASH and not (cell.module or cell.written)


def _drawn_format(title: str, row: str, cell: snap.SnapshotCell) -> str | None:
    """The ratio format a figure is drawn in; None where it is drawn as written. A copied
    Assumptions figure is a driver fraction, so it is formatted as a computed one is."""
    if title == "Assumptions":
        return tpl.PERCENT_FORMAT if cell.number_format != tpl.MULTIPLE_FORMAT else None
    drawn = tpl.display_format(title, row)
    return drawn if cell.kind == snap.COMPUTED or drawn == tpl.MULTIPLE_FORMAT else None


def _model_cell(ctx: _Context, title: str, row: str, cell: snap.SnapshotCell) -> dict[str, Any]:
    trace_id = None if _is_bare_gap(cell) else ctx.traces.cell(cell)
    if _text(cell) is None or cell.text == DASH:
        reason = None if cell.text in (DASH, "") else cell.text
        return {"value": None, "display": DASH, "traceId": trace_id, "reason": reason}
    value = _plain_figure(cell.text)
    drawn = _drawn_format(title, row, cell)
    percent = title != "Assumptions" or ctx.model.row_units.get((title, row)) == "percent"
    if value is not None and drawn is not None and percent:
        display = _DRAWN_FORMATS[drawn](value)
    else:
        display = cell.text
    return {"value": value, "display": display, "traceId": trace_id, "reason": None}


def _format_kind(title: str, row: str, unit: str | None) -> str:
    drawn = tpl.display_format(title, row)
    if drawn == tpl.PERCENT_FORMAT or unit in ("percent", "%"):
        return "percent"
    return "multiple" if drawn == tpl.MULTIPLE_FORMAT or unit in ("times", "x") else "money"


def _unique(label: str, taken: set[str], suffix: str = "") -> str:
    """`label` made unique among `taken`; a copy number goes before the row's own `suffix`."""
    drawn, place = label, 1
    base = label[: -len(suffix)] if suffix and label.endswith(suffix) else label
    tail = label[len(base) :]
    if tail and snap.contains_reference(f"{base} (2){tail}"):
        base, tail = label, ""
    while drawn in taken:
        place += 1
        drawn = f"{base} ({place}){tail}"
    taken.add(drawn)
    return drawn


def _missing_cell() -> dict[str, Any]:
    return {"value": None, "display": DASH, "traceId": None, "reason": None}


def _model_section(
    ctx: _Context, block: snap.Block, ids: Mapping[str, str], editable: set[tuple[str, str]]
) -> dict[str, Any] | None:
    title = block.name
    periods = list(ids)
    every = {name: cells for name, cells in _by_row(block.cells) if name != "Gap"}
    found = [
        (name, {c.column: c for c in cells if c.column in periods}) for name, cells in every.items()
    ]
    names = [name for name, cells in found if cells]
    styles = axis_mod._row_styles(title, names)
    parents = _group_parents(title, names)
    taken: set[str] = set()
    parts = {
        name: ctx.cleaner.label_parts(
            name, _row_extras(every[name], ctx.model.row_suffixes.get((title, name)))
        )
        for name in names
    }
    cleaned = {n: (base or _UNNAMED_ROW) + tail for n, (base, tail) in parts.items()}
    # a name the cleaning left as written keeps its place; a later alike one is numbered
    taken.update(name for name in names if cleaned[name] == name)
    labels = {
        name: cleaned[name]
        if cleaned[name] == name
        else _unique(cleaned[name], taken, parts[name][1])
        for name in names
    }
    rows = []
    for name, cells in found:
        if not cells:
            continue
        label = labels[name]
        unit = ctx.model.row_units.get((title, name)) or ctx.model.row_suffixes.get((title, name))
        kind = _format_kind(title, name, unit)
        style, display = styles[name]
        if display.startswith(name):  # a synthesized suffix ("(unrealised)") follows the name
            display = label + display[len(name) :]
        total = labels.get(parents.get(name, ""))
        rows.append(
            {
                "id": f"{title}|{label}",
                "label": label,
                "display": display,
                "style": style,
                "groupParentId": None if total is None else f"{title}|{total}",
                "editable": (title, name) in editable,
                "formatKind": kind,
                "unit": unit if kind == "money" else None,
                "cells": {
                    ids[p]: _model_cell(ctx, title, name, cells[p])
                    if p in cells
                    else _missing_cell()
                    for p in periods
                },
            }
        )
    if not rows:
        return None
    return {
        "id": re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-"),
        "title": title,
        "rows": rows,
    }


def _forecast_payload(
    engine: axis_mod.ForecastEngineSpec, ids: Mapping[str, str]
) -> dict[str, Any]:
    """Use the drawn period IDs and omit absent optional fields from legacy years."""
    data = asdict(engine)
    anchor = engine.anchor_period_id
    if anchor is not None:
        data["anchor_period_id"] = ids.get(anchor, anchor)
    for case in ("base_years", "downside_years"):
        years = list(data[case])
        for year in years:
            period = year["period_id"]
            year["period_id"] = ids.get(period, period)
            for key in axis_mod._SEPARATED_CASH_FLOW_ROWS:
                if year[key] is None:
                    del year[key]
        data[case] = years
    return data


def _as_reported_table(ctx: _Context, table: axis_mod.AsReportedTable) -> dict[str, Any]:
    """A table of figures the Model grid has no period column for, each label and cell cleaned and
    traced like a grid row."""
    col_taken: set[str] = set()
    cols = {col: _unique(ctx.clean_label(col), col_taken) for col in table.columns}
    row_taken: set[str] = set()
    rows = []
    for name, cells in table.rows:
        label = _unique(ctx.clean_label(name, _row_extras(list(cells.values()), None)), row_taken)
        rows.append(
            {
                "label": label,
                "cells": {
                    cols[column]: _model_cell(ctx, table.name, name, cell)
                    for column, cell in cells.items()
                },
            }
        )
    return {
        "title": ctx.clean(table.name),
        "columns": list(cols.values()),
        "rows": rows,
    }


def _build_model(ctx: _Context) -> dict[str, Any]:
    taken: set[str] = set()
    ids = {p.id: _unique(ctx.clean(p.id), taken) for p in ctx.model.periods}  # one map for all
    engine = ctx.model.forecast_engine
    editable = _INPUT_ROWS | {
        ("Cash flow", label)
        for key, label in axis_mod._SEPARATED_CASH_FLOW_ROWS.items()
        if key in engine.outflow_signs
    }
    sections = [_model_section(ctx, block, ids, editable) for block in ctx.model.blocks]
    return {
        "unit": ctx.model.unit or None,
        "periods": [
            {
                "id": ids[p.id],
                "label": p.label,
                "compactLabel": p.compact_label,
                "group": p.group,
                "endDate": p.end_date,
                "yearIndex": p.year_index,
            }
            for p in ctx.model.periods
        ],
        "sections": [section for section in sections if section is not None],
        "forecastEngine": _forecast_payload(engine, ids),
        "asReportedTables": [_as_reported_table(ctx, table) for table in ctx.model.tables],
    }


# --- KPIs --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Tile:
    """One Model row at the tile period: the latest LTM column, else the latest fiscal year."""

    model: Mapping[str, Any]
    period: str | None

    @classmethod
    def of(cls, model: Mapping[str, Any]) -> _Tile:
        periods = model["periods"]
        ltm = [p["id"] for p in periods if p["group"] == "ltm" and not p["id"].startswith("Prior")]
        years = ltm or [p["id"] for p in periods if p["group"] == "historic"]
        return cls(model, years[-1] if years else None)

    def row(self, title: str, label: str) -> Mapping[str, Any] | None:
        wanted = f"{title}|{label}"
        return next(
            (r for s in self.model["sections"] for r in s["rows"] if r["id"] == wanted), None
        )

    def cell(self, title: str, label: str, period: str | None = None) -> Mapping[str, Any] | None:
        row, at = self.row(title, label), period or self.period
        return None if row is None or at is None else row["cells"].get(at)

    def value(self, title: str, label: str) -> str | None:
        cell = self.cell(title, label)
        return None if cell is None else cell["value"]

    def of_group(self, group: str) -> list[str]:
        return [p["id"] for p in self.model["periods"] if p["group"] == group]

    def compact(self, period: str) -> str:
        return next(str(p["compactLabel"]) for p in self.model["periods"] if p["id"] == period)

    def ref(self, title: str, label: str, compare: Sequence[str] = ()) -> dict[str, Any] | None:
        row = self.row(title, label)
        if row is None or self.period is None:
            return None
        return {
            "section": title,
            "rowId": row["id"],
            "primaryPeriodId": self.period,
            "comparePeriodIds": list(compare),
            "formatKind": row["formatKind"],
        }


@dataclass(frozen=True)
class _Card:
    value: str | None
    display: str
    trace_id: str
    unit: str | None = None
    subline: Sequence[str] = ()
    model_ref: Mapping[str, Any] | None = None

    def drawn(self) -> dict[str, Any]:
        return {
            "value": self.value,
            "display": self.display,
            "unit": self.unit,
            "subline": list(self.subline),
            "modelRef": self.model_ref,
            "traceId": self.trace_id,
        }


def _cell_trace(ctx: _Context, cell: Mapping[str, Any] | None, missing: str) -> str:
    if cell is None or cell["traceId"] is None:
        return ctx.traces.gap(missing)
    return str(cell["traceId"])


def _money_display(money: _Money, cell: Mapping[str, Any] | None) -> str:
    """The card's figure in `money`; a figure the run states as other text stays as written."""
    if cell is None:
        return DASH
    return money.draw(cell["value"]) if cell["value"] is not None else str(cell["display"])


def _cell_is_computed(ctx: _Context, cell: Mapping[str, Any] | None) -> bool:
    """Whether the model computed the cell (a trace of kind `computed` that names no module)."""
    if cell is None or cell["traceId"] is None:
        return False
    entry = ctx.traces.entries.get(str(cell["traceId"]))
    return entry is not None and entry["kind"] == "computed" and entry["moduleName"] is None


def _row_money(ctx: _Context, tile: _Tile, title: str, label: str, *inputs: str) -> _Money:
    """The money the row's own unit names. A row that writes none takes the unit of the first of
    its `inputs` rows that writes one only where the model computed its figure; a figure the
    handoff states with no unit draws as no money."""
    row = tile.row(title, label)
    if row is not None and row["unit"] is not None:
        return _Money.of(row["unit"])
    if _cell_is_computed(ctx, tile.cell(title, label)):
        for name in inputs:
            other = tile.row(title, name)
            if other is not None and other["unit"] is not None:
                return _Money.of(other["unit"])
    return _Money.of(None)


def _floor_note(score: rec.CreditScore) -> str | None:
    return f"Floor: {score.reason}" if score.floored else None


def _credit_card(ctx: _Context) -> dict[str, Any]:
    score = ctx.snapshot.credit_score
    if score is None or score.score is None:
        reason = score.reason if score is not None else "The scorecard is not available."
        return _Card(None, DASH, ctx.traces.gap(reason)).drawn()
    cards = ctx.snapshot.scorecard.assessments if ctx.snapshot.scorecard else ()
    direction = next((a.view for a in cards if a.name == "Credit Direction" and a.view), None)
    counted = f"{score.scored}/{len(FACTORS)} factors"
    subline = [f"{counted} · {direction.lower()}" if direction else counted]
    subline += [note for note in (_floor_note(score),) if note]
    trace_id = ctx.traces.add("computed", "note", reason=score.reason or None)
    display = f"{score.score} · {rec.SCORE_NAMES[score.score - 1]}"
    return _Card(str(score.score), display, trace_id, subline=subline).drawn()


def _ebitda_card(ctx: _Context, tile: _Tile) -> dict[str, Any]:
    title, label = "Income statement", "Adj. EBITDA"
    cell = tile.cell(title, label)
    subline = []
    margin, growth = tile.cell(title, "Adj. EBITDA margin"), tile.cell(title, "Adj. EBITDA YoY")
    if margin is not None and margin["value"] is not None:
        subline.append(f"Margin {margin['display']}")
    if growth is not None and growth["value"] is not None:
        sign = "" if growth["value"].startswith("-") else "+"
        subline.append(f"{sign}{growth['display']} y/y")
    value = None if cell is None else cell["value"]
    structuring = tile.value(title, "Structuring EBITDA")
    if value is None and structuring is not None:
        drawn = _row_money(ctx, tile, title, "Structuring EBITDA", "EBITDA").draw(structuring)
        subline.append(f"Structuring EBITDA {drawn}")
    # a computed Adj. EBITDA takes the unit of the Structuring EBITDA it is computed from, which is
    # the reported EBITDA's own where that row is itself computed (no adjusted row)
    structuring_cell = tile.cell(title, "Structuring EBITDA")
    ebitda_input = "EBITDA" if _cell_is_computed(ctx, structuring_cell) else "Structuring EBITDA"
    money = _row_money(ctx, tile, title, label, ebitda_input)
    return _Card(
        value,
        _money_display(money, cell),
        _cell_trace(ctx, cell, "No Adj. EBITDA is stated."),
        money.label,
        subline,
        tile.ref(title, label),
    ).drawn()


def _ratio_card(ctx: _Context, tile: _Tile, label: str, compare: Sequence[str]) -> dict[str, Any]:
    title = "Credit metrics"
    cell = tile.cell(title, label)
    value = None if cell is None else cell["value"]
    subline = []
    for period in compare:
        other = tile.cell(title, label, period)
        if other is not None and other["value"] is not None:
            subline.append(f"{tile.compact(period)} {_as_multiple(other['value'])}")
    basis = tile.value(title, f"{label} on Structuring EBITDA")
    if value is None and basis is not None:
        subline.append(f"Structuring EBITDA basis {_as_multiple(basis)}")
    if value is not None:
        display = _as_multiple(value)
    else:
        display = DASH if cell is None else str(cell["display"])
    trace_id = _cell_trace(ctx, cell, f"No {label.lower()} is stated.")
    ref = tile.ref(title, label, compare)
    return _Card(value, display, trace_id, "x", subline, ref).drawn()


def _liquidity_card(ctx: _Context, tile: _Tile) -> dict[str, Any]:
    title = "Balance sheet"
    cell, label = tile.cell(title, "Liquidity"), "Liquidity"
    if cell is None or cell["display"] == DASH:
        cell, label = tile.cell(title, "Cash"), "Cash"
    parts = [
        f"{name} {_row_money(ctx, tile, title, row).draw(value)}"
        for name, row in (("Cash", "Cash"), ("Undrawn", "Undrawn revolver"))
        if (value := tile.value(title, row)) is not None
    ]
    subline = ["Cash only"] if label == "Cash" else [" · ".join(parts)] if parts else []
    undrawn = tile.row(title, "Undrawn revolver")
    cash_unit = _row_money(ctx, tile, title, "Cash").label
    # a computed Liquidity takes Cash's unit only where Undrawn does not state another
    agree = (
        undrawn is None or undrawn["unit"] is None or _Money.of(undrawn["unit"]).label == cash_unit
    )
    money = _row_money(ctx, tile, title, label, *(("Cash",) if agree else ()))
    return _Card(
        None if cell is None else cell["value"],
        _money_display(money, cell),
        _cell_trace(ctx, cell, "No liquidity or cash is stated."),
        money.label,
        subline,
        tile.ref(title, label),
    ).drawn()


def _build_kpis(ctx: _Context, model: Mapping[str, Any]) -> dict[str, Any]:
    tile = _Tile.of(model)
    base, downside = tile.of_group("base")[-1:], tile.of_group("downside")[-1:]
    return {
        "creditScore": _credit_card(ctx),
        "valuation": _Card(None, DASH, ctx.traces.gap(NO_VALUATION)).drawn(),
        "ltmAdjEbitda": _ebitda_card(ctx, tile),
        "ltmNetLeverage": _ratio_card(ctx, tile, "Net leverage", tile.of_group("pf") + base),
        "ltmInterestCover": _ratio_card(ctx, tile, "Interest cover", base + downside),
        "liquidity": _liquidity_card(ctx, tile),
    }


# --- Meta and header ---------------------------------------------------------------------------


def _slug(issuer: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", issuer.lower()).strip("-") or "issuer"


def _build_meta(ctx: _Context, has_deal: bool) -> dict[str, Any]:
    run_kind = next((c.text for c in ctx.cells("Header") if c.row == "Run kind"), "")
    return {
        "issuer": ctx.snapshot.issuer,
        "issuerSlug": "",  # set by `build_payload` from the cleaned issuer
        "asOf": ctx.snapshot.as_of,
        "pathwayTitle": ctx.snapshot.pathway_title,
        "runKind": run_kind,
        "reportingCurrency": ctx.money.currency,
        "currencySymbol": ctx.money.symbol,
        "unitLabel": ctx.money.label,
        "hasActiveDeal": has_deal,
        "generatedNote": GENERATED_NOTE,
    }


def _assessments(ctx: _Context) -> list[dict[str, Any]]:
    card = ctx.snapshot.scorecard
    views = {a.name: a for a in card.assessments} if card else {}
    inputs = dict(ctx.rows("Assessments", "Inputs"))
    found = []
    for name in ASSESSMENTS:
        view = views.get(name)
        cell = inputs.get(name, {}).get("View")
        if cell is not None:
            trace_id = ctx.traces.cell(cell)
        elif view is not None and view.view is not None:
            trace_id = ctx.traces.add("computed", "note", basis=view.basis)
        else:
            trace_id = ctx.traces.gap(f"No {name} assessment is available.")
        # The input cell states the assessment as drawn ("Not assessed" for none).
        stated = cell is not None and cell.kind not in _MISSING_KINDS
        value = cell.text if cell is not None and stated else None if view is None else view.view
        found.append({"label": name, "value": value, "traceId": trace_id})
    return found


def _shareholders(ctx: _Context) -> list[dict[str, Any]]:
    found = []
    for cell in ctx.cells("Shareholders"):
        text = _text(cell)
        if text is not None:
            trace_id = ctx.traces.cell(cell)
            found += [{"value": line, "traceId": trace_id} for line in text.split("\n") if line]
    return found


def _build_header(ctx: _Context) -> dict[str, Any]:
    header = {row: cells.get("Value") for row, cells in ctx.rows("Header")}
    ratings = {row: cells.get("Rating and outlook") for row, cells in ctx.rows("Corporate ratings")}

    def of(row: str) -> dict[str, Any]:
        return ctx.traced(header.get(row), f"No {row} is stated.")

    return {
        "company": of("Company"),
        "sector": of("Sector"),
        "country": of("Country"),
        "sponsors": {"value": None, "traceId": ctx.traces.gap(NO_SPONSORS)},
        "shareholders": _shareholders(ctx),
        "ratings": {
            key: ctx.traced(ratings.get(agency), f"No {agency} rating is stated.")
            for key, agency in (("moodys", "Moody's"), ("sp", "S&P"), ("fitch", "Fitch"))
        },
        "issuerFigi": of("Issuer FIGI"),
        "assessments": _assessments(ctx),
    }


# --- Recommendations ---------------------------------------------------------------------------


def _d666(ctx: _Context) -> dict[str, Any]:
    review = ctx.snapshot.review
    if review is None:
        return {"label": ctx.snapshot.proposal_label, "ran": False, "contradictions": []}
    return {
        "label": review.label,
        "ran": review.ran,
        "contradictions": [
            {"factor": c.factor, "level": c.level, "figures": list(c.figures)}
            for c in review.contradictions
        ],
    }


def _portfolio_trace(ctx: _Context) -> str:
    review = ctx.snapshot.review
    figures = [f for c in review.contradictions for f in c.figures] if review else []
    score = ctx.snapshot.credit_score
    value = None if score is None or score.score is None else str(score.score)
    return ctx.traces.add(
        "computed",
        "limitation" if figures else "note",
        operands=[{"label": "Credit Score", "value": value}],
        reason=NO_VALUATION,
        d666Figures=figures,
    )


def _portfolio(ctx: _Context, view: snap.ReferenceView) -> dict[str, Any]:
    """The run states no rating bucket, level or price for an instrument, so no Valuation and no
    proposed recommendation can be computed: both stay None."""
    return {
        "key": view.key,
        "name": ctx.clean_label(view.name),
        "asOf": view.as_of,
        "state": view.state,
        "message": NO_VALUATION if view.state == "stored" else view.message,
        "eligible": list(view.eligible),
        "weight": _decimal_str(view.weight),
        "weightNote": view.weight_note,
        "proposedCode": None,
        "proposedName": None,
        "heldToMw": False,
        "breachedLimits": list(view.breached),
        "notReadLimits": list(view.not_read),
        "medians": [
            {
                "assetType": m.asset_type,
                "bucket": m.bucket,
                "median": _decimal_str(m.median),
                "names": m.names,
                "measure": m.measure,
                "underFive": m.under_five,
            }
            for m in view.medians
        ],
        "ratingLimits": [
            {
                "parameter": parameter,
                "outcomes": [{"bucket": b, "outcome": o} for b, o in outcomes],
            }
            for parameter, outcomes in view.rating_limits
        ],
        "priceFloors": [
            {"parameter": parameter, "floor": format(floor, "f")}
            for parameter, floor in view.price_floors
        ],
        "traceId": _portfolio_trace(ctx),
    }


def _credit_score(score: rec.CreditScore | None) -> dict[str, Any]:
    empty = rec.CreditScore(None, 0, None, (), False, "")
    found = score or empty
    return {
        "score": found.score,
        "scoreName": None if found.score is None else rec.SCORE_NAMES[found.score - 1],
        "scoredCount": found.scored,
        "totalFactors": len(FACTORS),
        "mean": None if found.mean is None else rec.mean_hundredths(found.mean),
        "floored": found.floored,
        "floorReason": found.reason if found.floored else None,
        "gaps": list(found.gaps),
    }


def _matrix_rules() -> dict[str, Any]:
    return {
        "table": [list(row) for row in rec.TABLE],
        "recommendationNames": list(rec.RECOMMENDATION_NAMES),
        "scoreNames": list(rec.SCORE_NAMES),
        "bandEdges": [100, 40, -40, -100],  # `recommendation.band`, held by the parity test
        "minScored": rec.MIN_SCORED,
        "floorFactors": list(rec.FLOOR_FACTORS),
        "floorLevel": rec.FLOOR_LEVEL,
        "minNames": rec.MIN_NAMES,
    }


def _build_recommendations(ctx: _Context) -> dict[str, Any]:
    return {
        "portfolios": [_portfolio(ctx, view) for view in ctx.snapshot.references],
        "d666Review": _d666(ctx),
        "creditScore": _credit_score(ctx.snapshot.credit_score),
        "matrixRules": _matrix_rules(),
    }


# --- Narrative ---------------------------------------------------------------------------------


def _labelled(ctx: _Context, prefix: str) -> list[dict[str, Any]]:
    found = []
    for row, cells in ctx.rows("Strengths and weaknesses"):
        label, mechanism = (_text(cells.get(k)) for k in ("Label", "Mechanism"))
        label, mechanism = (ctx.clean(w) if w else w for w in (label, mechanism))
        if row.startswith(prefix) and (label or mechanism):
            value = ": ".join(part for part in (label, mechanism) if part)
            cell = cells.get("Mechanism") or cells["Label"]
            found.append({"value": value, "traceId": ctx.traces.cell(cell)})
    return found


def _performance(ctx: _Context) -> dict[str, Any]:
    cells = [c for c in ctx.cells("Historical performance") if c.row.startswith("Bottom line")]
    words = [ctx.clean(text) for cell in cells if (text := _text(cell))]
    trace_id = ctx.first_trace(cells, "No recent performance is stated.")
    return {"value": "\n\n".join(words) or None, "traceId": trace_id}


def _events(ctx: _Context) -> list[dict[str, Any]]:
    found = []
    for _, cells in ctx.rows("Near-term events"):
        event = _text(cells.get("Event"))
        if event:
            found.append(
                {
                    "date": _text(cells.get("Date / window")),
                    "event": event,
                    "relevance": _text(cells.get("Credit relevance")),
                    "traceId": ctx.traces.cell(cells["Event"]),
                }
            )
    return found


def _triggers(ctx: _Context) -> list[dict[str, Any]]:
    found = []
    for _, cells in ctx.rows("Monitoring triggers"):
        trigger = _text(cells.get("Trigger"))
        if trigger:
            found.append(
                {
                    "trigger": trigger,
                    "signal": _text(cells.get("Threshold / Signal")),
                    "traceId": ctx.traces.cell(cells["Trigger"]),
                }
            )
    return found


def _segment_mix(model: Mapping[str, Any]) -> list[dict[str, Any]]:
    tile = _Tile.of(model)
    rows = [r for s in model["sections"] for r in s["rows"] if s["title"] == "Income statement"]
    found = []
    for row in rows:
        cell = row["cells"].get(tile.period)
        segment = row["groupParentId"] == "Income statement|Revenue" and row["display"] != "YoY"
        if segment and cell and cell["value"] is not None and cell["traceId"] is not None:
            found.append(
                {"label": row["label"], "value": cell["value"], "traceId": cell["traceId"]}
            )
    return found


def _build_narrative(ctx: _Context, model: Mapping[str, Any]) -> dict[str, Any]:
    business = next(iter(ctx.cells("Business description")), None)
    return {
        "businessDescription": ctx.traced(business, "No business description is stated."),
        "creditSummary": {
            "strengths": _labelled(ctx, "Strength"),
            "weaknesses": _labelled(ctx, "Weakness"),
        },
        "recentPerformance": _performance(ctx),
        "catalysts": {"events": _events(ctx), "triggers": _triggers(ctx)},
        "segmentMix": _segment_mix(model),
        "geoMix": [],  # no handoff table of a geographic split is gathered
    }


# --- EBITDA bridge -----------------------------------------------------------------------------

_Steps = list[tuple[str, dict[str, snap.SnapshotCell]]]


def _bridge_steps(rows: _Rows) -> tuple[_Steps, dict[str, _Steps]]:
    """The bridge's endpoint rows, and its add-back rows by classification."""
    endpoints: _Steps = []
    steps: dict[str, _Steps] = {"realised": [], "unrealised": [], "unclassified": []}
    for row, cells in rows:
        found = cells.get("Classification")
        if found is None:
            continue
        if found.text == "not applicable":
            endpoints.append((row, cells))
        else:
            steps[found.text if found.text in steps else "unclassified"].append((row, cells))
    return endpoints, steps


def _step_values(ctx: _Context, steps: _Steps) -> list[dict[str, Any]]:
    return [
        {
            "label": ctx.clean_label(row, _row_extras(cells.values())),
            "value": _figure_of(cells.get("Amount")),
        }
        for row, cells in steps
    ]


def _adjustments_total(steps: Mapping[str, _Steps]) -> str | None:
    """The realised add-backs' exact sum; None with none, with any add-back unclassified, or with
    one that is not a figure."""
    values = [_figure_of(cells.get("Amount")) for _, cells in steps["realised"]]
    if steps["unclassified"] or not values:
        return None
    figures = [value for value in values if value is not None]
    return _total(figures) if len(figures) == len(values) else None


def _bridge_period(ctx: _Context, steps: Mapping[str, _Steps]) -> str | None:
    """The Model period that holds an add-back read from the same CP-1 line as a bridge step."""
    lines = {
        amount.line
        for found in steps.values()
        for _, cells in found
        if (amount := cells.get("Amount")) is not None and amount.line is not None
    }
    return next(
        (
            cell.column
            for block in ctx.model.blocks
            if block.name == "Income statement"
            for cell in block.cells
            if cell.module == "CP-1" and cell.line in lines
        ),
        None,
    )


def _bridge_gap(ctx: _Context, totals: Mapping[str, dict[str, snap.SnapshotCell]]) -> str | None:
    adjusted = totals.get("Adj. EBITDA", {}).get("Value")
    if adjusted is not None and adjusted.kind == snap.GAP:
        return adjusted.text
    return next((c.text for c in ctx.cells("EBITDA bridge") if c.row == "Gap"), None)


def _bridge_trace(
    ctx: _Context, totals: Mapping[str, dict[str, snap.SnapshotCell]], endpoints: _Steps
) -> str:
    anchor = (
        totals.get("Structuring EBITDA", {}).get("Value")
        or totals.get("Adj. EBITDA", {}).get("Value")
        or (endpoints[0][1].get("Amount") if endpoints else None)
    )
    if anchor is not None:
        return ctx.traces.cell(anchor)
    return ctx.first_trace(ctx.cells("EBITDA bridge"), "No EBITDA bridge is stated.")


def _build_bridge(ctx: _Context) -> dict[str, Any]:
    rows = ctx.rows("EBITDA bridge")
    endpoints, steps = _bridge_steps(rows)
    totals = dict(rows)
    unit = next((c.text for c in ctx.cells("EBITDA bridge") if c.column == "Reporting unit"), None)
    structuring = totals.get("Structuring EBITDA", {}).get("Value")
    return {
        "period": _bridge_period(ctx, steps),
        "unit": unit,
        "reported": _figure_of(endpoints[0][1].get("Amount")) if endpoints else None,
        "realisedAddBacks": _step_values(ctx, steps["realised"]),
        "adjustmentsTotal": _adjustments_total(steps),
        "adjEbitda": _figure_of(totals.get("Adj. EBITDA", {}).get("Value")),
        "unrealisedAddBacks": _step_values(ctx, steps["unrealised"]),
        "unclassifiedAddBacks": _step_values(ctx, steps["unclassified"]),
        "structuringEbitda": _figure_of(structuring),
        "gapReason": _bridge_gap(ctx, totals),
        "traceId": _bridge_trace(ctx, totals, endpoints),
    }


# --- Transaction -------------------------------------------------------------------------------


def _build_transaction(ctx: _Context) -> dict[str, Any] | None:
    blocks = (("transaction", "Transaction summary"), ("new-issue", "New issue"))
    cells = [(key, c) for key, name in blocks for c in ctx.cells(name) if c.row != "Gap"]
    if all(cell.kind in _MISSING_KINDS for _, cell in cells):
        return None
    return {
        "rows": [
            {
                "key": f"{key}|{at}",
                "label": " · ".join(
                    (ctx.clean_label(cell.row, _row_extras((cell,))), ctx.clean(cell.column))
                ),
                "value": _text(cell),
                "analystSlot": cell.kind == snap.ANALYST,
            }
            for at, (key, cell) in enumerate(cells)
        ],
        "traceId": ctx.traces.cell(next(c for _, c in cells if c.kind not in _MISSING_KINDS)),
    }


# --- Capital structure -------------------------------------------------------------------------


def _written_instrument(cells: Mapping[str, snap.SnapshotCell], row: str) -> str:
    """The instrument name as the handoff wrote it (the gathered cell text may be a stand-in)."""
    cell = cells.get("Instrument")
    return (cell.written or cell.text) if cell is not None and _text(cell) else row


def _instrument(
    ctx: _Context, at: int, row: str, cells: Mapping[str, snap.SnapshotCell]
) -> dict[str, Any]:
    def text(column: str) -> str | None:
        return _text(cells.get(column))

    def figure(column: str) -> str | None:
        return _figure_of(cells.get(column))

    anchor = cells.get("Principal") or next(iter(cells.values()))
    return {
        "id": f"inst-{at}",
        "name": ctx.clean_label(_written_instrument(cells, row), _row_extras(cells.values())),
        "currency": text("Currency"),
        "couponMargin": text("Coupon or Margin"),
        "spreadBps": figure("Spread (bps)"),
        "maturity": text("Maturity"),
        "outstanding": figure("Principal"),
        "structuringMultiple": None,  # CS-R10: only with a stated seniority rank; none is gathered
        "multiple": None,
        "figi": text("FIGI"),
        "facilityRatings": text("Facility rating"),
        "bid": figure("Bid"),
        "ask": figure("Ask"),
        "proposedCode": None,
        "proposedName": None,
        "status": "",
        "traceId": ctx.traces.cell(anchor),
    }


def _maturity_wall(
    ctx: _Context, rows: _Rows, instruments: Sequence[Mapping[str, Any]]
) -> tuple[list[dict[str, str]], bool]:
    """Principal by maturity year and ranking. Money of two currencies is never summed: when the
    wall holds more than one, each entry names its currency."""
    cleaned = [
        (
            str(day.year),
            ctx.clean(_text(cells.get("Ranking")) or "Ranking not stated"),
            ctx.clean(item["currency"] or "currency not stated"),
            item["outstanding"],
        )
        for (_, cells), item in zip(rows, instruments, strict=True)
        if item["outstanding"] is not None
        and (day := snap.read_day(item["maturity"] or "")) is not None
    ]
    mixed = len({currency for _, _, currency, _ in cleaned}) > 1
    found: dict[tuple[str, str, str], list[str]] = {}
    for year, ranking, currency, outstanding in cleaned:
        seniority = f"{ranking} ({currency})" if mixed else ranking
        found.setdefault((year, seniority, currency), []).append(outstanding)
    buckets = [
        {
            "year": year,
            "seniority": seniority,
            "amount": _total(amounts),
            "currency": currency,
        }
        for (year, seniority, currency), amounts in sorted(found.items())
    ]
    return buckets, mixed


_CURRENCY_NAMES = {
    **dict.fromkeys(("us dollar", "us dollars", "u.s. dollar", "u.s. dollars"), "USD"),
    **dict.fromkeys(("united states dollar", "united states dollars"), "USD"),
    **dict.fromkeys(
        ("british pound", "british pounds", "pound sterling", "pounds sterling"), "GBP"
    ),
    **dict.fromkeys(("uk pound", "uk pounds"), "GBP"),
    **dict.fromkeys(("euro", "euros"), "EUR"),
    "us$": "USD",
    "€": "EUR",
    "£": "GBP",
}
_CURRENCY_QUALIFIED = re.compile(
    r"([A-Z]{3})\s+(?:(?i:reporting\s+(?:currency|equivalent))"
    r"|(?i:\((?:millions?|m|mn|mm|billions?|bn|thousands?|k|units?)\))"
    r"|(?i:millions?|m|mn|mm|billions?|bn|thousands?|k|units?))"
)


def _row_currency(cell: str) -> str | None:
    """The single ISO 4217 code an explicit Currency cell names, else None."""
    cleaned = re.sub(r"\s+", " ", re.sub(r"[*_`]", "", cell).strip())
    if cleaned in ISO_4217:
        return cleaned
    qualified = _CURRENCY_QUALIFIED.fullmatch(cleaned)
    if qualified and qualified[1] in ISO_4217:
        return qualified[1]
    return _CURRENCY_NAMES.get(cleaned.casefold())


_NOT_MONEY = re.compile(
    r"\s*[(+-]?[\d.,]+(?:\s*[-–]\s*[\d.,]+)?\)?\s*"
    r"(?:%|bps?\b|basis[\s-]+points?\b|percentage[\s-]+points?\b|pct\b|per ?cent\b)",
    re.IGNORECASE,
)


def _is_money(text: str) -> bool:
    """Whether a Principal or Drawn figure is not written as a percentage or a spread."""
    return not _NOT_MONEY.match(re.sub(r"[*_`]", "", text).strip())


_BARE_SCALE = re.compile(
    r"millions?|m|mn|mm|billions?|bn|thousands?|k|units?", re.IGNORECASE | re.ASCII
)


def _period_unit_ok(period_unit: str | None, parts: tuple[str, str]) -> bool:
    """Whether a T4.14 period unit agrees with `parts` = (currency, scale); unparsed text fails
    closed."""
    if period_unit is None:
        return True
    parsed = snap._money_unit_parts(period_unit)
    if parsed is not None:
        return parsed == parts
    if scale_of(period_unit) is None and _row_currency(period_unit) == parts[0]:
        return True
    return (
        _BARE_SCALE.fullmatch(period_unit.strip()) is not None and scale_of(period_unit) == parts[1]
    )


def _rows_in_currency(doc: snap._Doc, unit: str) -> bool:
    """Whether every T4.18 row is money in `unit`: one Currency column naming its currency (a
    blank cell takes the declaration), Principal and Drawn figures that are not percentages, and,
    in a dated table, a T4.14 period unit that does not differ from the declaration."""
    parts = snap._money_unit_parts(unit)
    try:
        table = doc.register("T4.18")
    except (snap._Absent, ValueError):
        return False
    heads = [_clean_label(h) for h in table.headers]
    if parts is None or not table.rows or heads.count("currency") != 1:
        return False
    registered = _period_register(doc) if "periodid" in heads else None

    def row_ok(cells: Sequence[str]) -> bool:
        def at(head: str) -> str:
            return (
                cells[heads.index(head)].strip()
                if head in heads and heads.index(head) < len(cells)
                else ""
            )

        if at("currency") and _row_currency(at("currency")) != parts[0]:
            return False
        if not all(_is_money(at(head)) for head in ("principal", "drawn")):
            return False
        if registered is None:
            return True
        period = registered.get(at("periodid"))
        return period is not None and _period_unit_ok(period.unit, parts)

    return all(row_ok(row.cells) for row in table.rows)


def _verified_debt_unit(ctx: _Context, reader: Callable[[snap._Doc], str | None]) -> str | None:
    raw = ctx.snapshot.model_handoffs.get("CP-1")
    if raw is None:
        return None
    doc = snap._doc("CP-1", raw)
    unit = reader(doc)
    pinned = doc.sha256 == ctx.snapshot.handoff_sha256.get("CP-1")
    drawn_money = all(
        _is_money(cells[head].text)
        for _, cells in ctx.rows("Capital structure")
        for head in ("Principal", "Drawn")
        if head in cells
    )
    ok = unit is not None and pinned and drawn_money and _rows_in_currency(doc, unit)
    return unit if ok else None


def _heading_unit(ctx: _Context) -> str | None:
    return _verified_debt_unit(ctx, debt_heading_unit)


def _computed_ebitda_input(ctx: _Context, tile: _Tile, label: str) -> str:
    if label == "Adj. EBITDA":
        structuring_cell = tile.cell("Income statement", "Structuring EBITDA")
        return "EBITDA" if _cell_is_computed(ctx, structuring_cell) else "Structuring EBITDA"
    return "EBITDA"


def _ebitda_money(ctx: _Context, tile: _Tile, label: str) -> _Money:
    """The money unit of the active EBITDA measure, following computed LTM/EBITDA rows to their
    stated source unit."""
    ltm_label = f"LTM {label}"
    if tile.value("Credit metrics", ltm_label) is not None:
        ltm_row = tile.row("Credit metrics", ltm_label)
        if ltm_row is not None and ltm_row["unit"] is not None:
            return _Money.of(ltm_row["unit"])
    is_row = tile.row("Income statement", label)
    if is_row is not None and is_row["unit"] is not None:
        return _Money.of(is_row["unit"])
    if is_row is not None and any(_cell_is_computed(ctx, c) for c in is_row["cells"].values()):
        return _row_money(ctx, tile, "Income statement", _computed_ebitda_input(ctx, tile, label))
    return _Money.of(None)


def _ev_comparable(
    ctx: _Context,
    model_money: _Money,
    tile: _Tile,
    ebitda_pair: tuple[str | None, str | None],
    balance_rows: Sequence[tuple[str, str | None]],
) -> bool:
    if model_money.currency is None or model_money.scale is None:
        return False
    ltm_adj, ltm_struct = ebitda_pair
    if ltm_adj is not None and Decimal(ltm_adj) > 0:
        active_ebitda: str | None = "Adj. EBITDA"
    elif ltm_struct is not None and Decimal(ltm_struct) > 0:
        active_ebitda = "Structuring EBITDA"
    else:
        active_ebitda = None
    return (
        active_ebitda is None or _ebitda_money(ctx, tile, active_ebitda) == model_money
    ) and all(
        value is None or _row_money(ctx, tile, "Balance sheet", label) == model_money
        for label, value in balance_rows
    )


def _build_capital_structure(ctx: _Context, model: Mapping[str, Any]) -> dict[str, Any]:
    tile = _Tile.of(model)
    rows = ctx.rows("Capital structure")
    instruments = [_instrument(ctx, at, row, cells) for at, (row, cells) in enumerate(rows, 1)]

    def ebitda(label: str) -> str | None:
        ltm = tile.value("Credit metrics", f"LTM {label}")
        return ltm if ltm is not None else tile.value("Income statement", label)

    model_money = _Money.of(model.get("unit"))
    ltm_adj = ebitda("Adj. EBITDA")
    ltm_struct = ebitda("Structuring EBITDA")
    finance_leases = tile.value("Balance sheet", "Finance leases")
    total_debt = tile.value("Balance sheet", "Total debt")
    net_debt = tile.value("Balance sheet", "Net debt")
    balance_rows = (
        ("Net debt", net_debt),
        ("Total debt", total_debt),
        ("Finance leases", finance_leases),
    )
    ev_comparable = _ev_comparable(ctx, model_money, tile, (ltm_adj, ltm_struct), balance_rows)
    strict_unit = _verified_debt_unit(ctx, principal_unit) if ev_comparable else None
    strict_ok = strict_unit is not None and _Money.of(strict_unit) == model_money
    for item in instruments:
        inst_currency = item["currency"]
        item["evShareComparable"] = strict_ok and (
            inst_currency is None or _row_currency(inst_currency) == model_money.currency
        )

    wall, wall_mixed = _maturity_wall(ctx, rows, instruments)
    return {
        "unit": _heading_unit(ctx),
        "evComparable": ev_comparable,
        "ltmAdjEbitda": ltm_adj,
        "ltmStructuringEbitda": ltm_struct,
        "instruments": instruments,
        "financeLeases": finance_leases,
        "totalDebt": total_debt,
        "cash": tile.value("Balance sheet", "Cash"),
        "netDebt": net_debt,
        "maturityWall": wall,
        "maturityWallMixed": wall_mixed,
        "traceId": ctx.first_trace(
            ctx.cells("Capital structure"), "No capital structure is stated."
        ),
    }


# --- Relative value ----------------------------------------------------------------------------

_NAME_KEYS = ("Company", "Borrower Name", "Name")
_QUOTE_KEYS = ("Bid", "Ask", "Mid")


def _asset_types(ctx: _Context) -> set[str]:
    raw = ctx.snapshot.model_handoffs.get("CP-1")
    if raw is None:
        return set()
    try:
        table = snap._doc("CP-1", raw).register("T4.18")
    except (snap._Absent, ValueError) as error:
        _LOG.warning("credit snapshot payload: no asset type is read: %s", error)
        return set()
    return {
        kind
        for at in asset_type_columns(table.headers)
        for row in table.rows
        if len(row.cells) > 0
        and at < len(row.cells)
        and (kind := stated_asset_type(row.cells[at], instrument=row.cells[0]))
    }


def _peer(
    name: str, figures: Mapping[str, str | None], trace_id: str, **quotes: str | None
) -> dict[str, Any]:
    return {
        "name": name,
        "figures": dict(figures),
        "bid": quotes.get("bid"),
        "ask": quotes.get("ask"),
        "mid": quotes.get("mid"),
        "traceId": trace_id,
    }


def _exact_mean(first: Decimal, second: Decimal) -> str:
    """The unrounded mean of two finite decimals (precision spans the highest to lowest digit)."""
    with localcontext() as context:
        lowest = min(int(first.as_tuple().exponent), int(second.as_tuple().exponent))
        span = max(first.adjusted(), second.adjusted()) - lowest
        context.prec = max(span, 0) + 4
        return format((first + second) / 2, "f")


def _extract_peer(ctx: _Context, at: int, row: Mapping[str, str]) -> dict[str, Any]:
    """D409: a stated Mid is copied; else the exact mean of a numeric Bid and Ask; else None."""
    name = next((row[key] for key in _NAME_KEYS if row.get(key)), f"Unnamed peer {at}")
    bid, ask, stated = (_plain_figure(row.get(key) or "") for key in _QUOTE_KEYS)
    mid = stated
    if mid is None and bid is not None and ask is not None:
        mid = _exact_mean(Decimal(bid), Decimal(ask))
        trace_id = ctx.traces.add(
            "computed",
            "note",
            module=snap.RV_MODULE,
            operands=[{"label": "Bid", "value": bid}, {"label": "Ask", "value": ask}],
        )
    else:
        trace_id = ctx.traces.add("copied", "source", module=snap.RV_MODULE, written=stated)
    figures = {
        k: (v.strip() if isinstance(v, str) else v) or None
        for k, v in row.items()
        if k not in (*_NAME_KEYS, *_QUOTE_KEYS)
    }
    return _peer(name, figures, trace_id, bid=bid, ask=ask, mid=mid)


def _is_placeholder_peer(row: str, cells: Mapping[str, snap.SnapshotCell]) -> bool:
    """An unfilled `Peer 1` line; an instrument that merely starts with "Peer" is a real row."""
    return bool(re.fullmatch(r"Peer \d+", row)) and all(
        c.kind in _MISSING_KINDS for c in cells.values()
    )


def _issuer_rows(ctx: _Context) -> list[dict[str, Any]]:
    return [
        _peer(
            ctx.clean_label(row, _row_extras(cells.values())),
            {column: _text(cell) for column, cell in cells.items()},
            ctx.traces.cell(next(iter(cells.values()))),
        )
        for row, cells in ctx.rows("Peers and relative value")
        if not _is_placeholder_peer(row, cells)
    ]


def _valuation_peers(ctx: _Context) -> list[dict[str, Any]]:
    return [
        _peer(name, {}, ctx.traces.cell(cells["Peer issuer"]))
        for _, cells in ctx.rows("Peers")
        if (name := _text(cells.get("Peer issuer")))
    ]


def _market_gap(ctx: _Context) -> str | None:
    cells = ctx.cells("Market identifiers", "Inputs") + ctx.cells("Market data withheld", "Inputs")
    return next((c.text for c in cells if c.row == "Gap"), None)


def _build_relative_value(ctx: _Context, extract: Sequence[Mapping[str, str]]) -> dict[str, Any]:
    kinds = _asset_types(ctx)
    return {
        "hasLoans": "loan" in kinds,
        "hasBonds": "bond" in kinds,
        "indexRow": None,  # no index or sector row is gathered
        "issuerRows": _issuer_rows(ctx),
        "peerRows": [_extract_peer(ctx, at, row) for at, row in enumerate(extract[:10], 1)],
        "totalSelectedPeers": len(extract),
        "valuationPeers": _valuation_peers(ctx),
        "marketGap": _market_gap(ctx),
        "traceId": ctx.first_trace(ctx.cells("Peers"), "No relative value is stated."),
    }


# --- Scorecard ---------------------------------------------------------------------------------


def _build_scorecard(ctx: _Context) -> dict[str, Any]:
    card = ctx.snapshot.scorecard
    scores = {f.factor: f for f in card.factors} if card else {}
    cells = {row: found.get("Level") for row, found in ctx.rows("Scorecard")}
    factors = []
    for factor in FACTORS:
        score, cell = scores.get(factor), cells.get(factor)
        factors.append(
            {
                "factor": factor,
                "shortLabel": tpl.SCORECARD_SHORT_LABELS[factor],
                "level": None if score is None else score.level,
                "basis": None if score is None else score.basis,
                "traceId": ctx.traces.cell(cell)
                if cell is not None
                else ctx.traces.gap(f"No {factor} score is available."),
            }
        )
    return {"factors": factors, "assessments": _assessments(ctx)}


# --- Sources -----------------------------------------------------------------------------------


def _register_row(
    ctx: _Context,
    sheet: str,
    block: str,
    cell: snap.SnapshotCell,
) -> dict[str, str | None]:
    if cell.module == "Model output":
        sha = ctx.snapshot.source_sha256.get(f"model:{cell.section}")
    else:
        sha = ctx.snapshot.handoff_sha256.get(cell.module or "") or ctx.snapshot.source_sha256.get(
            cell.section or ""
        )
    return {
        "sheet": sheet,
        "block": block,
        "row": cell.row,
        "column": cell.column,
        "kind": cell.kind,
        "module": cell.module,
        "section": cell.section,
        "line": None if cell.line is None else str(cell.line),
        "written": cell.written or cell.text,
        "sha256": sha,
    }


def _extra_row(
    sheet: str, row: str, column: str, kind: str, written: str, **where: str | None
) -> dict[str, str | None]:
    return {
        "sheet": sheet,
        "block": where.get("block"),
        "row": row,
        "column": column,
        "kind": kind,
        "module": where.get("module"),
        "section": where.get("section"),
        "line": where.get("line"),
        "written": written,
        "sha256": where.get("sha256"),
    }


def _table_cells(ctx: _Context) -> Iterable[tuple[str, snap.SnapshotCell]]:
    """Every figure the Model draws in an as-reported table, with its table's name."""
    for table in ctx.model.tables:
        for _, cells in table.rows:
            for cell in cells.values():
                yield table.name, cell


def _row_bases(ctx: _Context) -> list[dict[str, str | None]]:
    """Each distinct basis or limitation a module wrote beside its figures, exactly."""
    found: dict[tuple[object, ...], dict[str, str | None]] = {}
    for block in (*ctx.snapshot.blocks, *ctx.model.blocks):
        for cell in block.cells:
            if cell.basis:
                key = (cell.row, cell.module, cell.section, cell.line, cell.basis)
                found.setdefault(
                    key,
                    _register_row(ctx, block.sheet, block.name, cell)
                    | {"column": "Row basis", "kind": "basis", "written": cell.basis},
                )
    for name, cell in _table_cells(ctx):
        if cell.basis:
            key = (cell.row, cell.module, cell.section, cell.line, cell.basis)
            found.setdefault(
                key,
                _register_row(ctx, "Model", name, cell)
                | {"column": "Row basis", "kind": "basis", "written": cell.basis},
            )
    return list(found.values())


def _register(ctx: _Context, extract: Sequence[Mapping[str, str]]) -> list[dict[str, str | None]]:
    rows = [
        _register_row(ctx, block.sheet, block.name, cell)
        for block in ctx.snapshot.blocks
        for cell in block.cells
        if cell.kind != snap.BLANK
    ]
    rows += [
        _register_row(ctx, "Model", block.name, cell)
        for block in ctx.model.blocks
        for cell in block.cells
        if not _is_bare_gap(cell) and cell.kind != snap.BLANK
    ]
    rows += [
        _register_row(ctx, "Model", name, cell)
        for name, cell in _table_cells(ctx)
        if not _is_bare_gap(cell) and cell.kind != snap.BLANK
    ]
    rows += _row_bases(ctx)
    rows += [
        _extra_row(
            "Basis",
            line.row,
            "Basis",
            "basis",
            line.text,
            block=line.block,
            module=line.module,
            section=line.section,
            line=str(line.line),
            sha256=ctx.snapshot.handoff_sha256.get(line.module),
        )
        for line in ctx.snapshot.basis_lines
    ]
    # D413: the selected set beyond the ten drawn peers stays readable here.
    rows += [
        _extra_row("RV peer extract", str(at), key, "copied", value, module=snap.RV_MODULE)
        for at, row in enumerate(extract[10:], 11)
        for key, value in row.items()
    ]
    return rows


def _limitations(ctx: _Context) -> list[str]:
    blocks = [*ctx.snapshot.blocks, *ctx.model.blocks]
    found = [
        cell.text
        for block in blocks
        for cell in block.cells
        if cell.row == "Gap" and cell.column == "Text"
    ]
    review = ctx.snapshot.review
    if review is not None and not review.ran:
        found.append(review.reason)
    return list(dict.fromkeys(text for text in found if text))


def _build_sources(ctx: _Context, extract: Sequence[Mapping[str, str]]) -> dict[str, Any]:
    snapshot = ctx.snapshot
    return {
        "runId": snapshot.run_id,
        "pathwayCode": snapshot.pathway,
        "traceById": ctx.traces.entries,
        "register": _register(ctx, extract),
        "handoffDigests": [
            {
                "moduleName": ctx.traces.module_name(module),
                "fileName": f"{module}.md",
                "sha256": sha,
            }
            for module, sha in sorted(snapshot.handoff_sha256.items())
        ],
        "sourceDigests": [
            {"fileName": name.removeprefix("model:"), "sha256": sha}
            for name, sha in sorted(snapshot.source_sha256.items())
        ],
        "limitations": _limitations(ctx),
    }


# --- Drawn text --------------------------------------------------------------------------------


# Fields that hold an id, a key or an enum the builder wrote: cleaned where built, never here.
_OPAQUE = frozenset(
    ("schema", "traceId", "id", "key", "group", "formatKind", "ebitda_basis", "downside_mode")
    + ("state", "issuerSlug", "rowId", "primaryPeriodId", "comparePeriodIds", "anchor_period_id")
    + ("period_id", "section", "groupParentId")
)
# Mappings whose keys are handoff words.
_DYNAMIC_KEYS = frozenset(("figures",))


# Suffixes the builders append to a row name; a Bloomberg code closes the name before them.
_SYNTHESIZED_SUFFIXES = (
    *(" (unclassified)", " (unrealised)", " (add-back)", " (segment)", " (facility)", " (KPI)"),
    *(" (driver)", " (mixed currency)", " (Net debt data)", " (currency not entered)", " YoY"),
    *(" reference rate", " interest rate"),
)
_COPY_SUFFIX = re.compile(r" \([1-9]\d*\)$")


def _row_extras(
    cells: Iterable[snap.SnapshotCell], model_suffix: str | None = None
) -> tuple[str, ...]:
    """The row suffixes the run recorded for a row: its cells' and the Model's."""
    found = {cell.row_suffix for cell in cells if cell.row_suffix}
    return (*found, model_suffix) if model_suffix else tuple(found)


def _trailing_paren_suffix(value: str, written: frozenset[str]) -> str:
    """A trailing ` (...)` the run did not write: a money unit, or a note after a written name."""
    ends = [start for start, end in snap._balanced_brackets(value) if end == len(value)]
    start = min(ends, default=0)
    if start < 2 or value[start - 1] != " " or value[start] != "(" or value in written:
        return ""
    unit = snap._money_unit_parts(value[start + 1 : -1]) is not None
    return value[start - 1 :] if unit or value[: start - 1] in written else ""


def _trailing_suffix(value: str, extras: Sequence[str], written: frozenset[str]) -> str:
    extra = max((e for e in extras if e and value.endswith(e)), key=len, default="")
    copy = _COPY_SUFFIX.search(value)
    fixed = next((s for s in _SYNTHESIZED_SUFFIXES if value.endswith(s)), "")
    return extra or (copy[0] if copy else "") or fixed or _trailing_paren_suffix(value, written)


def _peel_suffixes(
    value: str, extras: Sequence[str], written: frozenset[str]
) -> tuple[str, list[str]]:
    """(the name without its synthesized suffixes, those suffixes in their written order)."""
    parts: list[str] = []
    while (part := _trailing_suffix(value, extras, written)) and value[: -len(part)].strip():
        parts.insert(0, part)
        value = value[: -len(part)]
    return value, parts


@dataclass(frozen=True)
class _Cleaner:
    """Every string drawn outside `sources`: Bloomberg codes closing a name are left off (D216),
    source references go, module codes become module names. A string that still shows provenance
    is replaced whole, and logged. The pass is idempotent."""

    names: dn.Names
    module_names: Mapping[str, str]
    run_id: str
    issuer: str
    written: frozenset[str] = frozenset()  # every text the run's handoffs write

    def text(self, value: str) -> str:
        if value == self.issuer:
            leak = _ISSUER_LEAKS.search(value) or snap.contains_reference(value)
            if leak or self._runs(value):
                _LOG.warning("credit snapshot payload: a text showing provenance was replaced")
                return snap.SOURCE_REFERENCE
            return self.names.label(value)
        drawn = self.names.label(value)
        if snap.contains_reference(drawn) or self._runs(drawn):
            words = snap.without_references(drawn)
            drawn = snap.SOURCE_REFERENCE if not words or self._runs(words) else words
        out = snap.reader_text(drawn, self.module_names)
        if _LEAKS.search(out) or self._runs(out):
            _LOG.warning("credit snapshot payload: a text showing provenance was replaced")
            return snap.SOURCE_REFERENCE
        return out

    def _runs(self, value: str) -> bool:
        return bool(self.run_id) and self.run_id in value

    def label(self, value: str, extras: Sequence[str] = ()) -> str:
        """A row label: the name drawn without its closing code, the suffixes the builders added
        (and the run's `extras`) kept as they are."""
        base, suffix = self.label_parts(value, extras)
        return (base or _UNNAMED_ROW) + suffix

    def label_parts(self, value: str, extras: Sequence[str] = ()) -> tuple[str, str]:
        """(the drawn name, the drawn suffixes); the name is empty when none of its own remains."""
        base, parts = _peel_suffixes(value, extras, self.written)
        head = self._head(base)
        tail = ""
        for part in parts:
            drawn = self._suffix(part)
            if drawn and self._safe_suffix(head, tail, drawn):
                tail += drawn
        return head, tail

    def _head(self, base: str) -> str:
        if base != self.issuer:
            return self._phrase(base)
        cleaned = self.text(base)
        return "" if cleaned == snap.SOURCE_REFERENCE else cleaned

    def _safe_suffix(self, head: str, tail: str, drawn: str) -> bool:
        combined = head + tail + drawn
        probe = (head or _UNNAMED_ROW) + tail + drawn
        return not (
            snap.contains_reference(probe)
            or self._runs(combined)
            or (combined != self.issuer and bool(_LEAKS.search(probe)))
        )

    def _phrase(self, value: str) -> str:
        """One label phrase without its references (`snap.label_text`, never the sentence
        splitter) and without a closing code; empty when nothing of its own remains or it leaks."""
        own = snap.label_text(value, self.module_names)
        drawn = self.names.label(own, written=value) if own else ""
        if drawn and (_LEAKS.search(drawn) or self._runs(drawn) or snap.contains_reference(drawn)):
            _LOG.warning("credit snapshot payload: a text showing provenance was replaced")
            return ""
        return drawn

    def _suffix(self, part: str) -> str:
        body = part.lstrip()
        if part in _SYNTHESIZED_SUFFIXES or _COPY_SUFFIX.fullmatch(part):
            return part
        lead = part[: len(part) - len(body)]
        if snap._balanced_brackets(body)[-1:] == [(0, len(body))] and body.startswith("("):
            name, tail = self.label_parts(body[1:-1])
            return f"{lead}({name}{tail})" if name else ""
        cleaned = self._phrase(body)
        return f"{lead}{cleaned}" if cleaned else ""

    def issuer_slug(self, cleaned_issuer: str) -> str:
        slug = _slug(cleaned_issuer)
        leak = _ISSUER_LEAKS.search(slug) or self._runs(slug)
        return "issuer" if cleaned_issuer == snap.SOURCE_REFERENCE or leak else slug

    def tree(self, value: Any, key: str = "") -> Any:
        """Cleans the words. A fixed key and an opaque field (an id, a state, a format) are left
        as built; only the keys of `_DYNAMIC_KEYS` mappings are words."""
        if isinstance(value, str):
            return value if key in _OPAQUE else self.text(value)
        if isinstance(value, list):
            return [self.tree(item, key) for item in value]
        if not isinstance(value, dict):
            return value
        if key not in _DYNAMIC_KEYS:
            return {k: self.tree(item, k) for k, item in value.items()}
        taken: set[str] = set()
        return {_unique(self.text(k), taken): self.tree(item, k) for k, item in value.items()}


# --- The payload -------------------------------------------------------------------------------


def _context(snapshot: snap.Snapshot, names: Mapping[str, str], cleaner: _Cleaner) -> _Context:
    model = axis_mod.project_snapshot_model(snapshot)
    currency, scale = snap._money_unit_parts(model.unit) or (None, None)
    return _Context(
        snapshot,
        model,
        _Traces(names),
        _Money(currency, scale),
        {(block.sheet, block.name): block.cells for block in snapshot.blocks},
        cleaner,
    )


def build_payload(
    snapshot: snap.Snapshot, *, rv_peer_extract: Sequence[Mapping[str, str]] | None = None
) -> dict[str, Any]:
    """The report's data for `snapshot`. `rv_peer_extract` is the run's selected RV peers in
    selection order (D410); without it no peer row is drawn."""
    module_names = chips.module_names(snapshot.pathway)
    written = frozenset(text for texts in snapshot.handoff_names.values() for text in texts)
    cleaner = _Cleaner(
        dn.Names(snapshot.handoff_names), module_names, snapshot.run_id, snapshot.issuer, written
    )
    ctx = _context(snapshot, module_names, cleaner)
    extract = rv_peer_extract or ()
    model = _build_model(ctx)
    transaction = _build_transaction(ctx)
    drawn = {
        "schema": SCHEMA_VERSION,
        "meta": _build_meta(ctx, transaction is not None),
        "header": _build_header(ctx),
        "recommendations": _build_recommendations(ctx),
        **snapshot.analysis,
        "kpis": _build_kpis(ctx, model),
        "narrative": _build_narrative(ctx, model),
        "ebitdaBridge": _build_bridge(ctx),
        "transaction": transaction,
        "capitalStructure": _build_capital_structure(ctx, model),
        "relativeValue": _build_relative_value(ctx, extract),
        "scorecard": _build_scorecard(ctx),
        "model": model,
    }
    payload: dict[str, Any] = cleaner.tree(drawn)
    payload["meta"]["issuerSlug"] = cleaner.issuer_slug(payload["meta"]["issuer"])
    payload["sources"] = _build_sources(ctx, extract)
    return payload
