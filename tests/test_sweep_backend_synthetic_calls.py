"""BACKEND-Q-010: the synthetic fixture's call log is complete call records."""

from __future__ import annotations

import importlib.util
import json
import logging
from pathlib import Path

from deploy_workflow import library_index, update_library

_PATH = Path(__file__).resolve().parents[1] / "apps/issuer-library/fixtures/build_synthetic_run.py"


def _builder():
    spec = importlib.util.spec_from_file_location("build_synthetic_run_q010", _PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_built_fixture_call_log_reads_as_synthetic(tmp_path, caplog):
    builder = _builder()
    run_dir = builder.build(tmp_path, "synthetic-nbg-new-format-001")
    workflow = json.loads((run_dir / "workflow.json").read_text())
    verdict = library_index._log_execution(run_dir, workflow["run"], workflow["instructions"])
    assert verdict == "synthetic"
    with caplog.at_level(logging.WARNING):
        update_library.update_library(tmp_path)
    assert "call log not read" not in caplog.text
