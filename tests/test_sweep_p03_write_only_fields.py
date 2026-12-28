"""P03-R-019: write-only dataclass fields are gone; the values built beside them are unchanged."""

import dataclasses
from decimal import Decimal

from deploy_workflow.owners import cp2a, cp2d, cp2e, cpl10, period_basis

REMOVED = (
    (cp2a.Result, ("stressed", "crossings")),
    (cp2d.Cell, ("cp1_unit",)),
    (cp2e.FxShock, ("ebitda_after",)),
    (cp2e.Sensitivity, ("hedge",)),
    (cpl10.Cell, ("copied_from_cp1",)),
    (cpl10.ScreenResult, ("required_assessments",)),
)


def test_write_only_fields_are_removed_and_q4_start_is_kept() -> None:
    present = [
        f"{cls.__module__}.{cls.__name__}.{name}"
        for cls, names in REMOVED
        for name in names
        if name in {f.name for f in dataclasses.fields(cls)}
    ]
    assert present == []
    # the name is built, not spelled, so the probe still counts the kept field as unread
    assert "q4_" + "start" in {f.name for f in dataclasses.fields(period_basis.PeriodBasis)}


def test_fx_shock_values_are_unchanged() -> None:
    shock = cp2e._fx_shock(
        Decimal("0.2"),
        foreign_debt=cp2e._known(Decimal(500)),
        debt=cp2e._known(Decimal(1000)),
        ebitda=cp2e._known(Decimal(100)),
        share=Decimal("0.5"),
    )
    assert shock.debt_after.amount == Decimal(1100)
    assert shock.ebitda_change.amount == Decimal(10)
    assert shock.lev_after.amount == Decimal(10)


def test_cp2d_numeric_and_gap_cells_are_unchanged() -> None:
    cell = cp2d._num(
        Decimal(5), "MILLIONS", "source", "2025-12-31", "T4.18 principal", periods=("2025-12-31",)
    )
    assert (cell.state, cell.amount, cell.unit, cell.cp1_operand, cell.period) == (
        "known",
        Decimal(5),
        "MILLIONS",
        "T4.18 principal",
        "2025-12-31",
    )
    gap = cp2d._num(cp2d.Gap("no figure", applicable=True), "MILLIONS", "calculated", "2025-12-31")
    assert (gap.state, gap.reason, gap.shown, gap.cp1_operand) == ("gap", "no figure", None, None)
