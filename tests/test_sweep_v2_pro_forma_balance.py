"""A pro forma period's balance is never read for another column (chart-periods spec:
a PF row is a gap, never the reported figure; module-output-review item 10)."""

from decimal import Decimal

from deploy_vii.model import history
from deploy_vii.model._cells import periods_at
from deploy_vii.model.frame import SourceRef
from deploy_vii.model.registers import AccountRow, Cp1Registers, FacilityRow, PeriodRow
from deploy_vii.model.statements import _opening_cash, statement_frame

END = "2025-12-31"
CASH = "acct:cash_and_equivalents"


def _period(pid, ptype, **over):
    row = {"start": "2025-01-01", "end": END, "days": 365, "fy": "FY2025", **over}
    return PeriodRow(
        pid, row["fy"], None, ptype, row["start"], row["end"], row["days"], "USD", "MILLIONS", ()
    )


def _src(n):
    return SourceRef(f"S{n}", f"p{n}", f"cell {n}")


def _cash(pid, value, n):
    return AccountRow("cash_and_equivalents", pid, Decimal(value), "VERIFIED", _src(n))


def _regs(periods, accounts=(), facilities=()):
    return Cp1Registers(
        tuple(periods), tuple(accounts), (), (), (), tuple(facilities), (), "USD", "MILLIONS"
    )


def _frame(regs):
    cols = history.historical_columns(regs)
    return cols, history.account_frame(regs, cols)


def _column(cols, kind):
    return next(c for c in cols if c.kind == kind)


def test_a_fy_cash_is_not_read_from_a_pf_period():
    regs = _regs([_period("FY25", "FY"), _period("PF1", "PF")], [_cash("PF1", "999", 1)])
    cols, frame = _frame(regs)
    cell = frame[_column(cols, "FY").column_id][CASH]
    assert cell.value is None
    assert cell.basis != "REPORTED"


def test_b_reported_period_end_wins_over_an_earlier_pf_period():
    regs = _regs(
        [
            _period("FY25", "FY"),
            _period("PF1", "PF"),
            _period("PE25", "PERIOD_END", start=None, days=None),
        ],
        [_cash("PF1", "999", 1), _cash("PE25", "100", 2)],
    )
    cols, frame = _frame(regs)
    assert frame[_column(cols, "FY").column_id][CASH].value == Decimal(100)


def test_c_fy_facility_is_not_read_from_a_pf_period():
    fac = FacilityRow(
        "TLB", "Term loan B", "PF1", "TERM LOAN", "USD", Decimal(500), None, None,
        "SECURED", "SENIOR", "NOT_LEASE", None, "n/a", "FIXED", "NONE", None, None, None,
        None, _src(3),
    )  # fmt: skip
    regs = _regs([_period("FY25", "FY"), _period("PF1", "PF")], facilities=[fac])
    cols = history.historical_columns(regs)
    frame = statement_frame(history.account_frame(regs, cols), cols, regs)
    cell = frame[_column(cols, "FY").column_id].get("fac:TLB")
    assert cell is None or cell.value is None


def test_d_a_pf_column_still_reads_its_own_period():
    regs = _regs([_period("FY25", "FY"), _period("PF1", "PF")], [_cash("PF1", "999", 1)])
    assert periods_at(regs, "PF1", END) == ["PF1", "FY25"]
    cols, frame = _frame(regs)
    pf = [c for c in cols if c.period_id == "PF1"]
    if pf:
        assert frame[pf[0].column_id][CASH].value == Decimal(999)


def test_e_opening_cash_ignores_a_pf_period_on_the_opening_day():
    regs = _regs(
        [
            _period("FY25", "FY"),
            _period("PF1", "PF"),
            _period("FY26", "FY", start="2026-01-01", end="2026-12-31", fy="FY2026"),
        ],
        [_cash("PF1", "999", 1)],
    )
    cols = history.historical_columns(regs)
    assert periods_at(regs, None, END) == [None, "FY25"]
    assert _opening_cash(regs, _column_for(cols, "FY26")).value is None


def _column_for(cols, pid):
    return next(c for c in cols if c.period_id == pid)
