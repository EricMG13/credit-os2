"""A formula that already scales by 100 or 10000 must not also accept a second rescale."""

from __future__ import annotations

import pytest

from deploy_workflow.calc_checks import calc_issues


def _doc(row: str) -> str:
    return f"## Calculations\n\n| ID | Formula | Result | Unit |\n|---|---|---|---|\n{row}\n"


@pytest.mark.parametrize(
    "row",
    [
        "| C1 | 2,891 / 60,981 * 100 | 474% | % |",  # true 4.7408
        "| C1 | 20 / 100 * 100 | 2000% | |",  # true 20
        "| C1 | 100 * 2,891 / 60,981 | 474% | |",  # true 4.7408
        "| C1 | 0.0075 * 10000 | 750000bp | |",  # true 75
        "| C1 | 200 / 1000 * 100 | 2000% | % |",  # true 20
        "| C1 | 200 / 0.01 | 2000000% | % |",  # true 20000
    ],
)
def test_double_scaled_table_result_is_flagged(row: str) -> None:
    assert len(calc_issues(_doc(row))) == 1


def test_double_scaled_inline_result_is_flagged() -> None:
    row = "| C1 | Margin 200 / 1000 * 100 = 2000% | Mixed | ratio |"
    assert len(calc_issues(_doc(row))) == 1


def test_single_scaled_inline_result_stays_accepted() -> None:
    row = "| C1 | Margin 200 / 1000 * 100 = 20% | Mixed | ratio |"
    assert calc_issues(_doc(row)) == ()


@pytest.mark.parametrize(
    "row",
    [
        "| C1 | 2,891 / 60,981 * 100 | 4.74% | % |",
        "| C1 | 2,891 / 60,981 | 4.74% | % |",
        "| C1 | 250 / 1000 | 25% | |",
        "| C1 | 4.50 - 4.25 | 0.25% | % |",
        "| C1 | 0.0075 * 10000 | 75bp | |",
        "| C1 | 75 / 10000 | 75bp | |",
    ],
)
def test_single_scaling_and_ratio_as_percent_stay_accepted(row: str) -> None:
    assert calc_issues(_doc(row)) == ()
