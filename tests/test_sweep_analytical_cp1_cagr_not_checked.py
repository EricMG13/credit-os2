"""ANALYTICAL-Q-004: an annualised T4.9 growth Formula is not a one-period quotient.

SYNTHETIC handoffs. Expected values are hand arithmetic: (2,250 / 1,900)^(1/3) - 1 = 5.8%, whereas
the one-period reading 2,250 / 1,900 - 1 = 18.4%; 2,250 / 2,100 - 1 = 7.14%. Oracle:
docs/rulings/2026-11-15-method-script-checks.md (a Formula that is not a plain quotient is
"not checked", never a disagreement).
"""

import pytest
from test_method_scripts import cp1

from deploy_workflow import method_scripts as ms


def row(name, formula, n, d, stated):
    (out,) = [
        o for o in ms.run("CP-1", cp1({name: (formula, n, d, stated)})) if o.figure.startswith(name)
    ]
    return out


@pytest.mark.parametrize(
    "formula",
    [
        "(FY2024 / FY2021)^(1/3) - 1",
        "(FY2024 / FY2021)**(1/3) - 1",
        "FY2024 / FY2021 annualised - 1",
        "FY2024 / FY2021 annualized - 1",
        "CAGR: FY2024 / FY2021 - 1",
        "FY2024 / FY2021 per annum - 1",
        "(FY2024/FY2021)**0.333 - 1",
        "(FY2024/FY2021)0.333 - 1",
        "(FY2024 / FY2021) .333 - 1",
        "compound annual growth: FY2024 / FY2021",
        "compounded annual growth: FY2024 / FY2021",
    ],
)
def test_annualised_growth_is_not_checked(formula):
    out = row("Revenue CAGR", formula, "2,250", "1,900", "5.8%")
    assert out.status == "not checked"
    assert "annualised" in out.reason


def test_plain_growth_keeps_its_verdicts():
    assert row("Revenue growth", "FY2024 / FY2023 - 1", "2,250", "2,100", "7.1%").status == "agreed"
    assert (
        row("Revenue growth", "FY2024 / FY2023 - 1", "2,250", "2,100", "9.0%").status == "disagreed"
    )


def test_reason_names_both_annualised_and_exponent_forms():
    out = row("Leverage", "Net debt / annualised EBITDA", "3,000", "1,000", "3.0x")
    assert out.status == "not checked"
    assert "annualised or exponent formula" in out.reason


def test_plain_quotient_is_still_checked():
    assert row("Leverage", "Net debt / EBITDA", "3,000", "1,000", "3.0x").status == "agreed"
