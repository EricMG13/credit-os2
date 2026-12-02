"""Period key, trailing window and quarter boundary guards (V5-Q13; chart-periods spec)."""

from __future__ import annotations

from datetime import date

import pytest

from deploy_vii.financial_series import cp1_chart_series
from deploy_vii.period_order import period_key, structured_period_key
from deploy_vii.trailing_period import states_trailing_period
from tests.test_financial_series import module


def test_structured_key_carries_the_end_day() -> None:
    assert structured_period_key("PERIOD_END", date(2024, 9, 30)) == period_key("2024-09-30")
    assert structured_period_key("PERIOD_END", date(2024, 9, 15)) < structured_period_key(
        "PERIOD_END", date(2024, 9, 30)
    )


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        ("2024-10-01", "2025-09-30", True),  # 365 days
        ("2024-09-30", "2025-09-30", True),  # 366 days
        ("2024-09-26", "2025-09-30", True),  # 370 days
        ("2024-09-25", "2025-09-30", True),  # 371 days
        ("2024-09-24", "2025-09-30", False),  # 372 days
    ],
)
def test_trailing_window_bounds(start: str, end: str, expected: bool) -> None:
    stated = f"LTM Q3 2025: {start} to {end}"
    assert states_trailing_period(stated, end) is expected


def test_trailing_window_lower_bound_and_end_mismatch() -> None:
    assert states_trailing_period("LTM Q3 2025: 2024-10-02 to 2025-09-30", "2025-09-30")  # 364
    assert not states_trailing_period("LTM Q3 2025: 2024-10-03 to 2025-09-30", "2025-09-30")  # 363
    assert not states_trailing_period("LTM Q3 2025: 2024-10-01 to 2025-09-30", "2025-09-29")
    assert states_trailing_period("LTM Q3 2025: null to 2025-09-30", "2025-09-30")


def test_quarter_starting_on_the_previous_quarters_end_day_raises() -> None:
    periods = {
        "q1": ("QUARTER", "2025", "1", "2025-01-01", "2025-03-31"),
        "q2": ("QUARTER", "2025", "2", "2025-03-31", "2025-06-30"),
    }
    with pytest.raises(ValueError, match="Overlapping or inverted QUARTER periods"):
        cp1_chart_series(module(periods, {"Q:q1": "q1", "Q:q2": "q2"}))


def test_quarter_whose_start_equals_its_end_is_not_inverted() -> None:
    periods = {"q1": ("QUARTER", "2025", "1", "2025-03-31", "2025-03-31")}
    cp1_chart_series(module(periods, {"Q:q1": "q1"}))
