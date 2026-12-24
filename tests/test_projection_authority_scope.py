"""Regression checks for the projection's report and resume boundaries."""

import json
from pathlib import Path

from test_cpos_cash_bridge_record import workspace

from deploy_workflow.credit_os.source import parse_source
from deploy_workflow.owners.cpos_launch import Prepared, prepare, retained_trust_prompts


def test_report_keeps_locators_and_hides_raw_projection_operands() -> None:
    text = (
        "---\n"
        "document_coverage: {\"private\":\"source excerpt\"}\n"
        "committee_status: Draft only\n"
        "grounding_review: {\"private\":\"claim inventory\"}\n"
        "grounding_claims: [\"private claim list\"]\n"
        "---\n"
        "## Findings\nThe financing terms are pending.\n"
    )
    front, findings = parse_source(text)
    assert front["blocks"][0]["text"] == "committee_status: Draft only"
    assert front["blocks"][0]["line"] == 3
    assert findings["line"] == 7


def test_fresh_resume_preview_preserves_pre_projection_instruction_pins(tmp_path: Path) -> None:
    context, drop = workspace(tmp_path)
    data = json.loads(context.read_bytes())
    data["run"].update(run_type="secondary", deal_stage="secondary")
    context.write_text(json.dumps(data), encoding="utf-8")
    def stage(folder: str, resume: tuple[str, ...] | None = None) -> Prepared:
        return prepare(
            context,
            drop,
            tmp_path / folder,
            config="host",
            cap=None,
            prior="none",
            modules=("CP-1",),
            resume_trust=resume,
        )

    old = stage("old", ())
    selected = retained_trust_prompts(old.directory, old.plan)
    fresh = stage("fresh")
    resumed = stage("preview", selected)
    assert selected == ()
    assert resumed.plan.instructions == old.plan.instructions
    assert fresh.plan.instructions["CP-0"].sha256 != old.plan.instructions["CP-0"].sha256
