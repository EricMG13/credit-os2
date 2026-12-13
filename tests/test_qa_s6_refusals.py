"""D961 answer key for CP-2G acceptance."""

import pytest
from test_cp2g_downside_copy import WITH_MARKER
from test_cpos_forecast_review import written_forecast as shared_written_forecast
from test_cpos_launch import (
    _ROWS_SHOCK_NULL,
    _downside_rows_replaced,
    _flat_interest_block,
    _replay,
)
from test_cpos_periods import BASE, CP1
from test_cpos_scale import CP1_K, K, block_k, block_m
from test_qa_s6_rows import CP2A, MARKED, T2DS3, UNMARKED, _ak29, _replace_once, _task
from test_qa_s6_rows_mutants import NULL_ADVICE, edit_block

from deploy_workflow.owners import cpos_forecast
from deploy_workflow.owners.cpos_launch import _forecast_issues

written_forecast = shared_written_forecast

DECLINE_ADVICE = "[null, null, null], omit `forecast_lines` and say why in scope_limits."
STALE_LINES = (
    "Forecast inputs: CP-2G: forecast inputs: (root): Value error, forecast_lines must contain "
    "exactly one entry per case and fiscal year."
)
STALE_ROWS = (
    "Forecast inputs: rows could not be checked: the block states no downside case, but "
    "T2H.4, T2H.5 or T2H.6 holds Downside figures. Correct T2H.4, T2H.5, T2H.6 or the inputs "
    "block so that every Base and Downside row is readable and follows the forecast."
)
REVENUE_PROBLEM = (
    "CP-2G: base revenue: no table cell of CP-1 is at row `Sales turnover`, period `FY2024`"
)
REVENUE_ISSUE = (
    "Forecast inputs: CP-2G: base revenue: no table cell of CP-1 is at row `Sales turnover`, "
    "period `FY2024`. Correct the row, period, column or amount of revenue; if you cannot, "
    "state revenue as missing: amount null, no row, period or column, and the reason."
)
LEGACY_SCENARIOS = (
    "## Findings\n\n<!-- table-id: T2DS.1 -->\n"
    "| Scenario ID | EBITDA decline s | Cash-interest increase k |\n"
    "| --- | --- | --- |\n"
    "| s02 | 0.2000 | 0.3420 |\n"
)
STRESS_INPUTS = CP2A.replace("0.2000 | 0.3420", "0 | 0.3420") + T2DS3.replace("1,554.0", "1,000.0")
UNREAD_STRESS_LIMIT = "The downside's interest was not checked against the stress case."


def _with_lines(text, written_forecast):
    """Reuse a complete written-year fixture, at each case and year the answer declares."""
    template = written_forecast["forecast_lines"][1]

    def add(block):
        cases = ["REFERENCE"]
        for key, case in (
            ("upside_drivers", "UPSIDE"),
            ("downside_drivers", "DOWNSIDE_DRIVERS"),
            ("downside_shock", "DOWNSIDE"),
        ):
            if block.get(key) is not None:
                cases.append(case)
        block["forecast_lines"] = [
            {**template, "case": case, "year": span["year"]}
            for case in cases
            for span in block["years"]
        ]

    return edit_block(text, add)


def _check(task, text):
    return _forecast_issues(task, text, require_lines=True)


def _first_problem(text, cp1, expected):
    with pytest.raises(ValueError) as parse_error:
        cpos_forecast.parse(text, cp1, require_lines=True)
    assert str(parse_error.value) == expected
    with pytest.raises(ValueError) as delivery_error:
        cpos_forecast.model_files(cp1.encode(), text.encode())
    assert str(delivery_error.value) == expected


def test_four_wrong_rows_are_reported_in_base_order(tmp_path, written_forecast):
    text, cp1 = _ak29()
    text = _with_lines(text, written_forecast)
    task = _task(tmp_path, MARKED, cp1)

    def wrong_rows(block):
        for key, label in (
            ("taxes", "Tax remittance"),
            ("interest", "Interest outflow"),
            ("ebitda", "Operating earnings"),
            ("revenue", "Sales turnover"),
        ):
            block["base"][key]["row"] = label

    bad = edit_block(text, wrong_rows)
    _first_problem(bad, cp1, REVENUE_PROBLEM)
    assert _check(task, text) == ()
    assert _check(task, bad) == (
        REVENUE_ISSUE,
        (
            "Forecast inputs: CP-2G: base ebitda: no table cell of CP-1 is at row "
            "`Operating earnings`, period `FY2024`. Correct the row, period, column or amount of "
            "ebitda; if you cannot, state ebitda as missing: amount null, no row, period or "
            "column, and the reason."
        ),
        (
            "Forecast inputs: CP-2G: base interest: no table cell of CP-1 is at row "
            "`Interest outflow`, period `FY2024`. Correct the row, period, column or amount of "
            "interest; if you cannot, state interest as missing: amount null, no row, period or "
            "column, and the reason."
        ),
        (
            "Forecast inputs: CP-2G: base taxes: no table cell of CP-1 is at row `Tax remittance`, "
            "period `FY2024`. Correct the row, period, column or amount of taxes; if you cannot, "
            "state taxes as missing: amount null, no row, period or column, and the reason."
        ),
    )


def test_one_wrong_operand_keeps_its_single_issue(tmp_path, written_forecast):
    text, cp1 = _ak29()
    text = _with_lines(text, written_forecast)
    bad = edit_block(text, lambda block: block["base"]["revenue"].update(row="Sales turnover"))
    assert _check(_task(tmp_path, MARKED, cp1), bad) == (REVENUE_ISSUE,)


def test_mixed_base_problems_follow_the_blocks_order(tmp_path, written_forecast):
    text, cp1 = _ak29()
    text = _with_lines(text, written_forecast)

    def mixed(block):
        base = block["base"]
        base["revenue"].update(row="Sales turnover", amount="9999")
        base["ebitda"]["amount"] = "3814"
        del base["interest"]["row"]
        block["base"] = {"interest": base.pop("interest"), **base}

    bad = edit_block(text, mixed)
    _first_problem(
        bad,
        cp1,
        "CP-2G: base interest must name the `row` label and either the `period` header or the "
        "`column` header it was read from",
    )
    assert _check(_task(tmp_path, MARKED, cp1), bad) == (
        (
            "Forecast inputs: CP-2G: base interest must name the `row` label and either the "
            "`period` header or the `column` header it was read from. Correct the row, period, "
            "column or amount of interest; if you cannot, state interest as missing: amount "
            "null, no row, period or column, and the reason."
        ),
        REVENUE_ISSUE,
        (
            "Forecast inputs: CP-2G: base ebitda 3814 is not CP-1's cell at row "
            "`EBITDA (Reported)`, period `FY2024` (3,813). Correct the row, period, column or "
            "amount of ebitda; "
            "if you cannot, state ebitda as missing: amount null, no row, period or column, "
            "and the reason."
        ),
    )


def test_unnamed_base_reports_both_unprinted_amounts(tmp_path, written_forecast):
    text, cp1 = _ak29()

    def unnamed(block):
        for cell in block["base"].values():
            del cell["row"], cell["period"]
        block["base"]["revenue"]["amount"] = "9999"
        block["base"]["ebitda"]["amount"] = "8888"

    bad = _with_lines(edit_block(text, unnamed), written_forecast)
    _first_problem(bad, cp1, "CP-2G: base revenue 9999 is not printed in CP-1")
    assert _check(_task(tmp_path, MARKED, cp1), bad) == (
        (
            "Forecast inputs: CP-2G: base revenue 9999 is not printed in CP-1. Correct the row, "
            "period, column or amount of revenue; if you cannot, state revenue as missing: amount "
            "null, no row, period or column, and the reason."
        ),
        (
            "Forecast inputs: CP-2G: base ebitda 8888 is not printed in CP-1. Correct the row, "
            "period, column or amount of ebitda; if you cannot, state ebitda as missing: amount "
            "null, no row, period or column, and the reason."
        ),
    )


def _without_downside_rows(text):
    return "".join(line for line in text.splitlines(keepends=True) if " | Downside | " not in line)


def _drop_cases(block, *cases):
    block["forecast_lines"] = [
        entry for entry in block["forecast_lines"] if entry["case"] not in cases
    ]


def _without_downside(block):
    block.update(downside_shock=None, downside_drivers=None)
    _drop_cases(block, "DOWNSIDE", "DOWNSIDE_DRIVERS")


def _null_only(task, text):
    changed = edit_block(text, lambda block: block.update(downside_shock=None))
    assert _check(task, changed)[0].startswith(STALE_LINES)
    return changed


def _ak29_zero_shock():
    """The shock changes no value, so keeping the same drivers keeps all written rows valid."""
    text, cp1 = _ak29()

    def zero(block):
        block["downside_shock"].update(ebitda_decline="0", rate_increase="0")
        block["downside_drivers"] = block["upside_drivers"]
        block["scope_limits"].insert(0, UNREAD_STRESS_LIMIT)

    text = _without_downside_rows(edit_block(text, zero))
    rows = []
    for line in text.splitlines(keepends=True):
        rows.append(line)
        if " | Upside | " in line:
            rows.append(line.replace(" | Upside | ", " | Downside | ", 1))
    return "".join(rows), cp1


@pytest.mark.parametrize(
    ("instructions", "cp2a", "refusal"),
    [
        pytest.param(
            WITH_MARKER,
            CP2A,
            "Forecast inputs: `downside_shock` (0 / 0) is not CP-2A's Downside row. Copy the row "
            "of CP-2A's table T2DS.1 whose `Designation` is `Downside` unchanged (EBITDA "
            "decline / cash-interest increase: 0.2000 / 0.3420), or set `downside_shock` to null.",
            id="copied-designated",
        ),
        pytest.param(
            UNMARKED,
            LEGACY_SCENARIOS,
            "Forecast inputs: `downside_shock` (0 / 0) is not a CP-2A scenario. It must copy one "
            "CP-2A scenario unchanged: `rate_increase` is that scenario's proportional increase "
            "in cash interest (0 to 1), never a yield change. CP-2A's table T2DS.1 states "
            "(EBITDA decline / cash-interest increase): 0.2000 / 0.3420. If you cannot copy "
            "one of them, set `downside_shock` to null.",
            id="copied-scenario",
        ),
        pytest.param(
            MARKED,
            LEGACY_SCENARIOS,
            "Forecast inputs: `ebitda_decline` 0 is not a CP-2A scenario. CP-2A's table T2DS.1 "
            "states these declines: 0.2000. Copy one or set `downside_shock` to null.",
            id="decline-without-designation",
        ),
        pytest.param(
            MARKED,
            STRESS_INPUTS,
            "Forecast inputs: applying `rate_increase` to your forecast's first-year cash "
            "interest gives 1,545.1, but CP-2A's stressed cash interest is 1,000.0. Restate "
            "`rate_increase` over your own `rate_increase_base` so that the product is CP-2A's "
            "figure. If that needs an increase below 0 or above 1, set `downside_shock` to null "
            "and state the downside in `downside_drivers`.",
            id="stressed-interest",
        ),
    ],
)
def test_null_shock_refusals_explain_both_retries(
    tmp_path, written_forecast, instructions, cp2a, refusal
):
    text, cp1 = _ak29_zero_shock()
    text = _with_lines(text, written_forecast)
    task = _task(tmp_path, instructions, cp1, cp2a)
    only_null = _null_only(task, text)
    assert _check(task, edit_block(only_null, lambda block: _drop_cases(block, "DOWNSIDE"))) == ()
    without_cases = edit_block(text, _without_downside)
    if instructions == MARKED:
        assert _check(task, without_cases) == (STALE_ROWS,)
    assert _check(task, _without_downside_rows(without_cases)) == ()
    assert _check(task, text) == (refusal + NULL_ADVICE,)


def test_no_forward_interest_refusal_explains_both_retries(tmp_path, written_forecast):
    text, cp1 = _ak29()

    def remove_debt(block):
        block["base"]["debt"] = {"amount": None, "reason": "Debt was not supplied"}
        block["facilities"] = None
        block["downside_drivers"] = None

    columns = {"T2H.4": (8,), "T2H.5": (6, 7), "T2H.6": (3, 4)}
    table = ""
    lines = []
    for line in edit_block(text, remove_debt).splitlines(keepends=True):
        if line.startswith("### "):
            table = line.split()[1]
        if table in columns and line.startswith("| FY"):
            cells = line.split("|")
            for index in columns[table]:
                cells[index] = " Not calculable "
            line = "|".join(cells)
        lines.append(line)
    text = _with_lines("".join(lines), written_forecast)
    task = _task(tmp_path, MARKED, cp1)
    only_null = _null_only(task, text)

    def standalone(block):
        block["downside_drivers"] = {
            "ebitda_margin": {**block["base_drivers"]["ebitda_margin"], "values": ["0.4322"] * 3}
        }
        _drop_cases(block, "DOWNSIDE")

    with_drivers = edit_block(only_null, standalone)
    assert _check(task, with_drivers)[0].startswith(STALE_LINES)
    assert _check(task, _with_lines(with_drivers, written_forecast)) == ()
    assert _check(task, _without_downside_rows(edit_block(text, _without_downside))) == ()
    refusal = (
        "the first forecast year's cash interest is not calculable: set `downside_shock` to null "
        "and state the downside in `downside_drivers`"
    )
    with pytest.raises(ValueError) as error:
        cpos_forecast.model_files(cp1.encode(), text.encode())
    assert str(error.value) == "the forecast is withheld: " + refusal
    assert _check(task, text) == ("Forecast inputs: " + refusal + "." + NULL_ADVICE,)


def test_net_leverage_refusal_explains_both_retries(written_forecast):
    task, text = _replay()
    text = _with_lines(text, written_forecast)
    _null_only(task, text)
    standalone = _flat_interest_block(
        text, ["0.0625", "0.0627", "0.0629"], shock=False, margin=True
    )
    repaired = _with_lines(_downside_rows_replaced(standalone, _ROWS_SHOCK_NULL), written_forecast)
    assert _check(task, repaired) == ()
    assert _check(task, _without_downside_rows(edit_block(text, _without_downside))) == ()
    assert _check(task, text) == (
        "Forecast inputs: the downside net leverage in the credit metrics table (T2H.6) differs "
        "from the one Python computes from your block: FY2025 6.66x against 6.8089x, FY2026 "
        "6.01x against 6.2851x, FY2027 5.43x against 5.8170x. The reader is shown Python's "
        "figures, so the downside rows of T2H.4, T2H.5 and T2H.6 must all follow the path "
        "Python computes; "
        "restating T2H.6 alone is sent back again. `downside_shock` is applied on top of "
        "`downside_drivers`: it lowers EBITDA by `ebitda_decline` and raises cash interest by "
        "`rate_increase`. To hold cash interest flat, state `downside_drivers.interest_rate` "
        "before the shock (each year's flat interest divided by that year's opening debt and "
        "by 1 + `rate_increase`), or set `downside_shock` to null and state the whole downside "
        "case in `downside_drivers` (its `ebitda_margin` and `interest_rate`); then restate the "
        "downside rows of T2H.4, T2H.5 and T2H.6 so that they follow the block. If you cannot, set "
        "`downside_shock` and `downside_drivers` to null and remove the downside rows."
        + NULL_ADVICE,
    )


def test_null_shock_advice_with_existing_drivers_and_a_nonzero_shock(tmp_path, written_forecast):
    text, cp1 = _ak29()
    text = edit_block(text, lambda block: block["scope_limits"].insert(0, UNREAD_STRESS_LIMIT))
    text = _with_lines(text, written_forecast)
    task = _task(tmp_path, MARKED, cp1, LEGACY_SCENARIOS)
    only_null = _null_only(task, text)
    stated_drivers = edit_block(only_null, lambda block: _drop_cases(block, "DOWNSIDE"))
    (stale_rows_issue,) = _check(task, stated_drivers)
    assert stale_rows_issue.startswith("Forecast inputs: rows differ from the forecast")
    for field in ("FCF", "interest", "coverage"):
        assert f"FY2025 Downside {field}" in stale_rows_issue

    # Grow 7,940 by -4%, 1% and 3%, with 48.02% margin and 3% capex. Subtract tax and
    # working capital at 13%, 12% and 11% of revenue, and interest on opening facility
    # balances plus the unallocated 91 at 6%. Roll cash from 6,261 with FCF less debt
    # repayments of 574, 87 and 87 and FY2025 dividends of 4,348. Ratios use closing
    # debt and cash for leverage, interest for coverage and closing debt for FCF/debt.
    restated_rows = (
        (
            "| FY2025 | Downside | 7622.400000 | 3660.276480 | 48.020% | "
            "1124.217980 | 228.672000 | 895.545980 | Synthetic |"
        ),
        (
            "| FY2026 | Downside | 7698.624000 | 3696.879245 | 48.020% | "
            "1258.749365 | 230.958720 | 1027.790645 | Synthetic |"
        ),
        (
            "| FY2027 | Downside | 7929.582720 | 3807.785622 | 48.020% | "
            "1426.764023 | 237.887482 | 1188.876541 | Synthetic |"
        ),
        (
            "| FY2025 | Downside | 24880 / 6261 | 0 | 574 | 1545.146500 | 24306 / 2234.545980 | "
            "Not calculable: synthetic case |"
        ),
        (
            "| FY2026 | Downside | 24306 / 2234.545980 | 0 | 87 | 1514.295000 | 24219 / 3175.336625 | "
            "Not calculable: synthetic case |"
        ),
        (
            "| FY2027 | Downside | 24219 / 3175.336625 | 0 | 87 | 1508.767500 | 24132 / 4277.213166 | "
            "Not calculable: synthetic case |"
        ),
        (
            "| FY2025 | Downside | 6.640482x / 6.029996x | 2.368886x | 3.684465% | "
            "Not calculable: synthetic case | Synthetic |"
        ),
        (
            "| FY2026 | Downside | 6.551201x / 5.692278x | 2.441320x | 4.243737% | "
            "Not calculable: synthetic case | Synthetic |"
        ),
        (
            "| FY2027 | Downside | 6.337542x / 5.214261x | 2.523772x | 4.926556% | "
            "Not calculable: synthetic case | Synthetic |"
        ),
    )
    shocked_rows = (line for line in stated_drivers.splitlines() if " | Downside | " in line)
    repaired = stated_drivers
    for shocked, restated in zip(shocked_rows, restated_rows, strict=True):
        repaired = _replace_once(repaired, shocked, restated)
    assert _check(task, repaired) == ()
    assert _check(task, text) == (
        "Forecast inputs: `ebitda_decline` 0.1000 is not a CP-2A scenario. CP-2A's table T2DS.1 "
        "states these declines: 0.2000. Copy one or set `downside_shock` to null." + NULL_ADVICE,
    )


def _assert_decline_accepts(task, bad, refusal):
    def decline(block):
        for group in ("base_drivers", "upside_drivers", "downside_drivers"):
            for driver in (block.get(group) or {}).values():
                driver["values"] = [None, None, None]
        block["scope_limits"] = ["The forecast inputs could not be supported."]

    retained_lines = edit_block(bad, decline)
    assert _check(task, retained_lines)[0].startswith(
        "Forecast inputs: CP-2G: omit `forecast_lines` when declining to forecast."
    )
    declined = edit_block(retained_lines, lambda block: block.pop("forecast_lines"))
    assert _check(task, declined) == ()
    assert _check(task, bad) == (refusal + DECLINE_ADVICE,)


def test_general_fallback_names_the_omission_needed_to_decline(tmp_path, written_forecast):
    text, cp1 = _ak29()
    bad = _with_lines(
        edit_block(text, lambda block: block.update(currency="EUR")), written_forecast
    )
    _assert_decline_accepts(
        _task(tmp_path, MARKED, cp1),
        bad,
        "Forecast inputs: CP-1 nowhere names `EUR`: state `currency` as the three-letter code "
        "of the currency CP-1 reports its figures in. Correct the block; if you cannot, set every "
        "driver's values to ",
    )


@pytest.mark.parametrize("scale", [1, 1000], ids=["millions", "thousands"])
def test_name_the_cells_fallback_names_the_omission_needed_to_decline(
    tmp_path, written_forecast, scale
):
    if scale == 1:
        block, amounts, cp1 = block_m, BASE, CP1
        problem = (
            "a block must name the row and period of every base flow operand that has an amount."
        )
    else:
        block, amounts, cp1 = block_k, K, CP1_K
        problem = (
            "a block at scale 1000 must name the row and period of every base operand that has "
            "an amount."
        )
    cp1 += "\nThe reporting currency is USD."
    base = {key: {"amount": amount, "reason": None} for key, amount in amounts.items()}
    bad = _with_lines(block(base=base, scale=scale, currency="USD"), written_forecast)
    _assert_decline_accepts(
        _task(tmp_path, UNMARKED, cp1),
        bad,
        f"Forecast inputs: CP-2G: {problem} Name the row and the period or column of each base "
        "operand; if you cannot, set every driver's values to ",
    )
