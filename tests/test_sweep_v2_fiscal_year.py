"""V2-Q01: an ISO date is not a two-year spelling (expectations hand-written)."""

import pytest

from deploy_vii.model.dates import fiscal_year_number


@pytest.mark.parametrize(
    ("value", "year"),
    [
        ("2008-09-30", 2008),
        ("2011-12-31", 2011),
        ("2000-01-31", 2000),
        ("2009/10/01", 2009),
        ("2010-11-30", 2010),
        ("2005-06-30", 2005),
        ("2008-09-30 / FY2008", 2008),
        ("FY2008 / 2008-09-30", 2008),
        ("2024-09-30", 2024),
        ("FY2024 / 2024-09-30", 2024),
        ("FY2025/26", 2026),
        ("FY2025-2026", 2026),
        ("2025/27", 2025),
        ("2099/00", 2100),
        ("2008-09", 2009),
    ],
)
def test_fiscal_year_number(value: str, year: int) -> None:
    assert fiscal_year_number(value) == year


@pytest.mark.parametrize(
    "value",
    [
        "FY2025/26 - 12M",
        "FY2025/26 - 12 months",
        "2025-26 / 52 weeks",
        "FY2025/26 / 4Q",
    ],
)
def test_trailing_period_length_does_not_hide_the_two_year_spelling(value: str) -> None:
    assert fiscal_year_number(value) == 2026
