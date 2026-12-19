"""E-DL-08c: a resumed run reads the run kind its resume chain shows, by one rule.

The link is the inbox record ``state/<id>.json`` (``resumed_from``); the completion record keeps
what the run recorded; mixed chains and unreadable ancestors keep it and are logged.
"""

from __future__ import annotations

import json
import logging
import os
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
    chain_execution,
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
    state(workspace, "run-a")  # every inbox run has a record; a root names no parent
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


def test_a_synthetic_parent_with_a_child_that_made_real_calls_reads_not_recorded_and_logs(
    tmp_path, caplog
):
    pair(tmp_path, child_log=True)  # run-b keeps the fixture's real-model calls
    with caplog.at_level(logging.WARNING, logger=LOGGER):
        assert kinds(tmp_path)["run-b"] == ["Not recorded"] * 2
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
def test_an_unreadable_chain_reads_not_recorded_and_logs(tmp_path, caplog, damage):
    pair(tmp_path)
    damage(tmp_path)
    with caplog.at_level(logging.WARNING, logger=LOGGER):
        assert kinds(tmp_path)["run-b"] == ["Not recorded"] * 2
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


@pytest.fixture
def short_root(request):
    """A short root for socket-length paths, removed when the test ends."""
    roots: list[Path] = []

    def make() -> Path:
        roots.append(Path(tempfile.mkdtemp(prefix="s95")))
        return roots[-1]

    request.addfinalizer(lambda: [shutil.rmtree(r, ignore_errors=True) for r in roots])
    return make


def test_a_delivery_only_resume_of_a_synthetic_run_delivers_the_synthetic_words(
    tmp_path,
    synthetic_marks,  # noqa: F811
    monkeypatch,
    short_root,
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


# --- S9.5 fix 1: every ancestor is the same run; mutation survivors killed (probe K1-K15) ---


def set_mode(folder: Path, mode: str = "live-provider") -> None:
    path = folder / "workflow.json"
    path.write_text(json.dumps({**json.loads(path.read_text()), "execution": mode}))


def run_of(folder: Path) -> dict:
    return workflow_run(folder)[2]


def chain(folder: Path, run: object = "own") -> str | None:
    return chain_execution(folder, "live-provider", run_of(folder) if run == "own" else run)


def synthetic_pair(workspace: Path, **parent_spec: str) -> tuple[Path, Path]:
    """Parent a is marked synthetic (spec may make it another issuer's); b has no log."""
    a = make_run(workspace, "run-a", **parent_spec)
    synthetic_calls(a)
    b = make_run(workspace, "run-b")
    set_mode(a)
    set_mode(b)
    (b / "live" / "calls.jsonl").unlink()
    state(workspace, "run-a")
    state(workspace, "run-b", "run-a")
    return a, b


def test_k1_a_state_record_that_is_not_the_runs_own_keeps_the_record(tmp_path):
    _, b = synthetic_pair(tmp_path)
    (tmp_path / "state" / "run-b.json").write_text(
        json.dumps({"id": "other", "resumed_from": "run-a"})
    )
    assert chain(b) is None


@pytest.mark.parametrize("odd", [7, ["run-a"], {"x": 1}])
def test_k2_a_non_string_resumed_from_refuses_without_raising(tmp_path, odd):
    _, b = synthetic_pair(tmp_path)
    (tmp_path / "state" / "run-b.json").write_text(json.dumps({"id": "run-b", "resumed_from": odd}))
    assert chain(b) is None


def test_k3_a_hidden_parent_name_keeps_the_record(tmp_path):
    a, b = synthetic_pair(tmp_path)
    shutil.copytree(a, tmp_path / "runs" / ".hidden")
    state(tmp_path, "run-b", ".hidden")
    assert chain(b) is None


def test_k4_another_runs_marked_ancestor_keeps_the_record(tmp_path):
    _, b = synthetic_pair(tmp_path, as_of="2020-01-01")
    assert chain(b) is None


def test_k5_a_garbage_ancestor_log_keeps_the_record(tmp_path):
    a, b = synthetic_pair(tmp_path)
    write_calls(a, ["{not json"])
    assert chain(b) is None


def test_k6_an_unknown_recorded_mode_keeps_the_record(tmp_path):
    a, b = synthetic_pair(tmp_path)
    set_mode(a, "weird")
    assert chain(b) is None


@pytest.mark.parametrize("run", ["own", None, "not a mapping"])
def test_k7_k8_m1_a_foreign_ancestor_never_reads_synthetic(tmp_path, caplog, run):
    """Another issuer's run, recorded synthetic or marked by its log, is not this run's ancestor;
    with no shown run (the app passes ``manifest.get('run')``) none can be shown to be."""
    a, b = synthetic_pair(tmp_path, issuer_id="zzz", issuer_name="Other")
    set_mode(a, "synthetic")
    (a / "live" / "calls.jsonl").unlink()
    with caplog.at_level(logging.WARNING, logger=LOGGER):
        assert chain(b, run) is None
    assert caplog.records


@pytest.mark.parametrize("run", ["own", None])
def test_m1_a_foreign_marked_ancestor_never_reads_synthetic(tmp_path, run):
    _, b = synthetic_pair(tmp_path, issuer_id="zzz", issuer_name="Other")
    assert chain(b, run) is None


def test_m1_the_same_runs_recorded_synthetic_ancestor_still_reads_synthetic(tmp_path):
    a, b = synthetic_pair(tmp_path)
    set_mode(a, "synthetic")
    (a / "live" / "calls.jsonl").unlink()
    assert chain(b) == "synthetic"


def test_k9_a_synthetic_run_resumed_from_a_real_one_is_mixed(tmp_path):
    parent, child = make_run(tmp_path, "run-a"), make_run(tmp_path, "run-b")
    set_mode(parent)
    set_mode(child)
    synthetic_calls(child)
    state(tmp_path, "run-a")
    state(tmp_path, "run-b", "run-a")
    assert chain_execution(child, "synthetic", run_of(child)) is None


def test_k10_a_linked_live_folder_keeps_the_record(tmp_path):
    _, b = synthetic_pair(tmp_path)
    shutil.rmtree(b / "live")
    (tmp_path / "elsewhere").mkdir()
    (b / "live").symlink_to(tmp_path / "elsewhere")
    assert chain(b) is None


def _synthetic_root_chain(workspace: Path, names: list[str]) -> Path:
    """names[0] made synthetic calls; every later run was resumed and made none."""
    for index, name in enumerate(names):
        folder = make_run(workspace, name)
        set_mode(folder)
        if index == 0:
            synthetic_calls(folder)
            state(workspace, name)
        else:
            (folder / "live" / "calls.jsonl").unlink()
            state(workspace, name, names[index - 1])
    return workspace / "runs" / names[-1]


def test_k11_a_real_root_without_a_log_under_a_synthetic_run_is_mixed(tmp_path):
    root, middle, last = (make_run(tmp_path, n) for n in ("run-r", "run-s", "run-c"))
    for folder in (root, middle, last):
        set_mode(folder)
    (root / "live" / "calls.jsonl").unlink()
    synthetic_calls(middle)
    (last / "live" / "calls.jsonl").unlink()
    state(tmp_path, "run-r")
    state(tmp_path, "run-s", "run-r")
    state(tmp_path, "run-c", "run-s")
    assert chain(last) is None


def test_k12_a_three_hop_chain_to_a_synthetic_root_reads_synthetic(tmp_path):
    last = _synthetic_root_chain(tmp_path, ["r0", "r1", "r2"])
    assert chain(last) == "synthetic"


def test_k13_a_real_grandparent_with_its_log_makes_the_chain_mixed(tmp_path):
    grand, parent, child = (make_run(tmp_path, n) for n in ("r0", "r1", "r2"))
    for folder in (grand, parent, child):
        set_mode(folder)
    synthetic_calls(parent)
    (child / "live" / "calls.jsonl").unlink()
    state(tmp_path, "r0")
    state(tmp_path, "r1", "r0")
    state(tmp_path, "r2", "r1")
    assert chain(child) is None


def test_k14_a_cycle_keeps_the_record(tmp_path):
    a, b = synthetic_pair(tmp_path)
    (a / "live" / "calls.jsonl").unlink()
    state(tmp_path, "run-a", "run-b")
    assert chain(b) is None


def test_k15_a_replay_ancestor_keeps_the_recorded_replay_kind(tmp_path):
    a, b = synthetic_pair(tmp_path)
    set_mode(a, "retained-response-replay")
    (a / "live" / "calls.jsonl").unlink()
    assert chain(b) == "retained-response-replay"


AS_ROOT = hasattr(os, "geteuid") and os.geteuid() == 0  # no geteuid on Windows


@pytest.mark.skipif(AS_ROOT, reason="root reads any file")
def test_l1_warnings_carry_no_absolute_path(tmp_path, caplog):
    a, b = synthetic_pair(tmp_path)
    (a / "workflow.json").chmod(0)
    try:
        with caplog.at_level(logging.WARNING, logger=LOGGER):
            assert chain(b) is None
    finally:
        (a / "workflow.json").chmod(0o600)
    assert caplog.records
    assert all(str(tmp_path) not in r.getMessage() for r in caplog.records)
