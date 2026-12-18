"""Sweep backend lows: run activity payload."""

from __future__ import annotations

from pathlib import Path

from deploy_vii.registry import audit_id, audited
from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.owners.cpos_launch import METHODS
from react_frontend import run_activity


def test_resumed_record_does_not_forward_audit_ids_as_retained(tmp_path: Path) -> None:
    layout = Layout(tmp_path)
    layout.state.mkdir(parents=True)
    layout.runs.mkdir(parents=True)
    audits = sorted(audit_id(m) for m in audited(tuple(METHODS)))[:2]
    assert audits
    record = runs.Record(
        id="r2",
        pathway="credit_snapshot",
        folder="r2",
        status="running",
        claimed_at="2026-12-18T00:00:00Z",
        issuer_name="Acme",
        prepared=True,
        resumed_from="r1",
        retained_modules=("CP-0", "CP-1", "CP-1A", *audits),
    )
    runs.save(layout, record)
    (layout.runs / "r2").mkdir()
    body = run_activity.reply(layout, "r2").body
    assert body["retained_modules"] == ["CP-0", "CP-1", "CP-1A"]
