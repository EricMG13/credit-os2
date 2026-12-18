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
HASH = "a" * 64


def _tuples(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _tuples(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return tuple(_tuples(v) for v in value)
    return value


def _run(fn: Callable[[ModuleView], None], data: Data) -> str | None:
    module = ModuleView.model_validate(_tuples(data))
    try:
        fn(module)
    except ValueError as error:
        return str(error)
    return None


def _fact(data: Data, fact_id: str) -> Data:
    return next(f for f in data["facts"] if f["fact_id"] == fact_id)


def _table(data: Data, table_id: str) -> Data:
    return next(t for t in data["tables"] if t["table_id"] == table_id)


# ---------------------------------------------------------------- CP1B

_GROWTH_ROWS = {"revenue", "ebitda", "adjusted_ebitda"}


def _cp1b_fact(table_id: str, row: str, field: str) -> Data:
    fact: Data = {
        "fact_id": f"cp1b:{table_id}:{row}:{field}",
        "label": f"{row} {field}",
        "table_id": table_id,
        "row_id": row,
        "field": field,
    }
    if table_id == "T1B.3":
        return fact | {"text": "Assessment text"}
    fact["period"] = "FY24" if field == "prior" else "FY25"
    if field == "growth":
        fact["unit"] = "PERCENT"
        if row in _GROWTH_ROWS:
            return fact | {"amount": Decimal("0.1")}
        return fact | {"status": "not_applicable", "limitation": "Not a growth measure"}
    if row == "ebitda_margin":
        unit = "pp" if field == "delta" else "PERCENT"
        return fact | {"amount": Decimal("0.3"), "unit": unit}
    return fact | {
        "amount": Decimal(5),
        "unit": "MILLIONS",
        "currency": "USD",
        "scale": Decimal(1000000),
    }


def _cp1b_data() -> Data:
    layouts = cp1b_layouts(rv.scale_label("MILLIONS", "USD") or "")
    headings = {
        "prior": "Prior FY24 (audited)",
        "current": "Current FY25 (audited)",
        "delta": "Change (native unit; margin pp)",
        "growth": "Growth (%)",
        "assessment": "Assessment",
    }
    facts, tables = [], []
    for layout in layouts:
        rows = []
        for row_id, label in layout.rows:
            ids = []
            for field in layout.fields:
                fact = _cp1b_fact(layout.table_id, row_id, field)
                facts.append(fact)
                ids.append(fact["fact_id"])
            rows.append({"row_id": row_id, "label": label, "fact_ids": tuple(ids)})
        tables.append(
            {
                "table_id": layout.table_id,
                "title": layout.title,
                "columns": tuple({"field": f, "label": headings[f]} for f in layout.fields),
                "rows": tuple(rows),
                "row_header": layout.row_header,
            }
        )
    return {
        "module_id": "CP-1B",
        "title": "CP-1B",
        "aliases": (),
        "status": "accepted",
        "artifact_sha256": HASH,
        "facts": tuple(facts),
        "tables": tuple(tables),
    }


def _cp1b(data: Data) -> str | None:
    return _run(rv._validate_cp1b_layout, data)


def _mutated(mutate: Callable[[Data], None]) -> Data:
    data = _cp1b_data()
    data["facts"] = [dict(f) for f in data["facts"]]
    data["tables"] = [copy.deepcopy(t) for t in data["tables"]]
    mutate(data)
    return data


def _drop_table(data: Data) -> None:
    data["tables"] = data["tables"][:2]


def _extra_fact(data: Data) -> None:
    data["facts"].append({"fact_id": "other", "label": "x", "text": "x", "table_id": "other"})


def _no_currency(data: Data) -> None:
    _fact(data, "cp1b:T1B.1:revenue:current")["currency"] = None


def _lower_currency(data: Data) -> None:
    _fact(data, "cp1b:T1B.1:revenue:current")["currency"] = "usd"


def _title(data: Data) -> None:
    _table(data, "T1B.2")["title"] = "Other"


def _interface(data: Data) -> None:
    table = _table(data, "T1B.3")
    table["interface_id"] = "assessment"
    table["row_header"] = None
    table["columns"] = ({"field": "assessment", "label": "assessment"},)


def _fields(data: Data) -> None:
    table = _table(data, "T1B.2")
    table["columns"] = tuple(reversed(table["columns"][:2])) + table["columns"][2:]
    table["rows"] = tuple(
        {**r, "fact_ids": (r["fact_ids"][1], r["fact_ids"][0], r["fact_ids"][2])}
        for r in table["rows"]
    )


def _row_label(data: Data) -> None:
    _table(data, "T1B.2")["rows"][0]["label"] = "Cash"


def _row_kind(data: Data) -> None:
    _table(data, "T1B.2")["rows"][0]["row_kind"] = "total"


def _column_heading(data: Data) -> None:
    _table(data, "T1B.1")["columns"][2]["label"] = "Delta"


def _assessment_heading(data: Data) -> None:
    _table(data, "T1B.3")["columns"][0]["label"] = "Other"


def _unpaired(data: Data) -> None:
    _table(data, "T1B.2")["columns"][0]["label"] = "Prior FY24 (restated)"


def _set_prior_label(label: str) -> Callable[[Data], None]:
    def mutate(data: Data) -> None:
        for table_id in ("T1B.1", "T1B.2"):
            _table(data, table_id)["columns"][0]["label"] = label

    return mutate


def _set_current_label(label: str) -> Callable[[Data], None]:
    def mutate(data: Data) -> None:
        for table_id in ("T1B.1", "T1B.2"):
            _table(data, table_id)["columns"][1]["label"] = label

    return mutate


def _swap_ids(data: Data) -> None:
    a, b = "cp1b:T1B.1:revenue:prior", "cp1b:T1B.1:ebitda:prior"
    _fact(data, a)["fact_id"] = "tmp"
    _fact(data, b)["fact_id"] = a
    _fact(data, "tmp")["fact_id"] = b
    for row in _table(data, "T1B.1")["rows"]:
        row["fact_ids"] = tuple(
            {a: b, b: a}.get(i, i) if row["row_id"] in {"revenue", "ebitda"} else i
            for i in row["fact_ids"]
        )


def _fact_set(fact_id: str, **changes: Any) -> Callable[[Data], None]:
    def mutate(data: Data) -> None:
        _fact(data, fact_id).update(changes)

    return mutate


_REV = "cp1b:T1B.1:revenue:current"
_CASH = "cp1b:T1B.2:cash_closing:prior"
_ASSESS = "cp1b:T1B.3:drivers:assessment"
_MARGIN_D = "cp1b:T1B.1:ebitda_margin:delta"
_MARGIN_C = "cp1b:T1B.1:ebitda_margin:current"
_GROW = "cp1b:T1B.1:revenue:growth"
_NOGROW = "cp1b:T1B.1:cfo_reported:growth"
_PRIOR0 = "cp1b:T1B.1:revenue:prior"

_CP1B_CASES: list[tuple[str, Callable[[Data], None], str]] = [
    ("tables", _drop_table, "CP1B layout requires exactly its three ordered tables"),
    ("coverage", _extra_fact, "CP1B layout requires exact canonical fact coverage"),
    ("no-currency", _no_currency, "CP1B layout requires a reporting currency on revenue current"),
    (
        "lower-currency",
        _lower_currency,
        "CP1B layout requires a reporting currency on revenue current",
    ),
    ("title", _title, "CP1B layout has an invalid table title, header or interface"),
    ("interface", _interface, "CP1B layout has an invalid table title, header or interface"),
    ("fields", _fields, "CP1B layout has invalid ordered fields"),
    ("row-label", _row_label, "CP1B layout has invalid ordered rows or labels"),
    ("row-kind", _row_kind, "CP1B layout has invalid ordered rows or labels"),
    ("heading", _column_heading, "CP1B layout has invalid column headings"),
    ("assessment-heading", _assessment_heading, "CP1B layout has invalid column headings"),
    ("unpaired", _unpaired, "CP1B paired tables must share the same period headings"),
    (
        "no-parens",
        _set_prior_label("Prior FY24"),
        "CP1B layout has an invalid supplied period heading",
    ),
    (
        "empty-inner",
        _set_prior_label("Prior FY24 ( )"),
        "CP1B layout has an invalid supplied period heading",
    ),
    (
        "wrong-prefix",
        _set_current_label("Prior FY25 (audited)"),
        "CP1B layout has an invalid supplied period heading",
    ),
    (
        "requested-present",
        _set_prior_label("Requested FY24 (audited)"),
        "CP1B requested period heading must disclose absence",
    ),
    (
        "cell-pointers",
        _swap_ids,
        "CP1B layout cell pointers differ from canonical coordinates",
    ),
    (
        "precision",
        _fact_set(_REV, decimals=1),
        "CP1B layout does not permit a precision override",
    ),
    (
        "dimension-money",
        _fact_set(_REV, scale=Decimal(1)),
        "CP1B layout has incompatible native dimensions",
    ),
    (
        "dimension-margin-delta",
        _fact_set(_MARGIN_D, unit="PERCENT"),
        "CP1B layout has incompatible native dimensions",
    ),
    (
        "dimension-growth",
        _fact_set(_GROW, unit="MILLIONS"),
        "CP1B layout has incompatible native dimensions",
    ),
    (
        "dimension-assessment",
        _fact_set(_ASSESS, unit="PERCENT"),
        "CP1B layout has incompatible native dimensions",
    ),
    (
        "known-without-amount",
        _fact_set(_REV, amount=None, text="n/a"),
        "CP1B layout has an invalid numeric or assessment value",
    ),
    (
        "assessment-blank",
        _fact_set(_ASSESS, text=" "),
        "CP1B layout has an invalid numeric or assessment value",
    ),
    (
        "unsettled-blank-limitation",
        _fact_set(_NOGROW, limitation=" "),
        "CP1B layout has an invalid numeric or assessment value",
    ),
    (
        "no-period",
        _fact_set(_NOGROW, period=None),
        "CP1B numeric coordinates require a period descriptor",
    ),
    (
        "blank-period",
        _fact_set(_NOGROW, period=" "),
        "CP1B numeric coordinates require a period descriptor",
    ),
    (
        "nongrowth",
        _fact_set(_NOGROW, status="known", amount=Decimal("0.1"), limitation=None),
        "CP1B nongrowth rows require reasoned not_applicable",
    ),
    (
        "zero-prior",
        _fact_set(_PRIOR0, amount=Decimal(0)),
        "CP1B zero prior requires missing growth/ZERO_DENOMINATOR",
    ),
    (
        "zero-prior-wrong-limitation",
        lambda d: (
            _fact_set(_PRIOR0, amount=Decimal(0))(d),
            _fact_set(_GROW, status="missing", amount=None, limitation="gap", unit="PERCENT")(d),
        ),
        "CP1B zero prior requires missing growth/ZERO_DENOMINATOR",
    ),
]


def test_cp1b_canonical_layout_passes():
    assert _cp1b(_cp1b_data()) is None


@pytest.mark.parametrize(
    ("mutate", "message"), [c[1:] for c in _CP1B_CASES], ids=[c[0] for c in _CP1B_CASES]
)
def test_cp1b_layout_refusals(mutate, message):
    assert _cp1b(_mutated(mutate)) == message


def test_cp1b_requested_prior_heading_discloses_absence():
    assert _cp1b(_mutated(_set_prior_label("Requested FY24 (not supplied)"))) is None


def test_cp1b_zero_prior_with_disclosed_missing_growth_passes():
    def mutate(data: Data) -> None:
        _fact_set(_PRIOR0, amount=Decimal(0))(data)
        _fact_set(
            _GROW,
            status="missing",
            amount=None,
            limitation="ZERO_DENOMINATOR: prior is zero",
            unit="PERCENT",
        )(data)

    assert _cp1b(_mutated(mutate)) is None


def test_cp1b_unsettled_numeric_with_reason_passes():
    def mutate(data: Data) -> None:
        _fact_set(_MARGIN_C, status="missing", amount=None, limitation="gap")(data)
        _fact_set(_CASH, status="missing", amount=None, limitation="gap")(data)

    assert _cp1b(_mutated(mutate)) is None


# ---------------------------------------------------------------- CP4

_CP4_STATUS = "accepted"


def _cp4_data() -> Data:
    facts, tables = [], []
    for table_id, register in REGISTERS.items():
        keyed = table_id not in UNKEYED
        columns = register.columns[1:] if keyed else register.columns
        row_id = "none" if table_id == "T4F.2" else "r01"
        ids = []
        for field, _ in columns:
            fact: Data = {
                "fact_id": f"{table_id}.{row_id}.{field}",
                "label": field,
                "table_id": table_id,
                "row_id": row_id,
                "field": field,
            }
            if table_id == "T4F.2":
                fact |= {"status": "not_applicable", "limitation": "No figure is referenced"}
            else:
                fact["text"] = "text"
            facts.append(fact)
            ids.append(fact["fact_id"])
        tables.append(
            {
                "table_id": table_id,
                "title": register.title,
                "columns": tuple({"field": f, "label": label} for f, label in columns),
                "rows": ({"row_id": row_id, "label": "Row", "fact_ids": tuple(ids)},),
                "row_header": register.columns[0][1] if keyed else None,
            }
        )
    return {
        "module_id": "CP-4",
        "title": "CP-4",
        "aliases": (),
        "status": _CP4_STATUS,
        "artifact_sha256": HASH,
        "facts": tuple(facts),
        "tables": tuple(tables),
    }


def _cp4(data: Data) -> str | None:
    return _run(rv._validate_cp4_layout, data)


def _apply(data: Data, mutate: Callable[[Data], None]) -> Data:
    data["facts"] = [dict(f) for f in data["facts"]]
    data["tables"] = [copy.deepcopy(t) for t in data["tables"]]
    mutate(data)
    return data


def _populate_copy(data: Data, row_id: str = "ref01", **fact_changes: Any) -> None:
    table = _table(data, "T4F.2")
    data["facts"] = [f for f in data["facts"] if f["table_id"] != "T4F.2"]
    fact = {
        "fact_id": f"T4F.2.{row_id}.value",
        "label": "v",
        "table_id": "T4F.2",
        "row_id": row_id,
        "field": "value",
        "amount": Decimal(1),
        "unit": "x",
        "period": "FY25",
    } | fact_changes
    data["facts"].append(fact)
    table["columns"] = ({"field": "value", "label": "Value"},)
    table["rows"] = ({"row_id": row_id, "label": "Fig", "fact_ids": (fact["fact_id"],)},)
    table["row_header"] = "CP-1 figure"


def _cp4_set(table_id: str, **changes: Any) -> Callable[[Data], None]:
    def mutate(data: Data) -> None:
        _table(data, table_id).update(changes)

    return mutate


def _cp4_label(data: Data) -> None:
    _table(data, "T4.2")["columns"][0]["label"] = "Other"


def _cp4_fact_set(fact_id: str, **changes: Any) -> Callable[[Data], None]:
    def mutate(data: Data) -> None:
        _fact(data, fact_id).update(changes)

    return mutate


def _t49(field: str, **changes: Any) -> Callable[[Data], None]:
    def mutate(data: Data) -> None:
        _fact(data, f"T4.9.r01.{field}").update(
            {"amount": Decimal(1), "text": None, "period": "FY25"} | changes
        )

    return mutate


def _undeclared_fact(data: Data) -> None:
    data["facts"].append({"fact_id": "z", "label": "z", "text": "z", "table_id": "T9"})


def _blank_row_label(data: Data) -> None:
    _table(data, "T4.2")["rows"][0]["label"] = " "


def _no_rows(data: Data) -> None:
    table = _table(data, "T4.3")
    table["rows"] = ()
    data["facts"] = [f for f in data["facts"] if f["table_id"] != "T4.3"]


def _row_kind4(data: Data) -> None:
    _table(data, "T4.2")["rows"][0]["row_kind"] = "total"


def _reorder(data: Data) -> None:
    data["tables"] = data["tables"][1:] + data["tables"][:1]


def _bad_ref_row_id(data: Data) -> None:
    _populate_copy(data, row_id="x01")


def _fact_id_mismatch(data: Data) -> None:
    table = _table(data, "T4.2")
    old = table["rows"][0]["fact_ids"][0]
    new = "other.id"
    table["rows"][0]["fact_ids"] = (new, *table["rows"][0]["fact_ids"][1:])
    _fact(data, old)["fact_id"] = new


def _empty_copy_wrong(data: Data) -> None:
    _fact(data, "T4F.2.none.value").update({"unit": "x"})


def _hdr(data: Data) -> None:
    _table(data, "T4.2")["row_header"] = "Other"


def _unkeyed_hdr(data: Data) -> None:
    _table(data, "T4.13")["row_header"] = "Other"


def _nonshown(data: Data) -> None:
    data["status"] = "blocked"
    data["limitations"] = ("Blocked",)


def _nonshown_empty(data: Data) -> None:
    _nonshown(data)
    data["facts"], data["tables"], data["artifact_sha256"] = (), (), None


_CP4_CASES: list[tuple[str, Callable[[Data], None], str]] = [
    (
        "nonshown-output",
        _nonshown,
        "Nonshown CP4 cannot carry prior output into Full analysis",
    ),
    ("tables", _reorder, "CP4 requires its exact ordered 31 declared tables"),
    ("undeclared-fact", _undeclared_fact, "CP4 facts cannot belong to undeclared tables"),
    (
        "title",
        _cp4_set("T4.2", title="Other"),
        "CP4 table title, columns or interface differs from canonical layout",
    ),
    (
        "columns",
        _cp4_label,
        "CP4 table title, columns or interface differs from canonical layout",
    ),
    ("rows-empty", _no_rows, "CP4 requires nonempty labelled ordinary rows"),
    ("row-label", _blank_row_label, "CP4 requires nonempty labelled ordinary rows"),
    ("row-kind", _row_kind4, "CP4 requires nonempty labelled ordinary rows"),
    ("row-header", _hdr, "CP4 table has an invalid row header"),
    ("unkeyed-row-header", _unkeyed_hdr, "CP4 table has an invalid row header"),
    (
        "populated-header",
        lambda d: (_populate_copy(d), _table(d, "T4F.2").update(row_header=None)),
        "CP4 table has an invalid row header",
    ),
    (
        "copy-row-id",
        _bad_ref_row_id,
        "CP4 referenced copies require ordered numeric source rows",
    ),
    (
        "copy-not-known",
        lambda d: _populate_copy(
            d, status="missing", amount=None, unit=None, period=None, limitation="gap"
        ),
        "CP4 referenced copies require ordered numeric source rows",
    ),
    (
        "copy-text",
        lambda d: _populate_copy(d, amount=None, text="t", unit=None, period=None),
        "CP4 referenced copies require ordered numeric source rows",
    ),
    (
        "fact-identity",
        _fact_id_mismatch,
        "CP4 fact identity differs from its canonical coordinate",
    ),
    (
        "empty-copy",
        _empty_copy_wrong,
        "CP4 empty reference row must remain a reasoned absence",
    ),
    (
        "empty-copy-status",
        _cp4_fact_set("T4F.2.none.value", status="missing", limitation="gap"),
        "CP4 empty reference row must remain a reasoned absence",
    ),
    (
        "dimensionless-scale",
        _t49("headroom_share", unit="PERCENT", scale=Decimal(2)),
        "CP4 dimensionless figures require scale one and no currency",
    ),
    (
        "dimensionless-currency",
        _t49("headroom", unit="MULTIPLE", currency="USD"),
        "CP4 dimensionless figures require scale one and no currency",
    ),
    (
        "unsettled-with-reason-blank",
        _cp4_fact_set("T4.2.r01.document_family", text=None, status="missing", limitation=" "),
        "CP4 fact has an invalid known or nonknown value shape",
    ),
    (
        "known-blank-text",
        _cp4_fact_set("T4.2.r01.document_family", text=" "),
        "CP4 fact has an invalid known or nonknown value shape",
    ),
    (
        "known-amount-blank-unit",
        _t49("current", unit=" "),
        "CP4 fact has an invalid known or nonknown value shape",
    ),
    (
        "known-amount-blank-period",
        _t49("current", unit="x", period=" "),
        "CP4 fact has an invalid known or nonknown value shape",
    ),
    (
        "headroom-unit",
        _t49("headroom", unit="x"),
        "CP4 headroom has an incompatible native unit",
    ),
    (
        "headroom-share-unit",
        _t49("headroom_share", unit="x"),
        "CP4 headroom share requires a percentage fraction",
    ),
]


def test_cp4_canonical_layout_passes():
    assert _cp4(_cp4_data()) is None


@pytest.mark.parametrize(
    ("mutate", "message"), [c[1:] for c in _CP4_CASES], ids=[c[0] for c in _CP4_CASES]
)
def test_cp4_layout_refusals(mutate, message):
    assert _cp4(_apply(_cp4_data(), mutate)) == message


def test_cp4_nonshown_without_output_returns_quietly():
    assert _cp4(_apply(_cp4_data(), _nonshown_empty)) is None


def test_cp4_populated_reference_copy_passes():
    assert _cp4(_apply(_cp4_data(), _populate_copy)) is None


def test_cp4_valid_headroom_units_pass():
    def mutate(data: Data) -> None:
        _t49("headroom", unit="pp")(data)
        _t49("headroom_share", unit="PERCENT")(data)
        _t49("current", unit="x")(data)

    assert _cp4(_apply(_cp4_data(), mutate)) is None
