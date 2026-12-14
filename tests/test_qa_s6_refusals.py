"""Full-checker answer key for the S6f forecast refusal repairs."""

import json
from dataclasses import replace
from decimal import Decimal
from hashlib import sha256

import pytest
from test_cp2g_downside_copy import MARKER as COPY_MARKER
from test_cpos_launch import (
    DECLINE_ADVICE,
    FACILITY_ADVICE,
    FACILITY_ROW,
    FORECAST_FOLLOW_ON,
    OPERAND_END,
    PROOF_HANDOFFS,
    answer,
    good_task,
)
from test_qa_s6_rows import CP2A, HEADING, MARKER, T2DS3, _replace_once

from deploy_workflow.handoff_contract import _checked_handoff
from deploy_workflow.owners.cpos_launch import checker
from deploy_workflow.owners.cpos_launch_tables import coverage_pin

DEFERRED = (
    "CP-2G `### Coverage data`: the forecast periods and ratios were not checked "
    "because the inputs block is refused: align them with the corrected block."
)
DECLINE = "Correct the block; " + DECLINE_ADVICE
NO_INTEREST = (
    "Forecast inputs: the first forecast year's cash interest is not calculable: "
    "set `downside_shock` to null."
)


def _assert_forecast_reply(issues, *findings):
    assert issues[-1:] == (FORECAST_FOLLOW_ON,), issues
    assert issues.count(FORECAST_FOLLOW_ON) == 1
    for finding in findings:
        assert any(finding in issue for issue in issues[:-1]), issues


def _drop_cases(block, *cases):
    if "forecast_lines" in block:
        block["forecast_lines"] = [
            entry for entry in block["forecast_lines"] if entry["case"] not in cases
        ]


def _without_downside_rows(text):
    return "".join(line for line in text.splitlines(keepends=True) if " | Downside | " not in line)


def _stress_inputs(stated, *, decline="0.2000"):
    scenarios = CP2A.replace("0.2000 | 0.3420", f"{decline} | 0.0500")
    return scenarios + T2DS3.replace("1,525.1 | 1,554.0", f"36.00 | {stated}")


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
    if block.get("downside_drivers") is not None:
        return
    block["downside_drivers"] = {"ebitda_margin": block["base_drivers"]["ebitda_margin"]}
    if write_lines and "forecast_lines" in block:
        block["forecast_lines"] += [
            {**entry, "case": "DOWNSIDE_DRIVERS"}
            for entry in block["forecast_lines"]
            if entry["case"] == "REFERENCE"
        ]


@pytest.fixture
def full_proof(tmp_path):
    return _proof(tmp_path)


def _proof(tmp_path, cp2a=None, *, copy_contract=False):
    prepared, task, context = good_task(tmp_path, "CP-2G", "distressed_restructuring")
    handoffs = {name: (PROOF_HANDOFFS / f"{name}.md").read_bytes() for name in ("CP-1", "CP-2A")}
    if cp2a is not None:
        handoffs["CP-2A"] = cp2a.encode()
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
    marker = COPY_MARKER if copy_contract else MARKER
    pins = f"\n\n{coverage_pin('CP-2G')}.\n\n{marker}."
    check = checker(prepared.layout)

    def accept(text, *, legacy=False):
        instructions = pins if legacy else pins + "\n\nForecast lines contract R07 v1."
        pinned = replace(task, instructions=instructions.encode(), handoffs=handoffs)
        return _checked_handoff(pinned, text.encode(), check)

    return text, accept


def _coverage_ratios(text, *, keep_drivers=False, decline=False):
    before, coverage = text.split("### Coverage data\n", 1)
    base_ratios = {}
    for line in coverage.splitlines():
        if " (Base) | " in line:
            _, field, period, *_ = line.split("|")
            base_ratios[field, period] = line.split("|")[3]
    for line in coverage.splitlines():
        if " (Downside) | " in line and keep_drivers:
            _, field, period, *_ = line.split("|")
            cells = line.split("|")
            cells[3] = base_ratios[field.replace("(Downside)", "(Base)"), period]
            coverage = _replace_once(coverage, line, "|".join(cells))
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


def _rewrite_proof_rows(text, section, edit, *, case=None):
    marker = f"\n### {section}"
    before, body = text.split(marker, 1)
    heading, table, after = body.split("\n\n", 2)
    header, rule, *rows = table.splitlines()
    restated = []
    for row in rows:
        cells = [cell.strip() for cell in row.split("|")[1:-1]]
        restated.append(
            "| " + " | ".join(edit(cells)) + " |" if case is None or cells[1] == case else row
        )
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


def _refused_facility(text):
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
        return row

    broken = _rewrite_proof_block(text, state_facility)
    broken = _rewrite_proof_rows(broken, "T2H.4", operating)
    broken = _rewrite_proof_rows(broken, "T2H.5", debt_and_cash)
    broken = _rewrite_proof_rows(broken, "T2H.6", credit_metrics)
    broken = _rewrite_proof_rows(broken, "Coverage data", coverage)
    return broken


def _change_amount(text, operand, amount):
    return _rewrite_proof_block(text, lambda block: block["base"][operand].update(amount=amount))


def test_wrong_cash_defers_coverage_figures_and_restoring_it_alone_passes(full_proof):
    text, accept = full_proof
    bad = _change_amount(text, "cash", "120")
    issues = accept(bad)
    assert accept(_change_amount(bad, "cash", "100")) == ()
    assert issues == (
        DEFERRED,
        "Forecast inputs: CP-2G: base cash 120 is not CP-1's cell at row "
        "`cash`, period `FY2025` (100). Correct the row, period, column or amount of cash; "
        "if you cannot, state cash " + OPERAND_END,
        FORECAST_FOLLOW_ON,
    )


def test_several_wrong_operands_share_one_last_follow_on(full_proof):
    text, accept = full_proof
    wrong = {"revenue": "1100", "ebitda": "400", "interest": "39", "cash": "120"}
    correct = {"revenue": "1000", "ebitda": "300", "interest": "36", "cash": "100"}

    def amounts(answer_text, values):
        def edit(block):
            for field, value in values.items():
                block["base"][field]["amount"] = value

        return _rewrite_proof_block(answer_text, edit)

    bad = amounts(text, wrong)
    issues = accept(bad)
    assert accept(amounts(bad, correct)) == ()
    assert issues[0] == DEFERRED
    operands = tuple(
        f"Forecast inputs: CP-2G: base {name} {amount} is not CP-1's cell at row "
        f"`{name}`, period `FY2025` ({correct[name]}). Correct the row, period, column or "
        f"amount of {name}; if you cannot, state {name} {OPERAND_END}"
        for name, amount in wrong.items()
    )
    assert issues == (DEFERRED, *operands, FORECAST_FOLLOW_ON)


def test_coverage_only_refusal_still_gives_the_replacement(full_proof):
    text, accept = full_proof
    row = "| net leverage (Base) | FY2026E | 1.23 |"
    wrong = row.replace("1.23", "1.17")
    bad = _replace_once(text, row, wrong)
    issues = accept(bad)
    assert accept(_replace_once(bad, wrong, row)) == ()
    guidance = (
        "CP-2G `### Coverage data`: `net leverage (Base)` for FY2026E: "
        "`1.17` disagrees with the forecast calculated from your inputs block (case REFERENCE): "
        "write `1.23`, the calculated value rounded half up to two decimal places, "
        "or correct the inputs block."
    )
    assert issues == (guidance,)


@pytest.mark.parametrize("legacy", [False, True], ids=["written-lines", "older-block"])
@pytest.mark.parametrize("keep_drivers", [True, False], ids=["keep-drivers", "drop-drivers"])
def test_null_shock_repairs_keep_upside_and_preserve_legacy_blocks(
    full_proof, legacy, keep_drivers
):
    text, accept = full_proof

    def add_upside(block):
        block["upside_drivers"] = block["base_drivers"]
        if legacy:
            del block["forecast_lines"]
        else:
            block["forecast_lines"] += [
                {**entry, "case": "UPSIDE"}
                for entry in block["forecast_lines"]
                if entry["case"] == "REFERENCE"
            ]
        if not keep_drivers:
            _state_standalone_drivers(block)

    text = _rewrite_proof_block(text, add_upside)
    assert accept(text, legacy=legacy) == ()
    bad = _rewrite_proof_block(
        text, lambda block: block["downside_shock"].update(ebitda_decline="0.10")
    )
    issues = accept(bad, legacy=legacy)
    retry = _null_shock_retry(bad, keep_drivers=keep_drivers)
    assert ('"forecast_lines"' in retry) is not legacy
    assert '"upside_drivers"' in retry
    assert ('"case": "UPSIDE"' in retry) is not legacy
    assert accept(retry, legacy=legacy) == ()
    _assert_forecast_reply(issues, "CP-2A's Downside row's", DEFERRED)


@pytest.mark.parametrize(
    ("keep_drivers", "omitted_edit", "finding"),
    [
        (
            False,
            "DOWNSIDE",
            "forecast_lines must contain exactly one entry per case and fiscal year",
        ),
        (
            False,
            "DOWNSIDE_DRIVERS",
            "forecast_lines must contain exactly one entry per case and fiscal year",
        ),
        (
            True,
            "DOWNSIDE_DRIVERS",
            "forecast_lines must contain exactly one entry per case and fiscal year",
        ),
        (
            False,
            "T2H rows",
            "the block states no downside case, but T2H.4, T2H.5 or T2H.6 holds Downside figures",
        ),
        (True, "T2H rows", "FY2026 Downside FCF 67.20 against 132"),
        (
            False,
            "Coverage ratios",
            "the inputs block states no downside case; write `Not supplied: <reason>`",
        ),
        (True, "Coverage ratios", "(case DOWNSIDE_DRIVERS): write `1.23`"),
    ],
)
def test_null_shock_omissions_still_refuse(full_proof, keep_drivers, omitted_edit, finding):
    text, accept = full_proof
    if not keep_drivers:
        text = _rewrite_proof_block(text, _state_standalone_drivers)
    bad = _null_shock_retry(text, keep_drivers=keep_drivers, omit=omitted_edit)
    issues = accept(bad)
    assert any(finding in issue for issue in issues), issues
    assert accept(_null_shock_retry(text, keep_drivers=keep_drivers)) == ()


def _decline(block):
    for group in ("base_drivers", "upside_drivers", "downside_drivers"):
        for driver in (block.get(group) or {}).values():
            driver["values"] = [None, None, None]
    block.update(downside_shock=None, scope_limits=["The forecast inputs could not be supported."])
    del block["forecast_lines"]


@pytest.mark.parametrize(
    ("malformed_scale", "problem"),
    [
        ('"scale": 1, "scale": 1,', "forecast inputs must not repeat a JSON key"),
        ('"scale": invalid,', "the forecast inputs block is not a bounded JSON object"),
    ],
    ids=["repeated-key", "invalid-json"],
)
def test_decline_rewrites_malformed_json(full_proof, malformed_scale, problem):
    text, accept = full_proof
    bad = _replace_once(text, '"scale": 1,', malformed_scale)
    issues = accept(bad)
    declined = _rewrite_proof_block(text, _decline)
    assert accept(_coverage_ratios(declined, decline=True)) == ()
    assert issues == (DEFERRED, f"Forecast inputs: CP-2G: {problem}. {DECLINE}", FORECAST_FOLLOW_ON)


def test_missing_revenue_restates_gaps(full_proof):
    text, accept = full_proof
    bad = _rewrite_proof_block(
        text, lambda block: block["base"]["revenue"].update(row="Sales turnover")
    )
    issues = accept(bad)

    def state_missing(block):
        block["base"]["revenue"] = {"amount": None, "reason": "No CP-1 revenue cell found."}

    missing = _rewrite_proof_block(bad, state_missing)
    restated = _restate_missing_revenue(missing, "Not calculable: no base revenue")
    assert accept(_coverage_ratios(restated, decline=True)) == ()
    _assert_forecast_reply(
        issues, "no table cell of CP-1 is at row `Sales turnover`, period `FY2025`"
    )


def _restate_missing_debt(text):
    gap = "Not calculable: no base debt"

    def operating(row):
        row[5] = row[7] = gap
        return row

    def debt_and_cash(row):
        row[2] = gap + " / " + (row[2].split(" / ")[1] if row[0] == "FY2026" else gap)
        row[5:8] = [gap] * 3
        return row

    def credit_metrics(row):
        row[2:5] = [gap] * 3
        return row

    text = _rewrite_proof_rows(text, "T2H.4", operating)
    text = _rewrite_proof_rows(text, "T2H.5", debt_and_cash)
    text = _rewrite_proof_rows(text, "T2H.6", credit_metrics)
    return _coverage_ratios(text, decline=True)


def _state_missing_debt(block):
    block["base"]["debt"] = {"amount": None, "reason": "No CP-1 debt cell could be identified."}


@pytest.mark.parametrize("keep_drivers", [True, False], ids=["keep-drivers", "drop-drivers"])
def test_wrong_debt_can_be_marked_missing_and_the_shock_removed(full_proof, keep_drivers):
    text, accept = full_proof
    bad = _change_amount(text, "debt", "500")
    issues = accept(bad)
    missing = _rewrite_proof_block(bad, _state_missing_debt)
    repaired = _null_shock_retry(missing, keep_drivers=keep_drivers)
    assert accept(_restate_missing_debt(repaired)) == ()
    _assert_forecast_reply(issues, "base debt 500 is not CP-1's cell", DEFERRED)


def test_correcting_debt_also_restates_the_shock_base(full_proof):
    text, accept = full_proof
    bad = _rewrite_proof_block(
        _change_amount(text, "debt", "500"),
        lambda block: block["downside_shock"].update(rate_increase_base="30.00"),
    )
    issues = accept(bad)
    repaired = _change_amount(bad, "debt", "600")
    assert any("`rate_increase_base` 30.00 differs" in item for item in accept(repaired))
    repaired = _rewrite_proof_block(
        repaired, lambda block: block["downside_shock"].update(rate_increase_base="36.00")
    )
    assert accept(repaired) == ()
    _assert_forecast_reply(issues, "base debt 500 is not CP-1's cell", DEFERRED)


@pytest.mark.parametrize(
    "cannot_calculate", [True, False], ids=["missing-debt", "shock-below-zero"]
)
def test_null_shock_settles_both_designated_decline_and_interest_refusals(
    tmp_path, cannot_calculate
):
    text, accept = _proof(tmp_path, _stress_inputs("30.00"))
    bad = _rewrite_proof_block(
        text, lambda block: block["downside_shock"].update(ebitda_decline="0")
    )
    if cannot_calculate:
        bad = _rewrite_proof_block(bad, _state_missing_debt)
    issues = accept(bad)
    repaired = _null_shock_retry(bad, keep_drivers=False)
    if cannot_calculate:
        repaired = _restate_missing_debt(repaired)
        interest_issue = NO_INTEREST
    else:
        interest_issue = (
            "Forecast inputs: applying `rate_increase` to your forecast's first-year cash "
            "interest gives 37.80, but CP-2A's stressed cash interest is 30.00. Restate "
            "`rate_increase` over your own `rate_increase_base` so that the product is CP-2A's "
            "figure. If that needs an increase below 0 or above 1, set `downside_shock` to null."
        )
    assert accept(repaired) == ()
    _assert_forecast_reply(issues, "CP-2A's Downside row's 0.2000", DEFERRED)
    assert interest_issue in issues
    assert sum(issue.startswith("CP-2G `### Coverage data`") for issue in issues) == 1


# Synthetic proof's revenue and debt path. For 25% EBITDA decline, subtract the existing
# stressed interest and 10% of revenue for tax/WC, then 4% for capex. For the 13.75% rate
# shock, use 20% EBITDA decline and apply interest to opening debt at 6% times 1.1375.
# Closing cash is prior cash plus FCF less 50 repayment and 20 dividends.
# EBITDA, margin, CFO, FCF, interest, closing cash, liquidity, gross/net leverage, cover, FCF/debt.
COPIED_DECLINE_ROWS = (
    "236.25 22.50 93.45 51.45 37.80 81.45 131.45 2.33 1.98 6.25 9.35",
    "253.89 23.25 110.04 66.36 34.65 77.81 127.81 1.97 1.66 7.33 13.27",
    "269.94 24.00 125.97 80.98 31.50 88.79 138.79 1.67 1.34 8.57 17.99",
)
RESTATED_STRESS_ROWS = (
    "252.00 24.00 106.05 64.05 40.95 94.05 144.05 2.18 1.81 6.15 11.65",
    "270.82 24.80 124.08 80.40 37.54 104.45 154.45 1.85 1.46 7.21 16.08",
    "287.94 25.60 141.34 96.35 34.13 130.80 180.80 1.56 1.11 8.44 21.41",
)


def _restated_shock_tables(text, rows):
    years = {f"FY{year}": row.split() for year, row in enumerate(rows, start=2026)}

    def operating(row):
        ebitda, margin, cfo, fcf, *_ = years[row[0]]
        row[3:6] = [ebitda, margin + "%", cfo]
        row[7] = fcf
        return row

    def debt_and_cash(row):
        year = row[0]
        interest, cash, liquidity = years[year][4:7]
        if year != "FY2026":
            prior_cash = years[f"FY{int(year[2:]) - 1}"][5]
            row[2] = row[2].split(" / ")[0] + f" / {prior_cash}"
        row[5] = interest
        row[6] = row[6].split(" / ")[0] + f" / {cash}"
        row[7] = liquidity
        return row

    def credit_metrics(row):
        gross, net, cover, fcf_debt = years[row[0]][7:]
        row[2:5] = [f"{gross}x / {net}x", cover + "x", fcf_debt + "%"]
        return row

    def coverage(row):
        if row[0].endswith("(Downside)"):
            net, cover = years[row[1].removesuffix("E")][8:10]
            row[2] = net if row[0].startswith("net leverage") else cover
        return row

    for section, edit in (
        ("T2H.4", operating),
        ("T2H.5", debt_and_cash),
        ("T2H.6", credit_metrics),
    ):
        text = _rewrite_proof_rows(text, section, edit, case="Downside")
    return _rewrite_proof_rows(text, "Coverage data", coverage)


@pytest.mark.parametrize("copy_contract", [False, True], ids=["rows-contract", "copy-contract"])
@pytest.mark.parametrize("designated", [True, False], ids=["designated", "not-designated"])
def test_copying_the_decline_restates_the_downside_tables_and_ratios(
    tmp_path, designated, copy_contract
):
    cp2a = _stress_inputs("37.80", decline="0.2500")
    if not designated:
        cp2a = cp2a.replace("| Downside |", "| Sensitivity |")
    bad, accept = _proof(tmp_path, cp2a, copy_contract=copy_contract)
    if copy_contract:
        bad = _rewrite_proof_block(bad, lambda block: block.pop("forecast_lines"))
    issues = accept(bad, legacy=copy_contract)
    copied = _rewrite_proof_block(
        bad, lambda block: block["downside_shock"].update(ebitda_decline="0.2500")
    )
    stale = accept(copied, legacy=copy_contract)
    assert any("Downside FCF" in item or "downside net leverage" in item for item in stale)
    assert accept(_restated_shock_tables(copied, COPIED_DECLINE_ROWS), legacy=copy_contract) == ()
    _assert_forecast_reply(issues, "0.2500")
    if copy_contract or not designated:
        assert issues[-2].endswith("set `downside_shock` to null.")


@pytest.mark.parametrize("stressed_interest", ["40.95", "80.00"], ids=["restate", "out-of-range"])
def test_null_facilities_repairs_both_shock_fields_or_removes_the_shock(
    tmp_path, stressed_interest
):
    text, accept = _proof(tmp_path, _stress_inputs(stressed_interest))
    bad = _refused_facility(text)
    issues = accept(bad)
    # Reuse the written Base rows and Coverage: null facilities restores the 6% driver.
    rows, _ = text.split(BLOCK_START, 1)
    _, stale_block = bad.split(BLOCK_START, 1)
    _, coverage = text.split(BLOCK_END + "\n\n### Coverage", 1)
    payload, _ = stale_block.split(BLOCK_END, 1)
    repaired = rows + BLOCK_START + payload + BLOCK_END + "\n\n### Coverage" + coverage

    def remove_facilities(block):
        block["facilities"] = None
        block["downside_shock"]["rate_increase_base"] = "36.00"

    repaired = _rewrite_proof_block(repaired, remove_facilities)
    if stressed_interest == "40.95":
        assert any(
            "gives 37.80, but CP-2A's stressed cash interest is 40.95" in item
            for item in accept(repaired)
        )
        repaired = _rewrite_proof_block(
            repaired, lambda block: block["downside_shock"].update(rate_increase="0.1375")
        )
        repaired = _restated_shock_tables(repaired, RESTATED_STRESS_ROWS)
    else:
        repaired = _null_shock_retry(repaired, keep_drivers=False)
    assert accept(repaired) == ()
    assert issues == (
        "Forecast inputs: CP-2G: facility Notes fixed_rate_pct 6.50% is not printed in CP-1. "
        + FACILITY_ADVICE,
        FORECAST_FOLLOW_ON,
    )
