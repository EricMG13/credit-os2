"""D-MOD3-001 / T-MOD3-010-E06: a bare leverage figure 100x off is not the percent form."""

from deploy_workflow import method_scripts as ms

FIGURE = "Leverage proxy (FY2024)"


HEADER = (
    "| Metric Name | Formula | Numerator Value | Numerator Source | Denominator Value | "
    "Denominator Source | Period | Currency | Unit | Calculated Value | "
    "Calculation Status | Evidence Quality Tier | Limitations |"
)


def _cp1(stated: str) -> str:
    # SYNTHETIC: the T4.9 layout of tests/test_method_scripts.py::cp1.
    row = (
        "| Leverage proxy | Total principal / EBITDA | 2,500 | S1 | 400 | S1 | FY2024 | USD "
        f"| millions | {stated} | Calculated | A | — |"
    )
    rule = "|---" * 13 + "|"
    return (
        "## Findings\n### Bottom line\nLeverage is high.\n"
        f"### T4.9 Calculation register\n{HEADER}\n{rule}\n{row}\n## Gaps\nNone.\n"
    )


def test_leverage_100x_percent_refused() -> None:
    # By hand: 2,500 / 400 = 6.25. 625 is that x 100, and neither the formula nor the figure
    # says percent (docs/rulings/2026-11-15-method-script-checks.md, review fixes, CP-1).
    text = _cp1("625")
    found = {o.figure: o for o in ms.run("CP-1", text)}[FIGURE]
    assert found.status == "disagreed", (found.status, found.reason)
    assert found.recomputed == 6.25
    assert [issue for issue in ms.issues("CP-1", text) if FIGURE in issue]
