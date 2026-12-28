"""Apply scheduler admission to every connected view of a native publication."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import sqlite3
import stat
import threading
from collections import OrderedDict
from collections.abc import Callable, Mapping
from contextlib import closing
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any, BinaryIO, get_args

from deploy_workflow.credit_os import library_store
from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq.evidence_resolver import EvidenceConfig
from deploy_workflow.platform_io import flags as flag_bits
from deploy_workflow.platform_io import regular_open
from deploy_workflow.run_start import submissions
from deploy_workflow.storage_core.protocols import StoreError

_LOG = logging.getLogger(__name__)
_CHUNK_SIZE = 512 * 1024
_LOCK = threading.Lock()
EXPORT_PREFIX = "window.CREDIT_OS_DATA="
EXPORT_KEYS = ("catalogue", "workspace", "activity", "chips")
# The last publication parsed, with the sha256 of the bytes it was parsed from. One service reads
# one publication, and parsing it on every request grew with every run it lists
# (VERIFICATION.md 2026-11-18). The file is read and hashed on every request: its timestamps do
# not show every change (a rewrite in place under a restored time, a write through a mapping).
_kept: tuple[str, dict[str, Any]] | None = None
_kept_chip_index: tuple[Mapping[str, Any], Mapping[str, Mapping[str, Any]]] | None = None

type _StatToken = tuple[int, int, int, int, int]
type _CachedRecord = tuple[_StatToken | None, runs.Status | None, str | None, int | None]

_ADMISSION_LOCK = threading.Lock()
_ADMISSION_CACHE_SIZE = 64
_admission_cache: OrderedDict[str, dict[str, _CachedRecord]] = OrderedDict()


class _LinkedStateError(OSError):
    """A linked scheduler record makes the entire admission scan untrustworthy."""


@dataclass(frozen=True)
class AdmissionFilter:
    unfinished: frozenset[str]
    unreadable_stems: frozenset[str]
    digest: str
    state_blocked: bool = False

    def is_hidden(self, folder: object) -> bool:
        return self.state_blocked or (
            isinstance(folder, str)
            and (folder in self.unfinished or runs.name_key(folder) in self.unreadable_stems)
        )


def clear_admission_cache() -> None:
    """Discard the cached stat tokens and parsed scheduler records."""
    with _ADMISSION_LOCK:
        _admission_cache.clear()


def _publication_run_hidden(layout: Layout, folder: str) -> bool:
    state = admitted_filter(layout)
    if state.state_blocked or runs.name_key(folder) in state.unreadable_stems:
        raise StoreError("Publication run admission is unavailable.")
    return state.is_hidden(folder)


def publication_evidence(
    layout: Layout, catalog_dir: Path | None, outside: tuple[Path, ...]
) -> EvidenceConfig:
    return EvidenceConfig(
        layout,
        catalog_dir,
        outside,
        partial(_publication_run_hidden, layout),
        lambda folder: run_owner_lookup(layout)(folder),
    )


def _stat_token(info: os.stat_result) -> _StatToken:
    return info.st_mode, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _is_link(info: os.stat_result) -> bool:
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def _state_token(layout: Layout) -> _StatToken:
    # Check top down so the state path is never intentionally resolved through a link.
    for path in (layout.root, layout.engine, layout.state):
        info = path.lstat()
        if _is_link(info) or not stat.S_ISDIR(info.st_mode):
            raise OSError(f"{path.name} is not a plain directory")
    return _stat_token(info)


def _record_stats(state: Path) -> dict[str, os.stat_result]:
    records: dict[str, os.stat_result] = {}
    with os.scandir(state) as entries:
        for entry in entries:
            name = entry.name
            if (
                not os.path.normcase(name).endswith(".json")
                or name == runs._REGISTRY
                or name.startswith(".")
            ):
                continue
            if os.name == "nt":
                # Windows DirEntry.stat can omit the file index needed to detect replacement.
                info = (state / name).lstat()
            else:
                info = entry.stat(follow_symlinks=False)
            if _is_link(info):
                raise _LinkedStateError(f"{name} is a linked scheduler record")
            records[name] = info
    return records


def _decode_record(raw: bytes) -> runs.Record:
    # Follow runs._load's record schema using bytes from the guarded file descriptor.
    data = json.loads(raw.decode("utf-8"))
    for field in ("files", "modules", "retained_modules"):
        data[field] = runs._names(data.get(field, []))
    data["preset_modules"] = runs._optional_names(data.get("preset_modules"))
    data["approved_summary_limits"] = runs.approved_summary_limits(
        data.get("approved_summary_limits")
    )
    record = runs.Record(**data)
    runs._typed(record)
    if record.account_id is not None and (
        type(record.account_id) is not int or record.account_id < 1
    ):
        raise ValueError("account_id must be a positive integer")
    if record.status not in get_args(runs.Status):
        raise ValueError("unknown scheduler status")
    return record


def _same_record(path_info: os.stat_result, opened_info: os.stat_result) -> bool:
    path_token = _stat_token(path_info)
    opened_token = _stat_token(opened_info)
    if os.name != "nt":
        return path_token == opened_token
    # On Windows lstat can report creation time where fstat reports change time.
    return path_token[:4] == opened_token[:4] and getattr(
        path_info, "st_birthtime_ns", None
    ) == getattr(opened_info, "st_birthtime_ns", None)


def _check_record_link(path: Path) -> None:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return
    if _is_link(info):
        raise _LinkedStateError(f"{path.name} is a linked scheduler record")


def _refresh_record(
    path: Path, info: os.stat_result, previous: _CachedRecord | None
) -> _CachedRecord:
    token = _stat_token(info)
    if previous is not None and previous[0] == token:
        return previous
    if not stat.S_ISREG(token[0]):
        return token, None, None, None
    try:
        reader = _open_regular_reader(path)
        if reader is None:
            raise OSError("scheduler record could not be opened")
        with reader:
            opened = os.fstat(reader.fileno())
            if not _same_record(info, opened):
                raise OSError("scheduler record changed before reading")
            raw = reader.read()
            if _stat_token(os.fstat(reader.fileno())) != _stat_token(opened):
                raise OSError("scheduler record changed during reading")
        record = _decode_record(raw)
    except OSError as error:
        _check_record_link(path)
        _LOG.debug("scheduler record %s withheld: %s", path.name, error)
        # A transient read error must be retried even if the file metadata stays the same.
        return None, None, None, None
    except (ValueError, TypeError, AttributeError, RecursionError) as error:
        _LOG.debug("scheduler record %s unreadable (%s)", path.name, type(error).__name__)
        return token, None, None, None
    return token, record.status, record.id, record.account_id


def _admission_result(records: Mapping[str, _CachedRecord]) -> AdmissionFilter:
    unfinished = frozenset(
        record_id
        for _, status, record_id, _ in records.values()
        if record_id is not None and status != "finished"
    )
    unreadable = frozenset(
        runs.name_key(Path(name).stem)
        for name, (_, status, _, _) in records.items()
        if status is None
    )
    encoded = json.dumps((sorted(unfinished), sorted(unreadable), False), separators=(",", ":"))
    return AdmissionFilter(unfinished, unreadable, hashlib.sha256(encoded.encode()).hexdigest())


_EMPTY_ADMISSION = _admission_result({})
_BLOCKED_ADMISSION = AdmissionFilter(frozenset(), frozenset(), "state-blocked", state_blocked=True)


def _stable_records(
    layout: Layout, before: _StatToken, previous: Mapping[str, _CachedRecord]
) -> dict[str, _CachedRecord]:
    state = layout.state
    for _ in range(3):
        try:
            records = _record_stats(state)
        except FileNotFoundError:
            current = None
        else:
            current = {
                name: _refresh_record(state / name, info, previous.get(name))
                for name, info in records.items()
            }
        after = _state_token(layout)
        if after[:2] != before[:2]:
            raise OSError("scheduler state directory was replaced during scan")
        if current is not None and after == before:
            return current
        before = after
    raise OSError("scheduler state directory did not stabilize after three scans")


def _scan_records(layout: Layout) -> dict[str, _CachedRecord] | None:
    """Return a validated record snapshot, or None when scheduler state is blocked."""
    state = layout.state
    with _ADMISSION_LOCK:
        try:
            try:
                before = _state_token(layout)
            except FileNotFoundError:
                _admission_cache.pop(str(state.resolve()), None)
                return {}
            key = str(state.resolve())
            current = _stable_records(layout, before, _admission_cache.get(key, {}))
        except OSError as error:
            _LOG.debug("scheduler state blocked: %s", error)
            return None
        _admission_cache[key] = current
        _admission_cache.move_to_end(key)
        if len(_admission_cache) > _ADMISSION_CACHE_SIZE:
            _admission_cache.popitem(last=False)
        return current


def admitted_filter(layout: Layout) -> AdmissionFilter:
    """Scan scheduler metadata and reopen only new or changed run records."""
    records = _scan_records(layout)
    if records is None:
        return _BLOCKED_ADMISSION
    return _admission_result(records) if records else _EMPTY_ADMISSION


def run_owner_lookup(layout: Layout) -> Callable[[str], int | None]:
    """Build an owner lookup for this request from stat-validated scheduler records."""
    owners: dict[str, int | None] = {}
    for name, (_, _, record_id, account_id) in (_scan_records(layout) or {}).items():
        key = runs.name_key(Path(name).stem)
        # The filename must be unique after normalization and agree with the record ID.
        owner = account_id if record_id is not None and runs.name_key(record_id) == key else None
        owners[key] = None if key in owners else owner

    def lookup(run_folder: str) -> int | None:
        return (
            owners.get(runs.name_key(run_folder)) if submissions._valid_run_id(run_folder) else None
        )

    return lookup


def has_library_db(layout: Layout) -> bool:
    """Select SQLite even for a linked database, which the store will refuse."""
    return os.path.lexists(library_store.db_path(layout.engine / "library"))


def open_library_ro(layout: Layout) -> sqlite3.Connection:
    """Open the local library publication for reading. The caller closes it."""
    return library_store.open_db(layout.engine / "library", read_only=True)


def publication_digest(layout: Layout) -> str | None:
    """Read the committed publication digest, or hash the legacy export if absent."""
    if has_library_db(layout):
        with closing(open_library_ro(layout)) as db:
            return library_store.get_publication_state(db).digest
    reader = _open_regular_reader(layout.engine / "library" / "data.js")
    if reader is None:
        return None
    with reader:
        return _stream_digest(reader, None)


def admitted_run_folders(layout: Layout) -> list[str] | None:
    """Read the admitted SQLite folder IDs, or report that SQLite is absent."""
    if not has_library_db(layout):
        return None
    flt = admitted_filter(layout)
    if flt.state_blocked:
        return []
    with closing(open_library_ro(layout)) as db:
        return library_store.list_run_folders(
            db, exclude_folders=flt.unfinished, exclude_unreadable_stems=flt.unreadable_stems
        )


def list_admitted_run_rows(layout: Layout) -> tuple[list[dict[str, Any]], dict[str, str]] | None:
    """Read admitted SQLite summaries and metadata from one committed revision."""
    if not has_library_db(layout):
        return None
    flt = admitted_filter(layout)
    with closing(open_library_ro(layout)) as db:
        db.execute("BEGIN")
        rows = (
            []
            if flt.state_blocked
            else library_store.list_runs(
                db, exclude_folders=flt.unfinished, exclude_unreadable_stems=flt.unreadable_stems
            )
        )
        return rows, library_store.read_meta(db)


def _invalid_json(constant: str) -> None:
    raise ValueError(f"invalid JSON constant {constant}")


def _decoded(raw: bytes) -> dict[str, Any]:
    """The assignment's JSON object; anything else is refused."""
    assignment = raw.decode("utf-8").rstrip()
    if not assignment.startswith(EXPORT_PREFIX) or not assignment.endswith(";"):
        raise ValueError("invalid issuer library export")
    snapshot = json.loads(assignment[len(EXPORT_PREFIX) : -1], parse_constant=_invalid_json)
    if not isinstance(snapshot, dict):
        raise TypeError("invalid issuer library snapshot")
    if any(not isinstance(snapshot.get(key), dict) for key in EXPORT_KEYS):
        raise ValueError("invalid issuer library snapshot")
    return snapshot


def _open_regular_reader(path: Path) -> BinaryIO | None:
    """Open ``path`` as a regular file without following symlinks or blocking on a FIFO."""
    flags = flag_bits("O_RDONLY", "O_NOFOLLOW", "O_CLOEXEC", "O_NONBLOCK")
    try:
        fd = regular_open(path, flags)
    except (FileNotFoundError, NotADirectoryError, IsADirectoryError):
        return None
    except OSError as error:
        _LOG.info("library file %s not served: %s", path.name, error)
        return None
    try:
        return os.fdopen(fd, "rb")
    except BaseException:
        os.close(fd)
        raise


def _stream_digest(handle: BinaryIO, limit: int | None) -> str:
    """Hash ``handle`` in bounded chunks, aborting immediately if ``limit`` is exceeded."""
    if limit is not None and limit < 0:
        raise ValueError("issuer library export is over the size limit")
    hasher = hashlib.sha256()
    total = 0
    while True:
        to_read = _CHUNK_SIZE if limit is None else min(_CHUNK_SIZE, limit + 1 - total)
        chunk = handle.read(to_read)
        if not chunk:
            break
        total += len(chunk)
        if limit is not None and total > limit:
            raise ValueError("issuer library export is over the size limit")
        hasher.update(chunk)
        del chunk
    return hasher.hexdigest()


def _sync_chip_index_locked() -> None:
    global _kept_chip_index
    kept = _kept
    if _kept_chip_index is not None and (
        kept is None or _kept_chip_index[0] is not kept[1].get("chips")
    ):
        _kept_chip_index = None


def chip_index(
    chips: Mapping[str, Any],
    build: Callable[[Mapping[str, Any]], Mapping[str, Mapping[str, Any]]],
) -> Mapping[str, Mapping[str, Any]] | None:
    """Return a cached read-only chip index when ``chips`` is the active publication's chips."""
    global _kept_chip_index
    with _LOCK:
        _sync_chip_index_locked()
        kept = _kept
        if kept is None or kept[1].get("chips") is not chips:
            return None
        if _kept_chip_index is not None and _kept_chip_index[0] is chips:
            return _kept_chip_index[1]
    built = build(chips)
    with _LOCK:
        _sync_chip_index_locked()
        kept = _kept
        if kept is not None and kept[1].get("chips") is chips:
            if _kept_chip_index is not None and _kept_chip_index[0] is chips:
                return _kept_chip_index[1]
            _kept_chip_index = (chips, built)
        return built


def published(layout: Layout, *, limit: int | None = None) -> dict[str, Any] | None:
    """The service's publication as its JSON object; None when there is none.

    The object is shared between requests while the file's bytes stay the same: callers read it
    and build their replies from copies. ``limit`` refuses a publication of more bytes."""
    global _kept, _kept_chip_index
    path = layout.engine / "library" / "data.js"
    reader = _open_regular_reader(path)
    if reader is None:
        return None
    with reader as handle:
        with _LOCK:
            _sync_chip_index_locked()
            has_kept = _kept is not None
        if has_kept:
            digest = _stream_digest(handle, limit)
            with _LOCK:
                _sync_chip_index_locked()
                kept = _kept
                if kept is not None and kept[0] == digest:
                    return kept[1]
            handle.seek(0)
        if limit is not None and limit < 0:
            raise ValueError("issuer library export is over the size limit")
        raw = handle.read() if limit is None else handle.read(limit + 1)
        if limit is not None and len(raw) > limit:
            raise ValueError("issuer library export is over the size limit")
        digest = hashlib.sha256(raw).hexdigest()
        snapshot = _decoded(raw)
        with _LOCK:
            _sync_chip_index_locked()
            if _kept is not None and _kept[0] == digest:
                return _kept[1]
            _kept = (digest, snapshot)
            _kept_chip_index = None
            return snapshot


def admitted(
    snapshot: dict[str, Any], layout: Layout, *, state: AdmissionFilter | None = None
) -> dict[str, Any]:
    """Retain historical publications; hide managed runs until scheduler acceptance.

    Delivery writes the library before the scheduler decides the run's final status.
    A publication alone therefore cannot establish completion for a managed run.
    Historical library folders without a scheduler record retain native admission.
    """
    state = admitted_filter(layout) if state is None else state
    if not state.state_blocked and not state.unfinished and not state.unreadable_stems:
        return snapshot
    hidden = state.is_hidden
    workspace = snapshot["workspace"]
    published = {key: run for key, run in workspace["runs"].items() if not hidden(run["folder"])}
    output_ids = {
        output
        for run in published.values()
        for module in run.get("modules", {}).values()
        for output in module["outputs"]
    }
    outputs = {
        key: output
        for key, output in workspace.get("outputs", {}).items()
        if key in output_ids and (not output.get("run") or output["run"] in published)
    }
    hashes = {output["sha256"] for output in outputs.values()}
    return {
        **snapshot,
        "catalogue": {
            **snapshot["catalogue"],
            "real": [run for run in snapshot["catalogue"]["real"] if not hidden(run["id"])],
        },
        "workspace": {
            **workspace,
            "runs": published,
            "outputs": outputs,
            "handoffs": {
                key: value for key, value in workspace.get("handoffs", {}).items() if key in hashes
            },
            "models": [
                model
                for model in workspace.get("models", [])
                if not hidden(model.get("runId")) and not hidden(model.get("runFolder"))
            ],
        },
        "chips": {
            key: value
            for key, value in snapshot["chips"].items()
            if key.rpartition(":")[0] in outputs
        },
    }
