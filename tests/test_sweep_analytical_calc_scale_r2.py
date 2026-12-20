"""A correct figure agrees (method-script-checks ruling) even with a literal 100."""

from __future__ import annotations

from deploy_workflow.calc_checks import calc_issues


def _doc(row: str) -> str:
    return f"## Calculations\n\n| ID | Formula | Result | Unit |\n|---|---|---|---|\n{row}\n"


def test_literal_100_numerator_giving_fraction_agrees_with_percent() -> None:
    # Hand arithmetic: 100 * 0.065 / 260 = 0.025 = 2.5%.
    assert calc_issues(_doc("| C1 | 100 * 0.065 / 260 | 2.5% | % |")) == ()


def test_wrong_figure_with_literal_100_still_disagrees() -> None:
    assert len(calc_issues(_doc("| C1 | 100 * 0.065 / 260 | 25% | % |"))) == 1


def test_double_scale_474_still_disagrees() -> None:
    assert len(calc_issues(_doc("| C1 | 100 * 2,891 / 60,981 | 474% | |"))) == 1
