"""Four-quarter window bounds (364-371 days) and the four-quarter minimum."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from deploy_vii.financial_periods import PeriodConstruction
from deploy_vii.model_readiness import _check_quarter_sequence


def _quarters(lengths: tuple[int, ...]) -> list[PeriodConstruction]:
    out, start = [], date(2025, 1, 1)
    for i, days in enumerate(lengths):
        end = start + timedelta(days=days - 1)
        out.append(
            PeriodConstruction(
                construction_id=f"q{i}", column_key=f"q{i}", label=f"Q{i}", kind="QUARTER",
                fiscal_year="FY2025", fiscal_quarter=i + 1, start_date=start, end_date=end,
                days=days, own_period_id=None, stated_period_id=None, terms=(), formula="x",
                limitation=None,
            )
        )  # fmt: skip
        start = end + timedelta(days=1)
    return out


def _codes(lengths: tuple[int, ...]) -> list[str]:
    codes: list[str] = []
    _check_quarter_sequence(_quarters(lengths), lambda code, *_a: codes.append(code))
    return codes


# Hand sums: 91+91+91+x; the window is the four quarters' calendar span.
@pytest.mark.parametrize(
    ("last", "expected"), [(91, []), (98, []), (99, ["annual_span"]), (90, ["annual_span"])]
)
def test_four_quarter_window_is_364_to_371_days_inclusive(last: int, expected: list[str]) -> None:
    assert _codes((91, 91, 91, last)) == expected


def test_three_quarters_are_refused_as_quarter_count() -> None:
    assert _codes((91, 91, 91)) == ["quarter_count"]
