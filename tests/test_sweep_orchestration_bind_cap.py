"""Sweep orchestration: `_bind_cap` refuses a summary issued at another cap than the pathway's
(ORCHESTRATION-Q-014). Deep's cap is USD 50 by AGENTS.md, written here as a literal. Offline."""

from __future__ import annotations

from test_cost_visibility_answer_key import CHANGED, _draft, _records, _role, _submit, _summary
from test_run_start_service import answers_for

pytest_plugins = ["test_cost_visibility_answer_key"]  # its `app` fixture

DEEP = "deep_credit_assessment"


def _deep_answers() -> dict:
    answers = answers_for()
    answers["context"]["run"]["pathway"] = DEEP
    return answers


def _issue(server, accounts):
    _role(accounts, "analyst")  # an account that is shown no cost or cap
    sid, answers = _draft(server), _deep_answers()
    summary = _summary(server, sid, answers, cap=None)
    issued = server.scheduler.layout.uploads / sid / "issued"
    return sid, answers, summary, issued


def test_a_deep_summary_issued_at_another_cap_is_refused(app) -> None:
    server, accounts = app
    sid, answers, summary, issued = _issue(server, accounts)
    text = issued.read_text(encoding="ascii")
    assert "cap=50" in text  # the ruled Deep cap, as issued
    issued.write_text(text.replace("cap=50", "cap=20"), encoding="ascii")
    status, refused = _submit(server, sid, answers, summary["digest"])
    assert (status, refused) == (400, {"error": CHANGED})
    assert _records(server) == []


def test_an_unmodified_deep_summary_submits_at_fifty(app) -> None:
    server, accounts = app
    sid, answers, summary, _ = _issue(server, accounts)
    status, reply = _submit(server, sid, answers, summary["digest"])
    assert status == 200 and reply["status"] == "queued"
    assert [record.cap for record in _records(server)] == ["50"]
