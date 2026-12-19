"""Q-058: CP-1B edge pins (method_scripts_cp1b), expected values worked by hand.

SYNTHETIC, USD m. EBITDA 410 -> 380: 380 / 410 - 1 = -7.317% (stated -7.3%). The quotient's
rounding slack is (0.5 + 380 / 410 x 0.5) / 410 = 0.0023498, i.e. 0.23498 percent; with the
stated figure's one-decimal step of 0.1 the tolerance is 0.33498 percent.
"""

import pytest
from test_method_scripts_rest import T44_1B, T46_1B

from deploy_workflow import method_scripts as ms

_EBITDA = ("T4.6", "% Change: EBITDA")
_MISSING = "a prior or current value is not stated (missing, not zero)"


def _t46(*, prior: str = "410", current: str = "380", stated: str = "-7.3%") -> str:
    table = T46_1B.format(revenue="7.1%", ebitda=stated, fcf="n.m.", margin="-2.6pp")
    return table.replace(
        "| EBITDA | YoY | 410 | 380 | -30 |", f"| EBITDA | YoY | {prior} | {current} | -30 |"
    )


def _run(t46: str, t44: str | None = None, *, fy_pairs: bool = False):
    t44 = T44_1B.format(yoy="7.1%") if t44 is None else t44
    text = f"## Findings\n\n{t46}{t44}## Gaps\n"
    return ms.run("CP-1B", text, fy_pairs=fy_pairs)


def _by(outcomes):
    return {(o.register, o.figure): o for o in outcomes}


@pytest.mark.parametrize("prior", ["", "—", "none", "n/a", "Not applicable", "n.m."])
def test_unstated_prior_is_missing_not_zero(prior: str) -> None:
    outcome = _by(_run(_t46(prior=prior)))[_EBITDA]
    assert (outcome.status, outcome.reason) == ("not checked", _MISSING)


@pytest.mark.parametrize("stated", ["(7.3)", "-7.3", "(7.5)"])
def test_bare_figure_above_one_is_read_as_a_percent(stated: str) -> None:
    # A bare 7.3 above 1 is 7.3%; the parentheses or minus make it the accounting negative.
    assert _by(_run(_t46(stated=stated)))[_EBITDA].status == "agreed"


def test_bare_positive_figure_has_the_wrong_sign() -> None:
    assert _by(_run(_t46(stated="7.3")))[_EBITDA].status == "disagreed"


def test_tolerance_carries_the_priors_rounding_half() -> None:
    outcome = _by(_run(_t46()))[_EBITDA]
    assert outcome.tolerance == pytest.approx(0.1 + 100 * (0.5 + 380 / 410 * 0.5) / 410)


def test_t44_without_a_line_item_column_is_not_checked() -> None:
    t44 = T44_1B.format(yoy="7.1%").replace("| Line Item |", "| Item |")
    outcomes = [o for o in _run(_t46(), t44) if o.register == "T4.4"]
    assert [o.status for o in outcomes] == ["not checked"]
    assert "Line Item" in outcomes[0].reason


def test_t44_uses_the_latest_pair_when_two_fiscal_kinds_pair() -> None:
    # FY 100 -> 150 is +50%; CY 200 -> 220 is +10.0%. The CY columns are the later ones.
    t44 = (
        "### T4.4 - Performance table\n\n"
        "| Line Item | FY2023 | FY2024 | CY2023 | CY2024 | YoY Change (%) | Analyst Note |\n"
        "|---|---|---|---|---|---|---|\n"
        "| Revenue | 100 | 150 | 200 | 220 | 10.0% | x |\n\n"
    )
    outcomes = _by(_run(_t46(), t44, fy_pairs=True))
    assert outcomes[("T4.4", "% Change: Revenue")].status == "agreed"
