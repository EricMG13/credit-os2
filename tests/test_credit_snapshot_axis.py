"""AK-1: the pure Model axis and projection adapter (`credit_snapshot_axis`, slice P1a-2).

SYNTHETIC: the invented "Northbridge" cases (`tests/credit_snapshot_case.py` `MODEL_CASES` and
`CASES["full"]`) and the retained TransDigm CP-1 (`CASES["tdg_cp1"]`). Model cells are checked
against the hand-worked `expected_model_*.json`. Forecast figures are read by hand from
`cs.model_file_bytes` (the hand-written `forecast_exact.json`), anchors from the CP-1 handoffs.
"""

from __future__ import annotations

import ast
import hashlib
import json
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from typing import NamedTuple

import credit_snapshot_case as cs
import pytest

from deploy_workflow import credit_snapshot as snap
from deploy_workflow import credit_snapshot_axis as axis_mod

SOURCE = Path(axis_mod.__file__)
QUARTERS = [f"Q{n} {year}" for year in (2024, 2025) for n in range(1, 5)]
BASIS = {
    "interim": "adj_ebitda",  # CS-R8 case 1: no `EBITDA (Adjusted)` row
    "interim_adjusted": "structuring_ebitda",
    "interim_unclassified": "structuring_ebitda",
}


def gathered(tmp_path, case):
    built = cs.build_case(tmp_path, case)
    return snap.gather(snap.load_run(built.folder, built.stores.both()))


def cells_of(projected):
    return {(b.name, c.row, c.column): c for b in projected.blocks for c in b.cells}


@pytest.fixture(scope="module")
def snapshots(tmp_path_factory):
    cases = {**cs.MODEL_CASES, "full": cs.CASES["full"], "tdg_cp1": cs.CASES["tdg_cp1"]}
    return {name: gathered(tmp_path_factory.mktemp(name), case) for name, case in cases.items()}


@pytest.fixture(scope="module")
def projections(snapshots):
    return {name: axis_mod.project_snapshot_model(s) for name, s in snapshots.items()}


def anchor_sheet(snapshot):
    """The projected sheet, its latest LTM column and the `Total debt` row."""
    found = axis_mod._blocks(snapshot)
    model = {key: block for key, block in found.items() if key[0] == axis_mod.MODEL}
    sheet = axis_mod._model_sheet(snapshot, model, axis_mod._model_periods(found))
    return sheet, "LTM FY2025", ("Balance sheet", "Total debt")


def with_forecast(snapshot, edit):
    """The snapshot with its `forecast_exact.json` edited and re-pinned, as the producer pins it."""
    forecast = json.loads(snapshot.model_files["forecast_exact.json"])
    edit(forecast)
    raw = json.dumps(forecast).encode()
    digest = hashlib.sha256(raw).hexdigest()
    calculation = json.loads(snapshot.model_files["calculation.json"])
    calculation["forecast_exact_sha256"] = digest
    return replace(
        snapshot,
        model_files={
            **snapshot.model_files,
            "forecast_exact.json": raw,
            "calculation.json": json.dumps(calculation).encode(),
        },
        source_sha256={**snapshot.source_sha256, "model:forecast_exact.json": digest},
    )


# --- AK-1: every projected cell against the hand-worked key ---------------------------------------


@pytest.mark.parametrize("name", sorted(cs.MODEL_CASES))
def test_every_model_cell_equals_the_hand_worked_key(projections, name):
    cells = cells_of(projections[name])
    checked = set()
    for row in cs.expected_cells(cs.MODEL_CASES[name])["rows"]:
        if "line" in row:
            want = {row["line"]["column"]: row["line"]}
        else:
            want = row["cells"]
        for column, expected in want.items():
            where = (row["block"], row["row"], column)
            got = cells[where]
            assert got.kind == expected["kind"], where
            if expected["kind"] == snap.GAP:
                assert got.text == expected.get("text", "–"), where
                assert got.written == expected["reason"], where
            elif expected["kind"] == snap.COPIED:
                assert got.text == expected["text"], where
            else:
                assert Decimal(got.text) == Decimal(expected["value"]), where
            checked.add(row["block"])
    assert {"Income statement", "Credit metrics"} <= checked


@pytest.mark.parametrize("name", sorted(cs.MODEL_CASES))
def test_the_ebitda_basis_follows_cs_r8(projections, name):
    assert projections[name].forecast_engine.ebitda_basis == BASIS[name]


def test_adjusted_and_structuring_stay_on_their_own_rows(projections):
    cells = cells_of(projections["interim_adjusted"])
    assert cells["Income statement", "Adj. EBITDA", "Q4 2025"].text == "–"
    assert cells["Credit metrics", "LTM Structuring EBITDA", "LTM FY2025"].text == "340.0"
    cover = cells["Credit metrics", "Interest cover on Structuring EBITDA", "LTM FY2025"]
    assert cover.text == "5.151515"


def test_an_unclassified_add_back_is_tagged(projections):
    rows = {row for _, row, _ in cells_of(projections["interim_unclassified"])}
    assert "Pro forma acquisition EBITDA (unclassified)" in rows


# --- the period axis ------------------------------------------------------------------------------


def test_each_interim_period_has_its_group_label_end_and_year(projections):
    got = [
        (p.id, p.group, p.compact_label, p.end_date, p.year_index)
        for p in projections["interim"].periods
        if p.id not in QUARTERS
    ]
    assert got == [
        ("9M 2024", "ytd", "9M-24", "2024-09-30", None),
        ("9M 2025", "ytd", "9M-25", "2025-09-30", None),
        ("FY2023", "historic", "FY23", "2023-12-31", None),
        ("FY2024", "historic", "FY24", "2024-12-31", None),
        ("FY2025", "historic", "FY25", "2025-12-31", None),
        ("LTM FY2025", "ltm", "LTM", "2025-12-31", None),
        ("PF LTM", "pf", "PF", None, None),
        ("Base FY2026", "base", "FY26E", "2026-12-31", 1),
        ("Downside FY2026", "downside", "FY26D", "2026-12-31", 1),
    ]
    quarters = projections["interim"].periods[:8]
    assert [p.id for p in quarters] == QUARTERS
    assert {p.group for p in quarters} == {"quarterly"}
    assert quarters[2].compact_label == "Q3-24"


def test_only_stated_dates_are_in_period_dates(projections):
    dates = projections["interim"].period_dates
    assert dates["Q1 2024"] == "2024-01-01 to 2024-03-31"
    assert "PF LTM" not in dates


@pytest.mark.parametrize(
    ("name", "unit", "labels"),
    [
        ("full", "GBP millions", [("FY24", "2024-12-31"), ("FY25", "2025-12-31")]),
        ("tdg_cp1", "USD millions", [("FY23", "2023-09-30"), ("FY24", "2024-09-30")]),
    ],
)
def test_annual_cases_project_without_a_forecast(projections, name, unit, labels):
    projected = projections[name]
    assert projected.unit == unit
    assert [(p.compact_label, p.end_date) for p in projected.periods] == labels
    assert {p.group for p in projected.periods} == {"historic"}
    engine = projected.forecast_engine
    assert (engine.base_years, engine.downside_years, engine.downside_mode) == ((), (), "none")
    assert engine.ebitda_basis == "structuring_ebitda"
    assert engine.anchor_period_id == projected.periods[-1].id
    assert engine.anchor_undrawn is None


def test_annual_anchors_are_the_handoffs_figures_and_signs(projections):
    full = projections["full"].forecast_engine
    assert (full.anchor_revenue, full.anchor_closing_debt, full.anchor_closing_cash) == (
        "1234.5",
        "1450.0",
        "174.3",
    )
    tdg = projections["tdg_cp1"].forecast_engine
    assert (tdg.anchor_revenue, tdg.anchor_closing_debt, tdg.anchor_closing_cash) == (
        "7940",
        "24880",
        "6261",
    )
    assert tdg.outflow_signs == {
        "interest": 1,
        "capex": -1,
        "tax_wc": 1,
        "dividends": 1,
        "acquisitions": 1,
    }


def test_row_units_and_written_columns_are_carried(projections):
    full = projections["full"]
    assert full.row_units["Income statement", "Revenue"] == "GBP millions"
    key = ("Income statement", "Revenue", "FY2025 / 2025-12-31")
    assert full.cell_written_columns[key].startswith("FY2025")
    assert all(full.row_suffixes.values())


# --- the forecast engine --------------------------------------------------------------------------


def test_the_forecast_years_hold_the_written_decimals_and_no_zero_for_absent(projections):
    engine = projections["interim"].forecast_engine
    (base,) = engine.base_years
    (downside,) = engine.downside_years
    assert base == axis_mod.ForecastYearBaseline(
        period_id="Base FY2026",
        revenue="1320.0",
        ebitda=None,
        interest=None,
        tax_wc="132.0",
        cfo=None,
        capex=None,
        fcf=None,
        closing_debt="1450.0",
        closing_cash="190.0",
        undrawn="150.0",
        liquidity="340.0",
        net_debt=None,
        drivers={"revenue_growth": "0.05"},
    )
    assert (downside.period_id, downside.revenue, downside.closing_cash, downside.tax_wc) == (
        "Downside FY2026",
        "1240.0",
        "160.0",
        "124.0",
    )
    assert downside.drivers == {}  # the file states no shock and no downside driver
    assert engine.downside_mode == "shock"  # the `DOWNSIDE` case is the producer's shock case
    assert (
        engine.anchor_period_id,
        engine.anchor_revenue,
        engine.anchor_closing_debt,
        engine.anchor_closing_cash,
        engine.anchor_undrawn,
    ) == ("LTM FY2025", "1260.0", "1450.0", "174.3", "150.0")
    assert engine.outflow_signs["capex"] == -1
    assert engine.outflow_signs["interest"] == 1


def test_a_shock_case_carries_the_shock_and_the_drivers_it_was_applied_over(snapshots):
    def edit(forecast):
        forecast["downside_shock"] = {"ebitda_decline": "0.10", "rate_increase": "0.20"}
        forecast["downside_drivers"] = {"revenue_growth": {"values": ["-0.02"]}}
        forecast["downside_basis"] = "downside_drivers"

    engine = axis_mod.project_snapshot_model(
        with_forecast(snapshots["interim"], edit)
    ).forecast_engine
    assert engine.downside_mode == "shock"
    assert engine.downside_years[0].drivers == {
        "revenue_growth": "-0.02",
        "ebitda_decline": "0.10",
        "rate_increase": "0.20",
    }
    assert engine.base_years[0].drivers == {"revenue_growth": "0.05"}


def test_a_downside_driver_case_is_read_with_the_base_drivers_it_inherits(snapshots):
    def edit(forecast):
        forecast["outputs"]["DOWNSIDE_DRIVERS"] = forecast["outputs"].pop("DOWNSIDE")
        forecast["reference_drivers"]["ebitda_margin"] = {"values": ["0.25"]}
        forecast["downside_drivers"] = {"revenue_growth": {"values": ["-0.02"]}}

    engine = axis_mod.project_snapshot_model(
        with_forecast(snapshots["interim"], edit)
    ).forecast_engine
    assert engine.downside_mode == "drivers"
    assert engine.downside_years[0].drivers == {
        "revenue_growth": "-0.02",
        "ebitda_margin": "0.25",
    }


def test_a_shock_case_without_the_downside_basis_keeps_the_base_drivers(snapshots):
    def edit(forecast):
        forecast["downside_shock"] = {"ebitda_decline": "0.10", "rate_increase": "0.20"}
        forecast["downside_drivers"] = {"revenue_growth": {"values": ["-0.02"]}}

    engine = axis_mod.project_snapshot_model(
        with_forecast(snapshots["interim"], edit)
    ).forecast_engine
    assert engine.downside_years[0].drivers == {
        "revenue_growth": "0.05",
        "ebitda_decline": "0.10",
        "rate_increase": "0.20",
    }


@pytest.mark.parametrize("case", ["DOWNSIDE", "DOWNSIDE_DRIVERS"])
def test_a_null_downside_driver_inherits_the_base_driver(snapshots, case):
    def edit(forecast):
        forecast["outputs"][case] = forecast["outputs"].pop("DOWNSIDE")
        forecast["reference_drivers"]["ebitda_margin"] = {"values": ["0.25"]}
        forecast["downside_drivers"] = {"ebitda_margin": None}
        forecast["downside_basis"] = "downside_drivers"

    engine = axis_mod.project_snapshot_model(
        with_forecast(snapshots["interim"], edit)
    ).forecast_engine
    assert engine.downside_years[0].drivers == {
        "revenue_growth": "0.05",
        "ebitda_margin": "0.25",
    }


@pytest.mark.parametrize(
    ("written", "given"),
    [
        ("1E-7", "0.0000001"),
        ("-2.5e+3", "-2500"),
        ("not-a-num", None),
        ("NaN", None),
        ("1E+999999999", None),
    ],
)
def test_driver_and_shock_values_are_fixed_point_numbers_or_none(snapshots, written, given):
    def edit(forecast):
        forecast["reference_drivers"]["revenue_growth"] = {"values": [written]}
        forecast["downside_shock"] = {"ebitda_decline": written}

    engine = axis_mod.project_snapshot_model(
        with_forecast(snapshots["interim"], edit)
    ).forecast_engine
    assert engine.base_years[0].drivers == {"revenue_growth": given}
    assert engine.downside_years[0].drivers == {
        "revenue_growth": given,
        "ebitda_decline": given,
    }


@pytest.mark.parametrize(
    ("name", "basis"),
    [("interim", "adj_ebitda"), ("interim_adjusted", "structuring_ebitda")],
)
def test_a_forecast_ebitda_is_on_the_basis_the_model_places_it(snapshots, name, basis):
    def edit(forecast):
        for case in ("REFERENCE", "DOWNSIDE"):
            forecast["outputs"][case]["years"][0]["ebitda"] = {"amount": "355.5", "reason": None}

    engine = axis_mod.project_snapshot_model(with_forecast(snapshots[name], edit)).forecast_engine
    assert engine.ebitda_basis == basis
    assert engine.base_years[0].ebitda == "355.5"


def test_a_forecast_ebitda_on_another_measure_than_the_basis_is_not_given(snapshots):
    def edit(forecast):
        forecast["outputs"]["REFERENCE"]["years"][0]["ebitda"] = {"amount": "355.5"}

    snapshot = with_forecast(snapshots["interim_adjusted"], edit)
    cp1 = snapshot.model_handoffs["CP-1"].replace(
        b'"row": "EBITDA (Adjusted)"', b'"row": "EBITDA (Reported)"'
    )
    snapshot = replace(snapshot, model_handoffs={"CP-1": cp1})
    engine = axis_mod.project_snapshot_model(snapshot).forecast_engine
    assert engine.ebitda_basis == "structuring_ebitda"
    assert engine.base_years[0].revenue == "1320.0"
    assert engine.base_years[0].ebitda is None


@pytest.mark.parametrize(("opening", "expected"), [("340.0", "355.5"), ("308.0", None)])
def test_a_cp2g_forecast_ebitda_needs_its_opening_figure_to_match_the_row(
    snapshots, opening, expected
):
    def edit(forecast):
        forecast["consumed"]["CP-2G.md"] = "cp2g-digest"
        forecast["base"] = {"ebitda": {"amount": opening, "reason": None}}
        forecast["outputs"]["REFERENCE"]["years"][0]["ebitda"] = {"amount": "355.5"}

    snapshot = with_forecast(snapshots["interim_adjusted"], edit)
    snapshot = replace(snapshot, handoff_sha256={**snapshot.handoff_sha256, "CP-2G": "cp2g-digest"})
    engine = axis_mod.project_snapshot_model(snapshot).forecast_engine
    assert engine.base_years[0].revenue == "1320.0"
    assert engine.base_years[0].ebitda == expected


def test_an_anchor_in_another_unit_than_the_forecast_is_not_given(snapshots):
    def edit(forecast):
        forecast["units"] = "USD millions"

    engine = axis_mod.project_snapshot_model(
        with_forecast(snapshots["interim"], edit)
    ).forecast_engine
    assert engine.base_years
    assert (
        engine.anchor_revenue,
        engine.anchor_closing_debt,
        engine.anchor_closing_cash,
        engine.anchor_undrawn,
    ) == (None, None, None, None)


class CaseEdit(NamedTuple):
    """What `gathered_with_row_unit` changes besides the row's Unit cell."""

    renamed: bytes | None = None
    drop_forecast_keys: tuple[str, ...] = ()
    drop_ltm: bool = True
    clear_forecast_unit: bool = False


class AnchorRow(NamedTuple):
    row_prefix: bytes
    where: tuple[str, str]
    anchor_attr: str
    forecast_attr: str
    expected_forecast: str


def gathered_with_row_unit(tmp_path, monkeypatch, row_prefix, unit_cell, edit=None):
    """The `interim` case built from a CP-1 whose statement row starting `row_prefix` has its Unit
    cell replaced (and, with `edit.renamed`, its name changed there and in the forecast inputs), and
    model files without `edit.drop_forecast_keys`, without the forecast's own unit when
    `edit.clear_forecast_unit`, and, with `edit.drop_ltm`, without the LTM history column (so the
    anchor is CP-1's FY2025 figure), all before gathering: the readers parse them there."""
    edit = edit or CaseEdit()
    case = cs.MODEL_CASES["interim"]
    lines = case.handoffs["CP-1"].read_bytes().split(b"\n")
    (index,) = [i for i, line in enumerate(lines) if line.startswith(row_prefix)]
    assert lines[index].count(b"| GBP millions |") == 1
    lines[index] = lines[index].replace(b"| GBP millions |", unit_cell)
    content = b"\n".join(lines)
    if edit.renamed is not None:
        old = row_prefix.split(b"|")[1].strip()
        operand = b'"row": "' + old + b'"'
        assert content.count(operand) == 1
        content = content.replace(operand, b'"row": "' + edit.renamed + b'"')
        content = content.replace(row_prefix, row_prefix.replace(old, edit.renamed))
    edited = tmp_path / "CP-1-edited.md"
    edited.write_bytes(content)
    written = cs.model_file_bytes

    def edited_model_files(*args):
        files = written(*args)
        forecast = json.loads(files["forecast_exact.json"])
        for outputs in forecast["outputs"].values():
            for year in outputs["years"]:
                for key in edit.drop_forecast_keys:
                    year.pop(key, None)
        if edit.clear_forecast_unit:
            forecast.pop("units", None)
            forecast.pop("scale", None)
        raw = json.dumps(forecast).encode()
        calculation = json.loads(files["calculation.json"])
        calculation["forecast_exact_sha256"] = hashlib.sha256(raw).hexdigest()
        if edit.drop_ltm:
            history = calculation["history"]
            history["columns"] = [c for c in history["columns"] if c["label"] != "LTM FY2025"]
        return {
            **files,
            "forecast_exact.json": raw,
            "calculation.json": json.dumps(calculation).encode(),
        }

    monkeypatch.setattr(cs, "model_file_bytes", edited_model_files)
    return gathered(tmp_path, replace(case, handoffs={"CP-1": edited}))


@pytest.mark.parametrize("unit_cell", [b"| Unit not stated |", b"| |"])
@pytest.mark.parametrize(
    "row",
    [
        AnchorRow(
            b"| Total Debt | 1,400.0 |",
            ("Balance sheet", "Total debt"),
            "anchor_closing_debt",
            "closing_debt",
            "1450.0",
        ),
        AnchorRow(
            b"| Cash & Equivalents | 120.0 |",
            ("Balance sheet", "Cash"),
            "anchor_closing_cash",
            "closing_cash",
            "190.0",
        ),
    ],
    ids=["total_debt", "cash"],
)
def test_an_anchor_row_with_no_stated_unit_is_not_given_even_when_forecast_states_unit(
    tmp_path, monkeypatch, row, unit_cell
):
    snapshot = gathered_with_row_unit(tmp_path, monkeypatch, row.row_prefix, unit_cell)
    projected = axis_mod.project_snapshot_model(snapshot)
    engine = projected.forecast_engine
    assert getattr(engine.base_years[0], row.forecast_attr) == row.expected_forecast
    assert engine.anchor_period_id == "FY2025"
    assert getattr(engine, row.anchor_attr) is None
    assert row.where not in projected.row_units
    assert engine.anchor_revenue == "1260.0"  # the other rows state their unit


@pytest.mark.parametrize("clear_forecast_unit", [False, True])
def test_an_anchor_row_with_no_stated_unit_and_no_forecast_figure_is_not_given(
    tmp_path, monkeypatch, clear_forecast_unit
):
    snapshot = gathered_with_row_unit(
        tmp_path,
        monkeypatch,
        b"| Total Debt | 1,400.0 |",
        b"| Unit not stated |",
        CaseEdit(drop_forecast_keys=("closing_debt",), clear_forecast_unit=clear_forecast_unit),
    )
    projected = axis_mod.project_snapshot_model(snapshot)
    engine = projected.forecast_engine
    assert engine.base_years[0].closing_debt is None
    assert engine.anchor_period_id == "FY2025"
    assert engine.anchor_closing_debt is None
    assert ("Balance sheet", "Total debt") not in projected.row_units


def test_a_named_revenue_row_with_no_stated_unit_is_not_given(tmp_path, monkeypatch):
    snapshot = gathered_with_row_unit(
        tmp_path,
        monkeypatch,
        b"| Revenue | 280.0 |",
        b"| Unit not stated |",
        CaseEdit(renamed=b"Net sales"),
    )
    projected = axis_mod.project_snapshot_model(snapshot)
    engine = projected.forecast_engine
    assert engine.base_years[0].revenue == "1320.0"
    assert engine.anchor_period_id == "FY2025"
    assert engine.anchor_revenue is None
    assert ("Income statement", "Revenue") not in projected.row_units
    assert engine.anchor_closing_debt == "1450.0"


def test_an_anchor_row_in_another_unit_than_the_forecast_keeps_its_own_unit(tmp_path, monkeypatch):
    snapshot = gathered_with_row_unit(
        tmp_path, monkeypatch, b"| Total Debt | 1,400.0 |", b"| EUR millions |"
    )
    projected = axis_mod.project_snapshot_model(snapshot)
    engine = projected.forecast_engine
    assert engine.base_years[0].closing_debt == "1450.0"
    assert engine.anchor_period_id == "FY2025"
    assert engine.anchor_closing_debt is None
    assert projected.row_units["Balance sheet", "Total debt"] == "EUR millions"
    assert engine.anchor_revenue == "1260.0"


@pytest.mark.parametrize("stated", ["EUR millions", "Unit not stated"])
def test_an_anchor_cell_is_checked_against_its_own_unit(snapshots, stated):
    sheet, period, where = anchor_sheet(snapshots["interim"])
    origin = (axis_mod.FINANCIALS, "Closing debt (carrying value)")
    cells = sheet.legacy.cells[origin]
    assert [c.column for c in cells].count("Unit") == 1
    edited = [replace(c, text=stated) if c.column == "Unit" else c for c in cells]
    legacy = replace(sheet.legacy, cells={**sheet.legacy.cells, origin: edited})
    sheet = replace(sheet, legacy=legacy)
    assert sheet.units[where].text == "GBP millions"
    assert axis_mod._anchor_value(sheet, where, period, "GBP millions") is None


@pytest.mark.parametrize(("has_unit", "given"), [(True, "1450.0"), (False, None)])
def test_a_computed_anchor_cell_takes_its_rows_unit(snapshots, has_unit, given):
    sheet, period, where = anchor_sheet(snapshots["interim"])
    cell = sheet.grid[(*where, period)]
    computed = replace(cell, kind=snap.COMPUTED, module=None, section=None, line=None)
    units = {k: v for k, v in sheet.units.items() if has_unit or k != where}
    sheet = replace(sheet, grid={**sheet.grid, (*where, period): computed}, units=units)
    assert axis_mod._anchor_value(sheet, where, period, "GBP millions") == given


@pytest.mark.parametrize(
    ("suffix", "unit", "given"),
    [
        (axis_mod.MIXED_CURRENCY, "GBP millions", None),
        ("EUR millions", "GBP millions", None),
        ("EUR millions", None, None),
        ("GBP millions", "GBP millions", "1450.0"),
    ],
)
def test_an_anchor_suffix_must_agree_with_the_forecast_unit(snapshots, suffix, unit, given):
    sheet, period, where = anchor_sheet(snapshots["interim"])
    units = {k: v for k, v in sheet.units.items() if k != where}
    if unit is not None:
        units[where] = replace(sheet.units[where], text=unit)
    sheet = replace(sheet, units=units, suffixes={**sheet.suffixes, where: suffix})
    assert axis_mod._anchor_value(sheet, where, period, "GBP millions") == given


# --- purity ---------------------------------------------------------------------------------------


def test_the_axis_module_imports_no_workbook_library():
    text = SOURCE.read_text(encoding="utf-8")
    assert "openpyxl" not in text
    imported = {
        name
        for node in ast.walk(ast.parse(text))
        if isinstance(node, ast.Import | ast.ImportFrom)
        for name in [getattr(node, "module", None), *(a.name for a in node.names)]
        if name
    }
    assert "credit_snapshot_workbook" not in " ".join(imported)
    assert "credit_snapshot_formulas" not in " ".join(imported)
