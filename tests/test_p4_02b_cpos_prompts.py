"""CP-OS comparison caps and readiness-blocker prompt and handoff integration."""

import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import pytest
from test_cpos_launch import answer, context_file, good_task, issuer_folder
from test_p1b_caps import _set_cap
from test_p1b_caps import private_dir as private_dir  # noqa: PLC0414  (fixture)

from deploy_vii.contracts import Run
from deploy_workflow.handoff_delivery import HandoffInput
from deploy_workflow.owners import cpos, cpos_launch
from deploy_workflow.storage_core import caps, host_private

LITE = "lite_credit_assessment"
BLOCKER = {
    "id": "executed-agreement",
    "item": "Executed credit agreement pending",
    "severity": "conditional",
    "module": "CP-4",
    "locator": "annual.txt, page 2",
}


def test_comparison_budget_keeps_admitted_cap_without_host_store_access(
    private_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert caps.new_run_cap(LITE, host_private_dir=private_dir) == Decimal(20)
    _set_cap(private_dir, "15")
    intake = caps.new_run_cap(LITE, host_private_dir=private_dir)
    assert intake == Decimal(15)
    # Exercise the redundant lookup on the old child path, which uses the fallback table.
    monkeypatch.setattr(caps, "PATHWAY_CAP_USD", {**caps.PATHWAY_CAP_USD, LITE: intake})
    run = Run(
        run_id="comparison",
        issuer_id="nbg",
        issuer_name="Northbridge Synthetic Group",
        as_of=date(2026, 9, 30),
        case_kind="synthetic",
        pathway=LITE,
        requested_modules=("CP-8",),
    )
    with patch.object(
        host_private, "open_host_private", wraps=host_private.open_host_private
    ) as opened:
        plan = cpos.ComparisonPlan(
            run=run,
            prior=HandoffInput(path="prior/delivery.json", sha256="a" * 64),
            current=HandoffInput(path="current/delivery.json", sha256="b" * 64),
            instructions=HandoffInput(path="cp8.md", sha256="c" * 64),
            execution="live-provider",
            max_attempts=1,
            provider_cap_usd=Decimal(20),
        )
        assert plan.provider_cap_usd == Decimal(20)
        with pytest.raises(ValueError, match="ceiling of USD 20"):
            cpos.ComparisonPlan.model_validate(
                {**plan.model_dump(), "provider_cap_usd": Decimal(21)}
            )
    opened.assert_not_called()


@pytest.mark.parametrize(
    ("run_type", "deal_stage", "legal", "stage_guidance"),
    [
        ("primary", "pre_launch", "summary_terms", "At pre-launch, the executed credit agreement"),
        ("primary", "marketed", "summary_terms", "Final pricing pending"),
        ("primary", None, "summary_terms", "Final pricing pending"),
        ("secondary", "secondary", "executed", None),
        ("secondary", None, "executed", None),
        ("research", None, "executed", None),
    ],
)
def test_prepared_prompts_carry_stage_specific_readiness_rules(
    tmp_path: Path, run_type: str, deal_stage: str | None, legal: str, stage_guidance: str | None
) -> None:
    context = context_file(tmp_path)
    settings = json.loads(context.read_bytes())
    settings["run"]["run_type"] = run_type
    if deal_stage is not None:
        settings["run"]["deal_stage"] = deal_stage
    settings["attachments"]["legal_documents"] = legal
    context.write_text(json.dumps(settings), encoding="utf-8")

    prepared = cpos_launch.prepare(
        context,
        issuer_folder(tmp_path),
        tmp_path / "out",
        config="sol-medium",
        cap="20",
        modules=("CP-0", "CP-4"),
    )
    assert {"CP-0", "CP-4"} <= set(prepared.ordered)
    for module in prepared.ordered:
        pin = prepared.plan.instructions[module]
        prompt = (prepared.directory / pin.path).read_text(encoding="utf-8")
        guidance, _, _ = prompt.partition(cpos_launch.METHOD_MARK)
        if run_type == "research":
            assert "Write `readiness_blockers` once" not in guidance
            continue
        assert guidance.count("Write `readiness_blockers` once") == 1
        assert "single-line JSON array" in guidance
        assert '"severity": "blocking", "module": "<your module ID>"' in guidance
        assert "Use `conditional` when a pending item qualifies a decision" in guidance
        if stage_guidance is not None:
            assert stage_guidance in guidance
            assert "`expected_absences` without penalty" in guidance
            assert "use Provisional Terms for legal analysis" in guidance
        else:
            assert "At pre-launch" not in guidance
            assert "Final pricing pending" not in guidance
            assert "`expected_absences` without penalty" not in guidance


@pytest.mark.parametrize("blockers", [None, [], [BLOCKER]], ids=["legacy", "empty", "v1"])
def test_accepted_handoff_records_structured_blockers_in_attempt_review(
    tmp_path: Path, blockers: list[dict[str, str]] | None
) -> None:
    prepared, task, context = good_task(tmp_path, "CP-4")
    text = answer(context, list(prepared.layout.routes))
    if blockers is not None:
        text = f"---\nreadiness_blockers: {json.dumps(blockers)}\n---\n\n{text}"
    raw = text.encode()
    accepted, response_path = cpos._handoff(
        task, prepared.directory, lambda _: raw, cpos_launch.checker(prepared.layout), 1
    )

    assert accepted == raw
    review = (prepared.directory / response_path).with_name("1.review.json")
    metadata = json.loads(review.read_bytes())
    assert metadata["issues"] == []
    if blockers is None:
        assert "readiness_blockers" not in metadata
    else:
        assert metadata["readiness_blockers"] == blockers


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ("null", "must be a JSON array"),
        ("[", "readiness_blockers"),
        (json.dumps([{**BLOCKER, "module": "CP-2"}]), "name CP-4"),
    ],
)
def test_malformed_or_misattributed_blockers_return_repair_feedback(
    tmp_path: Path, payload: str, message: str
) -> None:
    prepared, task, context = good_task(tmp_path, "CP-4")
    text = answer(context, list(prepared.layout.routes))
    raw = f"---\nreadiness_blockers: {payload}\n---\n\n{text}".encode()
    issues = cpos._checked_handoff(task, raw, cpos_launch.checker(prepared.layout))
    assert len(issues) == 1 and message in issues[0]
