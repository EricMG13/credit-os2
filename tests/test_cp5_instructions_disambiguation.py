"""Offline CP-5 transport and handoff checks against the selected method."""

from datetime import date

import pytest
from test_cpos_launch import _without_placeholders, answer, good_task

from deploy_vii.contracts import Run
from deploy_workflow.owners import cpos_launch
from deploy_workflow.owners.cpos import _checked_handoff

OVERRIDE = "this overrides the method's `qa_status`, confidence score and band fields, its "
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
    ("issuer", "issuer_id", "pathway"),
    [
        ("Caesars Entertainment, Inc.", "caesars-entertainment", "earnings_update"),
        ("Air Canada", "air-canada", "deep_credit_assessment"),
    ],
)
def test_cp5_distinguishes_upstream_status_from_its_own_verdict(issuer, issuer_id, pathway):
    run = Run(
        issuer_name=issuer,
        issuer_id=issuer_id,
        run_id=f"probe-{issuer_id}",
        as_of=date(2026, 11, 15),
        case_kind="public",
        pathway=pathway,
    )
    for module in ("CP-5", "CP-2"):
        text = cpos_launch._instructions(run, module, ()).decode()
        header, method = text.split(cpos_launch.METHOD_MARK, 1)
        assert cpos_launch.TRANSPORT_RULES + cpos_launch.ROUTING_RULES in header
        assert OVERRIDE in header
        assert "Audit Summary score" in header
        if module == "CP-2":
            assert "T5.1" not in header
            assert "a QA status: " + OVERRIDE in header
            continue
        assert "T5.1" in method and "QA Status" in method
        assert "a QA status:" not in header
        assert "a QA status as your own front-matter self-verdict (`qa_status:`)" in header
        assert "T5.1 and its QA Status column remain required for upstream handoffs" in header
        assert "For missing upstream data justify `Not supplied: <reason>`" in header
        assert "Omitting the register or any required column is rejected" in header

    with pytest.raises(ValueError, match="CP-4 requires the run context"):
        cpos_launch._instructions(run, "CP-4", ())


def _register(status, omitted=None):
    row = ("CP-1", "CP-1.md", "Issuer", "Primary", "Complete", status, "Annual report")
    cells = (
        COLUMNS,
        ("---",) * len(COLUMNS),
        row,
    )
    lines = ["### T5.1 - Register", ""]
    for values in cells:
        kept = [value for name, value in zip(COLUMNS, values, strict=True) if name != omitted]
        lines.append("| " + " | ".join(kept) + " |")
    return "\n".join(lines) + "\n\n"


@pytest.fixture
def check_cp5(tmp_path):
    prepared, task, context = good_task(tmp_path, "CP-5", "earnings_update")
    raw = _without_placeholders(answer(context, list(prepared.plan.layout.routes)), ("T5.1",))
    check = cpos_launch.checker(prepared.layout)

    def issues(register, front=""):
        text = front + raw.replace("## Calculations", register + "## Calculations", 1)
        return _checked_handoff(task, text.encode(), check)

    return issues


@pytest.mark.parametrize("status", ["PASS", "Not supplied: the upstream handoff has no QA result"])
def test_upstream_status_is_accepted(check_cp5, status):
    assert check_cp5(_register(status)) == ()


@pytest.mark.parametrize("key", ["qa_status", "confidence_score", "confidence_band"])
def test_cp5_self_verdict_is_refused(check_cp5, key):
    issues = check_cp5(_register("PASS"), f"---\n{key}: PASS\n---\n\n")
    assert any(key in issue and "front matter" in issue for issue in issues)


def test_omitted_register_is_refused(check_cp5):
    assert any("Missing registers: T5.1." in issue for issue in check_cp5(""))


@pytest.mark.parametrize("column", COLUMNS)
def test_omitted_column_is_refused(check_cp5, column):
    issues = check_cp5(_register("PASS", column))
    assert any("T5.1 lacks the method's column" in issue and column in issue for issue in issues)
