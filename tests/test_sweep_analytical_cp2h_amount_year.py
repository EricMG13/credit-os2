"""ANALYTICAL-Q-009: a comma-free 4-digit covenant amount is a figure, not a year."""

from __future__ import annotations

import pytest
from test_method_scripts_cp2_triggers import cp2h

from deploy_workflow import method_scripts as ms


def _outcomes(*args: str):
    return ms.run("CP-2H", cp2h(*args))


@pytest.mark.parametrize(
    ("direction", "threshold", "value"),
    [
        ("minimum", "USD 2000m", "USD 2500m"),
        ("minimum", "USD 2,000m", "USD 2,500m"),
    ],
)
def test_amount_without_comma_checks_right_headroom(direction, threshold, value):
    # minimum: value - threshold = 2500 - 2000 = +500, Compliant
    outcomes = _outcomes(direction, threshold, value, "USD 500m", "Compliant")
    assert all(o.reason is None or "none is plainly" not in o.reason for o in outcomes)
    assert not any(o.status == "disagreed" for o in outcomes)


def test_amount_without_comma_catches_wrong_headroom():
    outcomes = _outcomes("minimum", "USD 2000m", "USD 2500m", "USD 900m", "Compliant")
    assert any(o.status == "disagreed" for o in outcomes)


def test_bps_threshold_is_a_figure():
    for args in (("maximum", "2000 bps", "1500 bps", "500 bps", "Compliant"),):
        outcomes = _outcomes(*args)
        assert not any(o.reason and "none is plainly" in o.reason for o in outcomes), args
        assert not any(o.status == "disagreed" for o in outcomes), args
