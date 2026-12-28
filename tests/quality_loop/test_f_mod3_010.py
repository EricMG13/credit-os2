"""D-MOD3-001 / T-MOD3-010-E06: a bare leverage figure 100x off is not the percent form."""

import pytest

from deploy_workflow import method_scripts as ms

FIGURE = "Leverage proxy (FY2024)"
HEADER = (
    "| Metric Name | Formula | Numerator Value | Numerator Source | Denominator Value | "
    "Denominator Source | Period | Currency | Unit | Calculated Value | "
    "Calculation Status | Evidence Quality Tier | Limitations |"
)


def _cp1(
    stated: str, name: str = "Leverage proxy", formula: str = "Total principal / EBITDA"
) -> str:
    # SYNTHETIC: the T4.9 layout of tests/test_method_scripts.py::cp1.
    row = (
        f"| {name} | {formula} | 2,500 | S1 | 400 | S1 | FY2024 | USD "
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


# By hand, all on 2,500 / 400 = 6.25.
@pytest.mark.parametrize(
    ("stated", "name", "formula", "status"),
    [
        ("6.25", "Leverage proxy", "Total principal / EBITDA", "agreed"),
        ("6.3x", "Leverage proxy", "Total principal / EBITDA", "agreed"),
        ("625%", "Leverage proxy", "Total principal / EBITDA", "agreed"),
        ("625", "Leverage proxy", "Total principal / EBITDA x 100", "agreed"),
        ("625", "Principal as % of EBITDA", "Total principal / EBITDA", "agreed"),
        ("625", "Principal per cent of EBITDA", "2,500 / 400", "agreed"),
        ("625", "Coverage proxy", "Adjusted EBITDA / cash interest", "disagreed"),
        ("625", "Pro forma principal / EBITDA", "2,500 / 400", "disagreed"),
        ("625", "Proxy", "Gross borrowings divided by adj. EBITDA", "disagreed"),
        ("625", "Proxy", "Net debt over EBITDA", "disagreed"),
        ("625", "Free cash flow to debt", "FCF / total debt", "agreed"),
        ("625", "Cost of debt", "Cash interest / total debt", "agreed"),
        ("625", "Interest burden", "Interest on debt / EBITDA", "agreed"),
        ("625", "EBITDA margin", "EBITDA / Revenue", "agreed"),
    ],
)
def test_only_a_leverage_or_coverage_quotient_loses_the_bare_percent(
    stated: str, name: str, formula: str, status: str
) -> None:
    (found,) = [o for o in ms.run("CP-1", _cp1(stated, name, formula)) if o.register == "T4.9"]
    assert found.status == status, found.reason
