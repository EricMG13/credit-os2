"""Offline CP-5 prompt and handoff checks."""

import re
from datetime import date

import pytest
from test_cpos_launch import _checked_handoff, _without_placeholders, answer, good_task

from deploy_vii.contracts import Run
from deploy_workflow.owners import cpos_launch as launch
from deploy_workflow.owners.cpos_launch_prompts import TRANSPORT_RULES

OVERRIDE = "this overrides the method's `qa_status`, confidence score and band fields, its "
BAN = "Do not state a confidence score, a confidence band or a QA status"
COLUMNS = (
    "Module",
    "Handoff canonical `.md` / run_id",
    "Scope",
    "Source Quality",
    "Envelope / Headings Status",
    "QA Status",
    "Notes",
)


@pytest.mark.parametrize(
    ("issuer", "issuer_id", "pathway", "run_id"),
    [
        (
            "Caesars Entertainment, Inc.",
            "caesars-entertainment",
            "earnings_update",
            "probe-caesars-eu",
        ),
        ("Air Canada", "air-canada", "deep_credit_assessment", "probe-air-canada-dca"),
    ],
)
def test_instruction_scope(issuer, issuer_id, pathway, run_id):
    run = Run(
        issuer_name=issuer,
        issuer_id=issuer_id,
        pathway=pathway,
        run_id=run_id,
        as_of=date(2026, 11, 15),
        case_kind="public",
    )
    with pytest.raises(ValueError, match="CP-4 instructions require the run context"):
        launch.instructions(run, "CP-4")
    for module in ("CP-5", "CP-2"):
        head, method = launch.instructions(run, module).decode().split(launch.METHOD_MARK, 1)
        assert launch.TRANSPORT_RULES + launch.ROUTING_RULES in head
        assert OVERRIDE + "Audit Summary score" in head
        if module == "CP-2":
            assert TRANSPORT_RULES in head
            assert BAN + ":" in head
            assert "T5.1" not in head
            continue
        assert BAN + " for your own front-matter self-verdict" in head
        assert not re.search(r"do not state\b[^.\n]*\ba QA status:", head, re.IGNORECASE)
        assert "T5.1" in method and "QA Status" in method
        assert "your own front matter (`qa_status:`" in head
        assert (
            "does not override the required T5.1 register or its required QA Status column" in head
        )
        assert "unavailable upstream data, enter `Not supplied: <reason>`" in head
        assert "Omitting the register or any required column is rejected" in head


@pytest.fixture(params=["earnings_update", "deep_credit_assessment"])
def check_cp5(tmp_path, request):
    prepared, task, context = good_task(tmp_path, "CP-5", request.param)
    raw = answer(context, list(prepared.plan.layout.routes))
    base = _without_placeholders(raw, ("T5.1",))
    check = launch.checker(prepared.layout)

    def issues(register, key=None):
        text = base.replace("## Calculations", register + "## Calculations")
        if key:
            text = f"---\n{key}: PASS\n---\n\n{text}"
        return _checked_handoff(task, text.encode(), check)

    return issues


def register(status="PASS", omit=None):
    values = ("CP-1", "CP-1.md", "Financials", "Annual filing", "Complete", status, "Reviewed")
    rows = (COLUMNS, ("---",) * len(COLUMNS), values)
    table = [
        "| "
        + " | ".join(cell for name, cell in zip(COLUMNS, row, strict=True) if name != omit)
        + " |"
        for row in rows
    ]
    return "\n".join(["### T5.1 - Register", "", *table, "", ""])


@pytest.mark.parametrize("status", ["PASS", "Not supplied: CP-1 reported no QA status"])
def test_accepts_upstream_status(check_cp5, status):
    assert check_cp5(register(status)) == ()


@pytest.mark.parametrize("key", ["qa_status", "confidence_score", "confidence_band"])
def test_refuses_self_verdict(check_cp5, key):
    issues = check_cp5(register(), key)
    assert any(key in issue and "front matter" in issue for issue in issues)


def test_refuses_missing_register(check_cp5):
    assert any("Missing registers: T5.1." in issue for issue in check_cp5(""))


@pytest.mark.parametrize("column", COLUMNS)
def test_refuses_missing_column(check_cp5, column):
    issues = check_cp5(register(omit=column))
    assert any("T5.1 lacks the method's column" in issue and column in issue for issue in issues)
