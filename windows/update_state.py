"""Inspect stopped workflow state and copy the stores and run records used by startup."""

from __future__ import annotations

import os
import re
import shutil
import sqlite3
import stat
from contextlib import AbstractContextManager, closing, nullcontext
from pathlib import Path

from deploy_workflow.inbox import filing, runs
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.run_start import submissions
from react_frontend.market import _read_options
from windows import bootstrap
from windows.ownership import directory, is_reparse_point, locked

_BUSY = "Work is queued, running, sealed or staged. Reopen Credit OS and resolve it first."
_UNKNOWN = "State could not be classified. Ask the maintainer to inspect it before updating."
_UNKNOWN_DB = "Unknown database or unsupported SQLite sidecar. Ask the maintainer before updating."
_META = "SELECT value FROM meta WHERE key = 'schema_version'"
_USER_VERSION = "PRAGMA user_version"
_STATE_TEMP = re.compile(
    r"\..+\.(?:json|pid)\.[a-z0-9_]{8}\.tmp|"
    rf"\.resume-{submissions._RUN_ID.pattern}-(?:local|a[1-9][0-9]*)\.tmp-[0-9a-f]{{32}}"
)
_RESUME_ISSUED = re.compile(r"\.resume-(.+)-(?:local|a[1-9][0-9]*)\.issued")
_SIDECARS = ("", "-wal", "-shm")
_SQLITE_ENDINGS = tuple(
    extension + sidecar
    for extension in (".db", ".sqlite", ".sqlite3")
    for sidecar in (*_SIDECARS, "-journal")
)

type Shapes = dict[Path, list[tuple[object, ...]]]
type _Specs = dict[Path, tuple[str, str]]


class StateRefused(ValueError):
    """The stopped state cannot be used for an update."""


def _present(path: Path) -> bool:
    try:
        path.lstat()
    except FileNotFoundError:
        return False
    return True


def _entries(folder: Path) -> list[Path]:
    return list(directory(folder).iterdir()) if _present(folder) else []


def _require_regular(info: os.stat_result) -> None:
    if not stat.S_ISREG(info.st_mode) or is_reparse_point(info) or info.st_nlink != 1:
        raise StateRefused(_UNKNOWN)


def watcher_guard(workspace: Path) -> AbstractContextManager[None]:
    """Hold an existing watcher lock for callers coordinating with older services."""
    engine = directory(workspace) / "_engine"
    if _present(engine):
        watcher = directory(engine) / "watcher.lock"
        if _present(watcher):
            return locked(watcher, "A workflow service still holds the workspace. Close it first.")
    return nullcontext()


def _load_record(layout: Layout, path: Path) -> runs.Record | None:
    if path.name.startswith("summary-") and path.is_dir():
        directory(path)
        return None
    _require_regular(path.lstat())
    if path.suffix != ".json" or path.name.startswith("."):
        return None
    bootstrap._read_object(path, _UNKNOWN)
    if path.name == filing.REGISTRY_NAME:
        filing._load(layout)
        return None
    record = runs._load(path)
    if record.id != path.stem:
        raise StateRefused(_UNKNOWN)
    return record


def _check_side_record(path: Path, ids: set[str]) -> None:
    if _STATE_TEMP.fullmatch(path.name) or (path.name.startswith("summary-") and path.is_dir()):
        return
    if path.suffix == ".json" and not path.name.startswith("."):
        return
    if path.suffix == ".pid" and path.stem in ids and int(path.read_text(encoding="ascii")) > 0:
        return
    match = _RESUME_ISSUED.fullmatch(path.name)
    if match is not None and match[1] in ids:
        approval = submissions._parse_issued_lines(path.read_text(encoding="ascii").split())
        approval.limits()
        if re.fullmatch(r"[0-9a-f]{64}", approval.digest):
            return
    raise StateRefused(_UNKNOWN)


def _check_staging(layout: Layout, ids: set[str]) -> None:
    reference = layout.engine / "reference_portfolios"
    if _present(reference):
        directory(reference)
    for folder in (layout.runs, layout.drops, reference / "runs"):
        for entry in _entries(folder):
            unrecorded_drop = folder == layout.drops and entry.name not in ids
            if unrecorded_drop and not entry.name.startswith(".stage-"):
                raise StateRefused(_UNKNOWN)
    for upload in _entries(layout.uploads):
        if _present(directory(upload) / "sealed"):
            raise StateRefused(_BUSY)


def check_work(workspace: Path) -> None:
    """Read scheduler state under caller-held exclusion, refusing busy or unknown work."""
    try:
        layout = Layout(directory(workspace))
        if not _present(layout.engine):
            return
        directory(layout.engine)
        entries = _entries(layout.state)
        records = [record for path in entries if (record := _load_record(layout, path)) is not None]
        if any(record.status in {"queued", "running"} for record in records):
            raise StateRefused(_BUSY)
        ids = {record.id for record in records}
        for path in entries:
            _check_side_record(path, ids)
        _check_staging(layout, ids)
    except StateRefused:
        raise
    except (OSError, ValueError, RecursionError, bootstrap.StartRefused) as error:
        raise StateRefused(_UNKNOWN) from error


def _specs(workspace: Path, accounts: Path) -> _Specs:
    return {
        accounts / "accounts.db": ("accounts", _META),
        workspace / "signal/signal.db": ("signal", _META),
        workspace / "_engine/library/library.db": ("library", _META),
        workspace / "_engine/market.sqlite": ("market", _USER_VERSION),
        accounts / "screens.db": ("screens", _USER_VERSION),
        accounts / "watchlists.db": ("coverage", _USER_VERSION),
    }


def _inventory(root: Path, specs: _Specs, omitted: set[Path]) -> set[Path]:
    selected: set[Path] = set()
    folders = [root]
    while folders:
        for path in _entries(folders.pop()):
            if path in omitted:
                continue
            info = path.lstat()
            if is_reparse_point(info) or stat.S_ISLNK(info.st_mode):
                raise StateRefused(_UNKNOWN)
            if path.name.casefold().endswith(_SQLITE_ENDINGS):
                _require_regular(info)
                selected.add(path)
            elif stat.S_ISDIR(info.st_mode):
                folders.append(path)
    allowed = {
        base.with_name(base.name + sidecar)
        for base in specs.keys() & selected
        for sidecar in _SIDECARS
    }
    if selected - allowed:
        raise StateRefused(_UNKNOWN_DB)
    return selected


def _settings_directory(settings: dict[str, object], key: str) -> Path:
    value = settings.get(key)
    if not isinstance(value, str) or not Path(value).is_absolute():
        raise StateRefused("State settings are incomplete. Restore the installation settings.")
    path = Path(value)
    directory(path if key != "accounts_directory" or _present(path) else path.parent)
    return path


def copy_state(target: Path, settings: dict[str, object]) -> dict[str, object]:
    """Copy stopped SQLite stores and run records into private staging and return its settings."""
    workspace = _settings_directory(settings, "workspace_root")
    accounts = _settings_directory(settings, "accounts_directory")
    directory(target)
    if target.is_relative_to(workspace) or target.is_relative_to(accounts):
        raise StateRefused("The state contains the updater's staging area. Ask the maintainer.")
    if accounts.is_relative_to(workspace):
        raise StateRefused("The accounts folder is inside the workspace. Check the settings.")
    layout = Layout(workspace)
    omitted = {layout.runs, layout.drops, layout.uploads, layout.engine / "watcher.lock"}
    omitted.add(layout.engine / "reference_portfolios/runs")
    specs = _specs(workspace, accounts)
    inventories = (
        (workspace, target / "w", _inventory(workspace, specs, omitted)),
        (accounts, target / "a", _inventory(accounts, specs, {workspace})),
    )
    for root, dest, files in inventories:
        dest.mkdir(mode=0o700)
        for source in sorted(files):
            path = dest / source.relative_to(root)
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, path)
    records = target / "w" / layout.state.relative_to(workspace)
    records.mkdir(parents=True, exist_ok=True)
    for record in runs._record_files(layout):
        if record.name.startswith("summary-") and record.is_dir():
            continue
        shutil.copyfile(record, records / record.name)
    return settings | {
        "workspace_root": str(target / "w"),
        "accounts_directory": str(target / "a"),
    }


def database_shapes(slot: Path, schema: dict[str, int], *, prepare: bool = False) -> Shapes:
    """Inspect a disposable copy, optionally disabling its background market reads."""
    specs = _specs(directory(slot / "w"), directory(slot / "a"))
    files = _inventory(slot, specs, {slot / "w/_engine/watcher.lock"})
    shapes: Shapes = {}
    for path, (family, query) in specs.items():
        if path not in files:
            continue
        with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db:
            expected = 0 if family in {"screens", "coverage"} else schema[family]
            row = db.execute(query).fetchone()
            if row is None or str(row[0]) != str(expected):
                raise StateRefused(_UNKNOWN)
            if db.execute("PRAGMA quick_check").fetchone() != ("ok",):
                raise StateRefused(_UNKNOWN)
            shapes[path] = db.execute(
                "SELECT type, name, sql FROM sqlite_schema ORDER BY type, name"
            ).fetchall()
            if prepare and family == "market":
                _quiet_market(db)
    return shapes


def _quiet_market(db: sqlite3.Connection) -> None:
    db.row_factory = sqlite3.Row
    if _read_options(db).enabled:
        with db:
            db.execute(
                "UPDATE options SET value = json_set(value, '$.enabled', json('false')) "
                "WHERE id = 1"
            )
