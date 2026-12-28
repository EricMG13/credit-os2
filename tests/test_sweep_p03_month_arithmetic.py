"""P03-R-016: one calendar-month implementation; add_months and window_start keep their results."""

import calendar
import re
from datetime import date
from pathlib import Path

import pytest

from deploy_workflow.owners import period_basis
from deploy_workflow.owners.cp2d import add_months
from deploy_workflow.owners.valuation_basis import window_start

OWNERS = Path(__file__).resolve().parents[1] / "src" / "deploy_workflow" / "owners"
YEARS = (1, 1999, 2000, 2023, 2024, 2100, 9998, 9999)
DAYS = (1, 15, 28, 29, 30, 31)
SHIFTS = (-25, -12, -1, 0, 1, 2, 12, 13, 36)


def oracle(start: date, months: int) -> date | None:
    """Independent: month-index arithmetic with calendar.monthrange; None outside years 1..9999."""
    index = start.year * 12 + (start.month - 1) + months
    year, month = index // 12, index % 12 + 1
    if not 1 <= year <= 9999:
        return None
    return date(year, month, min(start.day, calendar.monthrange(year, month)[1]))


def cases() -> list[date]:
    out = []
    for year in YEARS:
        for month in range(1, 13):
            for day in DAYS:
                if day <= calendar.monthrange(year, month)[1]:
                    out.append(date(year, month, day))
    return out


def test_both_names_match_the_oracle() -> None:
    checked = 0
    for start in cases()[::6]:
        for months in SHIFTS:
            want = oracle(start, months)
            if want is None:
                with pytest.raises(ValueError):
                    add_months(start, months)
                with pytest.raises(ValueError):
                    window_start(start, -months)
            else:
                assert add_months(start, months) == want
                assert window_start(start, -months) == want
            checked += 1
    assert 0 < checked <= 1000


def test_leap_day_and_month_end_clamps() -> None:
    assert add_months(date(2024, 2, 29), 12) == date(2025, 2, 28)
    assert add_months(date(2024, 1, 31), 1) == date(2024, 2, 29)
    assert window_start(date(2024, 3, 31), 1) == date(2024, 2, 29)
    assert window_start(date(2025, 3, 31), 12) == date(2024, 3, 31)


def test_month_index_arithmetic_is_written_once() -> None:
    pattern = re.compile(r"divmod\([^)]*12\)")
    hits = [
        n
        for n in ("cp2d", "valuation_basis", "period_basis")
        if pattern.search((OWNERS / f"{n}.py").read_text())
    ]
    assert hits == ["period_basis"]
    assert hasattr(period_basis, "add_months")
