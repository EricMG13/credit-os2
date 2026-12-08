"""Apply scheduler admission to every connected view of a native publication."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, BinaryIO

from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.platform_io import flags as flag_bits
from deploy_workflow.platform_io import regular_open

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


def admitted(snapshot: dict[str, Any], layout: Layout) -> dict[str, Any]:
    """Retain historical publications; hide managed runs until scheduler acceptance.

    Delivery writes the library before the scheduler decides the run's final status.
    A publication alone therefore cannot establish completion for a managed run.
    Historical library folders without a scheduler record retain native admission.
    """
    readable, unreadable = runs.load_readable(layout)
    # Fail closed for the run of an unreadable record file: its stem is the run ID, and a run whose
    # acceptance cannot be read is not shown. Every other publication stays visible.
    unfinished = {record.id for record in readable if record.status != "finished"}
    unreadable_stems = {runs.name_key(Path(name).stem) for name in unreadable}

    def hidden(name: Any) -> bool:
        # A library folder is the run ID; a file system may fold its case, so an unreadable file's
        # stem hides a folder of any case. Readable records' IDs are compared as stored.
        return name in unfinished or (
            isinstance(name, str) and runs.name_key(name) in unreadable_stems
        )

    workspace = snapshot["workspace"]
    published = {key: run for key, run in workspace["runs"].items() if not hidden(run["folder"])}
    if not unfinished and not unreadable_stems:
        return snapshot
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
