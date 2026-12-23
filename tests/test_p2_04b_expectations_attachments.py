"""Summary terms in the run preview, CP-0 attachment precheck and readiness prompt."""

import json
import re
from pathlib import Path

import pytest

from deploy_vii.context import DealStage, LegalDocuments, RunContext, RunType, load_context
from deploy_vii.readiness import ReadinessReview, SourceAssessment
from deploy_workflow.owners.cp0_attachments import _legal_issue
from deploy_workflow.prompts.fence import cp0_run_context_block, run_context_block
from deploy_workflow.prompts.p5 import P5_STATEMENT
from deploy_workflow.run_expectations import Guess, expectations

_PRIMARY_CONTEXT = Path(__file__).resolve().parents[1] / "cases/context/primary-full.json"


def _context(
    *,
    legal: LegalDocuments = "draft",
    stage: DealStage | None = None,
    run_type: RunType = "primary",
) -> RunContext:
    data = json.loads(_PRIMARY_CONTEXT.read_bytes())
    data["attachments"]["legal_documents"] = legal
    data["run"]["run_type"] = run_type
    if stage is not None:
        data["run"]["deal_stage"] = stage
    return load_context(json.dumps(data).encode())


@pytest.mark.parametrize(
    ("run_type", "guesses"),
    [
        ("primary", (Guess("term_sheet", "Cover says term sheet", None, None),)),
        ("primary", (Guess("amendment", "Cover says amendment", True, None),)),
        ("secondary", (Guess("offering_memorandum", "Cover says final OM", True, None),)),
        ("primary", ()),
    ],
)
def test_summary_terms_yield_one_provisional_cp4_row(
    run_type: RunType, guesses: tuple[Guess, ...]
) -> None:
    context = _context(legal="summary_terms", run_type=run_type)
    rows = expectations(("CP-4",), guesses, context, {})
    [legal] = [row for row in rows if row["scope"] == "CP-4"]
    assert legal["outcome"] == "limited"
    assert "Provisional Terms" in legal["reason"]
    for text in (legal["reason"], legal["fix"]):
        assert re.search(r"'[a-z_]+'", text) is None


@pytest.mark.parametrize(
    ("authority", "ready", "gaps", "missing"),
    [
        ("summary_terms", frozenset({"terms"}), (), False),
        ("summary_terms", frozenset(), (), True),
        ("draft", frozenset({"terms"}), (), True),
        ("draft", frozenset({"terms"}), ("legal_documents were unavailable.",), False),
    ],
)
def test_cp0_requires_ready_summary_terms_or_a_named_source_gap(
    authority: LegalDocuments, ready: frozenset[str], gaps: tuple[str, ...], missing: bool
) -> None:
    review = ReadinessReview(
        pack_sha256="0" * 64,
        objective="Review legal documents",
        reporting_period="Current quarter",
        issuer_confirmed=True,
        sources=(
            SourceAssessment(
                source_id="terms",
                document_family="Term sheet",
                authority=authority,
                entity="Northbridge Group",
                period="Current quarter",
                version_relationship="Supplied version",
                fidelity="verified" if ready else "blocked",
                citations=(),
            ),
        ),
        consumers=(),
        gaps=(),
        analysis=(),
    )
    issues = _legal_issue("summary_terms", review, ready, gaps)
    if missing:
        [issue] = issues
        assert "summary_terms" in issue
        assert "source gap naming legal_documents" in issue
    else:
        assert issues == ()


@pytest.mark.parametrize("stage", [None, ""])
def test_legacy_run_context_prompt_keeps_its_keys(stage: DealStage | None) -> None:
    context = _context(stage=stage)
    shared = json.loads(run_context_block(context).splitlines()[1])
    cp0 = json.loads(cp0_run_context_block(context).splitlines()[1])
    assert shared.keys() == {"note", "run_type", "research_questions"}
    assert cp0 == {**shared, "attachments": {"legal_documents": "draft"}}


def test_cp0_run_context_prompt_carries_stage_and_summary_terms() -> None:
    context = _context(legal="summary_terms", stage="marketed")
    shared = json.loads(run_context_block(context).splitlines()[1])
    cp0 = json.loads(cp0_run_context_block(context).splitlines()[1])
    assert cp0 == {
        **shared,
        "deal_stage": "marketed",
        "attachments": {"legal_documents": "summary_terms"},
    }


def test_p5_requires_matching_provisional_authority_and_keeps_context_nonlegal() -> None:
    assert "Assess a source as draft only when" in P5_STATEMENT
    assert "declares `legal_documents: draft`." in P5_STATEMENT
    assert "Assess a source as summary_terms only when" in P5_STATEMENT
    assert "declares `legal_documents: summary_terms`." in P5_STATEMENT
    assert (
        "The `context` source is never assessed as executed, filed, draft or summary_terms."
        in P5_STATEMENT
    )
