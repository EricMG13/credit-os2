"""Exercise update refusals and SQLite copies with real workspace files."""

from __future__ import annotations

import shutil
import sqlite3
import tomllib
from contextlib import closing
from dataclasses import fields
from inspect import formatannotation
from pathlib import Path
from typing import get_args, get_type_hints

import pytest

from deploy_workflow.inbox import filing, runs
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.run_expectations import Item
from deploy_workflow.run_start import submissions
from react_frontend import market
from windows.ownership import LeaseRefused, locked
from windows.update_state import check_work, copy_state, database_shapes, watcher_guard

_RUN_ID = "20261221-120000-01"
_CONTEXT = Path(__file__).resolve().parents[1] / "cases/context/research-minimal.json"
_BUSY = "Reopen Credit OS and resolve it first"
RECORD_FIELDS: dict[int, tuple[str, ...]] = {
    1: (
        "id: str",
        "pathway: str",
        "folder: str",
        "status: Status",
        "claimed_at: str",
        "issuer_id: str",
        "issuer_name: str",
        "as_of: str",
        "files: tuple[str, ...]",
        "started_at: str",
        "ended_at: str",
        "pid: int",
        "reason: str",
        "report: str",
        "name_differs: bool",
        "prepared: bool",
        "submission: str",
        "modules: tuple[str, ...]",
        "preset_modules: tuple[str, ...] | None",
        "max_turns: int",
        "level: str",
        "model: str",
        "effort: str",
        "submitted_by: str",
        "account_id: int | None",
        "digest: str",
        "prior: str",
        "cap: str",
        "approved_summary_limits: list[Item] | None",
        "newest_document_date: str",
        "config: str",
        "resumed_from: str",
        "retained_modules: tuple[str, ...]",
        "signal_authority_required: bool",
        "Status: ('queued', 'running', 'finished', 'failed', 'capped', 'rejected', 'interrupted')",
        "Item.id: str",
        "Item.scope: str",
        "Item.outcome: str",
        "Item.reason: str",
        "Item.fix: str",
        "Item.basis: str",
        "Item.evidence: Literal['per method', 'observed offline', 'observed live']",
        "Item.counted: bool",
        "Item.inherited_from: list[str]",
    ),
}


def test_run_record_fields_follow_the_declared_version() -> None:
    project = Path(__file__).resolve().parents[1] / "pyproject.toml"
    metadata = tomllib.loads(project.read_text(encoding="utf-8"))
    version = metadata["tool"]["credit-os"]["windows-runtime"]["data_schema"]["run_records"]
    actual = (
        *(f"{field.name}: {field.type}" for field in fields(runs.Record)),
        f"Status: {get_args(runs.Status)}",
        *(
            f"Item.{name}: {formatannotation(hint)}"
            for name, hint in get_type_hints(Item, include_extras=True).items()
        ),
    )
    assert actual == RECORD_FIELDS.get(version), "raise run_records and add the fields"


@pytest.fixture
def layout(tmp_path: Path) -> Layout:
    result = Layout(tmp_path.resolve() / "Workflow state")
    for folder in (result.state, result.runs, result.drops, result.uploads):
        folder.mkdir(parents=True)
    return result


def _save(layout: Layout, status: runs.Status) -> runs.Record:
    record = runs.Record(
        _RUN_ID,
        "credit_snapshot",
        "Northbridge Group",
        status,
        "2026-12-21T12:00:00Z",
        issuer_id="northbridge-group",
        issuer_name="Northbridge Group",
        as_of="2026-10-31",
        modules=("CP-1",),
        prepared=True,
    )
    runs.save(layout, record)
    return record


def _files(root: Path) -> dict[Path, bytes]:
    return {path.relative_to(root): path.read_bytes() for path in root.rglob("*") if path.is_file()}


@pytest.mark.parametrize("status", ["queued", "running"])
def test_queued_and_running_records_refuse_update(layout: Layout, status: runs.Status) -> None:
    _save(layout, status)
    with pytest.raises(ValueError, match=_BUSY):
        check_work(layout.root)


def test_sealed_submission_refuses_update(layout: Layout) -> None:
    sid = submissions.new(layout)
    check_work(layout.root)
    assert submissions.seal(layout, sid).is_dir()
    with pytest.raises(ValueError, match=_BUSY):
        check_work(layout.root)
    submissions.unseal(layout, sid)
    check_work(layout.root)


def test_staged_resume_without_new_record_refuses_update(layout: Layout) -> None:
    record = _save(layout, "interrupted")
    source = layout.drops / record.id
    source.mkdir()
    context = _CONTEXT.read_bytes()
    (source / "context.json").write_bytes(context)
    (layout.runs / record.id / "requests").mkdir(parents=True)
    check_work(layout.root)

    new_id = "20261221-120000-02"
    drop = layout.drops / new_id
    stage = layout.drops / f".stage-{new_id}-{'a' * 32}"
    shutil.copytree(source, stage)
    (layout.runs / stage.name).mkdir()
    check_work(layout.root)
    stage.rename(drop)
    (layout.runs / new_id / "requests").mkdir(parents=True)
    assert (drop / "context.json").read_bytes() == context
    assert runs.load_all(layout) == [record]
    with pytest.raises(ValueError, match="Ask the maintainer to inspect it"):
        check_work(layout.root)
    submissions.cleanup_staged_resume(layout, new_id)
    check_work(layout.root)


def test_unreadable_record_refuses_update(layout: Layout) -> None:
    record = _save(layout, "finished")
    for suffix in ("json", "pid"):
        (layout.state / f".{record.id}.{suffix}.abc123_x.tmp").touch()
    (layout.state / f".resume-{record.id}-a1.tmp-{'a' * 32}").touch()
    (layout.state / "summary-abc123_x").mkdir()
    check_work(layout.root)
    (layout.state / f"{record.id}.json").write_bytes(b"\xff")
    with pytest.raises(ValueError, match="Ask the maintainer to inspect it"):
        check_work(layout.root)


@pytest.fixture
def copy_locations(layout: Layout) -> tuple[Path, dict[str, object]]:
    accounts = layout.root.with_name("Account state")
    target = layout.root.with_name("Startup copy")
    accounts.mkdir()
    target.mkdir()
    return target, {
        "version": 1,
        "workspace_root": str(layout.root),
        "accounts_directory": str(accounts),
        "port": 8765,
    }


@pytest.mark.parametrize("accounts_exist", [True, False])
def test_idle_history_is_unchanged_and_copy_omits_workflow_files(
    layout: Layout, copy_locations: tuple[Path, dict[str, object]], accounts_exist: bool
) -> None:
    record = _save(layout, "finished")
    filing.issuer_folder(layout, record.issuer_id, record.issuer_name)
    drop = layout.drops / record.id
    drop.mkdir()
    (drop / "context.json").write_bytes(_CONTEXT.read_bytes())
    run = layout.runs / record.id
    run.mkdir()
    (run / "report.md").write_text("# Northbridge Group\n", encoding="utf-8")
    sid = submissions.new(layout)
    (submissions.files_folder(layout, sid) / "notes.txt").write_bytes(b"Draft notes")
    watcher = layout.engine / "watcher.lock"
    watcher.write_bytes(b"watcher\n")
    summary = layout.state / "summary-retained.json"
    summary.mkdir()
    (summary / "notes.txt").write_bytes(b"Local summary")
    before = _files(layout.root)
    target, settings = copy_locations
    if not accounts_exist:
        Path(str(settings["accounts_directory"])).rmdir()
    with locked(watcher, "Watcher already locked"):
        with (
            pytest.raises(LeaseRefused, match="A workflow service still holds the workspace"),
            watcher_guard(layout.root),
        ):
            pytest.fail("a second watcher acquired the lock")
        check_work(layout.root)
        assert copy_state(target, settings) == settings | {
            "workspace_root": str(target / "w"),
            "accounts_directory": str(target / "a"),
        }
    record_path = Path("_engine/state", f"{record.id}.json")
    assert _files(target / "w") == {record_path: before[record_path]}
    assert list((target / "a").iterdir()) == []
    assert _files(layout.root) == before


def test_unknown_database_is_refused_before_copying(
    layout: Layout, copy_locations: tuple[Path, dict[str, object]]
) -> None:
    target, settings = copy_locations
    with closing(sqlite3.connect(layout.engine / "other.sqlite3")) as db:
        db.execute("CREATE TABLE retained (id INTEGER PRIMARY KEY)")
    before = _files(layout.root)
    with pytest.raises(ValueError, match="Unknown database"):
        copy_state(target, settings)
    assert list(target.iterdir()) == []
    assert _files(layout.root) == before


def test_copied_market_store_opens_with_last_committed_wal_write(
    layout: Layout, copy_locations: tuple[Path, dict[str, object]]
) -> None:
    target, settings = copy_locations
    original = layout.engine / "market.sqlite"
    desk = market.Desk(layout.root)
    with closing(desk._connect()) as db, db:
        assert db.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"

    main_bytes = original.read_bytes()
    with closing(sqlite3.connect(original)) as reader:
        reader.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)
        reader.execute("BEGIN")
        assert reader.execute("SELECT value FROM options").fetchall() == []
        desk.configure(market.Options(interval_minutes=45))

    assert original.read_bytes() == main_bytes
    assert original.with_name("market.sqlite-wal").stat().st_size > 32
    before = _files(layout.root)
    copy_state(target, settings)
    copied = target / "w/_engine/market.sqlite"
    for suffix in ("", "-wal", "-shm"):
        assert (
            copied.with_name(copied.name + suffix).read_bytes()
            == before[Path(f"_engine/market.sqlite{suffix}")]
        )
    assert database_shapes(target, {"market": 2})[copied]
    with closing(market.Desk(target / "w")._connect()) as db:
        assert market._read_options(db).interval_minutes == 45
    assert _files(layout.root) == before
