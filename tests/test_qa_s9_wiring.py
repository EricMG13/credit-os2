"""S9a T1: the audit check on the production path (D-A11). The run loop checks a task whose
instructions carry the marker with `audit_issues`; the launcher's own checker, which is what a real
run passes, is never asked about an audit. Reuses T0's offline hybrid run; no `check` of its own."""

from __future__ import annotations

import json

import pytest
from test_qa_s9_hybrid import ORDER, Hybrid

from deploy_workflow.owners.cpos import run_handoffs
from deploy_workflow.run_events import ResponseRefused


def _run(hybrid: Hybrid, name: str):
    out = hybrid.root / name
    return out, lambda: run_handoffs(
        hybrid.manifest, out, execute=hybrid.answer, check=hybrid.base, events=out
    )


def test_the_launchers_checker_alone_accepts_audits_and_delivers_the_modules_only(
    tmp_path, monkeypatch
):
    hybrid = Hybrid(tmp_path, monkeypatch)
    out, run = _run(hybrid, "production")
    assert run().is_file()
    assert tuple(hybrid.calls) == ORDER
    done = json.loads(next(out.glob("completed-*.json")).read_text())
    assert set(done["modules"]) == {"CP-0", "CP-1", "CP-1A", "CP-5"}  # no audit is delivered
    assert set(done["module_execution"]) == set(done["modules"])


def test_the_launchers_checker_alone_rejects_a_fault_on_a_declared_limitation(
    tmp_path, monkeypatch
):
    hybrid = Hybrid(tmp_path, monkeypatch, attempts=2)
    hybrid.fail_audit = "CP-5Q0"
    _, run = _run(hybrid, "refused")
    with pytest.raises(ResponseRefused, match="CP-5Q0") as stopped:
        run()
    assert "limitation" in str(stopped.value).lower()
    assert hybrid.calls == ["CP-0", "CP-5Q0", "CP-5Q0"]
