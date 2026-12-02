"""Gap rules of the consumer status: an unreviewed or relevant BLOCK gap is never ready."""

from types import SimpleNamespace
from typing import Any, Literal

from deploy_vii.canonical_gaps import LedgerGap
from deploy_vii.downstream_readiness import (
    ConsumerAssessment,
    DownstreamReview,
    GapAssessment,
    RequirementAssessment,
    _assess_consumers,
    _requests,
)


def _row(severity: Literal["WARN", "BLOCK"], relevance: Literal["relevant", "not_relevant"] | None):
    gap = LedgerGap(
        gap_id="gap-1", origin="calculation_gate", artifact_sha256="0" * 64, reference="r",
        metric=None, periods=(), description="d", severity=severity,
        downstream_impact="i", recommended_action="Fix gap", citations=(),
    )  # fmt: skip
    # evidence ids are only checked by validate_downstream_review, which this test bypasses
    scopes = (GapAssessment(gap_ids=("gap-1",), relevance=relevance, evidence_ids=("ev-1",),
                            rationale="r"),) if relevance else ()  # fmt: skip
    need = RequirementAssessment(
        requirement="structured_data", status="sufficient", evidence_ids=("ev-1",), rationale="r"
    )
    consumer = ConsumerAssessment(entry="CP-5", requirements=(need,), gaps=scopes)
    review = DownstreamReview(inputs_sha256="0" * 64, consumers=(consumer,))
    # _assess_consumers reads only .consumers and .narrative.gaps of the inputs
    inputs: Any = SimpleNamespace(
        consumers=_requests(("CP-5",)), narrative=SimpleNamespace(gaps=(gap,))
    )
    return _assess_consumers(inputs, review)[0]


def test_an_unassessed_retained_gap_is_not_ready() -> None:
    row = _row("WARN", None)
    assert row.unassessed_gap_ids == ("gap-1",)
    assert row.status == "not_ready"


def test_a_relevant_block_gap_blocks_the_consumer() -> None:
    row = _row("BLOCK", "relevant")
    assert row.blocking_gap_ids == ("gap-1",)
    assert row.status == "not_ready"


def test_an_excluded_block_gap_does_not_block() -> None:
    row = _row("BLOCK", "not_relevant")
    assert row.blocking_gap_ids == ()
    assert row.status == "ready"
