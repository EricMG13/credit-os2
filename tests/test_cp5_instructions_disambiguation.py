"""Offline CP-5 transport and handoff checks against the selected method."""

import inspect
import re
from datetime import date

import pytest
from test_cpos_launch import _without_placeholders, answer, context_file, good_task

from deploy_vii.contracts import Run
from deploy_workflow.owners import cpos_launch, cpos_launch_prompts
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
def test_cp5_distinguishes_upstream_status_from_its_own_verdict(
    tmp_path, issuer, issuer_id, pathway
):
    run = Run(
        issuer_name=issuer,
        issuer_id=issuer_id,
        run_id=f"probe-{issuer_id}",
        as_of=date(2026, 11, 15),
        case_kind="public",
        pathway=pathway,
    )
    context = cpos_launch.load_context(context_file(tmp_path, pathway).read_bytes())
    with pytest.raises(ValueError, match="CP-4 instructions require the run context"):
        cpos_launch.instructions(run, "CP-4")
    assert cpos_launch.TRANSPORT_RULES is cpos_launch_prompts.TRANSPORT_RULES
    for module in ("CP-5", "CP-2"):
        text = cpos_launch._instructions(run, module, (), context=context).decode()
        assert text == cpos_launch.instructions(run, module).decode()
        header, method = text.split(cpos_launch.METHOD_MARK, 1)
        assert OVERRIDE in header
        assert "Audit Summary score" in header
        if module == "CP-2":
            assert cpos_launch.TRANSPORT_RULES + cpos_launch.ROUTING_RULES in header
            assert "T5.1" not in header
            assert "a QA status: " + OVERRIDE in header
            continue
        assert cpos_launch.transport_rules("CP-5") + cpos_launch.ROUTING_RULES in header
        assert "T5.1" in method and "QA Status" in method
        assert "a QA status:" not in header
        assert not re.search(r"do not state\b[^.\n]*\ba QA status:", header, re.IGNORECASE)
        assert "a QA status as your own front-matter self-verdict (`qa_status:`)" in header
        assert "it supplies before passing it on, and pins each by its sha256" in header
        assert "by the rules in the method block, and do not block for it" in header
        assert "anywhere in the handoff" in header
        assert "Omitting the register or any required column is rejected" in header
        assert (
            OVERRIDE + "Audit Summary score and its helper-script steps, so leave those fields "
            "and steps out. "
            "This front-matter self-verdict prohibition applies only to CP-5's own front-matter "
            "self-verdict (`qa_status:`, confidence score, confidence band, Audit Summary score) "
            "and does not omit or override the CP-5 method's required T5.1 register or "
            "its required "
            "QA Status column. When upstream data is unavailable, the T5.1 register takes a "
            "justified "
            "`Not supplied: <reason>` entry; omitting T5.1 or "
            "any required T5.1 column remains rejected."
        ) in header


def test_source_gate_requires_keyword_only_context():
    parameter = inspect.signature(cpos_launch._instructions).parameters["context"]
    assert parameter.kind is inspect.Parameter.KEYWORD_ONLY
    assert parameter.default is inspect.Parameter.empty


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


@pytest.fixture(params=["earnings_update", "deep_credit_assessment"])
def check_cp5(tmp_path, request):
    prepared, task, context = good_task(tmp_path, "CP-5", request.param)
    raw = _without_placeholders(answer(context, list(prepared.plan.layout.routes)), ("T5.1",))
    check = cpos_launch.checker(prepared.layout)

    def issues(register, front=""):
        text = front + raw.replace("## Calculations", register + "## Calculations", 1)
        return _checked_handoff(task, text.encode(), check)

    return issues


@pytest.mark.parametrize(
    "status",
    [
        "PASS",
        "Not supplied: the upstream handoff has no QA result",
        "Not supplied: CP-1 reported no QA status",
    ],
)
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
