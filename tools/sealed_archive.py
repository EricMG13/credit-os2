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
from pathlib import Path, PurePosixPath
from types import MappingProxyType
from typing import Any, BinaryIO

MANIFEST_NAME = "sealed-archive-manifest.json"
SCHEMA_VERSION = 1
_RUNS, _PORTFOLIOS = "_engine/runs", "_engine/reference_portfolios/runs"
_EDITIONS = "editions"
_RECEIPT = "delivery.json"
_RESPONSE, _REQUEST = ".response.md", ".request.json"
_REVIEW, _SIGNAL = ".review.json", ".signal_authority.json"
_SHA = re.compile(r"[0-9a-f]{64}")
_NAME = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9._-]*")
_HANDOFF = re.compile(r"(requests/([A-Z0-9-]+)/[0-9a-f]{64}/[1-9][0-9]*)\.response\.md")
_MAX_GROUPS = 1_000
_MAX_ENTRIES = 10_000
_MAX_DEPTH = 64
_MAX_JSON = 16 << 20
_FILE_FLAGS = getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
_DIR_FLAGS = os.O_DIRECTORY | os.O_NOFOLLOW if os.name == "posix" else 0
_Entry = dict[str, str | int]
_Manifest = dict[str, Any]
_GROUPS = (("runs", _RUNS, "run_folder"), ("reference_portfolios", _PORTFOLIOS, "run_id"))


class SealedArchiveError(RuntimeError):
    """Incomplete, invalid or unsafe archive."""


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise SealedArchiveError(message)


@contextmanager
def _archive_errors() -> Iterator[None]:
    try:
        yield
    except (OSError, ValueError, RecursionError) as error:
        raise SealedArchiveError("The sealed archive could not be read or written.") from error


def _segment(value: object, *, identifier: bool = False) -> str:
    if not isinstance(value, str) or value in {"", ".", ".."} or {"/", "\\"}.intersection(value):
        raise SealedArchiveError("Invalid archive path segment.")
    valid_id = not identifier or (".." not in value and _NAME.fullmatch(value) is not None)
    _require(valid_id and not ntpath.isreserved(value), "Invalid archive path segment.")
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
    reparse = getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    _require(not stat.S_ISLNK(info.st_mode) and not reparse, "Links are not accepted.")
    return info


def _directory(path: Path, *, create: bool = False) -> bool:
    _require(".." not in path.parts and len(path.parts) <= _MAX_DEPTH, "Invalid directory path.")
    for folder in (*reversed(path.parents), path):
        if (info := _entry(folder)) is None:
            if not create:
                return False
            folder.mkdir(mode=0o700)
        elif not stat.S_ISDIR(info.st_mode):
            raise SealedArchiveError("Expected an archive directory.")
    return True


def _children(folder: Path, *, optional: bool = False) -> list[Path]:
    if not _directory(folder):
        _require(optional, "A required archive directory is missing.")
        return []
    with os.scandir(folder) as entries:
        children = [folder / _segment(entry.name) for entry in islice(entries, _MAX_ENTRIES + 1)]
    _require(len(children) <= _MAX_ENTRIES, "Archive directory entry limit exceeded.")
    return sorted(children)


@contextmanager
def _reader(path: Path) -> Iterator[BinaryIO]:
    before = _entry(path) if _directory(path.parent) else None
    if before is None or not stat.S_ISREG(before.st_mode):
        raise SealedArchiveError("A required regular archive file is missing.")
    flags = _FILE_FLAGS | os.O_RDONLY | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        _require(os.path.samestat(before, os.fstat(stream.fileno())), "Archive file changed.")
        yield stream


def _writer(path: Path, dir_fd: int | None = None) -> BinaryIO:
    flags = _FILE_FLAGS | os.O_RDWR | os.O_CREAT | os.O_EXCL
    return os.fdopen(os.open(path, flags, 0o600, dir_fd=dir_fd), "w+b")


def _copy(reader: BinaryIO, writer: BinaryIO | None, limit: int | None = None) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    while chunk := reader.read(1 << 20):
        size += len(chunk)
        _require(limit is None or size <= limit, "Archive JSON exceeds its size limit.")
        digest.update(chunk)
        if writer is not None:
            writer.write(chunk)
    return digest.hexdigest(), size


def _strict_json(pairs: list[tuple[str, Any]] | str) -> dict[str, Any]:
    if isinstance(pairs, str):
        raise SealedArchiveError("Invalid JSON constant in archive evidence.")
    result = dict(pairs)
    _require(len(result) == len(pairs), "Duplicate JSON key in archive evidence.")
    return result


def _object(value: object) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise SealedArchiveError("Archive evidence must be a JSON object.")
    return value


def _json(path: Path, pin: str | None = None) -> dict[str, Any]:
    with _reader(path) as stream:
        raw = stream.read(_MAX_JSON + 1)
    _require(len(raw) <= _MAX_JSON, "Archive JSON exceeds its size limit.")
    _require(pin is None or hashlib.sha256(raw).hexdigest() == pin, "Archive JSON pin mismatch.")
    return _object(json.loads(raw, object_pairs_hook=_strict_json, parse_constant=_strict_json))


class _Inventory:
    def __init__(self, root: Path, stage: Path | None) -> None:
        self.root, self.stage = root, stage
        self.paths: dict[str, PurePosixPath] = {}
        self.files: list[_Entry] = []
        self.scanned = 0

    def take(self, relative: str, *, pin: str | None = None, source: Path | None = None) -> _Entry:
        key = relative.casefold()
        _require(key not in self.paths and len(self.paths) < _MAX_ENTRIES, "Invalid inventory.")
        self.paths[key] = PurePosixPath(relative)
        target = self.stage / relative if self.stage is not None else None
        if target is not None:
            _directory(target.parent, create=True)
        limit = _MAX_JSON if key.endswith(".json") else None
        with _reader(source or self.root / relative) as reader, ExitStack() as stack:
            _require(limit is None or os.fstat(reader.fileno()).st_size <= limit, "JSON too large.")
            writer = stack.enter_context(_writer(target)) if target is not None else None
            digest, size = _copy(reader, writer, limit)
        _require(pin is None or digest == pin, "An archive file differs from its pinned digest.")
        entry: _Entry = {"path": relative, "sha256": digest, "bytes": size}
        self.files.append(entry)
        return entry

    def json(self, relative: str, pin: str | None = None) -> dict[str, Any]:
        record = self.take(relative, pin=pin)
        return _json((self.stage or self.root) / relative, str(record["sha256"]))

    def children(self, relative: str, *, optional: bool = False) -> list[Path]:
        children = _children(self.root / relative, optional=optional)
        self.scanned += len(children)
        _require(self.scanned <= _MAX_ENTRIES, "Archive traversal entry limit exceeded.")
        return children

    def _receipt(self, folder: str, *, exact: bool) -> None:
        pins = _object(self.json(f"{folder}/{_RECEIPT}").get("files"))
        _require(len(pins) <= _MAX_ENTRIES and _RECEIPT not in pins, "Invalid receipt inventory.")
        if exact and {p.name for p in self.children(folder)} != pins.keys() | {_RECEIPT}:
            raise SealedArchiveError("Delivery inventory differs from receipt.")
        for name, digest in pins.items():
            self.take(f"{folder}/{_segment(name)}", pin=_digest(digest))

    def _attempt(self, stem: str, response_pin: str | None = None) -> None:
        review = self.json(stem + _REVIEW)
        self.json(stem + _SIGNAL, _digest(review.get("signal_authority_sha256")))
        digest = review.get("response_sha256")
        _require(response_pin is None or digest == response_pin, "Review response pin mismatch.")
        if response_pin is not None or _entry(self.root / (stem + _RESPONSE)) is not None:
            pin = _digest(digest) if "response_sha256" in review else None
            self.take(stem + _RESPONSE, pin=pin)
        if response_pin is not None or _entry(self.root / (stem + _REQUEST)) is not None:
            self.json(stem + _REQUEST)

    def _handoffs(self, folder: str, pins: dict[str, Any]) -> None:
        _require(len(pins) <= _MAX_GROUPS, "Archive handoff limit exceeded.")
        selected = set()
        for module, pin in pins.items():
            entry = _object(pin)
            path = entry.get("path")
            match = _HANDOFF.fullmatch(path.replace("\\", "/")) if isinstance(path, str) else None
            if match is None or match[2] != module:
                raise SealedArchiveError("Invalid selected handoff path.")
            stem = f"{folder}/{match[1]}"
            self._attempt(stem, _digest(entry.get("sha256")))
            selected.add(stem)
        news = f"{folder}/requests/CP-NEWS"
        fingerprints = self.children(news, optional=True)
        _require(bool(fingerprints) or _entry(self.root / news) is None, "Empty CP-NEWS directory.")
        for fingerprint in fingerprints:
            evidence = f"{news}/{_digest(fingerprint.name)}"
            attempts = {
                p.name.removesuffix(suffix)
                for p in self.children(evidence)
                for suffix in (_RESPONSE, _REQUEST, _REVIEW, _SIGNAL)
                if p.name.endswith(suffix)
            }
            if not attempts or any(not re.fullmatch(r"[1-9][0-9]*", name) for name in attempts):
                raise SealedArchiveError("Invalid or empty CP-NEWS attempt inventory.")
            for stem in sorted({f"{evidence}/{name}" for name in attempts} - selected):
                self._attempt(stem)

    def _run(self, name: str, digest: str) -> dict[str, Any]:
        folder = f"{_RUNS}/{name}"
        start = len(self.files)
        seal = self.json(f"{folder}/delivery-{digest}.json", digest)
        if _entry(self.root / folder / _RECEIPT) is not None:
            self._receipt(folder, exact=False)
        for subfolder in self.children(f"{folder}/deliveries", optional=True):
            if (info := _entry(subfolder)) is not None and stat.S_ISDIR(info.st_mode):
                self._receipt(f"{folder}/deliveries/{subfolder.name}", exact=True)
        self._handoffs(folder, _object(seal.get("handoffs")))
        return {"run_folder": name, "delivery_digest": digest, "files": self.files[start:]}

    def _portfolio(self, run_id: str) -> dict[str, Any]:
        root = f"{_PORTFOLIOS}/{run_id}"
        start, pending = len(self.files), [root]
        while pending:
            for path in self.children(pending.pop()):
                relative = path.relative_to(self.root).as_posix()
                if (info := _entry(path)) is not None and stat.S_ISDIR(info.st_mode):
                    pending.append(relative)
                else:
                    self.take(relative)
        if self.stage is not None:
            _directory(self.stage / root, create=True)
        return {"run_id": run_id, "files": self.files[start:]}

    def _editions(self, folder: Path) -> list[_Entry]:
        start = len(self.files)
        for path in _children(folder.absolute()):
            _entry(path)
            if not path.name.endswith(".html"):
                _require(self.stage is not None, "Unexpected archived edition entry.")
                continue
            name = _segment(path.name, identifier=True)
            pin = path.stem if _SHA.fullmatch(path.stem) else None
            row = self.take(f"{_EDITIONS}/{name}", pin=pin, source=path)
            row["file"] = row.pop("path")
        return self.files[start:]

    def collect(self, runs: Mapping[str, str], ids: Sequence[str], html: Path | None) -> _Manifest:
        _require(len(runs) + len(ids) <= _MAX_GROUPS, "Archive run limit exceeded.")
        for names in (runs, ids):
            unique = {_segment(name, identifier=True).casefold() for name in names}
            _require(len(unique) == len(names), "Duplicate archive run identifier.")
        return {
            "schema_version": SCHEMA_VERSION,
            "runs": [self._run(name, _digest(runs[name])) for name in sorted(runs)],
            "reference_portfolios": [self._portfolio(run_id) for run_id in sorted(ids)],
            "editions": [] if html is None else self._editions(html),
        }

    def check_tree(self, ids: Sequence[str]) -> None:
        files = {*self.paths.values(), PurePosixPath(MANIFEST_NAME)}
        dirs = {PurePosixPath(_PORTFOLIOS, run_id) for run_id in ids}
        dirs |= {parent for path in files | dirs for parent in path.parents}
        expected = dict.fromkeys(dirs, stat.S_IFDIR) | dict.fromkeys(files, stat.S_IFREG)
        del expected[PurePosixPath(".")]
        for folder in sorted(dirs):
            for path in _children(self.root / folder):
                kind = stat.S_IFMT(info.st_mode) if (info := _entry(path)) is not None else -1
                relative = PurePosixPath(path.relative_to(self.root).as_posix())
                _require(kind == expected.pop(relative, None), "Unexpected archive entry.")
        _require(not expected, "Missing archive entry.")


@_archive_errors()
def archive_sealed_files(
    *,
    root: Path,
    destination: Path,
    runs: Mapping[str, str] = MappingProxyType({}),
    reference_portfolio_runs: Sequence[str] = (),
    editions_dir: Path | None = None,
) -> dict[str, Any]:
    """Publish the archive as one directory after all pinned artifacts are checked."""
    root, destination = root.absolute(), destination.absolute()
    _require(_directory(destination.parent) and _entry(destination) is None, "Invalid destination.")
    with tempfile.TemporaryDirectory(dir=destination.parent) as temporary:
        stage = Path(temporary) / "archive"
        stage.mkdir(mode=0o700)
        manifest = _Inventory(root, stage).collect(runs, reference_portfolio_runs, editions_dir)
        raw = json.dumps(manifest, indent=2).encode()
        _require(len(raw) <= _MAX_JSON, "Archive manifest size limit exceeded.")
        with _writer(stage / MANIFEST_NAME) as writer:
            writer.write(raw)
        _require(_entry(destination) is None, "The archive destination already exists.")
        stage.rename(destination)
    return manifest


def _index(rows: object, key: str) -> dict[str, dict[str, Any]]:
    files = key in {"file", "path"}
    if not isinstance(rows, list) or len(rows) > (_MAX_ENTRIES if files else _MAX_GROUPS):
        raise SealedArchiveError("Invalid archive manifest collection.")
    index = {}
    for row in map(_object, rows):
        name = row.get(key)
        if not isinstance(name, str) or name in index:
            raise SealedArchiveError("Invalid or duplicate archive manifest entry.")
        _require(not files or type(row.get("bytes")) is int, "Invalid archive file size.")
        index[name] = row if files else {**row, "files": _index(row.get("files"), "path")}
    return index


def _inventory_index(manifest: dict[str, Any]) -> dict[str, Any]:
    groups = {group: _index(manifest.get(group), key) for group, _, key in _GROUPS}
    return manifest | groups | {_EDITIONS: _index(manifest.get(_EDITIONS), "file")}


@_archive_errors()
def verify_sealed_archive(archive_dir: Path) -> dict[str, Any]:
    """Check every manifest entry against the archive's sealed inventory and bytes."""
    archive_dir = archive_dir.absolute()
    manifest = _json(archive_dir / MANIFEST_NAME)
    version = manifest.get("schema_version")
    _require(type(version) is int and version == SCHEMA_VERSION, "Invalid manifest version.")
    declared = _inventory_index(manifest)
    runs = {name: _digest(row.get("delivery_digest")) for name, row in declared["runs"].items()}
    ids = list(declared["reference_portfolios"])
    inventory = _Inventory(archive_dir, None)
    actual = inventory.collect(runs, ids, archive_dir / _EDITIONS if declared[_EDITIONS] else None)
    _require(declared == _inventory_index(actual), "Archive contents differ from manifest.")
    inventory.check_tree(ids)
    return manifest


def _remove_created(name: Path, parent: int, identity: os.stat_result) -> None:
    try:
        current = os.stat(name, dir_fd=parent, follow_symlinks=False)
        if os.path.samestat(identity, current):
            remove = os.rmdir if stat.S_ISDIR(identity.st_mode) else os.unlink
            remove(name, dir_fd=parent)
    except FileNotFoundError:
        return


class _Restore:
    def __init__(self, opened: ExitStack, undo: ExitStack) -> None:
        self.opened, self.undo = opened, undo
        self.dirs: dict[Path, int] = {}

    def _dir(self, path: Path) -> int:
        _require(".." not in path.parts and len(path.parts) <= _MAX_DEPTH, "Invalid restore path.")
        parent: int | None = None
        for folder in (*reversed(path.parents), path):
            name = folder if parent is None else Path(folder.name)
            fd = self.dirs.get(folder)
            try:
                current = os.stat(name, dir_fd=parent, follow_symlinks=False)
            except FileNotFoundError:
                if parent is None or fd is not None:
                    raise
                os.mkdir(name, 0o700, dir_fd=parent)
                current = os.stat(name, dir_fd=parent, follow_symlinks=False)
                _require(stat.S_ISDIR(current.st_mode), "The restore directory changed.")
                self.undo.callback(_remove_created, name, parent, current)
            if fd is None:
                fd = os.open(name, _DIR_FLAGS, dir_fd=parent)
                self.opened.callback(os.close, fd)
                self.dirs[folder] = fd
            _require(os.path.samestat(current, os.fstat(fd)), "The restore directory changed.")
            parent = fd
        assert parent is not None
        return parent

    def group(self, archive: Path, target: Path, prefix: str, entries: list[_Manifest]) -> None:
        with os.scandir(self._dir(target)) as scan:
            _require(next(scan, None) is None, "Restore requires clean target directories.")
        key = "file" if prefix == _EDITIONS else "path"
        for entry in entries:
            relative = entry[key]
            output = target / Path(relative).relative_to(prefix)
            parent, name = self._dir(output.parent), Path(output.name)
            with _reader(archive / relative) as reader, _writer(name, parent) as writer:
                self.undo.callback(_remove_created, name, parent, os.fstat(writer.fileno()))
                self._dir(output.parent)
                _copy(reader, writer)
                writer.seek(0)
                match = _copy(writer, None) == (entry["sha256"], entry["bytes"])
                _require(match, "A restored file differs from the verified manifest.")
            self._dir(output.parent)


@_archive_errors()
def restore_sealed_archive(
    *, archive_dir: Path, root: Path, editions_dir: Path | None = None
) -> dict[str, Any]:
    """Verify before copying and roll back newly created paths on failure."""
    _require(bool(_DIR_FLAGS), "Restore requires no-follow directory descriptors.")
    manifest = verify_sealed_archive(archive_dir)
    with ExitStack() as opened, ExitStack() as undo:
        restore = _Restore(opened, undo)
        archive_dir, root = archive_dir.absolute(), root.absolute()
        editions = manifest["editions"]
        if editions and editions_dir is None:
            raise SealedArchiveError("Restore requires an explicit editions directory.")
        for group, prefix, key in _GROUPS:
            for row in manifest[group]:
                relative = f"{prefix}/{row[key]}"
                restore.group(archive_dir, root / relative, relative, row["files"])
        if editions and editions_dir is not None:
            restore.group(archive_dir, editions_dir.absolute(), _EDITIONS, editions)
        undo.pop_all()
    return manifest
