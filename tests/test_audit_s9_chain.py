"""E-DL-08c: a resumed run reads the run kind its resume chain shows, by one rule.

The link is the inbox record ``state/<id>.json`` (``resumed_from``); the completion record keeps
what the run recorded; mixed chains and unreadable ancestors keep it and are logged.
"""

from __future__ import annotations

import json
import logging
import shutil
import tempfile
from pathlib import Path

import pytest
from library_fixtures import make_run, method
from test_audit_s9_delivery_words import LIVE, SYNTHETIC, fake, synthetic_marks  # noqa: F401
from test_audit_s9_run_kind import synthetic_calls, write_calls
from test_cpos_launch import RULING, answer, launch, main, prepare, provider  # noqa: F401

from deploy_workflow import credit_snapshot as snap
from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import ensure_layout
from deploy_workflow.library_index import (
    EXECUTION_WORDS,
    build_library,
    displayed_execution,
    workflow_run,
)
from deploy_workflow.owners import cpos

LOGGER = "deploy_workflow.library_index"


def state(workspace: Path, run_id: str, resumed_from: str = "") -> None:
    (workspace / "state").mkdir(exist_ok=True)
    record = {"id": run_id, "resumed_from": resumed_from}
    (workspace / "state" / f"{run_id}.json").write_text(json.dumps(record))


def kinds(workspace: Path) -> dict[str, list[str]]:
    library = build_library(workspace, workspace / "library", method(""))
    return {run["id"]: [m["execution"] for m in run["modules"]] for run in library.runs}


def record_execution(folder: Path) -> None:
    """The fixture's workflow.json states no ``execution``; a CP-OS launch always does."""
    path = folder / "workflow.json"
    path.write_text(json.dumps({**json.loads(path.read_text()), "execution": "live-provider"}))


def pair(workspace: Path, *, parent_synthetic: bool = True, child_log: bool = False) -> None:
    """Run a (parent) and run b (resumed from a, no call log of its own unless ``child_log``)."""
    a = make_run(workspace, "run-a")
    if parent_synthetic:
        synthetic_calls(a)
    b = make_run(workspace, "run-b")
    record_execution(a)
    record_execution(b)
    if not child_log:
        (b / "live" / "calls.jsonl").unlink()
    state(workspace, "run-b", "run-a")


def test_a_resumed_run_with_no_log_reads_its_synthetic_parents_kind(tmp_path):
    pair(tmp_path)
    assert kinds(tmp_path) == {"run-a": ["Synthetic test"] * 2, "run-b": ["Synthetic test"] * 2}
    recorded = json.loads(next((tmp_path / "runs/run-b").glob("completed-*.json")).read_text())
    assert set(recorded["module_execution"].values()) == {"live-provider"}  # not rewritten


def test_a_real_chain_stays_model_provider_without_a_warning(tmp_path, caplog):
    pair(tmp_path, parent_synthetic=False)
    with caplog.at_level(logging.WARNING, logger=LOGGER):
        assert kinds(tmp_path)["run-b"] == ["Model provider"] * 2
    assert caplog.records == []


def test_a_synthetic_parent_with_a_child_that_made_real_calls_keeps_the_record_and_logs(
    tmp_path, caplog
):
    pair(tmp_path, child_log=True)  # run-b keeps the fixture's real-model calls
    with caplog.at_level(logging.WARNING, logger=LOGGER):
        assert kinds(tmp_path)["run-b"] == ["Model provider"] * 2
    assert any("mixes run kinds" in r.getMessage() for r in caplog.records)


def _break_unreadable_log(workspace: Path) -> None:
    write_calls(workspace / "runs" / "run-a", ["{not json"])


def _break_missing_folder(workspace: Path) -> None:
    shutil.rmtree(workspace / "runs" / "run-a")


def _break_linked_folder(workspace: Path) -> None:
    a = workspace / "runs" / "run-a"
    a.rename(workspace / "runs" / "run-a-real")
    a.symlink_to(workspace / "runs" / "run-a-real")


def _break_cycle(workspace: Path) -> None:
    state(workspace, "run-a", "run-b")
    (workspace / "runs" / "run-a" / "live" / "calls.jsonl").unlink()


def _break_foreign_record(workspace: Path) -> None:
    state(workspace, "run-b", "../run-a")


def _break_other_run(workspace: Path) -> None:
    path = workspace / "runs" / "run-a" / "workflow.json"
    other = json.loads(path.read_text())
    other["run"]["as_of"] = "2020-01-01"
    path.write_text(json.dumps(other))


@pytest.mark.parametrize(
    "damage",
    [
        _break_unreadable_log,
        _break_missing_folder,
        _break_linked_folder,
        _break_cycle,
        _break_foreign_record,
        _break_other_run,
    ],
)
def test_an_unreadable_chain_keeps_the_record_and_logs(tmp_path, caplog, damage):
    pair(tmp_path)
    damage(tmp_path)
    with caplog.at_level(logging.WARNING, logger=LOGGER):
        assert kinds(tmp_path)["run-b"] == ["Model provider"] * 2
    assert caplog.records


def test_a_replay_module_is_not_remapped(tmp_path):
    pair(tmp_path)
    folder = tmp_path / "runs" / "run-b"
    _, workflow, _ = workflow_run(folder)
    held = {"CP-0": "live-provider", "CP-1": "retained-response-replay"}
    assert displayed_execution(folder, workflow, held) == {
        "CP-0": "synthetic",
        "CP-1": "retained-response-replay",
    }


def test_a_run_outside_a_runs_folder_reads_as_today(tmp_path, caplog):
    pair(tmp_path)
    elsewhere = tmp_path / "elsewhere" / "run-b"
    shutil.copytree(tmp_path / "runs" / "run-b", elsewhere)
    _, workflow, _ = workflow_run(elsewhere)
    held = {"CP-0": "live-provider", "CP-1": "live-provider"}
    with caplog.at_level(logging.WARNING, logger=LOGGER):
        assert displayed_execution(elsewhere, workflow, held) == held
    assert caplog.records == []


def short_root() -> Path:
    return Path(tempfile.mkdtemp(prefix="s95"))


def test_a_delivery_only_resume_of_a_synthetic_run_delivers_the_synthetic_words(
    tmp_path,
    synthetic_marks,  # noqa: F811
    monkeypatch,
):
    """Adapted from the S9.4 adversary's probe_chain.py, which has no inbox record for B."""
    real_deliver, failed = cpos.deliver, []

    def deliver_once_fails(manifest, staging):
        if not failed:
            failed.append(True)
            raise RuntimeError("delivery interrupted")
        return real_deliver(manifest, staging)

    monkeypatch.setattr(cpos, "deliver", deliver_once_fails)
    layout = ensure_layout(short_root())
    a, b = layout.runs / "run-a", layout.runs / "run-b"
    argv = launch(tmp_path, "--live", "--ruling", str(RULING), pathway="lite_credit_assessment")
    argv[argv.index("--out") + 1] = str(a)
    routes = list(
        prepare(
            tmp_path / "context.json",
            tmp_path / "issuer",
            tmp_path / "preview",
            config="sol-medium",
            cap="15",
        ).plan.layout.routes
    )
    synthetic_marks.answer = lambda context: answer(context, routes)
    try:
        main(argv)  # the launcher may report the interrupted delivery as a status, not raise
    except RuntimeError:
        pass
    assert failed
    assert (a / "live" / "calls.jsonl").exists() and not list(a.glob("completed-*.json"))
    for rid, parent in (("run-a", ""), ("run-b", "run-a")):
        runs.save(
            layout,
            runs.Record(
                rid,
                "lite_credit_assessment",
                rid,
                "failed",
                "2026-11-29T00:00:00Z",
                issuer_id="iss1",
                issuer_name="Issuer 1",
                as_of="2026-11-01",
                model="gpt",
                effort="balanced",
                config="copilot-sol-medium",
                resumed_from=parent,
                retained_modules=("CP-0",) if parent else (),
            ),
        )
    shutil.copytree(a / "requests", b / "requests")
    argv_b = [str(b) if arg == str(a) else arg for arg in argv]
    assert main(argv_b) == 0
    assert not (b / "live" / "calls.jsonl").exists()

    (delivery,) = (b / "deliveries").iterdir()
    view = json.loads((delivery / "view.json").read_text())
    words = {m["limitations"][0] for m in view["modules"]}
    assert words == {SYNTHETIC}, words
    completed = json.loads(next(b.glob("completed-*.json")).read_text())
    assert set(completed["module_execution"].values()) == {"live-provider"}  # not rewritten

    rows = {
        m["execution"]
        for m in build_library(layout.engine, layout.root / "lib").runs[-1]["modules"]
    }
    assert rows == {EXECUTION_WORDS["synthetic"]}, rows
    assert set(snap.load_run(b, []).execution.values()) == {"synthetic"}
    assert LIVE not in "".join(p.read_text() for p in delivery.rglob("*.md"))
