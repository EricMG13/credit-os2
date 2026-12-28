"""Sweep orchestration: a layer audit that exhausts its retries (ORCHESTRATION-Q-006).

Offline, synthetic."""

from __future__ import annotations

import pytest
from test_qa_s9_hybrid import LAYER_ANSWER, Hybrid

from deploy_workflow.run_events import ResponseRefused


def test_q006_layer_audit_exhausting_retries_stops_the_run(tmp_path, monkeypatch):
    hybrid = Hybrid(tmp_path, monkeypatch, attempts=3, layer=True)
    bad = LAYER_ANSWER + b"| 1 | CP-1 | Critical | f | text that is not in any handoff |\n"
    original = hybrid.answer

    def answer(task):
        if task.module_id == "CP-5QL1":
            hybrid.calls.append(task.module_id)
            hybrid.tasks.setdefault(task.module_id, task)
            return bad
        return original(task)

    hybrid.answer = answer
    with pytest.raises(ResponseRefused, match="cpos_module_failed"):
        hybrid.run("fails")
    assert hybrid.calls.count("CP-5QL1") == 3
    assert "CP-5" not in hybrid.accepted("fails")
