"""D975 regression tests for CP-2G's base operand refusals."""

import json
from dataclasses import replace
from hashlib import sha256

import pytest
from test_cpos_launch import PROOF_HANDOFFS, answer, good_task
from test_qa_s6_rows import HEADING, MARKER, _replace_once

from deploy_workflow.handoff_contract import _checked_handoff
from deploy_workflow.owners import cpos_forecast
from deploy_workflow.owners.cpos_launch import checker
from deploy_workflow.owners.cpos_launch_tables import coverage_pin

BLOCK_START = HEADING + "\n\n```json\n"
REVENUE_ISSUE = (
    "Forecast inputs: CP-2G: base revenue: no table cell of CP-1 is at row `Sales turnover`, "
    "period `FY2025`. Correct the row, period, column or amount of revenue; if you cannot, "
    "state revenue as missing: amount null, no row, period or column, and the reason."
)


@pytest.fixture
def proof(tmp_path):
    prepared, task, context = good_task(tmp_path, "CP-2G", "distressed_restructuring")
    handoffs = {name: (PROOF_HANDOFFS / f"{name}.md").read_bytes() for name in ("CP-1", "CP-2A")}
    # This cell matches the amount but states a different scale from the inputs block.
    handoffs["CP-1"] += (
        b"\n### Supplementary amounts\n\n| Line item | FY2025 | Unit |\n"
        b"| --- | --- | --- |\n| supplementary taxes | 20 | USD thousands |\n"
    )
    context["handoffs"] = {
        name: {"sha256": sha256(raw).hexdigest()} for name, raw in handoffs.items()
    }
    envelope = answer(context, list(prepared.layout.routes))
    report = (PROOF_HANDOFFS / "CP-2G.md").read_text(encoding="utf-8")
    findings = report.partition("## Calculations")[0]
    route_tables = envelope[
        envelope.index("### Forward credit path") : envelope.index("### Confidence inputs")
    ]
    findings = _replace_once(
        findings, "### Confidence inputs", route_tables + "### Confidence inputs"
    )
    _, heading, closing = envelope.partition("## Calculations")
    text = envelope.partition("## Findings")[0] + findings + heading + closing
    instructions = f"\n\n{coverage_pin('CP-2G')}.\n\n{MARKER}.\n\nForecast lines contract R07 v1."
    task = replace(task, instructions=instructions.encode(), handoffs=handoffs)
    check = checker(prepared.layout)

    def accept(reply):
        return _checked_handoff(task, reply.encode(), check)

    return text, handoffs["CP-1"], accept


def _edit_base(text, edit):
    before, fenced = text.split(BLOCK_START, 1)
    payload, after = fenced.split("\n```", 1)
    block = json.loads(payload)
    edit(block["base"])
    return before + BLOCK_START + json.dumps(block) + "\n```" + after


def _wrong_rows(text):
    def change(base):
        for key, row in (
            ("taxes", "Tax remittance"),
            ("revenue", "Sales turnover"),
            ("interest", "Interest outflow"),
            ("ebitda", "Operating earnings"),
        ):
            # Move the edited keys to the end, in an order distinct from the fixture's.
            base[key] = {**base.pop(key), "row": row}

    return _edit_base(text, change)


def test_four_wrong_rows_are_reported_in_block_order_and_one_edit_passes(proof):
    text, _, accept = proof
    bad = _wrong_rows(text)

    def correct(base):
        for key in ("taxes", "revenue", "interest", "ebitda"):
            base[key]["row"] = key

    assert accept(_edit_base(bad, correct)) == ()
    assert accept(bad) == (
        (
            "Forecast inputs: CP-2G: base taxes: no table cell of CP-1 is at row `Tax remittance`, "
            "period `FY2025`. Correct the row, period, column or amount of taxes; if you cannot, "
            "state taxes as missing: amount null, no row, period or column, and the reason."
        ),
        REVENUE_ISSUE,
        (
            "Forecast inputs: CP-2G: base interest: no table cell of CP-1 is at row "
            "`Interest outflow`, period `FY2025`. Correct the row, period, column or amount of "
            "interest; if you cannot, state interest as missing: amount null, no row, period or "
            "column, and the reason."
        ),
        (
            "Forecast inputs: CP-2G: base ebitda: no table cell of CP-1 is at row "
            "`Operating earnings`, period `FY2025`. Correct the row, period, column or amount of "
            "ebitda; if you cannot, state ebitda as missing: amount null, no row, period or "
            "column, and the reason."
        ),
    )


def test_mixed_operand_faults_share_one_reply(proof):
    text, _, accept = proof

    def mixed(base):
        base["revenue"]["row"] = "Sales turnover"
        del base["ebitda"]["row"]
        base["interest"]["amount"] = "37"
        base["taxes"]["row"] = "supplementary taxes"

    assert accept(_edit_base(text, mixed)) == (
        REVENUE_ISSUE,
        (
            "Forecast inputs: CP-2G: base ebitda must name the `row` label and either the `period` "
            "header or the `column` header it was read from. Correct the row, period, column or "
            "amount of ebitda; if you cannot, state ebitda as missing: amount null, no row, period "
            "or column, and the reason."
        ),
        (
            "Forecast inputs: CP-2G: base interest 37 is not CP-1's cell at row `interest`, period "
            "`FY2025` (36). Correct the row, period, column or amount of interest; if you cannot, "
            "state interest as missing: amount null, no row, period or column, and the reason."
        ),
        (
            "Forecast inputs: CP-2G: base taxes: row `supplementary taxes` states its Unit as "
            "`USD thousands`, not the block's unit (USD millions, scale 1); state a reason instead "
            "of an amount. Correct the row, period, column or amount of taxes; if you cannot, "
            "state taxes as missing: amount null, no row, period or column, and the reason."
        ),
    )


def test_unnamed_block_reports_both_unprinted_amounts(proof):
    text, _, accept = proof

    def unnamed(base):
        for cell in base.values():
            del cell["row"], cell["period"]
        base["ebitda"]["amount"] = "9999"
        base["capex"]["amount"] = "8888"

    assert accept(_edit_base(text, unnamed)) == (
        (
            "Forecast inputs: CP-2G: base ebitda 9999 is not printed in CP-1. Correct the row, "
            "period, column or amount of ebitda; if you cannot, state ebitda as missing: amount "
            "null, no row, period or column, and the reason."
        ),
        (
            "Forecast inputs: CP-2G: base capex 8888 is not printed in CP-1. Correct the row, "
            "period, column or amount of capex; if you cannot, state capex as missing: amount "
            "null, no row, period or column, and the reason."
        ),
    )


def _wrong_revenue(text):
    return _edit_base(text, lambda base: base["revenue"].update(row="Sales turnover"))


def test_one_wrong_operand_keeps_its_single_issue(proof):
    text, _, accept = proof
    assert accept(_wrong_revenue(text)) == (REVENUE_ISSUE,)


def test_parse_and_model_files_keep_only_the_first_error_in_their_message(proof):
    text, cp1, _ = proof
    bad = _wrong_rows(text)
    expected = (
        "CP-2G: base taxes: no table cell of CP-1 is at row `Tax remittance`, period `FY2025`"
    )
    with pytest.raises(ValueError) as parse_error:
        cpos_forecast.parse(bad, cp1.decode(), require_lines=True)
    assert str(parse_error.value) == expected
    with pytest.raises(ValueError) as delivery_error:
        cpos_forecast.model_files(cp1, bad.encode())
    assert str(delivery_error.value) == expected


def test_reply_keeps_existing_checker_text_and_adds_only_the_operand_issue(proof):
    text, _, accept = proof
    bad_ratio = _replace_once(
        text,
        "| net leverage (Base) | FY2026E | 1.23 |",
        "| net leverage (Base) | FY2026E | 2.00 |",
    )
    existing = (
        "CP-2G `### Coverage data`: `net leverage (Base)` for FY2026E: `2.00` disagrees with "
        "the forecast calculated from your inputs block (case REFERENCE): write `1.23`, the "
        "calculated value rounded half up to two decimal places, or correct the inputs block."
    )
    assert accept(bad_ratio) == (existing,)
    assert accept(_wrong_revenue(bad_ratio)) == (existing, REVENUE_ISSUE)
