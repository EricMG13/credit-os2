"""A period ending in the same quarter of another year is not in the quarter (ANALYTICAL-Q-046)."""

from datetime import date

import pytest
from test_iq_theme_sheet import C01, C1, Q_LEVERAGE, P, Q, evidence

from deploy_workflow.iq.theme_sheet import Quarter, Reason, Unranked, build


@pytest.mark.parametrize("end", [date(2025, 9, 30), date(2027, 9, 30)])
def test_same_quarter_number_in_another_year_is_not_in_the_quarter(end: date) -> None:
    other_year = evidence("c11", Q_LEVERAGE, end=end)
    sheet = build([C1], Quarter(2026, 3), [P, Q], [C01, other_year], ["id:p"])
    assert sheet.unranked == (Unranked(Q, (Reason(0, "period_not_in_quarter"),)),)


def test_same_year_and_quarter_is_in_the_quarter() -> None:
    inside = evidence("c11", Q_LEVERAGE, end=date(2026, 7, 1))
    sheet = build([C1], Quarter(2026, 3), [P, Q], [C01, inside], ["id:q", "id:p"])
    assert sheet.unranked == ()
