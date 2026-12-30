"""Archive sealed delivery evidence and restore it to offline, isolated targets."""

from __future__ import annotations

import hashlib
import json
import ntpath
import os
import re
import stat
import tempfile
from collections.abc import Iterator, Mapping, Sequence
from contextlib import ExitStack, contextmanager
from itertools import islice
from pathlib import Path
from types import MappingProxyType
from typing import Any, BinaryIO

MANIFEST_NAME = "sealed-archive-manifest.json"
SCHEMA_VERSION = 1
_RUNS, _PORTFOLIOS = "_engine/runs", "_engine/reference_portfolios/runs"
_EDITIONS = "editions"
_RECEIPT = "delivery.json"
_NEWS = "requests/CP-NEWS"
_RESPONSE, _REQUEST = ".response.md", ".request.json"
_REVIEW, _SIGNAL = ".review.json", ".signal_authority.json"
_SHA = re.compile(r"[0-9a-f]{64}")
_NAME = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9._-]*")
_HANDOFF = re.compile(r"(requests/([A-Z0-9-]+)/[0-9a-f]{64}/[1-9][0-9]*)\.response\.md")
_NEWS_SIDECAR = re.compile(r"([1-9][0-9]*)\.(?:review|signal_authority)\.json")
_MAX_GROUPS = 1_000
_MAX_ENTRIES = 10_000
_MAX_DEPTH = 64
_MAX_JSON = 16 << 20
_FILE_FLAGS = getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
_Entry = dict[str, str | int]
_GROUPS = (("runs", _RUNS, "run_folder"), ("reference_portfolios", _PORTFOLIOS, "run_id"))


class SealedArchiveError(RuntimeError):
    pass


@contextmanager
def _archive_errors() -> Iterator[None]:
    try:
        yield
    except (OSError, ValueError, RecursionError) as error:
        raise SealedArchiveError("The sealed archive could not be read or written.") from error


def _segment(value: object, *, identifier: bool = False) -> str:
    if (
        not isinstance(value, str)
        or value in {"", ".", ".."}
        or "/" in value
        or "\\" in value
        or ntpath.isreserved(value)
        or (identifier and (".." in value or not _NAME.fullmatch(value)))
    ):
        raise SealedArchiveError("Invalid archive path segment.")
    return value


def _digest(value: object) -> str:
    if not isinstance(value, str) or not _SHA.fullmatch(value):
        raise SealedArchiveError("Invalid SHA-256 digest.")
    return value


def _entry(path: Path) -> os.stat_result | None:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if stat.S_ISLNK(info.st_mode) or (
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise SealedArchiveError("Links are not accepted in sealed archive paths.")
    return info


def _directory(path: Path, *, create: bool = False, undo: ExitStack | None = None) -> bool:
    if ".." in path.parts or len(path.parts) > _MAX_DEPTH:
        raise SealedArchiveError("Invalid archive directory path.")
    for folder in (*reversed(path.parents), path):
        info = _entry(folder)
        if info is None:
            if not create:
                return False
            folder.mkdir(mode=0o700)
            if undo is not None:
                undo.callback(folder.rmdir)
        elif not stat.S_ISDIR(info.st_mode):
            raise SealedArchiveError("Expected an archive directory.")
    return True


def _children(folder: Path, *, optional: bool = False) -> list[Path]:
    if not _directory(folder):
        if optional:
            return []
        raise SealedArchiveError("A required archive directory is missing.")
    with os.scandir(folder) as entries:
        children = [folder / _segment(entry.name) for entry in islice(entries, _MAX_ENTRIES + 1)]
    if len(children) > _MAX_ENTRIES:
        raise SealedArchiveError("Archive directory entry limit exceeded.")
    return sorted(children)


@contextmanager
def _reader(path: Path) -> Iterator[BinaryIO]:
    before = _entry(path) if _directory(path.parent) else None
    if before is None or not stat.S_ISREG(before.st_mode):
        raise SealedArchiveError("A required regular archive file is missing.")
    fd = os.open(path, _FILE_FLAGS | os.O_RDONLY | getattr(os, "O_NONBLOCK", 0))
    with os.fdopen(fd, "rb") as stream:
        if not os.path.samestat(before, os.fstat(fd)):
            raise SealedArchiveError("The archive file changed when it was opened.")
        yield stream


def _writer(path: Path) -> BinaryIO:
    fd = os.open(path, _FILE_FLAGS | os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    return os.fdopen(fd, "wb")


def _transfer(source: Path, target: Path | None, undo: ExitStack | None = None) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with _reader(source) as reader, ExitStack() as stack:
        writer = stack.enter_context(_writer(target)) if target is not None else None
        if target is not None and undo is not None:
            undo.callback(target.unlink)
        while chunk := reader.read(1 << 20):
            digest.update(chunk)
            size += len(chunk)
            if writer is not None:
                writer.write(chunk)
    return digest.hexdigest(), size


def _strict_json(pairs: list[tuple[str, Any]] | str) -> dict[str, Any]:
    if isinstance(pairs, str):
        raise SealedArchiveError("Invalid JSON constant in archive evidence.")
    result = dict(pairs)
    if len(result) != len(pairs):
        raise SealedArchiveError("Duplicate JSON key in archive evidence.")
    return result


def _object(value: object) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise SealedArchiveError("Archive evidence must be a JSON object.")
    return value


def _json(path: Path, pin: str | None = None) -> dict[str, Any]:
    with _reader(path) as stream:
        raw = stream.read(_MAX_JSON + 1)
    if len(raw) > _MAX_JSON or (pin is not None and hashlib.sha256(raw).hexdigest() != pin):
        raise SealedArchiveError("Archive JSON exceeds its size limit or differs from its pin.")
    data = json.loads(raw, object_pairs_hook=_strict_json, parse_constant=_strict_json)
    return _object(data)


class _Inventory:
    def __init__(self, root: Path, stage: Path | None) -> None:
        self.root = root
        self.stage = stage
        self.paths: set[str] = set()
        self.scanned = 0

    def take(self, relative: str, *, pin: str | None = None, source: Path | None = None) -> _Entry:
        key = relative.casefold()
        if key in self.paths or len(self.paths) == _MAX_ENTRIES:
            raise SealedArchiveError("Duplicate archive path or archive file limit exceeded.")
        self.paths.add(key)
        target = self.stage / relative if self.stage is not None else None
        if target is not None:
            _directory(target.parent, create=True)
        digest, size = _transfer(source if source is not None else self.root / relative, target)
        if pin is not None and digest != pin:
            raise SealedArchiveError("An archive file differs from its pinned digest.")
        return {"path": relative, "sha256": digest, "bytes": size}

    def json(self, relative: str, files: list[_Entry], pin: str | None = None) -> dict[str, Any]:
        record = self.take(relative, pin=pin)
        files.append(record)
        return _json((self.stage or self.root) / relative, str(record["sha256"]))

    def children(self, relative: str, *, optional: bool = False) -> list[Path]:
        children = _children(self.root / relative, optional=optional)
        self.scanned += len(children)
        if self.scanned > _MAX_ENTRIES:
            raise SealedArchiveError("Archive traversal entry limit exceeded.")
        return children


def _receipt(inventory: _Inventory, folder: str, files: list[_Entry], *, exact: bool) -> None:
    pins = _object(inventory.json(f"{folder}/{_RECEIPT}", files).get("files"))
    if len(pins) > _MAX_ENTRIES or _RECEIPT in pins:
        raise SealedArchiveError("Invalid delivery receipt inventory.")
    if exact and {path.name for path in inventory.children(folder)} != pins.keys() | {_RECEIPT}:
        raise SealedArchiveError("A delivery directory differs from its receipt inventory.")
    for name, digest in pins.items():
        files.append(inventory.take(f"{folder}/{_segment(name)}", pin=_digest(digest)))


def _attempt(
    inventory: _Inventory, stem: str, files: list[_Entry], response_pin: str | None = None
) -> None:
    review = inventory.json(stem + _REVIEW, files)
    inventory.json(stem + _SIGNAL, files, _digest(review.get("signal_authority_sha256")))
    if response_pin is not None and review.get("response_sha256") != response_pin:
        raise SealedArchiveError("The review differs from the selected response pin.")
    if response_pin is not None or _entry(inventory.root / (stem + _RESPONSE)) is not None:
        files.append(inventory.take(stem + _RESPONSE, pin=response_pin))
    if response_pin is not None or _entry(inventory.root / (stem + _REQUEST)) is not None:
        inventory.json(stem + _REQUEST, files)


def _handoffs(
    inventory: _Inventory, folder: str, pins: dict[str, Any], files: list[_Entry]
) -> None:
    if len(pins) > _MAX_GROUPS:
        raise SealedArchiveError("Archive handoff limit exceeded.")
    selected = set()
    for module, pin in pins.items():
        entry = _object(pin)
        path = entry.get("path")
        match = _HANDOFF.fullmatch(path.replace("\\", "/")) if isinstance(path, str) else None
        if match is None or match[2] != module:
            raise SealedArchiveError("Invalid selected handoff path.")
        stem = f"{folder}/{match[1]}"
        _attempt(inventory, stem, files, _digest(entry.get("sha256")))
        selected.add(stem)
    for fingerprint in inventory.children(f"{folder}/{_NEWS}", optional=True):
        news = f"{folder}/{_NEWS}/{_digest(fingerprint.name)}"
        stems = {
            f"{news}/{match[1]}"
            for path in inventory.children(news)
            if (match := _NEWS_SIDECAR.fullmatch(path.name)) is not None
        }
        for stem in sorted(stems - selected):
            _attempt(inventory, stem, files)


def _run(inventory: _Inventory, name: str, digest: str) -> dict[str, Any]:
    folder = f"{_RUNS}/{name}"
    files: list[_Entry] = []
    seal = inventory.json(f"{folder}/delivery-{digest}.json", files, digest)
    if _entry(inventory.root / folder / _RECEIPT) is not None:
        _receipt(inventory, folder, files, exact=False)
    for subfolder in inventory.children(f"{folder}/deliveries", optional=True):
        if (info := _entry(subfolder)) is not None and stat.S_ISDIR(info.st_mode):
            _receipt(inventory, f"{folder}/deliveries/{subfolder.name}", files, exact=True)
    _handoffs(inventory, folder, _object(seal.get("handoffs")), files)
    return {"run_folder": name, "delivery_digest": digest, "files": files}


def _portfolio(inventory: _Inventory, run_id: str) -> dict[str, Any]:
    root = f"{_PORTFOLIOS}/{run_id}"
    files = []
    pending = [root]
    while pending:
        for path in inventory.children(pending.pop()):
            relative = path.relative_to(inventory.root).as_posix()
            info = _entry(path)
            if info is not None and stat.S_ISDIR(info.st_mode):
                pending.append(relative)
            else:
                files.append(inventory.take(relative))
    if inventory.stage is not None:
        _directory(inventory.stage / root, create=True)
    return {"run_id": run_id, "files": files}


def _editions(inventory: _Inventory, folder: Path) -> list[_Entry]:
    files = []
    for path in _children(folder):
        _entry(path)
        if not path.name.endswith(".html"):
            continue
        name = _segment(path.name, identifier=True)
        pin = path.stem if _SHA.fullmatch(path.stem) else None
        record = inventory.take(f"{_EDITIONS}/{name}", pin=pin, source=path)
        record["file"] = record.pop("path")
        files.append(record)
    return files


def _collect(
    inventory: _Inventory,
    runs: Mapping[str, str],
    portfolios: Sequence[str],
    editions: Path | None,
) -> dict[str, Any]:
    if len(runs) + len(portfolios) > _MAX_GROUPS:
        raise SealedArchiveError("Archive run limit exceeded.")
    run_pins = {_segment(name, identifier=True): _digest(pin) for name, pin in runs.items()}
    run_ids = [_segment(run_id, identifier=True) for run_id in portfolios]
    for names in (list(run_pins), run_ids):
        if len({name.casefold() for name in names}) != len(names):
            raise SealedArchiveError("Duplicate archive run identifier.")
    return {
        "schema_version": SCHEMA_VERSION,
        "runs": [_run(inventory, name, run_pins[name]) for name in sorted(run_pins)],
        "reference_portfolios": [_portfolio(inventory, run_id) for run_id in sorted(run_ids)],
        "editions": [] if editions is None else _editions(inventory, editions),
    }


def archive_sealed_files(
    *,
    root: Path,
    destination: Path,
    runs: Mapping[str, str] = MappingProxyType({}),
    reference_portfolio_runs: Sequence[str] = (),
    editions_dir: Path | None = None,
) -> dict[str, Any]:
    """Publish the archive as one directory after all pinned artifacts are checked."""
    with _archive_errors():
        root, destination = root.absolute(), destination.absolute()
        editions = None if editions_dir is None else editions_dir.absolute()
        if not _directory(destination.parent) or _entry(destination) is not None:
            raise SealedArchiveError("Archive destination must be new and its parent must exist.")
        with tempfile.TemporaryDirectory(dir=destination.parent) as temporary:
            stage = Path(temporary) / "archive"
            stage.mkdir(mode=0o700)
            manifest = _collect(_Inventory(root, stage), runs, reference_portfolio_runs, editions)
            raw = json.dumps(manifest, indent=2).encode()
            if len(raw) > _MAX_JSON:
                raise SealedArchiveError("Archive manifest size limit exceeded.")
            with _writer(stage / MANIFEST_NAME) as writer:
                writer.write(raw)
            if _entry(destination) is not None:
                raise SealedArchiveError("The archive destination already exists.")
            stage.rename(destination)
    return manifest


def _index(rows: object, key: str) -> dict[str, dict[str, Any]]:
    files = key in {"file", "path"}
    limit = _MAX_ENTRIES if files else _MAX_GROUPS
    if not isinstance(rows, list) or len(rows) > limit:
        raise SealedArchiveError("Invalid archive manifest collection.")
    index = {}
    for item in rows:
        row = _object(item)
        name = row.get(key)
        if not isinstance(name, str) or name in index:
            raise SealedArchiveError("Invalid or duplicate archive manifest entry.")
        if files and type(row.get("bytes")) is not int:
            raise SealedArchiveError("Invalid archive file size.")
        index[name] = row
    return index


def _inventory_index(manifest: dict[str, Any]) -> dict[str, Any]:
    result = dict(manifest)
    for group, _, key in _GROUPS:
        groups = _index(manifest.get(group), key)
        result[group] = {
            name: {**entry, "files": _index(entry.get("files"), "path")}
            for name, entry in groups.items()
        }
    result["editions"] = _index(manifest.get("editions"), "file")
    return result


def verify_sealed_archive(archive_dir: Path) -> dict[str, Any]:
    """Check every manifest entry against the archive's sealed inventory and bytes."""
    with _archive_errors():
        archive_dir = archive_dir.absolute()
        manifest = _json(archive_dir / MANIFEST_NAME)
        version = manifest.get("schema_version")
        if type(version) is not int or version != SCHEMA_VERSION:
            raise SealedArchiveError("Unsupported sealed archive manifest version.")
        declared = _inventory_index(manifest)
        runs = {name: _digest(row.get("delivery_digest")) for name, row in declared["runs"].items()}
        editions = archive_dir / _EDITIONS
        actual = _collect(
            _Inventory(archive_dir, None),
            runs,
            tuple(declared["reference_portfolios"]),
            editions if _directory(editions) else None,
        )
        if declared != _inventory_index(actual):
            raise SealedArchiveError("The archive contents differ from the manifest.")
    return manifest


def _restore_group(
    archive: Path, target: Path, prefix: str, entries: list[dict[str, Any]], undo: ExitStack
) -> None:
    if _children(target, optional=True):
        raise SealedArchiveError("Restore requires clean target directories.")
    _directory(target, create=True, undo=undo)
    key = "file" if prefix == _EDITIONS else "path"
    for entry in entries:
        relative = entry[key]
        output = target / Path(relative).relative_to(prefix)
        _directory(output.parent, create=True, undo=undo)
        _transfer(archive / relative, output, undo)
        if _transfer(output, None) != (entry["sha256"], entry["bytes"]):
            raise SealedArchiveError("A restored file differs from the verified manifest.")


def restore_sealed_archive(
    *, archive_dir: Path, root: Path, editions_dir: Path | None = None
) -> dict[str, Any]:
    """Verify before copying and roll back newly created paths on failure."""
    manifest = verify_sealed_archive(archive_dir)
    with _archive_errors(), ExitStack() as undo:
        archive_dir, root = archive_dir.absolute(), root.absolute()
        editions = manifest["editions"]
        if editions and editions_dir is None:
            raise SealedArchiveError("Restore requires an explicit editions directory.")
        for group, prefix, key in _GROUPS:
            for row in manifest[group]:
                relative = f"{prefix}/{row[key]}"
                _restore_group(archive_dir, root / relative, relative, row["files"], undo)
        if editions and editions_dir is not None:
            _restore_group(archive_dir, editions_dir.absolute(), _EDITIONS, editions, undo)
        undo.pop_all()
    return manifest
