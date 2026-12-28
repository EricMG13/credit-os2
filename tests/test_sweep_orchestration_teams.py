"""An oversize model-written lead must not make a finished card unpostable (ORCHESTRATION-Q-015)."""

from deploy_workflow.inbox import teams
from deploy_workflow.inbox.runs import Record


def _record() -> Record:
    return Record(
        id="a",
        pathway="lite",
        folder="f",
        status="finished",
        claimed_at="2026-12-17T10:00:00Z",
        issuer_name="X",
        started_at="2026-12-17T10:00:00Z",
        ended_at="2026-12-17T10:30:00Z",
        submitted_by="A B",
    )


def test_oversize_lead_still_posts_within_the_card_limit() -> None:
    link = teams.Links("http://h", teams.CONNECTED_PAGES)
    card = teams.finished_card(_record(), link, (1, 1), "word " * 6000)
    assert teams._posted_bytes(card) <= teams._CARD_BYTES
