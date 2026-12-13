"""S8c fix 1 (S8-R11): the scope names a writer only for the execution the delivery records.

A run whose delivered execution is `synthetic` made no model call, so its scope must not name the
config's model (E-DL-08b: the one rule the app, the Library and the workbook share)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from test_cpos_launch import RULING, covenant_answer, prepare_routes, provider  # noqa: F401
from test_cpos_launch import launch as live_argv
from test_qa_s8a_scope_writer import MODULE_ID, written_by

from deploy_workflow.handoff_writers import module_writers
from deploy_workflow.owners import cpos
from deploy_workflow.owners.cpos_launch import main

SYNTHETIC = "synthetic test content (no model call)"


def test_a_synthetic_run_does_not_name_the_configs_model(
    tmp_path: Path,
    provider,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real = cpos._delivered_execution
    monkeypatch.setattr(
        cpos,
        "_delivered_execution",
        lambda d, r, e: {m: "synthetic" for m in real(d, r, e)},
    )
    argv = live_argv(tmp_path, "--live", "--ruling", str(RULING))
    routes = prepare_routes(tmp_path, "sol-medium", modules=None)
    provider.answer = lambda context: covenant_answer(context, routes)
    assert main(argv) == 0
    receipt = next((tmp_path / "out/deliveries").glob("*/delivery.json"))
    scope = json.loads(receipt.read_text())["scope"]
    assert "gpt-6.1-sol" not in scope
    groups = written_by(scope)
    assert [w for w, _ in groups] == [SYNTHETIC]
    assert all(MODULE_ID.fullmatch(m) for m in groups[0][1])


def test_each_execution_reads_its_own_writer() -> None:
    execution = {
        "CP-1": "live-provider",
        "CP-2": "synthetic",
        "CP-3": "retained-response-replay",
        "CP-4": "host-session",
    }
    assert module_writers("W", execution) == {
        "CP-1": "W",
        "CP-2": SYNTHETIC,
        "CP-3": "writer not recorded (replayed)",
        "CP-4": "W",
    }
