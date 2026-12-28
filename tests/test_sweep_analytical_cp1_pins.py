"""Q-057: CP-1D unequal-boundary guard and CP-1B negative-prior rule.

CP-1D NOTE: "`NONE` is reserved for a bridge with numeric equal boundaries and no adjustment
rows"; a bridge 100 -> 150 with no adjustment rows is therefore not a zero-add-back bridge.
CP-1B module docstring: "a prior below zero (a change on a negative base has more than one
convention)" is not checked.
"""

from test_method_scripts_cp1d import _table
from test_method_scripts_rest import T44_1B, T46_1B

from deploy_workflow import method_scripts as ms

_NONE_RESPONSE = (
    "## T1D.1\n\n| Add-Back ID | Description |\n| --- | --- |\n| NONE | none |\n\n"
    "## T1D.2\n\n| Add-Back ID | Assessment |\n| --- | --- |\n| NONE | none |"
)


def _bridge(opening: str, closing: str) -> str:
    return _table(
        "Chart data: EBITDA bridge",
        ("Step", "Amount", "Add-Back ID", "Reporting unit", "Basis and limitation"),
        (
            ("Reported EBITDA", opening, "Not applicable", "US$m", "x"),
            ("Adjusted EBITDA", closing, "Not applicable", "US$m", "x"),
        ),
        heading="###",
    )


def test_unequal_boundaries_with_a_none_row_are_not_checked() -> None:
    outcomes = ms.run("CP-1D", _NONE_RESPONSE, {"CP-1": _bridge("100", "150")})
    assert outcomes
    assert {o.status for o in outcomes} == {"not checked"}


def test_equal_boundaries_with_a_none_row_agree() -> None:
    outcomes = ms.run("CP-1D", _NONE_RESPONSE, {"CP-1": _bridge("100", "100")})
    assert outcomes
    assert {o.status for o in outcomes} == {"agreed"}


def test_infinite_equal_boundaries_do_not_establish_an_empty_bridge() -> None:
    outcomes = ms.run("CP-1D", _NONE_RESPONSE, {"CP-1": _bridge("Infinity", "Infinity")})
    assert outcomes
    assert {o.status for o in outcomes} == {"not checked"}


def _t46(*, prior: str, current: str, stated: str) -> str:
    table = T46_1B.format(revenue="7.1%", ebitda=stated, fcf="n.m.", margin="-2.6pp")
    return table.replace(
        "| EBITDA | YoY | 410 | 380 | -30 |", f"| EBITDA | YoY | {prior} | {current} | 100 |"
    )


def test_cp1b_negative_prior_is_not_checked_not_judged() -> None:
    # Module docstring: "a prior below zero (a change on a negative base has more than one
    # convention)" is not checked; -400 -> -300 stated 25.0% must not be agreed or disagreed.
    text = (
        "## Findings\n\n"
        + _t46(prior="-400", current="-300", stated="25.0%")
        + T44_1B.format(yoy="7.1%")
        + "## Gaps\n"
    )
    outcome = {(o.register, o.figure): o for o in ms.run("CP-1B", text)}[
        ("T4.6", "% Change: EBITDA")
    ]
    assert outcome.status == "not checked"
    assert "below zero" in outcome.reason
