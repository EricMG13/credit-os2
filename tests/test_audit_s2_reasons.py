"""Audit S2.3: stop reasons in words (E-RN-05) and an unreadable run record (E-RN-04)."""

import json
import logging

import pytest

from deploy_workflow import http_base
from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import Layout
from react_frontend.run_activity import listing, reply

_CAPPED = (
    "The run reached its spending cap and stopped before the report. "
    "To try again, choose Use this run's inputs on the run's page."
)
_REJECTED = "The run was not started because its approval was not in place."
_UNREADABLE = "this run's record cannot be read; ask whoever runs the service to check its log"


def _save(layout: Layout, status: runs.Status, reason: str) -> None:
    layout.state.mkdir(parents=True, exist_ok=True)
    record = runs.Record(
        id="ended",
        pathway="credit_snapshot",
        folder="ended",
        status=status,
        claimed_at="2026-11-17T08:00:00Z",
        ended_at="2026-11-17T08:03:00Z",
        reason=reason,
    )
    runs.save(layout, record)
    (layout.runs / "ended").mkdir(parents=True, exist_ok=True)


@pytest.mark.parametrize(
    ("status", "stored", "shown"),
    [("capped", "stopped at the cap", _CAPPED), ("rejected", "approval not in place", _REJECTED)],
)
def test_capped_and_rejected_reasons_are_sent_in_words_and_the_record_keeps_the_stored_text(
    tmp_path, status, stored, shown
):
    layout = Layout(tmp_path)
    _save(layout, status, stored)

    assert listing(layout).body["ended"][0]["reason"] == shown
    assert reply(layout, "ended").body["reason"] == shown
    assert json.loads((layout.state / "ended.json").read_text("utf-8"))["reason"] == stored


def test_a_run_whose_own_record_cannot_be_read_answers_500_in_words_and_logs_the_cause(
    tmp_path, caplog
):
    layout = Layout(tmp_path)
    layout.state.mkdir(parents=True)
    (layout.state / "broken.json").write_text("{not json", encoding="utf-8")

    with caplog.at_level(logging.ERROR), pytest.raises(http_base.Reply) as caught:
        reply(layout, "broken")

    assert caught.value.status == 500
    assert caught.value.body == {"error": _UNREADABLE}
    assert "broken" in caplog.text
    assert "JSONDecodeError" in caplog.text
    assert str(tmp_path) not in caught.value.body["error"]


def test_reason_sentences_use_one_apostrophe_form():
    from react_frontend import run_activity

    texts = [v for k, v in vars(run_activity).items() if k.startswith("_") and isinstance(v, str)]
    texts += [
        t
        for v in vars(run_activity).values()
        if isinstance(v, dict)
        for t in v.values()
        if isinstance(t, str)
    ]
    assert any("run's" in t for t in texts)
    assert not [t for t in texts if "’" in t]
