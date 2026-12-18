"""ENGINE-R-002: characterization of the CP1B and CP4 layout validators (messages and order)."""

from __future__ import annotations

import copy
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import pytest

from deploy_vii import report_view as rv
from deploy_vii.bindings.cp1b import cp1b_layouts
from deploy_vii.contracts import ModuleView
from deploy_vii.cp4_legal import REGISTERS, UNKEYED

Data = dict[str, Any]
Mut = Callable[[Data], None]


def _tuples(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _tuples(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return tuple(_tuples(v) for v in value)
    return value


def _check(fn: Callable[[ModuleView], None], data: Data, mutate: Mut | None = None) -> str | None:
    data["facts"] = [dict(f) for f in data["facts"]]
    data["tables"] = [copy.deepcopy(t) for t in data["tables"]]
    if mutate:
        mutate(data)
    module = ModuleView.model_validate(_tuples(data))
    try:
        fn(module)
    except ValueError as error:
        return str(error)
    return None


def _fact(d: Data, fid: str) -> Data:
    return next(f for f in d["facts"] if f["fact_id"] == fid)


def _table(d: Data, tid: str) -> Data:
    return next(t for t in d["tables"] if t["table_id"] == tid)


def F(fid: str, **kw: Any) -> Mut:
    return lambda d: _fact(d, fid).update(kw)


def T(tid: str, **kw: Any) -> Mut:
    return lambda d: _table(d, tid).update(kw)


def both(*muts: Mut) -> Mut:
    return lambda d: [m(d) for m in muts] and None


def _module(module_id: str, facts: list[Data], tables: list[Data]) -> Data:
    return {
        "module_id": module_id,
        "title": module_id,
        "aliases": (),
        "status": "accepted",
        "artifact_sha256": "a" * 64,
        "facts": facts,
        "tables": tables,
    }


# ---------------------------------------------------------------- CP1B


def _cp1b_fact(table_id: str, row: str, field: str) -> Data:
    fact: Data = {"fact_id": f"cp1b:{table_id}:{row}:{field}", "label": row}
    fact |= {"table_id": table_id, "row_id": row, "field": field}
    if table_id == "T1B.3":
        return fact | {"text": "Assessment text"}
    fact["period"] = "FY24" if field == "prior" else "FY25"
    if field == "growth":
        fact["unit"] = "PERCENT"
        if row in {"revenue", "ebitda", "adjusted_ebitda"}:
            return fact | {"amount": Decimal("0.1")}
        return fact | {"status": "not_applicable", "limitation": "Not a growth measure"}
    if row == "ebitda_margin":
        unit = "pp" if field == "delta" else "PERCENT"
        return fact | {"amount": Decimal("0.3"), "unit": unit}
    money = {"unit": "MILLIONS", "currency": "USD", "scale": Decimal(1000000)}
    return fact | money | {"amount": Decimal(5)}


def _cp1b_data() -> Data:
    heads = {"prior": "Prior FY24 (audited)", "current": "Current FY25 (audited)"}
    heads |= {"delta": "Change (native unit; margin pp)", "growth": "Growth (%)"}
    heads |= {"assessment": "Assessment"}
    facts, tables = [], []
    for layout in cp1b_layouts(rv.scale_label("MILLIONS", "USD") or ""):
        rows = []
        for row_id, label in layout.rows:
            row_facts = [_cp1b_fact(layout.table_id, row_id, f) for f in layout.fields]
            facts += row_facts
            ids = tuple(f["fact_id"] for f in row_facts)
            rows.append({"row_id": row_id, "label": label, "fact_ids": ids})
        columns = tuple({"field": f, "label": heads[f]} for f in layout.fields)
        tables.append(
            {"table_id": layout.table_id, "title": layout.title, "columns": columns}
            | {"rows": tuple(rows), "row_header": layout.row_header}
        )
    return _module("CP-1B", facts, tables)


def _cp1b(mutate: Mut | None = None) -> str | None:
    return _check(rv._validate_cp1b_layout, _cp1b_data(), mutate)


def _label(index: int, label: str, tables: tuple[str, ...] = ("T1B.1", "T1B.2")) -> Mut:
    def mutate(d: Data) -> None:
        for tid in tables:
            _table(d, tid)["columns"][index]["label"] = label

    return mutate


def _swap_ids(d: Data) -> None:
    a, b = "cp1b:T1B.1:revenue:prior", "cp1b:T1B.1:ebitda:prior"
    _fact(d, a)["fact_id"] = "tmp"
    _fact(d, b)["fact_id"] = a
    _fact(d, "tmp")["fact_id"] = b
    for row in _table(d, "T1B.1")["rows"]:
        if row["row_id"] in {"revenue", "ebitda"}:
            row["fact_ids"] = tuple({a: b, b: a}.get(i, i) for i in row["fact_ids"])


def _swap_fields(d: Data) -> None:
    table = _table(d, "T1B.2")
    table["columns"] = tuple(reversed(table["columns"][:2])) + table["columns"][2:]
    for r in table["rows"]:
        i = r["fact_ids"]
        r["fact_ids"] = (i[1], i[0], i[2])


def _row(key: str, value: str) -> Mut:
    return lambda d: _table(d, "T1B.2")["rows"][0].update({key: value})


def _interface(d: Data) -> None:
    T("T1B.3", interface_id="assessment", row_header=None)(d)
    _table(d, "T1B.3")["columns"] = ({"field": "assessment", "label": "assessment"},)


def _extra_fact(d: Data) -> None:
    d["facts"].append({"fact_id": "other", "label": "x", "text": "x", "table_id": "other"})


R, C = "cp1b:T1B.1:revenue:current", "cp1b:T1B.1:revenue:"
G, NG = C + "growth", "cp1b:T1B.1:cfo_reported:growth"
ASSESS, MD = "cp1b:T1B.3:drivers:assessment", "cp1b:T1B.1:ebitda_margin:delta"
P0 = C + "prior"
ZERO = F(P0, amount=Decimal(0))
MISSING = {"status": "missing", "amount": None, "unit": "PERCENT"}
HEAD = "CP1B layout has an invalid supplied period heading"
PERIOD = "CP1B numeric coordinates require a period descriptor"
VALUE = "CP1B layout has an invalid numeric or assessment value"
DIMS = "CP1B layout has incompatible native dimensions"
ORDER = "CP1B layout has invalid ordered rows or labels"
SHAPE = "CP1B layout has an invalid table title, header or interface"
CURRENCY = "CP1B layout requires a reporting currency on revenue current"
ZEROMSG = "CP1B zero prior requires missing growth/ZERO_DENOMINATOR"

_CP1B_CASES: list[tuple[str, Mut, str]] = [
    (
        "tables",
        lambda d: d.update(tables=d["tables"][:2]),
        "CP1B layout requires exactly its three ordered tables",
    ),
    ("coverage", _extra_fact, "CP1B layout requires exact canonical fact coverage"),
    ("no-currency", F(R, currency=None), CURRENCY),
    ("lower-currency", F(R, currency="usd"), CURRENCY),
    ("title", T("T1B.2", title="Other"), SHAPE),
    ("interface", _interface, SHAPE),
    ("fields", _swap_fields, "CP1B layout has invalid ordered fields"),
    ("row-label", _row("label", "Cash"), ORDER),
    ("row-kind", _row("row_kind", "total"), ORDER),
    ("heading", _label(2, "Delta", ("T1B.1",)), "CP1B layout has invalid column headings"),
    (
        "assessment-heading",
        _label(0, "Other", ("T1B.3",)),
        "CP1B layout has invalid column headings",
    ),
    (
        "unpaired",
        _label(0, "Prior FY24 (restated)", ("T1B.2",)),
        "CP1B paired tables must share the same period headings",
    ),
    ("no-parens", _label(0, "Prior FY24"), HEAD),
    ("empty-inner", _label(0, "Prior FY24 ( )"), HEAD),
    ("wrong-prefix", _label(1, "Prior FY25 (audited)"), HEAD),
    (
        "requested-present",
        _label(0, "Requested FY24 (audited)"),
        "CP1B requested period heading must disclose absence",
    ),
    ("cell-pointers", _swap_ids, "CP1B layout cell pointers differ from canonical coordinates"),
    ("precision", F(R, decimals=1), "CP1B layout does not permit a precision override"),
    ("dimension-money", F(R, scale=Decimal(1)), DIMS),
    ("dimension-margin-delta", F(MD, unit="PERCENT"), DIMS),
    ("dimension-growth", F(G, unit="MILLIONS"), DIMS),
    ("dimension-assessment", F(ASSESS, unit="PERCENT"), DIMS),
    ("known-without-amount", F(R, amount=None, text="n/a"), VALUE),
    ("assessment-blank", F(ASSESS, text=" "), VALUE),
    ("unsettled-blank-limitation", F(NG, limitation=" "), VALUE),
    ("no-period", F(NG, period=None), PERIOD),
    ("blank-period", F(NG, period=" "), PERIOD),
    (
        "nongrowth",
        F(NG, status="known", amount=Decimal("0.1"), limitation=None),
        "CP1B nongrowth rows require reasoned not_applicable",
    ),
    ("zero-prior", ZERO, ZEROMSG),
    ("zero-prior-wrong-limitation", both(ZERO, F(G, **MISSING, limitation="gap")), ZEROMSG),
]
_CP1B_PASSES: list[tuple[str, Mut | None]] = [
    ("canonical", None),
    ("requested-prior", _label(0, "Requested FY24 (not supplied)")),
    ("zero-prior-disclosed", both(ZERO, F(G, **MISSING, limitation="ZERO_DENOMINATOR: zero"))),
    (
        "unsettled-numeric",
        both(
            F("cp1b:T1B.1:ebitda_margin:current", status="missing", amount=None, limitation="gap"),
            F("cp1b:T1B.2:cash_closing:prior", status="missing", amount=None, limitation="gap"),
        ),
    ),
]


@pytest.mark.parametrize(
    ("mutate", "message"), [c[1:] for c in _CP1B_CASES], ids=[c[0] for c in _CP1B_CASES]
)
def test_cp1b_layout_refusals(mutate, message):
    assert _cp1b(mutate) == message


@pytest.mark.parametrize("mutate", [c[1] for c in _CP1B_PASSES], ids=[c[0] for c in _CP1B_PASSES])
def test_cp1b_layouts_that_pass(mutate):
    assert _cp1b(mutate) is None


# ---------------------------------------------------------------- CP4


def _cp4_data() -> Data:
    facts, tables = [], []
    for tid, reg in REGISTERS.items():
        keyed = tid not in UNKEYED
        columns = reg.columns[1:] if keyed else reg.columns
        row = "none" if tid == "T4F.2" else "r01"
        base = {"table_id": tid, "row_id": row}
        row_facts = [
            {"fact_id": f"{tid}.{row}.{f}", "label": f, "field": f} | base for f, _ in columns
        ]
        for fact in row_facts:
            if tid == "T4F.2":
                fact |= {"status": "not_applicable", "limitation": "No figure is referenced"}
            else:
                fact["text"] = "text"
        facts += row_facts
        ids = tuple(f["fact_id"] for f in row_facts)
        tables.append(
            {
                "table_id": tid,
                "title": reg.title,
                "row_header": reg.columns[0][1] if keyed else None,
            }
            | {"columns": tuple({"field": f, "label": lb} for f, lb in columns)}
            | {"rows": ({"row_id": row, "label": "Row", "fact_ids": ids},)}
        )
    return _module("CP-4", facts, tables)


def _cp4(mutate: Mut | None = None) -> str | None:
    return _check(rv._validate_cp4_layout, _cp4_data(), mutate)


def _populate_copy(row_id: str = "ref01", **changes: Any) -> Mut:
    def mutate(d: Data) -> None:
        d["facts"] = [f for f in d["facts"] if f["table_id"] != "T4F.2"]
        fact = {"fact_id": f"T4F.2.{row_id}.value", "label": "v", "table_id": "T4F.2"}
        fact |= {"row_id": row_id, "field": "value", "amount": Decimal(1), "unit": "x"}
        fact |= {"period": "FY25"} | changes
        d["facts"].append(fact)
        row = {"row_id": row_id, "label": "Fig", "fact_ids": (fact["fact_id"],)}
        T("T4F.2", columns=({"field": "value", "label": "Value"},), rows=(row,))(d)
        _table(d, "T4F.2")["row_header"] = "CP-1 figure"

    return mutate


def _t49(field: str, **changes: Any) -> Mut:
    return F(
        f"T4.9.r01.{field}", **({"amount": Decimal(1), "text": None, "period": "FY25"} | changes)
    )


def _fact_id(d: Data) -> None:
    ids = _table(d, "T4.2")["rows"][0]["fact_ids"]
    _fact(d, ids[0])["fact_id"] = "other.id"
    _table(d, "T4.2")["rows"][0]["fact_ids"] = ("other.id", *ids[1:])


def _no_rows(d: Data) -> None:
    T("T4.3", rows=())(d)
    d["facts"] = [f for f in d["facts"] if f["table_id"] != "T4.3"]


def _t42_row(**kw: Any) -> Mut:
    return lambda d: _table(d, "T4.2")["rows"][0].update(kw)


def _bad_label(d: Data) -> None:
    _table(d, "T4.2")["columns"][0]["label"] = "Other"


def _nonshown(d: Data) -> None:
    d |= {"status": "blocked", "limitations": ("Blocked",)}


def _nonshown_empty(d: Data) -> None:
    _nonshown(d)
    d |= {"facts": (), "tables": (), "artifact_sha256": None}


E4F = "T4F.2.none.value"
DOC = "T4.2.r01.document_family"
COPYMSG = "CP4 referenced copies require ordered numeric source rows"
LAYOUT = "CP4 table title, columns or interface differs from canonical layout"
ROWS = "CP4 requires nonempty labelled ordinary rows"
HEADER = "CP4 table has an invalid row header"
ABSENCE = "CP4 empty reference row must remain a reasoned absence"
DIMLESS = "CP4 dimensionless figures require scale one and no currency"
KNOWN = "CP4 fact has an invalid known or nonknown value shape"

_CP4_CASES: list[tuple[str, Mut, str]] = [
    ("nonshown-output", _nonshown, "Nonshown CP4 cannot carry prior output into Full analysis"),
    (
        "tables",
        lambda d: d.update(tables=d["tables"][1:] + d["tables"][:1]),
        "CP4 requires its exact ordered 31 declared tables",
    ),
    (
        "undeclared-fact",
        lambda d: d["facts"].append({"fact_id": "z", "label": "z", "text": "z", "table_id": "T9"}),
        "CP4 facts cannot belong to undeclared tables",
    ),
    ("title", T("T4.2", title="Other"), LAYOUT),
    ("columns", _bad_label, LAYOUT),
    ("rows-empty", _no_rows, ROWS),
    ("row-label", _t42_row(label=" "), ROWS),
    ("row-kind", _t42_row(row_kind="total"), ROWS),
    ("row-header", T("T4.2", row_header="Other"), HEADER),
    ("unkeyed-row-header", T("T4.13", row_header="Other"), HEADER),
    ("populated-header", both(_populate_copy(), T("T4F.2", row_header=None)), HEADER),
    ("copy-row-id", _populate_copy("x01"), COPYMSG),
    (
        "copy-not-known",
        _populate_copy(status="missing", amount=None, unit=None, period=None, limitation="gap"),
        COPYMSG,
    ),
    ("copy-text", _populate_copy(amount=None, text="t", unit=None, period=None), COPYMSG),
    ("fact-identity", _fact_id, "CP4 fact identity differs from its canonical coordinate"),
    ("empty-copy", F(E4F, unit="x"), ABSENCE),
    ("empty-copy-status", F(E4F, status="missing", limitation="gap"), ABSENCE),
    ("dimensionless-scale", _t49("headroom_share", unit="PERCENT", scale=Decimal(2)), DIMLESS),
    ("dimensionless-currency", _t49("headroom", unit="MULTIPLE", currency="USD"), DIMLESS),
    ("unsettled-with-reason-blank", F(DOC, text=None, status="missing", limitation=" "), KNOWN),
    ("known-blank-text", F(DOC, text=" "), KNOWN),
    ("known-amount-blank-unit", _t49("current", unit=" "), KNOWN),
    ("known-amount-blank-period", _t49("current", unit="x", period=" "), KNOWN),
    ("headroom-unit", _t49("headroom", unit="x"), "CP4 headroom has an incompatible native unit"),
    (
        "headroom-share-unit",
        _t49("headroom_share", unit="x"),
        "CP4 headroom share requires a percentage fraction",
    ),
]
_CP4_PASSES: list[tuple[str, Mut | None]] = [
    ("canonical", None),
    ("nonshown-without-output", _nonshown_empty),
    ("populated-reference-copy", _populate_copy()),
    (
        "valid-headroom-units",
        both(
            _t49("headroom", unit="pp"),
            _t49("headroom_share", unit="PERCENT"),
            _t49("current", unit="x"),
        ),
    ),
]


@pytest.mark.parametrize(
    ("mutate", "message"), [c[1:] for c in _CP4_CASES], ids=[c[0] for c in _CP4_CASES]
)
def test_cp4_layout_refusals(mutate, message):
    assert _cp4(mutate) == message


@pytest.mark.parametrize("mutate", [c[1] for c in _CP4_PASSES], ids=[c[0] for c in _CP4_PASSES])
def test_cp4_layouts_that_pass(mutate):
    assert _cp4(mutate) is None
