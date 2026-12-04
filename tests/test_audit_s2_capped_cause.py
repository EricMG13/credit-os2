"""Audit S2.8: a capped run's reason states the cause only (E-RN-05 as amended by D192)."""

from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import Layout
from react_frontend.run_activity import listing, reply

_SENTENCE = "The run reached its spending cap and stopped before the report."


def test_capped_reason_is_exactly_the_cause_in_row_and_alert(tmp_path):
    layout = Layout(tmp_path)
    layout.state.mkdir(parents=True, exist_ok=True)
    runs.save(
        layout,
        runs.Record(
            id="capped",
            pathway="credit_snapshot",
            folder="capped",
            status="capped",
            claimed_at="2026-11-17T08:00:00Z",
            ended_at="2026-11-17T08:03:00Z",
            reason="stopped at the cap",
        ),
    )
    (layout.runs / "capped").mkdir(parents=True, exist_ok=True)

    assert listing(layout).body["ended"][0]["reason"] == _SENTENCE
    assert reply(layout, "capped").body["reason"] == _SENTENCE
