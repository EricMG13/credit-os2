"""D961 answer key for CP-2G acceptance."""

import json
from dataclasses import replace
from decimal import Decimal
from hashlib import sha256

import pytest
from test_cp2g_downside_copy import WITH_MARKER
from test_cpos_forecast_review import written_forecast as shared_written_forecast
from test_cpos_launch import (
    _ROWS_SHOCK_NULL,
    DECLINE_ADVICE,
    FACILITY_ADVICE,
    FACILITY_ROW,
    OPERAND_END,
    PROOF_HANDOFFS,
    _downside_rows_replaced,
    _flat_interest_block,
    _replay,
    answer,
    good_task,
)
from test_cpos_periods import BASE, CP1
from test_cpos_scale import CP1_K, K, block_k, block_m
from test_qa_s6_rows import (
    CP2A,
    HEADING,
    MARKED,
    MARKER,
    T2DS3,
    UNMARKED,
    _ak29,
    _replace_once,
    _task,
)
from test_qa_s6_rows_mutants import NULL_ADVICE, edit_block

from deploy_workflow.handoff_contract import _checked_handoff
from deploy_workflow.owners import cpos_forecast
from deploy_workflow.owners.cpos_launch import _forecast_issues, checker
from deploy_workflow.owners.cpos_launch_tables import coverage_pin

written_forecast = shared_written_forecast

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
    "state revenue " + OPERAND_END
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
            "ebitda; if you cannot, state ebitda " + OPERAND_END
        ),
        (
            "Forecast inputs: CP-2G: base interest: no table cell of CP-1 is at row "
            "`Interest outflow`, period `FY2024`. Correct the row, period, column or amount of "
            "interest; if you cannot, state interest " + OPERAND_END
        ),
        (
            "Forecast inputs: CP-2G: base taxes: no table cell of CP-1 is at row `Tax remittance`, "
            "period `FY2024`. Correct the row, period, column or amount of taxes; if you cannot, "
            "state taxes " + OPERAND_END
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

    cp1 = _replace_once(cp1, "| (539) | USD millions |", "| (539) | USD thousands |")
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
            "column or amount of interest; if you cannot, state interest " + OPERAND_END
        ),
        REVENUE_ISSUE,
        (
            "Forecast inputs: CP-2G: base ebitda 3814 is not CP-1's cell at row "
            "`EBITDA (Reported)`, period `FY2024` (3,813). Correct the row, period, column or "
            "amount of ebitda; "
            "if you cannot, state ebitda " + OPERAND_END
        ),
        (
            "Forecast inputs: CP-2G: base taxes: row `Cash paid for income taxes, net of refunds` "
            "states its Unit as "
            "`USD thousands`, not the block's unit (USD millions, scale 1); state a reason "
            "instead of an amount. Correct the row, period, column or amount of taxes; if you "
            "cannot, state taxes " + OPERAND_END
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
            "period, column or amount of revenue; if you cannot, state revenue " + OPERAND_END
        ),
        (
            "Forecast inputs: CP-2G: base ebitda 8888 is not printed in CP-1. Correct the row, "
            "period, column or amount of ebitda; if you cannot, state ebitda " + OPERAND_END
        ),
    )


def _without_downside_rows(text):
    return "".join(line for line in text.splitlines(keepends=True) if " | Downside | " not in line)


def _drop_cases(block, *cases):
    if "forecast_lines" in block:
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
            "| FY2026 | Downside | 24306 / 2234.545980 | 0 | 87 | 1514.295000 | "
            "24219 / 3175.336625 | Not calculable: synthetic case |"
        ),
        (
            "| FY2027 | Downside | 24219 / 3175.336625 | 0 | 87 | 1508.767500 | "
            "24132 / 4277.213166 | Not calculable: synthetic case |"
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


def _null_driver_values(block):
    for group in ("base_drivers", "upside_drivers", "downside_drivers"):
        for driver in (block.get(group) or {}).values():
            driver["values"] = [None, None, None]
    block["scope_limits"] = ["The forecast inputs could not be supported."]


def _assert_decline_accepts(task, bad, refusal):
    retained_lines = edit_block(bad, _null_driver_values)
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
        "of the currency CP-1 reports its figures in. Correct the block; ",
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
        "operand; ",
    )


BLOCK_START = HEADING + "\n\n```json\n"
BLOCK_END = "\n```"


def _rewrite_proof_block(text, edit):
    """Replace only the fenced JSON, preserving the Coverage table below it."""
    _, payload_and_tail = text.split(BLOCK_START, 1)
    payload, _ = payload_and_tail.split(BLOCK_END, 1)
    block = json.loads(payload)
    edit(block)
    return _replace_once(
        text, BLOCK_START + payload + BLOCK_END, BLOCK_START + json.dumps(block) + BLOCK_END
    )


def _state_standalone_drivers(block, *, write_lines=True):
    # Keeping the reference margin and every other base driver makes the unshocked rows
    # and ratios equal the written Base figures. Keep a complete set of written-year lines.
    block["downside_drivers"] = {"ebitda_margin": block["base_drivers"]["ebitda_margin"]}
    if write_lines and "forecast_lines" in block:
        block["forecast_lines"] += [
            {**entry, "case": "DOWNSIDE_DRIVERS"}
            for entry in block["forecast_lines"]
            if entry["case"] == "REFERENCE"
        ]


@pytest.fixture
def full_proof(tmp_path):
    prepared, task, context = good_task(tmp_path, "CP-2G", "distressed_restructuring")
    handoffs = {name: (PROOF_HANDOFFS / f"{name}.md").read_bytes() for name in ("CP-1", "CP-2A")}
    context["handoffs"] = {
        name: {"sha256": sha256(raw).hexdigest()} for name, raw in handoffs.items()
    }
    envelope = answer(context, list(prepared.layout.routes))
    proof = (PROOF_HANDOFFS / "CP-2G.md").read_text(encoding="utf-8")
    route_tables = envelope[
        envelope.index("### Forward credit path") : envelope.index("### Confidence inputs")
    ]
    findings = proof.split("## Calculations", 1)[0]
    findings = _replace_once(
        findings, "### Confidence inputs", route_tables + "### Confidence inputs"
    )
    text = (
        envelope.split("## Findings", 1)[0]
        + findings
        + "## Calculations"
        + envelope.split("## Calculations", 1)[1]
    )
    pins = f"\n\n{coverage_pin('CP-2G')}.\n\n{MARKER}."
    check = checker(prepared.layout)

    def accept(text, *, legacy=False):
        instructions = pins if legacy else pins + "\n\nForecast lines contract R07 v1."
        pinned = replace(task, instructions=instructions.encode(), handoffs=handoffs)
        return _checked_handoff(pinned, text.encode(), check)

    assert accept(text) == ()
    return text, accept


def _coverage_ratios(text, *, keep_drivers=False, decline=False):
    before, coverage = text.split("### Coverage data\n", 1)
    base_ratios = {}
    for line in coverage.splitlines():
        if " (Base) | " in line:
            _, field, period, *_ = line.split("|")
            base_ratios[field, period] = line
    for line in coverage.splitlines():
        if " (Downside) | " in line and keep_drivers:
            _, field, period, *_ = line.split("|")
            base = base_ratios[field.replace("(Downside)", "(Base)"), period]
            coverage = _replace_once(coverage, line, base.replace("(Base)", "(Downside)", 1))
        elif " (Downside) | " in line or (decline and " (Base) | " in line):
            cells = line.split("|")
            cells[3] = " Not supplied: no forecast for this case "
            coverage = _replace_once(coverage, line, "|".join(cells))
    return before + "### Coverage data\n" + coverage


def _restated_downside_rows(text):
    base_rows = {}
    for line in text.splitlines():
        if line.startswith("| FY") and " | Base | " in line:
            base_rows[line.split("|", 2)[1]] = line
        if line.startswith("| FY") and " | Downside | " in line:
            base = base_rows[line.split("|", 2)[1]]
            text = _replace_once(text, line, base.replace(" | Base | ", " | Downside | ", 1))
    return text


def _null_shock_retry(text, *, keep_drivers, omit=None):
    def repair(block):
        block["downside_shock"] = None
        if omit != "DOWNSIDE":
            _drop_cases(block, "DOWNSIDE")
        if keep_drivers:
            _state_standalone_drivers(block, write_lines=omit != "DOWNSIDE_DRIVERS")
        else:
            block["downside_drivers"] = None
            if omit != "DOWNSIDE_DRIVERS":
                _drop_cases(block, "DOWNSIDE_DRIVERS")

    text = _rewrite_proof_block(text, repair)
    if omit != "T2H rows":
        text = _restated_downside_rows(text) if keep_drivers else _without_downside_rows(text)
    if omit != "Coverage ratios":
        text = _coverage_ratios(text, keep_drivers=keep_drivers)
    return text


@pytest.mark.parametrize("legacy", [False, True], ids=["written-lines", "older-block"])
@pytest.mark.parametrize("keep_drivers", [True, False], ids=["keep-drivers", "drop-drivers"])
def test_full_checker_accepts_both_literal_null_shock_repairs(full_proof, legacy, keep_drivers):
    text, accept = full_proof
    if not keep_drivers:
        text = _rewrite_proof_block(text, _state_standalone_drivers)
    if legacy:
        text = _rewrite_proof_block(text, lambda block: block.pop("forecast_lines"))
    assert accept(text, legacy=legacy) == ()
    repaired = _null_shock_retry(text, keep_drivers=keep_drivers)
    assert ('"forecast_lines"' in repaired) is not legacy
    assert accept(repaired, legacy=legacy) == ()


@pytest.mark.parametrize(
    ("keep_drivers", "omit", "expected"),
    [
        pytest.param(False, "DOWNSIDE", STALE_LINES, id="retained-shock-entries"),
        pytest.param(False, "DOWNSIDE_DRIVERS", STALE_LINES, id="retained-driver-entries"),
        pytest.param(True, "DOWNSIDE_DRIVERS", STALE_LINES, id="missing-driver-entries"),
        pytest.param(False, "T2H rows", STALE_ROWS, id="retained-rows"),
        pytest.param(
            True, "T2H rows", "FY2026 Downside FCF 67.20 against 132", id="unrestated-rows"
        ),
        pytest.param(
            False,
            "Coverage ratios",
            "the inputs block states no downside case; write `Not supplied: <reason>`",
            id="retained-ratios",
        ),
        pytest.param(
            True,
            "Coverage ratios",
            "`1.80` disagrees with the forecast calculated from your inputs block "
            "(case DOWNSIDE_DRIVERS): write `1.23`",
            id="unrestated-ratios",
        ),
    ],
)
def test_full_checker_refuses_each_omitted_null_shock_edit(
    full_proof, keep_drivers, omit, expected
):
    text, accept = full_proof
    if not keep_drivers:
        text = _rewrite_proof_block(text, _state_standalone_drivers)
    assert accept(text) == ()
    issues = accept(_null_shock_retry(text, keep_drivers=keep_drivers, omit=omit))
    assert any(expected in issue for issue in issues), issues


@pytest.mark.parametrize(
    ("malformed_scale", "problem"),
    [
        ('"scale": 1, "scale": 1,', "forecast inputs must not repeat a JSON key"),
        ('"scale": invalid,', "the forecast inputs block is not a bounded JSON object"),
    ],
    ids=["repeated-key", "invalid-json"],
)
def test_full_checker_accepts_literal_decline_from_malformed_json(
    full_proof, malformed_scale, problem
):
    text, accept = full_proof
    broken = _replace_once(text, '"scale": 1,', malformed_scale)

    def decline(block):
        _null_driver_values(block)
        del block["forecast_lines"]

    # Rewrite the fenced block as valid JSON with unique keys. Leave T2H and the rest
    # of the answer as written, and write a reasoned gap in every Coverage ratio cell.
    declined = _rewrite_proof_block(text, decline)
    assert accept(_coverage_ratios(declined, decline=True)) == ()
    issues = accept(broken)
    assert f"Forecast inputs: CP-2G: {problem}. Correct the block; " + DECLINE_ADVICE in issues


def _rewrite_proof_rows(text, section, edit):
    marker = f"\n### {section}"
    before, body = text.split(marker, 1)
    heading, table, after = body.split("\n\n", 2)
    header, rule, *rows = table.splitlines()
    restated = [
        "| " + " | ".join(edit([cell.strip() for cell in row.split("|")[1:-1]])) + " |"
        for row in rows
    ]
    table = "\n".join((header, rule, *restated))
    return f"{before}{marker}{heading}\n\n{table}\n\n{after}"


def _restate_missing_revenue(text, gap):
    def operating(row):
        row[2:8] = [gap] * 6
        return row

    def debt_and_cash(row):
        if row[0] != "FY2026":
            row[2] = row[2].split(" / ", 1)[0] + " / " + gap
        row[6] = row[6].split(" / ", 1)[0] + " / " + gap
        row[7] = gap
        return row

    def credit_metrics(row):
        row[2:5] = [gap] * 3
        return row

    text = _rewrite_proof_rows(text, "T2H.4", operating)
    text = _rewrite_proof_rows(text, "T2H.5", debt_and_cash)
    return _rewrite_proof_rows(text, "T2H.6", credit_metrics)


def test_full_checker_accepts_literal_missing_operand_repair(full_proof):
    text, accept = full_proof
    broken = _rewrite_proof_block(
        text, lambda block: block["base"]["revenue"].update(row="Sales turnover")
    )
    issues = accept(broken)

    def state_missing(block):
        block["base"]["revenue"] = {
            "amount": None,
            "reason": "No CP-1 cell could be identified for base revenue.",
        }

    missing = _rewrite_proof_block(broken, state_missing)
    restated_rows = _restate_missing_revenue(missing, "Not calculable: no base revenue")
    assert accept(_coverage_ratios(restated_rows, decline=True)) == ()
    stale_rows = accept(_coverage_ratios(missing, decline=True))
    assert any("T2H.4" in issue for issue in stale_rows), stale_rows
    stale_ratios = accept(restated_rows)
    assert any("Not supplied: <reason>" in issue for issue in stale_ratios), stale_ratios
    assert REVENUE_ISSUE.replace("FY2024", "FY2025") in issues


# A 6.50% coupon on opening debt of 600, 550 and 500 replaces the 6% driver.
# Deduct the extra interest from CFO and FCF and roll the cash difference forward.
# The downside applies the same 5% shock as the proof. Debt amortises 50 each year.
FACILITY_ROWS = {
    ("FY2026", "Base"): ("171.00", "129.00", "159.00", "39.00", "1.24", "8.08", "23.45%"),
    ("FY2027", "Base"): ("193.57", "149.89", "238.89", "35.75", "0.77", "9.47", "29.98%"),
    ("FY2028", "Base"): ("214.95", "169.96", "338.85", "32.50", "0.31", "11.07", "37.77%"),
    ("FY2026", "Downside"): ("106.05", "64.05", "94.05", "40.95", "1.81", "6.15", "11.65%"),
    ("FY2027", "Downside"): ("124.08", "80.40", "104.45", "37.54", "1.46", "7.21", "16.08%"),
    ("FY2028", "Downside"): ("141.34", "96.35", "130.80", "34.13", "1.11", "8.44", "21.41%"),
}


@pytest.fixture
def refused_facility(full_proof):
    text, accept = full_proof

    def state_facility(block):
        block["facilities"] = [
            {
                **FACILITY_ROW,
                "balance": "600",
                "fixed_rate_pct": "6.50",
                "annual_amortisation": "50",
            }
        ]
        block["downside_shock"]["rate_increase_base"] = "39.00"

    def operating(row):
        cfo, fcf, *_ = FACILITY_ROWS[row[0], row[1]]
        row[5], row[7] = cfo, fcf
        return row

    def debt_and_cash(row):
        year, case = row[:2]
        _, _, cash, interest, *_ = FACILITY_ROWS[year, case]
        if year != "FY2026":
            prior = f"FY{int(year[2:]) - 1}"
            row[2] = row[2].split(" / ", 1)[0] + " / " + FACILITY_ROWS[prior, case][2]
        row[5] = interest
        row[6] = row[6].split(" / ", 1)[0] + " / " + cash
        row[7] = f"{Decimal(cash) + 50:.2f}"
        return row

    def credit_metrics(row):
        _, _, _, _, leverage, cover, fcf_to_debt = FACILITY_ROWS[row[0], row[1]]
        row[2] = row[2].split(" / ", 1)[0] + f" / {leverage}x"
        row[3:5] = [f"{cover}x", fcf_to_debt]
        return row

    def coverage(row):
        field, case = row[0].removesuffix(")").split(" (")
        leverage, cover, _ = FACILITY_ROWS[row[1].removesuffix("E"), case][-3:]
        row[2] = leverage if field == "net leverage" else cover
        row[4] = "Synthetic facility forecast."
        return row

    broken = _rewrite_proof_block(text, state_facility)
    broken = _rewrite_proof_rows(broken, "T2H.4", operating)
    broken = _rewrite_proof_rows(broken, "T2H.5", debt_and_cash)
    broken = _rewrite_proof_rows(broken, "T2H.6", credit_metrics)
    broken = _rewrite_proof_rows(broken, "Coverage data", coverage)
    return text, broken, accept


def _null_facility_retry(text, broken, omit=None):
    # The proof writes the rows and Coverage ratios without the facility.
    restated_rows, restated_block = text.split(BLOCK_START, 1)
    stale_rows, stale_block = broken.split(BLOCK_START, 1)
    payload, stale_coverage = stale_block.split(BLOCK_END, 1)
    _, restated_coverage = restated_block.split(BLOCK_END, 1)
    rows = stale_rows if omit == "T2H rows" else restated_rows
    coverage = stale_coverage if omit == "Coverage ratios" else restated_coverage

    def repair(block):
        block["facilities"] = None
        if block["downside_shock"] is None:
            return
        if omit == "rate_increase_base":
            del block["downside_shock"]["rate_increase_base"]
        elif omit != "stale rate_increase_base":
            block["downside_shock"]["rate_increase_base"] = "36.00"  # 600 at 6%

    return _rewrite_proof_block(rows + BLOCK_START + payload + BLOCK_END + coverage, repair)


def test_full_checker_accepts_literal_null_facilities_repair(refused_facility):
    text, broken, accept = refused_facility
    assert accept(_null_facility_retry(text, broken)) == ()
    assert accept(broken) == (
        "Forecast inputs: CP-2G: facility Notes fixed_rate_pct 6.50% is not printed in CP-1. "
        + FACILITY_ADVICE,
    )


def test_full_checker_accepts_null_facilities_repair_without_a_downside_shock(refused_facility):
    text, broken, accept = refused_facility
    text = _null_shock_retry(text, keep_drivers=False)
    broken = _null_shock_retry(broken, keep_drivers=False)
    assert '"rate_increase_base"' not in broken
    (issue,) = accept(broken)
    assert issue.startswith(
        "Forecast inputs: CP-2G: facility Notes fixed_rate_pct 6.50% is not printed in CP-1. "
    )
    repaired = _null_facility_retry(text, broken)
    assert '"rate_increase_base"' not in repaired
    assert accept(repaired) == ()


@pytest.mark.parametrize(
    ("omit", "expected"),
    [
        ("T2H rows", "FY2026 Base FCF 129.00 against 132"),
        ("Coverage ratios", "`8.08` disagrees with the forecast calculated from your inputs block"),
        ("rate_increase_base", "`rate_increase_base` is not stated"),
        ("stale rate_increase_base", "`rate_increase_base` 39.00 differs"),
    ],
)
def test_full_checker_refuses_each_omitted_null_facilities_edit(refused_facility, omit, expected):
    text, broken, accept = refused_facility
    issues = accept(_null_facility_retry(text, broken, omit))
    assert any(expected in issue for issue in issues), issues
