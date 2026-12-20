"""Regression tests for B04-01: sub-1% explicit scaling vs interior 100*a/b operands."""

from __future__ import annotations

import pytest

from deploy_workflow.calc_checks import calc_issues


def _doc(row: str) -> str:
    return f"## Calculations\n\n| ID | Formula | Result | Unit |\n|---|---|---|---|\n{row}\n"


@pytest.mark.parametrize(
    ("row", "expected_fragment"),
    [
        ("| C1 | (50.2 - 50.0) / 50.0 * 100 | 40% | % |", "= 0.4, not 40%."),
        ("| C1 | 0.005 * 100 | 50% | % |", "= 0.5, not 50%."),
        ("| C1 | 100 * 0.005 | 50% | % |", "= 0.5, not 50%."),
        ("| C1 | 0.005 / 0.01 | 50% | % |", "= 0.5, not 50%."),
        ("| C1 | (50.2 - 50.0) / 50.0 / 0.01 | 40% | % |", "= 0.4, not 40%."),
        ("| C1 | 100 * (0.065 / 260) | 2.5% | % |", "= 0.025, not 2.5%."),
        ("| C1 | -(0.005 * 100) | -50% | % |", "= -0.5, not -50%."),
        ("| C1 | 0.00005 * 10000 | 5000bp | bp |", "= 0.5, not 5000bp."),
        ("| C1 | 0.00005 / 0.0001 | 5000bp | bp |", "= 0.5, not 5000bp."),
        ("| C1 | 10000 * 0.00005 / 1 | 5000bp | bp |", "= 0.5, not 5000bp."),
        ("| C1 | 10000 * 0.00005 / 2 | 2500bp | bp |", "= 0.25, not 2500bp."),
        ("| C1 | 0.00005 / 0.0001 / 2 | 2500bp | bp |", "= 0.25, not 2500bp."),
        ("| C1 | 0.005 / 0.01 / 2 | 25% | % |", "= 0.25, not 25%."),
        ("| C1 | 100 * 2,891 / 60,981 | 474% | % |", "not 474%."),
        ("| C1 | Inline 0.005 * 100 = 50% | Mixed | ratio |", "= 0.5, not 50%."),
    ],
)
def test_explicit_sub_one_percent_and_bps_scaling_flags_double_scale(
    row: str, expected_fragment: str
) -> None:
    issues = calc_issues(_doc(row))
    assert len(issues) == 1
    assert expected_fragment in issues[0]
    assert "(40%)" not in issues[0]
    assert "(50%)" not in issues[0]
    assert "(25%)" not in issues[0]
    assert "(5000bp)" not in issues[0]
    assert "(2500bp)" not in issues[0]


@pytest.mark.parametrize(
    "row",
    [
        "| C1 | (50.2 - 50.0) / 50.0 * 100 | 0.4% | % |",
        "| C1 | 0.005 * 100 | 0.5% | % |",
        "| C1 | 100 * 0.005 | 0.5% | % |",
        "| C1 | 0.005 / 0.01 | 0.5% | % |",
        "| C1 | 0.005 / 0.01 / 2 | 0.25% | % |",
        "| C1 | 0.00005 * 10000 | 0.5bp | bp |",
        "| C1 | 0.00005 / 0.0001 | 0.5bp | bp |",
        "| C1 | 10000 * 0.00005 / 1 | 0.5bp | bp |",
        "| C1 | 10000 * 0.00005 / 2 | 0.25bp | bp |",
        "| C1 | 0.00005 / 0.0001 / 2 | 0.25bp | bp |",
        "| C1 | 100 * 0.065 / 260 | 2.5% | % |",
        "| C1 | 100 * 2,891 / 60,981 | 4.74% | % |",
        "| C1 | 20 / (2 * 100) | 10% | % |",
        "| C1 | Inline 0.005 * 100 = 0.5% | Mixed | ratio |",
    ],
)
def test_valid_single_scaled_and_interior_literal_cases_pass(row: str) -> None:
    assert calc_issues(_doc(row)) == ()
