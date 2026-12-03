"""R-03: the forecast's named base operands and operands build have one source each."""

from decimal import Decimal
from pathlib import Path

from deploy_workflow.owners import cpos_forecast, cpos_periods
from deploy_workflow.owners.cpos_forecast import Operand
from deploy_workflow.owners.cpos_periods import ByColumn

_BASE = {
    # amount, row, header (period) and no column: the plain (row, header) tuple
    "revenue": Operand(amount="10.5", reason=None, row="Revenue", period="FY2024"),
    # amount, row, header and a column: ByColumn(row, header)
    "ebitda": Operand(amount="7", reason=None, row="FY2024", column="Net debt"),
    # amount missing: absent from the named map, Val(None, reason) in the operands
    "interest": Operand(amount=None, reason="not printed", row="Rent", period="FY2024"),
    # row missing: absent
    "taxes": Operand(amount="3", reason=None, period="FY2024"),
    # header empty: absent
    "wc": Operand(amount="4", reason=None, row="Tax"),
    **{k: Operand(amount="1", reason=None) for k in ("capex", "fcf", "debt", "cash", "undrawn")},
}


class _Inputs:
    base = _BASE


def test_named_operands_literal() -> None:
    assert cpos_periods.named_operands(_Inputs()) == {  # type: ignore[arg-type]
        "revenue": ("Revenue", "FY2024"),
        "ebitda": ByColumn("FY2024", "Net debt"),
    }


def test_base_operands_keep_missing_none() -> None:
    ops = cpos_forecast.base_operands(_Inputs())  # type: ignore[arg-type]
    assert ops.revenue.amount == Decimal("10.5")
    assert ops.ebitda.amount == Decimal(7)
    assert ops.interest.amount is None
    assert ops.interest.reason == "not printed"
    assert ops.taxes.amount == Decimal(3)
    assert ops.wc.amount == Decimal(4)


def test_each_build_is_written_once() -> None:
    root = Path(cpos_forecast.__file__).parent
    text = (root / "cpos_forecast.py").read_text() + (root / "cpos_periods.py").read_text()
    assert text.count("if o.amount is not None and o.row is not None") == 1
    assert text.count("cp2g.Val(None if o.amount is None") == 1
