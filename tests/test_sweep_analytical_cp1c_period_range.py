"""ANALYTICAL-Q-032: a peer period written as a range is read at its end date."""

from datetime import date

import pytest

from deploy_workflow import method_scripts_cp1c as cp1c


@pytest.mark.parametrize(
    "cell",
    [
        "2023-10-01 to 2024-09-30",
        "Oct 2023 - Sep 2024",
        "1 Oct 2023 - 30 Sep 2024",
        "2023-10-01 – 2024-09-30",
    ],
)
def test_a_range_is_read_at_its_end(cell: str) -> None:
    assert cp1c._parse_period_end(cell) == date(2024, 9, 30)


def test_a_range_ending_long_before_the_issuer_end_is_an_earlier_period() -> None:
    assert cp1c._parse_period_end("2022-10-01 to 2023-09-30") == date(2023, 9, 30)


def test_single_dates_are_unchanged() -> None:
    assert cp1c._parse_period_end("2024-09-30") == date(2024, 9, 30)
    assert cp1c._parse_period_end("15 Sep 2024") == date(2024, 9, 15)
    assert cp1c._parse_period_end("Sep 30, 2024") == date(2024, 9, 30)
    assert cp1c._parse_period_end("Sep 2024") == date(2024, 9, 30)


@pytest.mark.parametrize(
    ("cell", "expected"),
    [
        ("30 Sep 2024 (filed 15 Nov 2024)", date(2024, 9, 30)),
        ("Last: 30 Jun 2025 | Next: 30 Sep 2025", date(2025, 6, 30)),
        ("2023-10-01 through 2024-09-30", date(2024, 9, 30)),
        ("1 Oct 2023 until 30 Sep 2024", date(2024, 9, 30)),
        ("1 Oct 2023 \u2014 30 Sep 2024", date(2024, 9, 30)),
    ],
)
def test_only_a_joined_range_is_read_at_its_end(cell: str, expected: date) -> None:
    assert cp1c._parse_period_end(cell) == expected
