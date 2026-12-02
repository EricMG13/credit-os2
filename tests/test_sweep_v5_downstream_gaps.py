"""Gap rules of the consumer status: an unreviewed or relevant BLOCK gap is never ready."""

from types import SimpleNamespace

from deploy_vii.downstream_readiness import (
    ConsumerAssessment,
    ConsumerRequest,
    DownstreamReview,
    GapAssessment,
    _assess_consumers,
)


def _row(severity: str, relevance: str | None):
    gap = SimpleNamespace(
        gap_id="gap-1", severity=severity, origin="financial", recommended_action="Fix gap"
    )
    request = ConsumerRequest(
        entry="CP-5",
        canonical_module="CP-5",
        consumer_type="infra",
        requirements=(),
        policy="step_12",
    )
    scopes = ()
    if relevance:
        scopes = (
            GapAssessment(
                gap_ids=("gap-1",), relevance=relevance, evidence_ids=("ev-1",), rationale="r"
            ),
        )
    review = DownstreamReview(
        inputs_sha256="0" * 64, consumers=(ConsumerAssessment(entry="CP-5", gaps=scopes),)
    )
    inputs = SimpleNamespace(consumers=(request,), narrative=SimpleNamespace(gaps=(gap,)))
    return _assess_consumers(inputs, review)[0]  # type: ignore[arg-type]


def test_an_unassessed_retained_gap_is_not_ready() -> None:
    row = _row("WARNING", None)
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
