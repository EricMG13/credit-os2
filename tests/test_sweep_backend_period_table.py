"""BACKEND-Q-017: a Period-table label listed with conflicting ends is left out, as `from_typed`
leaves out a conflicting end (reason `end date conflicting`); the same end twice is one period."""

from __future__ import annotations

from datetime import date
from typing import Any

from react_frontend import coverage_periods as cp


def _sections(*rows: tuple[str, str, str]) -> list[dict[str, Any]]:
    table = {
        "type": "table",
        "headers": ["Period", "Start", "End"],
        "rows": [{"cells": list(row), "line": at} for at, row in enumerate(rows, 1)],
    }
    return [{"heading": "Period table", "blocks": [table]}]


def test_conflicting_ends_leave_the_label_out_of_every_group() -> None:
    found, left = cp.from_period_table(
        _sections(
            ("FY2024", "2023-10-01", "2024-09-30"),
            ("FY2024", "2023-01-01", "2023-12-31"),
            ("FY2023", "2022-01-01", "2022-12-31"),
        )
    )
    assert found == [cp.Period("FY2023", "FY", date(2022, 12, 31))]
    assert left == [{"period": "FY2024", "reason": "end date conflicting"}]
    assert all(
        m["period"] != "FY2024" for g in cp.groups({"a": ("A", found)}) for m in g["members"]
    )


def test_a_label_repeated_with_the_same_end_is_one_period() -> None:
    found, left = cp.from_period_table(
        _sections(("FY2024", "a", "2024-09-30"), ("FY2024", "b", "2024-09-30"))
    )
    assert found == [cp.Period("FY2024", "FY", date(2024, 9, 30))]
    assert left == []


def test_an_ordinary_table_is_unchanged() -> None:
    found, left = cp.from_period_table(
        _sections(("FY2024", "a", "2024-09-30"), ("Q1 2025", "b", "2024-12-31"), ("YTD", "c", "x"))
    )
    assert [p.label for p in found] == ["FY2024", "Q1 2025"]
    assert [x["period"] for x in left] == ["YTD"]


def test_whitespace_padded_matching_end_dates_do_not_conflict() -> None:
    found, left = cp.from_period_table(
        _sections(("FY2025", "a", "2025-12-31"), ("FY2025", "b", "2025-12-31 "))
    )
    assert found == [cp.Period("FY2025", "FY", date(2025, 12, 31))]
    assert left == []


def test_valid_and_unparseable_end_dates_still_conflict() -> None:
    found, left = cp.from_period_table(
        _sections(("FY2025", "a", "2025-12-31"), ("FY2025", "b", "not-a-date"))
    )
    assert found == []
    assert left == [{"period": "FY2025", "reason": "end date conflicting"}]
