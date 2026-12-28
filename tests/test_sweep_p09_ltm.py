"""LTM Adj. EBITDA arithmetic: METHODOLOGY-REVIEW.md selects the CP-1 credit_metrics method,
"Flow LTM = latest FY + current YTD - prior comparable YTD". Expected values are literals."""

from decimal import Decimal

from deploy_vii.model.frame import Cell
from deploy_vii.model.metrics import _ratio
from deploy_workflow.model_handoff_delivery import _ltm_cell


def test_ltm_is_fiscal_year_plus_ytd_minus_prior_ytd() -> None:
    cell = _ltm_cell(Cell(Decimal(100)), Cell(Decimal(30)), Cell(Decimal(20)))
    assert cell.value == Decimal(110)


def test_ltm_exact_decimals() -> None:
    cell = _ltm_cell(Cell(Decimal("1234.5")), Cell(Decimal("300.25")), Cell(Decimal("200.75")))
    assert cell.value == Decimal("1334.00")


def test_ltm_missing_operand_stays_missing_with_its_reason() -> None:
    missing = Cell(None, "WINDOW_MISSING", note="prior-year window is missing")
    cell = _ltm_cell(Cell(Decimal(100)), Cell(Decimal(30)), missing)
    assert cell.value is None
    assert cell.reason == "WINDOW_MISSING"
    assert cell.note == "prior-year window is missing"


def test_senior_secured_multiple_is_debt_over_ltm() -> None:
    ltm = _ltm_cell(Cell(Decimal(100)), Cell(Decimal(30)), Cell(Decimal(20)))
    multiple = _ratio(((Cell(Decimal(220)), 1),), ((ltm, 1),))
    assert multiple.value == Decimal(2)
