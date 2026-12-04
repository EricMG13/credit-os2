"""E-DL-08: a run that made no provider call is never labelled as a model-provider run.

The proof adapter's calls say ``synthetic`` while the run's files still record ``live-provider``.
The app, the Library index and the workbook decide from the same function
(`deploy_workflow.library_index.synthetic_run`); the recorded value is never rewritten.
"""

from __future__ import annotations

import io
import json
import logging
from pathlib import Path

import credit_snapshot_case as cs
import pytest
from library_fixtures import make_run, method
from openpyxl import load_workbook

from deploy_workflow import credit_snapshot as snap
from deploy_workflow import credit_snapshot_workbook as writer
from deploy_workflow.library_index import Refused, build_library, synthetic_run

STAMP = "2026-11-01T10:00:00Z"


def call(run: dict, module: str, *, model: str = "synthetic", request: str = "synthetic") -> dict:
    return {
        "schema_version": "model-call/1",
        "run_id": run["run_id"],
        "case_id": run["issuer_id"],
        "pathway": run["pathway"],
        "module_id": module,
        "step_id": "step-1",
        "attempt": 0,
        "call_index": 0,
        "config_id": run["run_id"],  # the fixture's run id carries no configuration suffix
        "provider": "synthetic",
        "requested_model": "gpt-6.1-sol",
        "reported_model": model,
        "requested_effort": "medium",
        "invocation_digest": "a" * 64,
        "request_id": request,
        "http_status": 200,
        "started_at": STAMP,
        "first_byte_at": STAMP,
        "finished_at": STAMP,
        "input_tokens": 1,
        "cached_read_tokens": 0,
        "cache_write_tokens": 0,
        "output_tokens": 1,
        "reasoning_tokens": 0,
        "reserved_usd": "0",
        "settled_usd": "0",
        "cost_status": "computed",
        "tool_calls": [],
        "submit_sha256": None,
        "error_class": None,
        "error": None,
    }


def write_calls(folder: Path, lines: list[str]) -> None:
    (folder / "live" / "calls.jsonl").write_text("".join(f"{line}\n" for line in lines))


def synthetic_calls(folder: Path, **marks: str) -> None:
    workflow = json.loads((folder / "workflow.json").read_text())
    write_calls(
        folder,
        [json.dumps(call(workflow["run"], m, **marks)) for m in workflow["instructions"]],
    )


def library_modules(workspace: Path) -> list[str]:
    library = build_library(workspace, workspace / "library", method(""))
    assert library.excluded == []
    (run,) = library.runs
    return [m["execution"] for m in run["modules"]]


def test_library_module_rows_call_a_synthetic_run_a_synthetic_test(tmp_path):
    folder = make_run(tmp_path, "run-a")
    synthetic_calls(folder)
    assert library_modules(tmp_path) == ["Synthetic test", "Synthetic test"]
    recorded = json.loads(next(folder.glob("completed-*.json")).read_text())
    assert set(recorded["module_execution"].values()) == {"live-provider"}


def test_library_keeps_a_run_with_real_provider_calls_as_model_provider(tmp_path):
    make_run(tmp_path, "run-a")  # the fixture's calls name a real model
    assert library_modules(tmp_path) == ["Model provider", "Model provider"]


def test_a_retained_live_run_whose_log_cannot_be_read_stays_live_and_is_logged(tmp_path, caplog):
    folder = make_run(tmp_path, "run-a")
    synthetic_calls(folder)
    write_calls(folder, ["{not json"])
    with caplog.at_level(logging.WARNING, logger="deploy_workflow.library_index"):
        assert library_modules(tmp_path) == ["Model provider", "Model provider"]
    assert any("call log not read as synthetic" in r.getMessage() for r in caplog.records)


def test_a_log_that_mixes_synthetic_and_real_calls_is_not_called_synthetic(tmp_path, caplog):
    folder = make_run(tmp_path, "run-a")
    run = json.loads((folder / "workflow.json").read_text())["run"]
    write_calls(
        folder,
        [json.dumps(call(run, "CP-0")), json.dumps(call(run, "CP-1", model="gpt-6.1-sol"))],
    )
    with caplog.at_level(logging.WARNING, logger="deploy_workflow.library_index"):
        assert library_modules(tmp_path) == ["Model provider", "Model provider"]
    assert caplog.records


def test_a_missing_log_is_not_synthetic(tmp_path):
    folder = make_run(tmp_path, "run-a")
    (folder / "live" / "calls.jsonl").unlink()
    assert library_modules(tmp_path) == ["Model provider", "Model provider"]


def run_kind_cells(folder: Path, stores) -> tuple[str, str]:
    shot = snap.gather(snap.load_run(folder, stores))
    book = load_workbook(io.BytesIO(writer.workbook_bytes(shot)))
    (row,) = [
        r
        for r in book["Sources"].iter_rows(values_only=True)
        if r and "Run kind" in r and "Value" in r
    ]
    return str(book[row[0]][row[1]].value), " | ".join(str(c) for c in row if c is not None)


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    return cs.build_case(tmp_path_factory.mktemp("kind"), cs.CASES["full"])


def test_the_workbook_reads_a_synthetic_run_as_a_synthetic_test(built):
    original = (built.folder / "live" / "calls.jsonl").read_bytes()
    try:
        synthetic_calls(built.folder)
        value, source = run_kind_cells(built.folder, built.stores.both())
    finally:
        (built.folder / "live" / "calls.jsonl").write_bytes(original)
    assert value == "Synthetic test"
    assert "Model provider" not in source
    assert "Synthetic test" in source


def test_the_workbook_still_reads_real_provider_calls_as_model_provider(built):
    value, source = run_kind_cells(built.folder, built.stores.both())
    assert value == "Model provider"
    assert "Model provider" in source


RUN = {"run_id": "nbg-2025-03-31-p-sol", "issuer_id": "nbg", "pathway": "p", "as_of": "2025-03-31"}


def pure(*lines: dict) -> bytes:
    return b"".join(json.dumps(x).encode() + b"\n" for x in lines)


def test_the_shared_rule_binds_calls_to_the_run_config_and_modules():
    ok = {**call(RUN, "CP-1"), "config_id": "sol"}
    assert synthetic_run(pure(ok), RUN, ["CP-1"]) is True
    assert synthetic_run(pure({**ok, "config_id": "copilot-sol"}), RUN, ["CP-1"]) is True
    assert synthetic_run(None, RUN, ["CP-1"]) is False
    for bad in ({**ok, "config_id": "other"}, {**ok, "case_id": "x"}, {**ok, "module_id": "CP-9"}):
        with pytest.raises(Refused):
            synthetic_run(pure(bad), RUN, ["CP-1"])
