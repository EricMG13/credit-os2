"""Regression tests for review findings 24-26 (group F)."""

from __future__ import annotations

import pytest
from test_credit_snapshot_model_review import Built, computed
from test_sweep_backend_addback_units import _bridge_in

from deploy_vii import report_view as rv
from react_frontend import preview


@pytest.mark.parametrize(
    "name",
    ["CP-1_attempt-2.md", "CP-1-retry-attempt-2.md", "CP-1-attempt-3.md", "CP-1 attempt-4.md"],
)
def test_a_root_attempt_named_by_output_label_is_accepted(name):
    assert preview._safe_source(name, "CP-1") == name


@pytest.mark.parametrize("name", ["CP-10-attempt-2.md", "CP-1-notes.md", "CP-2-attempt-2.md"])
def test_other_names_are_still_refused(name):
    with pytest.raises(ValueError):
        preview._safe_source(name, "CP-1")


def test_a_dash_unit_cell_is_unknown_not_a_unit_clash(tmp_path):
    run = Built("interim_adjusted", tmp_path, _bridge_in("–"))
    computed(run.cell("Income statement", "Adj. EBITDA", "FY2025"), "332.0")


def test_a_cut_never_separates_a_currency_figure_from_its_scale_word():
    pieces = [word for _, word in rv._words("revenue of $5.2 billion and -1,234 million", "")]
    assert pieces == ["revenue", "of", "$5.2 billion", "and", "-1,234 million"]


@pytest.mark.parametrize(
    "name",
    [
        "CP-1-x/../../../secret-attempt-2.md",
        "CP-1-../../other-run/CP-1-attempt-1.md",
        "CP-1-x\\..\\secret-attempt-2.md",
    ],
)
def test_a_label_holding_a_path_is_refused(name):
    with pytest.raises(ValueError):
        preview._safe_source(name, "CP-1")


def test_a_dash_unit_cell_does_not_set_a_row_unit():
    from deploy_workflow import credit_snapshot as snap
    from deploy_workflow import credit_snapshot_model as model

    def unit_cell(text, kind):
        return snap.SnapshotCell("Model", "Financials", "EBITDA", "Unit", kind, text)

    source = object.__new__(model._Source)
    group = model._Group("EBITDA")
    source.add(group, unit_cell("–", snap.COPIED))
    source.add(group, unit_cell("not in handoff", snap.GAP))
    assert group.unit == ""
    source.add(group, unit_cell("USD millions", snap.COPIED))
    assert group.unit == "USD millions"
