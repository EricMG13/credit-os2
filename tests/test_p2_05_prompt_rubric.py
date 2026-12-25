"""P2-05 checks for the opt-in prompt blocks and the existing CP-4 prompt pin."""

import hashlib
import json
import re
from pathlib import Path
from typing import get_args

import pytest
from test_cpos_launch import (
    CP4_DEEP_EXECUTED_SHA256_AT_39F1803,
    context_file,
    issuer_folder,
    with_legal,
)

from deploy_workflow.owners.cpos_launch import prepare
from deploy_workflow.owners.cpos_launch_prompts import (
    PRIMARY_EVIDENCE_RUBRIC,
    READINESS_BLOCKERS_RULE,
    TAX_WC_SEPARATION_RULE,
    readiness_blockers_block,
)
from deploy_workflow.valuation_engine.dtos import BlockerSeverity, ReadinessBlocker


def test_readiness_blocker_example_matches_wire_dto() -> None:
    example = re.search(r"`readiness_blockers: (\[\{[^`\n]+\}\])`", READINESS_BLOCKERS_RULE)
    assert example is not None
    [entry] = json.loads(example[1])
    assert ReadinessBlocker.from_dict(entry).to_dict() == entry
    for severity in get_args(BlockerSeverity):
        assert f"`{severity}`" in READINESS_BLOCKERS_RULE
    assert "YAML front matter" in READINESS_BLOCKERS_RULE
    assert "single-line JSON array" in READINESS_BLOCKERS_RULE
    assert "`readiness_blockers: []`" in READINESS_BLOCKERS_RULE


def test_readiness_severity_tracks_decision_impact() -> None:
    blocking, conditional = READINESS_BLOCKERS_RULE.split("Use `conditional`", maxsplit=1)
    assert "financials or capital structure" in blocking
    assert "unresolved critical contradiction prevents a decision" in blocking
    assert "qualifies a decision" in conditional
    assert "expected but not yet due" in conditional


def test_primary_rubric_keeps_absences_separate_from_errors() -> None:
    assert "`expected_absences` without penalty" in PRIMARY_EVIDENCE_RUBRIC
    assert "`insufficient_info_disclosures` from assessable claims" in PRIMARY_EVIDENCE_RUBRIC
    assert "`critical_errors` and `material_analytical_errors`" in PRIMARY_EVIDENCE_RUBRIC
    assert "`summary_terms`, use Provisional Terms for legal analysis" in PRIMARY_EVIDENCE_RUBRIC
    assert "never claim enforceable covenant headroom" in PRIMARY_EVIDENCE_RUBRIC


def test_marketed_summary_terms_include_stage_specific_conditional_examples() -> None:
    block = readiness_blockers_block("marketed", "summary_terms")
    assert block.startswith(READINESS_BLOCKERS_RULE + PRIMARY_EVIDENCE_RUBRIC)
    assert "Executed credit agreement pending" in block
    assert "Final pricing pending" in block
    assert "Provisional Terms" in block


def test_secondary_executed_uses_baseline_and_summary_terms_still_add_the_rubric() -> None:
    assert readiness_blockers_block() == readiness_blockers_block("secondary", "executed")
    assert readiness_blockers_block("secondary", "executed") == READINESS_BLOCKERS_RULE
    assert readiness_blockers_block("secondary", "summary_terms") == (
        READINESS_BLOCKERS_RULE + PRIMARY_EVIDENCE_RUBRIC
    )


@pytest.mark.parametrize(
    ("deal_stage", "expected"),
    [
        ("pre_launch", "final pricing and compliance certificate"),
        ("priced", "Final pricing is due."),
        ("executed", "less than 90 days after close"),
    ],
)
def test_each_other_primary_stage_has_its_own_guidance(deal_stage: str, expected: str) -> None:
    block = readiness_blockers_block(deal_stage)
    assert block.startswith(READINESS_BLOCKERS_RULE + PRIMARY_EVIDENCE_RUBRIC)
    assert expected in block
    assert "Final pricing pending" not in block


def test_tax_and_working_capital_are_separate_without_losing_legacy_reconciliation() -> None:
    assert "Cash tax and Working capital on separate forecast rows" in TAX_WC_SEPARATION_RULE
    assert "legacy three-year runs" in TAX_WC_SEPARATION_RULE
    assert "`tax_wc = cash_tax + working_capital` exactly before rounding" in TAX_WC_SEPARATION_RULE
    assert "do not infer either component" in TAX_WC_SEPARATION_RULE
    assert "use zero only when supported" in TAX_WC_SEPARATION_RULE
    assert "fiscal-year-end month" in TAX_WC_SEPARATION_RULE
    assert "actual period dates for non-calendar fiscal years" in TAX_WC_SEPARATION_RULE


def test_deep_executed_cp4_keeps_its_assembled_prompt_pin(tmp_path: Path) -> None:
    context = with_legal(context_file(tmp_path, "deep_credit_assessment"), "executed")
    output = tmp_path / "out"
    prepared = prepare(context, issuer_folder(tmp_path), output, config="sol-medium", cap="40")
    prompt = (output / prepared.plan.instructions["CP-4"].path).read_text()
    assert hashlib.sha256(prompt.encode()).hexdigest() == CP4_DEEP_EXECUTED_SHA256_AT_39F1803
