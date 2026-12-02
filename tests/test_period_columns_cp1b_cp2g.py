"""Answer key for CP-1B's T4.4 fiscal-year pairing and CP-2G's period sentence (S7-T7a, G-28).

The API this file specifies (it exists after S7-T7; until then this file fails):

- `method_scripts_cp1b.PERIOD_COLUMNS_PIN == "Period columns contract G28 v1"`, inside `CP1B_NOTE`.
  The note says T4.4's YoY column is the fiscal-year pair and that quarter and LTM comparisons go in
  T4.6 and `Chart data: prior and current results`.
- `method_scripts.run(module, text, upstream=None, *, fy_pairs=False)` and
  `method_scripts.issues(module, text, upstream=None, *, fy_pairs=False)` take the keyword
  `fy_pairs`; `method_scripts_cp1b._t44(..., fy_pairs=False)` is the layer below. With
  `fy_pairs=True` T4.4's year-earlier pair is the fiscal-year pair (FY columns) whenever one exists,
  and the refusal "more than one period kind with a year-earlier column" stands only when there is
  no fiscal-year pair. With `fy_pairs=False` (instructions without the pin: retained and resumed
  answers) today's behaviour stands.
- The launcher (`cpos_launch._method_issues`) passes `fy_pairs=True` only when the pin is in the
  instructions before METHOD_MARK. Building a CP-1B HandoffTask is impractical, so the wiring is
  left to T7's own tests; this file asserts at the `method_scripts` level.
- CP-2G: `FORECAST_BLOCK` (`cpos_launch_prompts.py`, CP-2G's instruction) gains
  a sentence that flows stay under the fiscal-year column. No change to the flow rule.

Every expected value is hand-worked: 1100 / 1000 - 1 = 10.0%; 300 / 250 - 1 = 20.0%;
1210 / 1100 - 1 = 10.0%. The "pinned old behaviour" values were recorded by running the code as it
stood before S7-T7 (HEAD 520a0ed1) once.
"""

import pytest
from test_cpos_launch import forecast_block
from test_cpos_periods import BASE, CP1, NAMED

from deploy_workflow import method_scripts as ms
from deploy_workflow import method_scripts_cp1b
from deploy_workflow.owners import cpos_launch_prompts
from deploy_workflow.owners.cpos_forecast import parse

OLD_MESSAGE = "T4.4 has more than one period kind with a year-earlier column"


def t44(columns: list[str], values: list[str], yoy: str) -> str:
    """A T4.6-less CP-1B body: only T4.4, one Revenue row (no Net Income row)."""
    head = " | ".join(columns)
    rule = "|".join("---" for _ in range(len(columns) + 3))
    row = " | ".join(values)
    table = (
        f"### T4.4 - Performance table\n\n| Line Item | {head} | YoY Change (Abs) | YoY Change (%) "
        f"| Analyst Note |\n|{rule}|\n| Revenue | {row} | n.m. | {yoy} | Note. |\n\n"
    )
    return f"## Findings\n\n{table}## Gaps\n"


def fy_and_quarters(yoy: str) -> str:
    return t44(["FY2023", "FY2024", "Q1 2024", "Q1 2025"], ["1000", "1100", "250", "300"], yoy)


def keyword(fy_pairs: bool) -> dict[str, bool]:
    """No keyword stands for fy_pairs=False, so the pinned old-behaviour cases run today."""
    return {"fy_pairs": True} if fy_pairs else {}


def t44_outcomes(text: str, *, fy_pairs: bool):
    return [o for o in ms.run("CP-1B", text, **keyword(fy_pairs)) if o.register == "T4.4"]


def t44_issues(text: str, *, fy_pairs: bool) -> tuple[str, ...]:
    return tuple(i for i in ms.issues("CP-1B", text, **keyword(fy_pairs)) if "T4.4" in i)


# ----------------------------------------------------------------- CP-1B, T4.4 with fy_pairs=True


def test_the_fy_pair_governs_when_a_quarter_pair_is_also_present():
    text = fy_and_quarters("10.0%")  # 1100 / 1000 - 1
    assert t44_issues(text, fy_pairs=True) == ()
    (outcome,) = t44_outcomes(text, fy_pairs=True)
    assert outcome.figure == "% Change: Revenue" and outcome.status == "agreed"


def test_the_quarter_pair_percentage_is_refused_against_the_fy_pair():
    (issue,) = t44_issues(fy_and_quarters("20.0%"), fy_pairs=True)  # 300 / 250 - 1
    assert "`% Change: Revenue`" in issue


def test_pinned_old_behaviour_without_the_pin_the_quarter_pair_is_the_one_checked():
    # Recorded by running today's code once (before S7-T7): the latest year is 2025, only Q1 pairs
    # there, so the quarter pair governs: the FY pair's 10.0% is sent back, 20.0% agrees.
    (issue,) = t44_issues(fy_and_quarters("10.0%"), fy_pairs=False)
    assert "`% Change: Revenue`" in issue and "recomputes 20 %" in issue
    assert t44_issues(fy_and_quarters("20.0%"), fy_pairs=False) == ()


def test_pinned_old_behaviour_a_wrong_fy_yoy_is_not_seen_when_the_quarter_has_no_pair():
    # Recorded: FY2023/FY2024 + Q4 2024/Q1 2025 has no pair at the latest year (2025); no issue.
    columns, values = ["FY2023", "FY2024", "Q4 2024", "Q1 2025"], ["1000", "1100", "280", "300"]
    assert t44_issues(t44(columns, values, "15.0%"), fy_pairs=False) == ()


def test_the_fy_check_still_runs_when_the_quarter_has_no_year_earlier_column():
    columns, values = ["FY2023", "FY2024", "Q4 2024", "Q1 2025"], ["1000", "1100", "280", "300"]
    (issue,) = t44_issues(t44(columns, values, "15.0%"), fy_pairs=True)
    assert "`% Change: Revenue`" in issue
    assert t44_issues(t44(columns, values, "10.0%"), fy_pairs=True) == ()


def test_the_fy_pair_of_the_latest_year_governs_with_quarters_of_both_years():
    columns = ["FY2024", "FY2025", "Q1 2024", "Q1 2025"]
    values = ["1100", "1210", "250", "300"]
    assert t44_issues(t44(columns, values, "10.0%"), fy_pairs=True) == ()  # 1210 / 1100 - 1
    assert t44_issues(t44(columns, values, "20.0%"), fy_pairs=True) != ()


@pytest.mark.parametrize("fy_pairs", [False, True])
def test_no_fy_and_two_kinds_is_still_refused_with_the_existing_message(fy_pairs):
    text = t44(["Q3 2024", "Q3 2025", "9M 2024", "9M 2025"], ["200", "220", "600", "690"], "10.0%")
    (outcome,) = t44_outcomes(text, fy_pairs=fy_pairs)
    assert outcome.status == "not checked" and OLD_MESSAGE in outcome.reason


# ------------------------------------------------------------------------- CP-1B instruction note


def test_the_note_carries_the_pin_and_says_what_the_yoy_column_is():
    assert method_scripts_cp1b.PERIOD_COLUMNS_PIN == "Period columns contract G28 v1"
    note = method_scripts_cp1b.CP1B_NOTE
    assert method_scripts_cp1b.PERIOD_COLUMNS_PIN in note
    assert "fiscal-year" in note and "YoY" in note
    assert "T4.6" in note and "Chart data: prior and current results" in note
    assert ms.NOTES["CP-1B"] == note


# ------------------------------------------------------------------------------------------ CP-2G


def named_base(amounts):
    return {
        k: {"amount": v, "reason": None, "row": NAMED[k][0], "period": NAMED[k][1]}
        for k, v in amounts.items()
    }


def flows_under(**periods):
    base = named_base(BASE)
    for key, period in periods.items():
        base[key] = {**base[key], "period": period}
    return base


def test_a_quarter_end_balance_passes():
    base = flows_under(debt="9M 2025", cash="9M 2025")
    base["debt"]["amount"], base["cash"]["amount"] = "590", "120"
    assert parse(forecast_block(base=base), CP1).base["debt"].amount == "590"


def test_a_quarter_flow_is_refused_with_todays_message():
    base = flows_under(revenue="Q3 2025")
    base["revenue"]["amount"] = "270"
    with pytest.raises(ValueError, match=r"base revenue is named under `Q3 2025`.*twelve months"):
        parse(forecast_block(base=base), CP1)


def test_the_forecast_instruction_says_flows_stay_under_the_fiscal_year_column():
    # CP-2G's instruction is cpos_launch_prompts.FORECAST_BLOCK (cpos_launch sends it to CP-2G).
    assert "fiscal-year column" in cpos_launch_prompts.FORECAST_BLOCK
