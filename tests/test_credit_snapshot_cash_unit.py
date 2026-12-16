"""The Key figures liquidity card carries the unit the cash figure's own row writes
(owner D258, redesigned tile RD11).

SYNTHETIC: the invented "Northbridge" cases, with their T4.6 Cash & Equivalents lines replaced;
also the retained TransDigm CP-1 (as of 2024-09-30). Scope: the interactive
report's payload (`build_payload`): the Model row the liquidity card points at. Expected units are
read by hand from the Balance sheet Cash lines.
"""

from __future__ import annotations

from dataclasses import replace

import credit_snapshot_case as cs
import pytest

from deploy_workflow import credit_snapshot as snap
from deploy_workflow import credit_snapshot_payload as payload_mod

# Balance sheet Cash & Equivalents row of the invented case: FY2025 is the latest period.
CASH_ROW = (
    "| Cash & Equivalents | 174.3 | 150.0 | GBP millions"
    " | Reported | NBG_annual_2025.pdf, page 38 |"
)
CASH_HDR = "| Line item | FY2025 | FY2024 | Unit | Basis | Source |\n|---|---|---|---|---|---|"


def _split_cash(fy25_unit: str, fy24_unit: str) -> str:
    return (
        f"| Cash & Equivalents | 174.3 |  | {fy25_unit}"
        " | Reported | NBG_annual_2025.pdf, page 38 |\n"
        f"| Cash & Equivalents |  | 150.0 | {fy24_unit}"
        " | Reported | NBG_annual_2025.pdf, page 38 |"
    )


def cash_unit(tmp_path, name, edits=()):
    """The unit of the Model row the liquidity card draws (None where the row writes none), with
    the card's own drawn figure; case `name` has `edits` `(old, new)` applied to its CP-1."""
    case = cs.CASES[name]
    files = dict(case.handoffs)
    if edits:
        text = files["CP-1"].read_text(encoding="utf-8")
        for old, new in edits:
            assert text.count(old) == 1
            text = text.replace(old, new)
        files["CP-1"] = tmp_path / "CP-1.md"
        files["CP-1"].write_text(text, encoding="utf-8")
    built = cs.build_case(tmp_path / "case", replace(case, handoffs=files))
    payload = payload_mod.build_payload(
        snap.gather(snap.load_run(built.folder, built.stores.both()))
    )
    card = payload["kpis"]["liquidity"]
    section, _, label = card["modelRef"]["rowId"].partition("|")
    (balance,) = [s for s in payload["model"]["sections"] if s["title"] == section]
    (row,) = [r for r in balance["rows"] if r["id"] == card["modelRef"]["rowId"]]
    assert label == "Cash"
    return row["unit"], card


@pytest.mark.parametrize(
    ("name", "unit", "drawn"),
    [("full", "GBP millions", "£174.3m"), ("tdg_cp1", "USD millions", "$6,261m")],
)
def test_the_liquidity_card_carries_the_written_unit(tmp_path, name, unit, drawn):
    written, card = cash_unit(tmp_path, name)
    assert written == unit
    assert card["display"] == drawn


@pytest.mark.parametrize(
    ("edits", "unit"),
    [
        (((CASH_ROW, _split_cash("GBP thousands", "GBP millions")),), "GBP thousands"),
        (((CASH_ROW, _split_cash("GBP millions", "GBP thousands")),), "GBP millions"),
    ],
)
def test_where_periods_differ_the_card_takes_the_drawn_periods_own_unit(tmp_path, edits, unit):
    assert cash_unit(tmp_path, "full", edits)[0] == unit


def test_the_card_draws_the_figure_in_the_rows_own_scale_not_the_reports(tmp_path):
    edits = ((CASH_ROW, _split_cash("GBP thousands", "GBP millions")),)
    _, card = cash_unit(tmp_path, "full", edits)
    assert card["display"] == "£174.3k"
    assert card["unit"] == "£k"


@pytest.mark.parametrize("written", ["Not supplied: no unit stated", ""])
def test_a_row_that_writes_no_money_unit_leaves_the_unit_unstated(tmp_path, written):
    edits = ((CASH_ROW, CASH_ROW.replace("GBP millions", written)),)
    unit, card = cash_unit(tmp_path, "full", edits)
    assert unit is None
    assert card["unit"] is None
    assert card["display"] == "174.3"


def test_a_table_with_no_unit_column_leaves_the_unit_unstated(tmp_path):
    _, sep, t46_and_after = (
        cs.CASES["full"]
        .handoffs["CP-1"]
        .read_text(encoding="utf-8")
        .partition("### T4.6 Balance sheet")
    )
    assert sep
    t46, sep2, _ = t46_and_after.partition("\n### ")
    t46_no_unit = t46.replace(
        CASH_HDR, "| Line item | FY2025 | FY2024 | Basis | Source |\n|---|---|---|---|---|"
    ).replace(" GBP millions |", "")
    assert t46_no_unit != t46
    edits = ((f"{sep}{t46}{sep2}", f"{sep}{t46_no_unit}{sep2}"),)
    assert cash_unit(tmp_path, "full", edits)[0] is None
