"""An Admin refused for a cap that changed since the summary is told the figure (rule C3).

The shared helpers come from the cost-visibility answer-key module, which is not edited."""

from __future__ import annotations

from decimal import Decimal

from test_cost_visibility_answer_key import (
    _draft,
    _role,
    _submit,
    _summary,
)
from test_run_start_service import answers_for

from deploy_workflow.run_start import submissions

pytest_plugins = ["test_cost_visibility_answer_key"]  # its `app` fixture


def _cap_moves_to_25(monkeypatch) -> None:
    changed = {**submissions.PATHWAY_CAP_USD, "credit_snapshot": Decimal(25)}
    monkeypatch.setattr(submissions, "PATHWAY_CAP_USD", changed)
    monkeypatch.setattr("deploy_workflow.inbox.scheduler.PATHWAY_CAP_USD", changed)
    monkeypatch.setattr("deploy_workflow.run_start.service.PATHWAY_CAP_USD", changed)


def test_an_admin_refused_for_a_changed_cap_is_told_the_figure(app, monkeypatch) -> None:
    server, accounts = app
    _role(accounts, "admin")
    sid, answers = _draft(server), answers_for()
    summary = _summary(server, sid, answers)
    _cap_moves_to_25(monkeypatch)
    status, refused = _submit(server, sid, answers, summary["digest"], shown_cap="25")
    assert status == 400
    assert "USD 25" in refused["error"], refused
