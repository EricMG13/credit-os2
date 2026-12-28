"""E-DL-08: the fallback arms of the shared synthetic-run reading, pinned by what readers see.

Each test fails if the arm it names is removed: an unreadable or inconsistent call log leaves the
recorded words as they are (and logs it); a missing one leaves them without a log line; a module
recorded as missing stays missing.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path

import pytest
from library_fixtures import make_run
from test_audit_s9_run_kind import synthetic_calls, write_calls

from deploy_workflow import credit_snapshot as snap
from deploy_workflow import library_index as li

LOGGER = "deploy_workflow.library_index"


def shown(folder: Path, recorded: dict, **workflow_changes) -> dict:
    _, workflow, _ = li.workflow_run(folder)
    workflow.update(workflow_changes)
    return li.displayed_execution(folder, workflow, recorded)


def recorded_of(folder: Path) -> dict:
    return json.loads(next(folder.glob("completed-*.json")).read_text())["module_execution"]


def test_a_synthetic_log_flips_the_recorded_live_modules(tmp_path):
    folder = make_run(tmp_path, "run-a")
    synthetic_calls(folder)
    recorded = recorded_of(folder)
    assert set(shown(folder, recorded).values()) == {"synthetic"}


AS_ROOT = hasattr(os, "geteuid") and os.geteuid() == 0  # no geteuid on Windows


@pytest.mark.skipif(AS_ROOT, reason="root reads any file")
def test_an_unreadable_call_log_keeps_the_record_and_is_logged(tmp_path, caplog):
    folder = make_run(tmp_path, "run-a")
    synthetic_calls(folder)
    log = folder / "live" / "calls.jsonl"
    log.chmod(0)
    try:
        with caplog.at_level(logging.WARNING, logger=LOGGER):
            result = shown(folder, recorded_of(folder))
    finally:
        log.chmod(0o644)
    assert result == recorded_of(folder)
    assert any("call log not read as synthetic" in r.getMessage() for r in caplog.records)


def test_a_log_too_deep_to_read_keeps_the_record_and_is_logged(tmp_path, caplog, monkeypatch):
    folder = make_run(tmp_path, "run-a")
    synthetic_calls(folder)

    def too_deep(*_args, **_kwargs):
        raise RecursionError("maximum recursion depth exceeded")

    monkeypatch.setattr(li, "synthetic_run", too_deep)
    with caplog.at_level(logging.WARNING, logger=LOGGER):
        result = shown(folder, recorded_of(folder))
    assert result == recorded_of(folder)
    assert any("RecursionError" in r.getMessage() for r in caplog.records)


def test_a_missing_call_log_keeps_the_record_without_a_log_line(tmp_path, caplog):
    folder = make_run(tmp_path, "run-a")
    (folder / "live" / "calls.jsonl").unlink()
    with caplog.at_level(logging.WARNING, logger=LOGGER):
        result = shown(folder, recorded_of(folder))
    assert result == recorded_of(folder)
    assert caplog.records == []


def test_a_workflow_whose_instructions_are_not_an_object_names_no_module(tmp_path):
    folder = make_run(tmp_path, "run-a")
    synthetic_calls(folder)
    recorded = recorded_of(folder)
    assert shown(folder, recorded, instructions=["CP-1", "CP-2"]) == recorded


def test_blank_lines_in_the_call_log_do_not_hide_a_synthetic_run(tmp_path):
    folder = make_run(tmp_path, "run-a")
    synthetic_calls(folder)
    lines = (folder / "live" / "calls.jsonl").read_text().splitlines()
    write_calls(folder, [lines[0], "", "   ", *lines[1:], ""])
    assert set(shown(folder, recorded_of(folder)).values()) == {"synthetic"}


def test_a_module_recorded_as_missing_stays_missing_under_a_synthetic_log(tmp_path):
    folder = make_run(tmp_path, "run-a")
    synthetic_calls(folder)
    result = shown(folder, {"CP-1": None, "CP-2": "live-provider"})
    assert result == {"CP-1": None, "CP-2": "synthetic"}


def test_the_workbook_reading_keeps_the_recorded_words_when_the_workflow_cannot_be_read(tmp_path):
    folder = make_run(tmp_path, "run-a")
    synthetic_calls(folder)
    held = recorded_of(folder)
    (folder / "workflow.json").write_text("not json")
    assert snap._execution({"module_execution": held}, folder) == held


def test_the_workbook_reading_of_a_non_object_record_is_empty(tmp_path):
    folder = make_run(tmp_path, "run-a")
    synthetic_calls(folder)
    for held in (["live-provider"], "live-provider", None):
        assert snap._execution({"module_execution": held}, folder) == {}
