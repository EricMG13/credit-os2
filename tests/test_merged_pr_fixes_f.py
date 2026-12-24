"""Regression tests for Split PR-G (review findings 24-26, group F)."""

from __future__ import annotations

import dataclasses

import pytest
from test_credit_snapshot_model_review import Built, computed
from test_sweep_backend_addback_units import _bridge_in

from deploy_vii import report_view as rv
from deploy_workflow import credit_snapshot as snap
from deploy_workflow import credit_snapshot_model as model
from deploy_workflow import credit_snapshot_model_blocks as model_blocks
from deploy_workflow import credit_snapshot_trailing as tr
from react_frontend import preview

_UNKNOWN_UNIT_INPUTS = [
    None,
    (snap.GAP, "not in handoff"),
    (snap.GAP, "GBP millions"),
    (snap.COPIED, "-"),
    (snap.COPIED, "–"),
    (snap.COPIED, "—"),
    (snap.COPIED, "   "),
]


def _cell(block, row, column, kind, text):
    return snap.SnapshotCell("Model", block, row, column, kind, text)


def _cell_map(blocks):
    return {(block.name, cell.row, cell.column): cell for block in blocks for cell in block.cells}


@pytest.mark.parametrize(
    "name",
    [
        "CP-1_attempt-2.md",
        "CP-1-retry-attempt-2.md",
        "CP-1-attempt-3.md",
        "CP-1 attempt-4.md",
        "CP-1-a..b-attempt-2.md",
    ],
)
def test_a_root_attempt_named_by_output_label_is_accepted(name):
    assert preview._is_root_attempt(name, "CP-1")
    assert preview._safe_source(name, "CP-1") == name


@pytest.mark.parametrize("name", ["CP-10-attempt-2.md", "CP-1-notes.md", "CP-2-attempt-2.md"])
def test_other_names_are_still_refused(name):
    assert not preview._is_root_attempt(name, "CP-1")
    with pytest.raises(ValueError):
        preview._safe_source(name, "CP-1")


@pytest.mark.parametrize(
    "name",
    [
        "CP-1-x/../../../secret-attempt-2.md",
        "CP-1-../../other-run/CP-1-attempt-1.md",
        "CP-1-x\\..\\secret-attempt-2.md",
        "CP-1-a\x00-attempt-2.md",
        "CP-1-.-attempt-2.md",
        "CP-1-..-attempt-2.md",
        "sub/CP-1-attempt-2.md",
        "CP-1-sub/x-attempt-2.md",
    ],
)
def test_a_label_holding_a_path_or_control_char_is_refused(name):
    assert not preview._is_root_attempt(name, "CP-1")
    with pytest.raises(ValueError):
        preview._safe_source(name, "CP-1")


def test_a_dash_unit_cell_is_unknown_not_a_unit_clash(tmp_path):
    run = Built("interim_adjusted", tmp_path, _bridge_in("–"))
    cell = run.cell("Income statement", "Adj. EBITDA", "FY2025")
    assert cell.kind == snap.GAP
    assert cell.written == snap.BRIDGE_RECONCILIATION_GAP
    assert cell.written != tr.UNITS


@pytest.mark.parametrize("unit_spec", _UNKNOWN_UNIT_INPUTS)
def test_unit_text_returns_empty_for_none_gap_dashes_and_blank(unit_spec):
    cell = None if unit_spec is None else _cell("Financials", "EBITDA", "Unit", *unit_spec)
    assert model._unit_text(cell) == ""
    real = _cell("Financials", "EBITDA", "Unit", snap.COPIED, "GBP millions")
    assert model._unit_text(real) == "GBP millions"


@pytest.mark.parametrize("unit_spec", [s for s in _UNKNOWN_UNIT_INPUTS if s is not None])
def test_source_add_clears_dash_blank_and_gap_units(unit_spec):
    axis = model_blocks._ModelAxis(("FY2025",), {})
    t44 = "T4.4 Income Statement"
    found = {
        ("Model", "Financials"): snap.Block(
            "Model",
            "Financials",
            (
                dataclasses.replace(
                    _cell("Financials", "Revenue", "FY2025", snap.COPIED, "1000.0"),
                    section=t44,
                ),
                dataclasses.replace(
                    _cell("Financials", "Revenue", "Unit", *unit_spec),
                    section=t44,
                ),
                dataclasses.replace(
                    _cell("Financials", "EBITDA (Reported)", "FY2025", snap.COPIED, "308.0"),
                    section=t44,
                ),
                dataclasses.replace(
                    _cell("Financials", "EBITDA (Reported)", "Unit", *unit_spec),
                    section=t44,
                ),
                dataclasses.replace(
                    _cell("Financials", "EBITDA (Reported)", "Unit", snap.COPIED, "GBP millions"),
                    section=t44,
                ),
            ),
        )
    }
    source = model._Source(found, axis)
    groups = {group.label: group for group in source.statement("T4.4")}
    assert groups["Revenue"].unit == ""
    assert groups["EBITDA (Reported)"].unit == "GBP millions"

    cells = _cell_map(model.project(found, axis, {}, {}))
    computed(cells["Income statement", "Adj. EBITDA margin", "FY2025"], "0.308000")


@pytest.mark.parametrize("unit_spec", _UNKNOWN_UNIT_INPUTS)
def test_source_read_pro_forma_clears_dash_unit_and_avoids_cover_clash(unit_spec):
    axis = model_blocks._ModelAxis(("PF LTM",), {})
    t44 = "T4.4 Income Statement"
    pf = "Pro forma interest and cover"
    pf_cells = [
        dataclasses.replace(
            _cell(pf, "Pro forma interest", "PF LTM", snap.COPIED, "50.0"),
            section=pf,
        ),
    ]
    if unit_spec is not None:
        pf_cells.append(
            dataclasses.replace(
                _cell(pf, "Pro forma interest", "Reporting unit", *unit_spec),
                section=pf,
            )
        )
    found = {
        ("Model", "Financials"): snap.Block(
            "Model",
            "Financials",
            (
                dataclasses.replace(
                    _cell("Financials", "EBITDA (Reported)", "PF LTM", snap.COPIED, "200.0"),
                    section=t44,
                ),
                dataclasses.replace(
                    _cell("Financials", "EBITDA (Reported)", "Unit", snap.COPIED, "GBP millions"),
                    section=t44,
                ),
            ),
        ),
        ("Model", pf): snap.Block("Model", pf, tuple(pf_cells)),
    }
    source = model._Source(found, axis)
    assert source.pro_forma_units.get("Pro forma interest", "") == ""

    cells = _cell_map(model.project(found, axis, {}, {}))
    computed(cells["Credit metrics", "Interest cover", "PF LTM"], "4.000000")

    with_unit = {
        ("Model", pf): snap.Block(
            "Model",
            pf,
            (
                pf_cells[0],
                _cell(pf, "Pro forma interest", "Reporting unit", snap.COPIED, "GBP millions"),
            ),
        )
    }
    assert model._Source(with_unit, axis).pro_forma_units["Pro forma interest"] == "GBP millions"


@pytest.mark.parametrize("unit_spec", _UNKNOWN_UNIT_INPUTS)
def test_source_register_rows_clears_dash_blank_and_gap_units(unit_spec):
    axis = model_blocks._ModelAxis(("FY2025",), {})
    t44 = "T4.4 Income Statement"
    row_key = ("AB-1", "", 1)
    reg_cells = [
        dataclasses.replace(
            _cell("EBITDA adjustments", "Restructuring costs", "FY2025", snap.COPIED, "20.0"),
            row_key=row_key,
        ),
        dataclasses.replace(
            _cell(
                "EBITDA adjustments",
                "Restructuring costs",
                "FY2025 linked realization",
                snap.COPIED,
                "realised",
            ),
            row_key=row_key,
        ),
    ]
    if unit_spec is not None:
        reg_cells.append(
            dataclasses.replace(
                _cell("EBITDA adjustments", "Restructuring costs", "Unit", *unit_spec),
                row_key=row_key,
            )
        )
    found = {
        ("Model", "Financials"): snap.Block(
            "Model",
            "Financials",
            (
                dataclasses.replace(
                    _cell("Financials", "EBITDA (Reported)", "FY2025", snap.COPIED, "308.0"),
                    section=t44,
                ),
                dataclasses.replace(
                    _cell("Financials", "EBITDA (Reported)", "Unit", snap.COPIED, "GBP millions"),
                    section=t44,
                ),
                dataclasses.replace(
                    _cell("Financials", "EBITDA (Adjusted)", "FY2025", snap.COPIED, "328.0"),
                    section=t44,
                ),
                dataclasses.replace(
                    _cell("Financials", "EBITDA (Adjusted)", "Unit", snap.COPIED, "GBP millions"),
                    section=t44,
                ),
            ),
        ),
        ("Model", "EBITDA adjustments"): snap.Block(
            "Model", "EBITDA adjustments", tuple(reg_cells)
        ),
    }
    source = model._Source(found, axis)
    assert [row.unit for row in source._register_rows()] == [""]

    cells = _cell_map(model.project(found, axis, {}, {}))
    computed(cells["Income statement", "Adj. EBITDA", "FY2025"], "328.0")

    with_unit = {
        ("Model", "EBITDA adjustments"): snap.Block(
            "Model",
            "EBITDA adjustments",
            tuple(reg_cells[:2])
            + (
                dataclasses.replace(
                    _cell(
                        "EBITDA adjustments",
                        "Restructuring costs",
                        "Unit",
                        snap.COPIED,
                        "GBP millions",
                    ),
                    row_key=row_key,
                ),
            ),
        )
    }
    assert [row.unit for row in model._Source(with_unit, axis)._register_rows()] == ["GBP millions"]


@pytest.mark.parametrize("unit_spec", _UNKNOWN_UNIT_INPUTS)
def test_source_bridge_clears_dash_blank_and_gap_units(unit_spec):
    axis = model_blocks._ModelAxis(("FY2025",), {})
    t44 = "T4.4 Income Statement"
    row_key = ("AB-1", "", 1)
    bridge_cells = [
        _cell("EBITDA bridge", "Reported EBITDA", "Bridge", snap.COPIED, "308.0"),
        _cell("EBITDA bridge", "Restructuring costs", "Bridge", snap.COPIED, "20.0"),
        dataclasses.replace(
            _cell(
                "EBITDA bridge",
                "Restructuring costs",
                "Add-back status",
                snap.COPIED,
                "realised",
            ),
            row_key=row_key,
        ),
        _cell("EBITDA bridge", "Structuring EBITDA", "Bridge", snap.COMPUTED, "328.0"),
    ]
    if unit_spec is not None:
        bridge_cells.extend(
            [
                _cell("EBITDA bridge", "Reported EBITDA", "Unit", *unit_spec),
                _cell("EBITDA bridge", "Restructuring costs", "Unit", *unit_spec),
            ]
        )
    found = {
        ("Model", "Financials"): snap.Block(
            "Model",
            "Financials",
            (
                dataclasses.replace(
                    _cell("Financials", "EBITDA (Reported)", "FY2025", snap.COPIED, "308.0"),
                    section=t44,
                ),
                dataclasses.replace(
                    _cell("Financials", "EBITDA (Reported)", "Unit", snap.COPIED, "GBP millions"),
                    section=t44,
                ),
                dataclasses.replace(
                    _cell("Financials", "EBITDA (Adjusted)", "FY2025", snap.COPIED, "328.0"),
                    section=t44,
                ),
                dataclasses.replace(
                    _cell("Financials", "EBITDA (Adjusted)", "Unit", snap.COPIED, "GBP millions"),
                    section=t44,
                ),
            ),
        ),
        ("Model", "EBITDA bridge"): snap.Block("Model", "EBITDA bridge", tuple(bridge_cells)),
    }
    bridge = model._Source(found, axis).bridge()
    assert bridge is not None
    assert bridge.opening_unit == ""
    assert [addback.unit for addback in bridge.addbacks] == [""]

    cells = _cell_map(model.project(found, axis, {}, {}))
    computed(cells["Income statement", "Adj. EBITDA", "FY2025"], "328.0")

    with_unit = {
        ("Model", "EBITDA bridge"): snap.Block(
            "Model",
            "EBITDA bridge",
            tuple(bridge_cells[:4])
            + (
                _cell("EBITDA bridge", "Reported EBITDA", "Unit", snap.COPIED, "GBP millions"),
                _cell("EBITDA bridge", "Restructuring costs", "Unit", snap.COPIED, "GBP millions"),
            ),
        )
    }
    real_bridge = model._Source(with_unit, axis).bridge()
    assert real_bridge is not None
    assert real_bridge.opening_unit == "GBP millions"
    assert [addback.unit for addback in real_bridge.addbacks] == ["GBP millions"]


def test_a_cut_never_separates_a_currency_figure_from_its_scale_word():
    pieces = [word for _, word in rv._words("revenue of $5.2 billion and -1,234 million", "")]
    assert pieces == ["revenue", "of", "$5.2 billion", "and", "-1,234 million"]
