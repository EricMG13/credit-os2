"""E-DL-08: a real run's call log is not parsed for a mark it lacks (S9 review M1).

A log whose bytes do not contain the mark token cannot hold a marked call, so a real run with a
long or partly invalid log reads as recorded, with no warning. A log that does contain the token
keeps every refusal.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from library_fixtures import make_run, model_call

from deploy_workflow.library_index import displayed_execution, has_synthetic_mark

_LOGGER = "deploy_workflow.library_index"


def _read(folder: Path) -> tuple[dict, dict]:
    workflow = json.loads((folder / "workflow.json").read_text())
    completed = json.loads(next(folder.glob("completed-*.json")).read_text())
    return workflow, completed["module_execution"]


def _write(folder: Path, lines: list[str]) -> bytes:
    raw = "".join(f"{line}\n" for line in lines).encode()
    (folder / "live" / "calls.jsonl").write_bytes(raw)
    return raw


def _real_lines(folder: Path, count: int) -> list[str]:
    run = _read(folder)[0]["run"]
    return [json.dumps(model_call(run, "CP-1")) for _ in range(count)]


def test_a_real_run_over_the_call_cap_reads_live_provider_without_a_warning(tmp_path, caplog):
    folder = make_run(tmp_path, "run-a")
    raw = _write(folder, _real_lines(folder, 1001))
    workflow, execution = _read(folder)
    with caplog.at_level(logging.WARNING, logger=_LOGGER):
        shown = displayed_execution(folder, workflow, execution)
    assert set(shown.values()) == {"live-provider"}
    assert caplog.records == []
    assert has_synthetic_mark(raw) is False


def test_a_real_run_with_an_invalid_call_line_keeps_the_record_and_is_logged(tmp_path, caplog):
    folder = make_run(tmp_path, "run-a")
    _write(folder, [*_real_lines(folder, 1), json.dumps({"schema_version": "model-call/0"})])
    workflow, execution = _read(folder)
    with caplog.at_level(logging.WARNING, logger=_LOGGER):
        shown = displayed_execution(folder, workflow, execution)
    assert shown == execution
    assert any("call log not read as synthetic" in r.getMessage() for r in caplog.records)


def test_a_synthetic_run_over_the_call_cap_is_still_refused_and_logged(tmp_path, caplog):
    folder = make_run(tmp_path, "run-a")
    run = _read(folder)[0]["run"]
    marked = json.dumps(
        model_call(
            run, "CP-1", provider="synthetic", reported_model="synthetic", request_id="synthetic"
        )
    )
    _write(folder, [marked] * 1001)
    workflow, execution = _read(folder)
    with caplog.at_level(logging.WARNING, logger=_LOGGER):
        shown = displayed_execution(folder, workflow, execution)
    assert shown == execution
    assert any("call log not read as synthetic" in r.getMessage() for r in caplog.records)
