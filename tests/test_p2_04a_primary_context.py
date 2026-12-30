"""Primary deal context and the CP-0 to CP-4 authority boundary."""

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from deploy_vii.business_context import Quote
from deploy_vii.context import (
    ContextRefused,
    LegalDocuments,
    effective_deal_stage,
    load_context,
    preparation_request,
)
from deploy_vii.contracts import Citation, Fact, Input, Module
from deploy_vii.cp4_legal import (
    Covenant,
    CovenantInterpretationSubmission,
    LegalDocument,
    ProtectionScore,
    covenant_interpretation,
    cp4_upstream,
)
from deploy_vii.preparation import PreparedPack, SourceRequest, prepare
from deploy_vii.readiness import ReadinessReview, SourceAssessment, context_authority_issues

_CASES = Path(__file__).resolve().parents[1] / "cases/context"
_THRESHOLD = "The Borrower shall not permit the net leverage ratio to exceed 5.00 to 1.00."
_METRIC = "Reported net leverage was 4.00 to 1.00."


def _primary() -> dict[str, Any]:
    data: dict[str, Any] = json.loads((_CASES / "primary-full.json").read_bytes())
    return data


@pytest.mark.parametrize("stage", ["pre_launch", "marketed"])
def test_early_primary_validates_with_only_summary_terms(stage: str) -> None:
    data = _primary()
    data["run"]["deal_stage"] = stage
    data["attachments"]["legal_documents"] = "summary_terms"
    data["deal_terms"] = []
    data["quotes"] = []
    context = load_context(json.dumps(data).encode())
    assert effective_deal_stage(context.run) == stage
    assert context.run.model_dump()["deal_stage"] == stage
    assert context.attachments.legal_documents == "summary_terms"
    assert context.deal_terms == context.quotes == ()


@pytest.mark.parametrize("stage", ["priced", "executed"])
def test_later_primary_requires_a_facility_row(stage: str) -> None:
    data = _primary()
    data["run"]["deal_stage"] = stage
    data["deal_terms"] = []
    with pytest.raises(ContextRefused, match="deal_terms: add at least one facility row"):
        load_context(json.dumps(data).encode())


@pytest.mark.parametrize(
    ("run_type", "expected"),
    [("primary", "marketed"), ("secondary", "secondary"), ("research", "secondary")],
)
def test_unset_deal_stage_preserves_legacy_wire_bytes(run_type: str, expected: str) -> None:
    data = _primary()
    data["run"]["run_type"] = run_type
    legacy = load_context(json.dumps(data).encode()).run
    legacy_wire = json.dumps(data["run"], separators=(",", ":"))
    data["run"]["deal_stage"] = ""
    explicit_empty = load_context(json.dumps(data).encode()).run
    assert effective_deal_stage(legacy) == effective_deal_stage(explicit_empty) == expected
    assert legacy.model_dump_json() == explicit_empty.model_dump_json() == legacy_wire


def _pack(tmp_path: Path, legal_documents: LegalDocuments) -> PreparedPack:
    data = _primary()
    data["attachments"]["legal_documents"] = legal_documents
    raw = json.dumps(data).encode()
    (tmp_path / "context.json").write_bytes(raw)
    (tmp_path / "terms.txt").write_text(f"{_THRESHOLD}\n{_METRIC}\n", encoding="utf-8")
    request = preparation_request(
        load_context(raw),
        run_id="primary-terms",
        context_path="context.json",
        sources=(SourceRequest(source_id="terms", path="terms.txt", media_type="text/plain"),),
    )
    return prepare(request, tmp_path, tmp_path / "pack")


@pytest.mark.parametrize(
    ("declared", "authority", "source_id", "expected"),
    [
        ("summary_terms", "summary_terms", "terms", []),
        (
            "draft",
            "summary_terms",
            "terms",
            [
                (
                    "Summary terms authority needs a context that declares "
                    "summary terms legal documents: terms"
                ),
            ],
        ),
        (
            "summary_terms",
            "draft",
            "terms",
            ["Draft authority needs a context that declares draft legal documents: terms"],
        ),
        (
            "summary_terms",
            "summary_terms",
            "context",
            ["Context source cannot be classified summary_terms"],
        ),
        ("draft", "draft", "terms", []),
        ("draft", "draft", "context", ["Context source cannot be classified draft"]),
        ("executed", "filed", "context", ["Context source cannot be classified filed"]),
        ("executed", "executed", "context", ["Context source cannot be classified executed"]),
    ],
)
def test_cp0_requires_matching_legal_authority_on_a_real_source(
    tmp_path: Path,
    declared: LegalDocuments,
    authority: str,
    source_id: str,
    expected: list[str],
) -> None:
    pack = _pack(tmp_path, declared)
    assessment = SourceAssessment.model_validate(
        {
            "source_id": source_id,
            "document_family": "Terms",
            "authority": authority,
            "entity": pack.run.issuer_name,
            "period": "Current quarter",
            "version_relationship": "Supplied version",
            "fidelity": "verified",
            "citations": (),
        }
    )
    review = ReadinessReview(
        pack_sha256=pack.content_hash(),
        objective="Review terms",
        reporting_period="Current quarter",
        issuer_confirmed=True,
        sources=(assessment,),
        consumers=(),
        gaps=(),
        analysis=(),
    )
    assert context_authority_issues(pack, review) == expected


def _submission() -> CovenantInterpretationSubmission:
    quote = Quote(source_id="terms", locator="line:1", quote=_THRESHOLD)
    return CovenantInterpretationSubmission(
        documents=(
            LegalDocument(
                source_id="terms",
                document_family="Loan terms",
                governing_entity="Northbridge Group",
                date_or_amendment="Current terms",
                citations=(quote,),
                limitation=None,
            ),
        ),
        covenants=(
            Covenant(
                name="Net leverage",
                kind="maintenance",
                document_id="terms",
                clause="Financial covenant",
                definition_text="Net leverage ratio",
                test_formula="Net debt divided by EBITDA",
                threshold_text="5.00 to 1.00",
                threshold_unit="multiple",
                threshold_value="5.00",
                comparison="<=",
                metric_ref="net-leverage",
                metric_basis="Same definition",
                facility_ids=(),
                period_scope="Each test period",
                citations=(quote,),
                limitation=None,
            ),
        ),
        capacity=(),
        red_flags=(),
        protection_score=ProtectionScore(
            rating="Insufficient Information",
            rationale="The pack covers only one covenant.",
            basis="Supplied terms",
            citations=(),
            limitation="The remaining provisions are unavailable.",
        ),
        gaps=(),
    )


def _legal_inputs(pack: PreparedPack, authority: LegalDocuments) -> tuple[Module, Module]:
    terms = next(source for source in pack.sources if source.source_id == "terms")
    assert terms.sha256 is not None
    cp0 = Module(
        module_id="CP-0",
        status="accepted",
        run_id=pack.run.run_id,
        issuer_id=pack.run.issuer_id,
        as_of=pack.run.as_of,
        facts=(
            Fact(
                fact_id="T3.terms.authority",
                table_id="T3",
                row_id="terms",
                field="authority",
                label="Authority",
                text=authority,
            ),
        ),
    )
    cp1 = Module(
        module_id="CP-1",
        status="accepted",
        run_id=pack.run.run_id,
        issuer_id=pack.run.issuer_id,
        as_of=pack.run.as_of,
        facts=(
            Fact(
                fact_id="net-leverage",
                table_id="T4.10",
                label="Net leverage",
                amount=Decimal("4.00"),
                unit="MULTIPLE",
                period="q3-2026",
                citations=(
                    Citation(
                        source_id="terms",
                        source_sha256=terms.sha256,
                        locator="line:2",
                        quote=_METRIC,
                    ),
                ),
            ),
        ),
    )
    return cp0, cp1


@pytest.mark.parametrize(
    ("authority", "headroom", "verdict"),
    [
        ("summary_terms", None, "Not calculable"),
        ("executed", Decimal("1.00"), "Within threshold on the CP-1 metric"),
    ],
)
def test_cp4_cites_terms_and_withholds_provisional_headroom(
    tmp_path: Path, authority: LegalDocuments, headroom: Decimal | None, verdict: str
) -> None:
    pack = _pack(tmp_path, authority)
    cp0, cp1 = _legal_inputs(pack, authority)
    upstream = cp4_upstream(pack, cp0, cp1)
    inputs = (
        Input(input_id="prepared-pack", sha256=pack.content_hash()),
        Input(input_id="CP-0", sha256=cp0.content_hash()),
        Input(input_id="CP-1", sha256=cp1.content_hash()),
    )
    report = covenant_interpretation(pack, _submission(), upstream, inputs)
    facts = {fact.field: fact for fact in report.facts if fact.table_id == "T4.9"}
    assert facts["threshold"].text == "5.00 to 1.00"
    assert facts["threshold"].citations[0].source_id == "terms"
    assert facts["current"].amount == Decimal("4.00")
    assert facts["headroom"].amount == headroom
    assert facts["test_on_cp_1_metric"].text == verdict
    if authority == "summary_terms":
        assert facts["headroom"].status == "missing"
        assert facts["headroom_share"].status == "missing"
        assert any("Provisional Terms" in limitation for limitation in report.limitations)
