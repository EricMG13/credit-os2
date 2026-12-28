"""Calc-check messages show the scale the comparison used, not an unrescaled one."""

from __future__ import annotations

from deploy_workflow.calc_checks import calc_issues


def _doc(formula: str, result: str) -> str:
    return (
        "# Handoff\n\n## Calculations\n\n| ID | Formula | Result | Unit |\n"
        f"| --- | --- | --- | --- |\n| C1 | {formula} | {result} | % |\n"
    )


def test_explicit_hundred_formula_message_has_no_invented_percent() -> None:
    issues = calc_issues(_doc("15 / 300 * 100", "40%"))
    assert len(issues) == 1
    assert "= 5" in issues[0]
    assert "500%" not in issues[0]


def test_fraction_to_percent_row_still_shows_percent_bracket() -> None:
    issues = calc_issues(_doc("3 / 10", "40%"))
    assert len(issues) == 1
    assert "(30%)" in issues[0]
