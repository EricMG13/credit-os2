"""Q-058: CP-2G KPI rounding slack and blank KPI cell (method_scripts_cp2g), worked by hand.

Base FY2026 coverage: EBITDA 1,100 / interest 330 = 3.333x. Stated `3.3x` has a 0.1 step; the
quotient's slack is (0.5 + 3.333 x 0.5) / 330 = 0.0065657, so the tolerance is 0.1065657.
Base FY2025 FCF/debt: 300 / 4,800 = 6.25%. Stated `6.25%` has a 0.01 step in percent; the slack
is (0.5 + 0.0625 x 0.5) / 4,800 = 0.00011068, i.e. 0.011068 percent, so the tolerance is
0.021068 percent.
"""

import pytest
from test_method_scripts import METRICS, cp2g

from deploy_workflow import method_scripts as ms


def _by(text: str):
    return {o.figure: o for o in ms.run("CP-2G", text)}


def test_coverage_tolerance_carries_the_interest_and_ebitda_rounding() -> None:
    outcome = _by(cp2g())["Coverage (FY2026, Base)"]
    assert outcome.tolerance == pytest.approx(0.1 + (0.5 + (1100 / 330) * 0.5) / 330)
    assert outcome.tolerance == pytest.approx(0.1065657, abs=1e-7)


def test_fcf_over_debt_tolerance_carries_the_fcf_and_debt_rounding() -> None:
    outcome = _by(cp2g())["FCF/debt (FY2025, Base)"]
    assert outcome.tolerance == pytest.approx(0.01 + 100 * (0.5 + 0.0625 * 0.5) / 4800)
    assert outcome.tolerance == pytest.approx(0.021068, abs=1e-6)


def test_blank_coverage_cell_states_no_figure() -> None:
    metrics = METRICS | {("FY2026", "Base"): ("4.2x / 3.6x", "", "7.6%")}
    outcome = _by(cp2g(metrics=metrics))["Coverage (FY2026, Base)"]
    assert (outcome.status, outcome.reason) == ("not checked", "T2H.6 states no Coverage figure")
