"""E-DL-08d: when the run-kind rule refuses, the Library and workbook read "Not recorded".

A call log that is unreadable, mixed or malformed, or a resume chain that is mixed, leaves the
recorded ``live-provider`` unproven. The Library row and the workbook's Run kind then say so; the
delivered limitation words (cpos), a missing log and the recorded files are as before.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import credit_snapshot_case as cs
import pytest
from library_fixtures import make_run, method
from test_audit_s9_chain import kinds, pair, record_execution, state
from test_audit_s9_run_kind import call, run_kind_cells, synthetic_calls, write_calls

from deploy_workflow import credit_snapshot as snap
from deploy_workflow.library_index import build_library, workflow_run
from deploy_workflow.owners import cpos

LOGGER = "deploy_workflow.library_index"


def mixed_log(folder: Path) -> None:
    run = json.loads((folder / "workflow.json").read_text())["run"]
    write_calls(
        folder,
        [json.dumps(call(run, "CP-0")), json.dumps(call(run, "CP-1", model="gpt-6.1-sol"))],
    )


def malformed_log(folder: Path) -> None:
    write_calls(folder, ["{not json"])


def mixed_chain(workspace: Path) -> Path:
    pair(workspace, child_log=True)  # synthetic parent, child with real calls
    return workspace / "runs" / "run-b"


def workbook_words(folder: Path) -> str:
    completion = json.loads(next(folder.glob("completed-*.json")).read_text())
    return snap.run_kind(snap._execution(completion, folder))


def delivered(folder: Path) -> dict:
    _, workflow, _ = workflow_run(folder)
    held = {"CP-0": "live-provider", "CP-1": "retained-response-replay"}

    class Request:
        run = type("R", (), {"model_dump": lambda self, mode: workflow["run"]})()
        instructions = workflow["instructions"]

    return cpos._delivered_execution(folder, Request(), held)  # type: ignore[arg-type]


@pytest.mark.parametrize("damage", [mixed_log, malformed_log])
def test_a_refused_call_log_reads_not_recorded_and_the_record_is_kept(tmp_path, caplog, damage):
    folder = make_run(tmp_path, "run-a")
    damage(folder)
    with caplog.at_level(logging.WARNING, logger=LOGGER):
        library = build_library(tmp_path, tmp_path / "library", method(""))
        assert workbook_words(folder) == "Not recorded"
    assert [m["execution"] for m in library.runs[0]["modules"]] == ["Not recorded"] * 2
    assert any("call log not read" in r.getMessage() for r in caplog.records)
    recorded = json.loads(next(folder.glob("completed-*.json")).read_text())
    assert set(recorded["module_execution"].values()) == {"live-provider"}
    assert delivered(folder) == {"CP-0": "live-provider", "CP-1": "retained-response-replay"}


def test_a_mixed_resume_chain_reads_not_recorded(tmp_path, caplog):
    folder = mixed_chain(tmp_path)
    with caplog.at_level(logging.WARNING, logger=LOGGER):
        assert kinds(tmp_path)["run-b"] == ["Not recorded"] * 2
        assert workbook_words(folder) == "Not recorded"
    assert any("mixes run kinds" in r.getMessage() for r in caplog.records)
    assert delivered(folder)["CP-0"] == "live-provider"  # cpos keeps the recorded value


def test_an_unfollowable_chain_reads_not_recorded(tmp_path):
    pair(tmp_path)
    state(tmp_path, "run-b", "run-gone")
    assert kinds(tmp_path)["run-b"] == ["Not recorded"] * 2


def test_a_missing_log_and_a_synthetic_log_read_as_before(tmp_path):
    folder = make_run(tmp_path, "run-a")
    (folder / "live" / "calls.jsonl").unlink()
    assert kinds(tmp_path) == {"run-a": ["Model provider"] * 2}
    assert workbook_words(folder) == "Model provider"
    synthetic_calls(folder)
    assert kinds(tmp_path) == {"run-a": ["Synthetic test"] * 2}


def test_the_workbook_cell_and_sources_row_read_not_recorded(tmp_path_factory):
    built = cs.build_case(tmp_path_factory.mktemp("refused"), cs.CASES["full"])
    malformed_log(built.folder)
    value, source = run_kind_cells(built.folder, built.stores.both())
    assert value == "Not recorded"
    assert "Model provider" not in source


def test_the_methodology_check_still_reads_the_recorded_execution(tmp_path):
    folder = make_run(tmp_path, "run-a")
    record_execution(folder)
    malformed_log(folder)
    library = build_library(tmp_path, tmp_path / "library", method(""))
    assert library.excluded == []  # a refused run stays admitted


def test_an_ancestor_with_no_inbox_record_is_a_refusal_not_a_chain_root(tmp_path, caplog):
    pair(tmp_path)  # run-a is synthetic
    (tmp_path / "state" / "run-a.json").unlink()
    with caplog.at_level(logging.WARNING, logger=LOGGER):
        assert kinds(tmp_path)["run-b"] == ["Not recorded"] * 2
    assert any("resume chain not read" in r.getMessage() for r in caplog.records)
