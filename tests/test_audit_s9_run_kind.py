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
from library_fixtures import make_run, method, model_call, rewrite_completion
from openpyxl import load_workbook

from deploy_workflow import credit_snapshot as snap
from deploy_workflow import credit_snapshot_workbook as writer
from deploy_workflow.library_index import Refused, build_library, synthetic_run

STAMP = "2026-11-01T10:00:00Z"


def call(run: dict, module: str, *, model: str = "synthetic", request: str = "synthetic") -> dict:
    """A schema-valid call record carrying the adapter's marks (a real call: pass other values)."""
    return model_call(run, module, provider="synthetic", reported_model=model, request_id=request)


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


def test_library_keeps_a_run_with_real_provider_calls_as_model_provider(tmp_path, caplog):
    make_run(tmp_path, "run-a")  # the fixture's calls are valid and name a real model
    with caplog.at_level(logging.WARNING, logger="deploy_workflow.library_index"):
        assert library_modules(tmp_path) == ["Model provider", "Model provider"]
    assert caplog.records == []  # read as a real log, not by the logged fail-open


def test_a_synthetic_run_leaves_a_host_session_module_as_it_is(tmp_path):
    folder = make_run(tmp_path, "run-a")
    rewrite_completion(folder, lambda r: r["module_execution"].update({"CP-1": "host-session"}))
    synthetic_calls(folder)
    assert library_modules(tmp_path) == ["Synthetic test", "Host session"]


def test_a_retained_live_run_whose_log_cannot_be_read_stays_live_and_is_logged(tmp_path, caplog):
    folder = make_run(tmp_path, "run-a")
    synthetic_calls(folder)
    write_calls(folder, ["{not json"])
    with caplog.at_level(logging.WARNING, logger="deploy_workflow.library_index"):
        assert library_modules(tmp_path) == ["Not recorded", "Not recorded"]
    assert any("call log not read as synthetic" in r.getMessage() for r in caplog.records)


def test_a_log_that_mixes_synthetic_and_real_calls_is_not_called_synthetic(tmp_path, caplog):
    folder = make_run(tmp_path, "run-a")
    run = json.loads((folder / "workflow.json").read_text())["run"]
    write_calls(
        folder,
        [json.dumps(call(run, "CP-0")), json.dumps(call(run, "CP-1", model="gpt-6.1-sol"))],
    )
    with caplog.at_level(logging.WARNING, logger="deploy_workflow.library_index"):
        assert library_modules(tmp_path) == ["Not recorded", "Not recorded"]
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


def test_the_workbook_reads_real_calls_from_a_valid_log_not_the_fail_open(built, caplog):
    with caplog.at_level(logging.WARNING, logger="deploy_workflow.library_index"):
        run_kind_cells(built.folder, built.stores.both())
    assert [r for r in caplog.records if r.name == "deploy_workflow.library_index"] == []


RUN = {"run_id": "nbg-2025-03-31-p-sol", "issuer_id": "nbg", "pathway": "p", "as_of": "2025-03-31"}


def pure(*lines: dict) -> bytes:
    return b"".join(json.dumps(x).encode() + b"\n" for x in lines)


def test_the_shared_rule_binds_calls_to_the_run_config_and_modules():
    ok = {**call(RUN, "CP-1"), "config_id": "sol"}
    assert synthetic_run(pure(ok), RUN, ["CP-1"]) is True
    assert synthetic_run(pure({**ok, "config_id": "copilot-sol"}), RUN, ["CP-1"]) is True
    assert synthetic_run(None, RUN, ["CP-1"]) is False
    for bad in (
        {**ok, "config_id": "other"},
        {**ok, "case_id": "x"},
        {**ok, "module_id": "CP-9"},
        {**ok, "request_id": "req_1"},  # marked model, real request: a mixed call
        {**ok, "reported_model": "gpt-6.1-sol"},  # marked request, real model
        {**ok, "config_id": RUN["run_id"]},  # the whole run id is not the configuration
        {**ok, "config_id": "copilot-copilot-sol"},
        {**ok, "run_id": "other-run"},
        {**ok, "pathway": "other"},
    ):
        with pytest.raises(Refused):
            synthetic_run(pure(bad), RUN, ["CP-1"])


def test_the_shared_rule_refuses_a_log_over_the_record_cap():
    ok = {**call(RUN, "CP-1"), "config_id": "sol"}
    assert synthetic_run(pure(*[ok] * 1000), RUN, ["CP-1"]) is True
    with pytest.raises(Refused):
        synthetic_run(pure(*[ok] * 1001), RUN, ["CP-1"])


def test_a_run_id_that_names_a_copilot_configuration_accepts_only_that_configuration():
    run = {**RUN, "run_id": "nbg-2025-03-31-p-copilot-sol"}
    ok = {**call(run, "CP-1"), "config_id": "copilot-sol"}
    assert synthetic_run(pure(ok), run, ["CP-1"]) is True
    with pytest.raises(Refused):
        synthetic_run(pure({**ok, "config_id": "copilot-copilot-sol"}), run, ["CP-1"])


def test_a_run_id_without_the_usual_shape_accepts_only_itself_as_the_configuration():
    run = {**RUN, "run_id": "hand-built-run"}
    ok = {**call(run, "CP-1"), "config_id": "hand-built-run"}
    assert synthetic_run(pure(ok), run, ["CP-1"]) is True
    for bad in ("other", "copilot-hand-built-run"):
        with pytest.raises(Refused):
            synthetic_run(pure({**ok, "config_id": bad}), run, ["CP-1"])
