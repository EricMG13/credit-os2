"""Read approved third-party skill texts and their separate notices."""

import errno
import hashlib
import json
import os
import re
import stat
from collections.abc import Mapping
from dataclasses import dataclass, fields
from datetime import date
from pathlib import Path
from types import MappingProxyType
from typing import Literal, cast

FOLDER = Path(__file__).resolve().parent / "third_party"
REGISTER = "register.json"
APPROVED_LICENCES = ("Apache-2.0",)
# Owner decision id to the approved text and notice hashes (D1243).
APPROVALS: Mapping[str, tuple[str, str]] = MappingProxyType({})

Code = Literal[
    "path",
    "register",
    "duplicate",
    "licence",
    "approval",
    "provenance",
    "hash",
    "notice_hash",
    "encoding",
    "unregistered",
]


class RegisterRefused(ValueError):
    def __init__(self, entry: str, code: Code) -> None:
        self.entry = entry
        self.code = code
        super().__init__(f"{entry}: {code}")


@dataclass(frozen=True)
class Entry:
    id: str
    file: str
    sha256: str
    licence: str
    origin: str
    upstream_revision: str
    notice_file: str
    notice_sha256: str
    changes: str
    approved_by: str
    approved_on: str


@dataclass(frozen=True)
class Text:
    entry: Entry
    text: str
    notice: str


@dataclass(frozen=True)
class Register:
    texts: tuple[Text, ...]

    def get(self, entry_id: str) -> Text | None:
        return next((text for text in self.texts if text.entry.id == entry_id), None)


_ENTRY_FIELDS = {field.name for field in fields(Entry)}
type _FileId = tuple[int, int]


def _path_info(path: Path, entry: str) -> tuple[int, _FileId]:
    try:
        info = path.lstat()
    except (FileNotFoundError, ValueError):
        raise RegisterRefused(entry, "path") from None
    except OSError as err:
        if err.errno == errno.ENAMETOOLONG:
            raise RegisterRefused(entry, "path") from None
        raise
    kind = stat.S_IFMT(info.st_mode)
    if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        kind = stat.S_IFLNK
    return kind, (info.st_dev, info.st_ino)


def _file_path(folder: Path, name: str, entry: str) -> tuple[Path, _FileId]:
    parts = name.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        raise RegisterRefused(entry, "path")
    # Keep Win32 from reinterpreting filenames, including dot and space aliases.
    if os.sep == "\\" and any(
        "\\" in part or ":" in part or part.endswith((".", " ")) for part in parts
    ):
        raise RegisterRefused(entry, "path")
    for part in parts[:-1]:
        folder = folder / part
        if _path_info(folder, entry)[0] != stat.S_IFDIR:
            raise RegisterRefused(entry, "path")
    path = folder / parts[-1]
    kind, identity = _path_info(path, entry)
    if kind != stat.S_IFREG:
        raise RegisterRefused(entry, "path")
    return path, identity


def _read(path: Path, seen: dict[Path, bytes], entry: str) -> bytes:
    if path not in seen:
        try:
            seen[path] = path.read_bytes()
        except FileNotFoundError:
            raise RegisterRefused(entry, "path") from None
    return seen[path]


def _parse_entry(value: object) -> Entry:
    if not isinstance(value, dict) or value.keys() != _ENTRY_FIELDS:
        raise RegisterRefused("", "register")
    if not all(isinstance(field, str) for field in value.values()):
        raise RegisterRefused("", "register")
    entry = Entry(**cast(dict[str, str], value))
    if re.fullmatch(r"[a-z0-9][a-z0-9-]*", entry.id) is None:
        raise RegisterRefused("", "register")
    return entry


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    members = dict(pairs)
    if len(members) != len(pairs):
        raise RegisterRefused("", "register")
    return members


def _entries(raw: bytes) -> list[Entry]:
    try:
        value: object = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)
    except (ValueError, RecursionError):
        raise RegisterRefused("", "register") from None
    if not isinstance(value, dict) or value.keys() != {"entries"}:
        raise RegisterRefused("", "register")
    entries: object = value["entries"]
    if not isinstance(entries, list):
        raise RegisterRefused("", "register")
    return [_parse_entry(entry) for entry in entries]


def _check_duplicates(entries: list[Entry]) -> None:
    ids: set[str] = set()
    files: set[str] = set()
    notices = {entry.notice_file for entry in entries}
    for entry in entries:
        folded = entry.file.casefold()
        if entry.id in ids or folded in files or entry.file in notices:
            raise RegisterRefused(entry.id, "duplicate")
        ids.add(entry.id)
        files.add(folded)


def _identity(folder: Path, name: str, entry: str) -> _FileId | None:
    # A name that breaks the path rule has no identity; load refuses it as path in its turn.
    try:
        return _file_path(folder, name, entry)[1]
    except RegisterRefused:
        return None


def _check_identities(folder: Path, entries: list[Entry]) -> None:
    texts: set[_FileId] = set()
    notices: set[_FileId] = set()
    for entry in entries:
        text = _identity(folder, entry.file, entry.id)
        notice = _identity(folder, entry.notice_file, entry.id)
        clash = text is not None and (text in texts or text in notices or text == notice)
        if clash or notice in texts:
            raise RegisterRefused(entry.id, "duplicate")
        if text is not None:
            texts.add(text)
        if notice is not None:
            notices.add(notice)


def _check_approval(entry: Entry, approvals: Mapping[str, tuple[str, str]]) -> None:
    if entry.licence not in APPROVED_LICENCES:
        raise RegisterRefused(entry.id, "licence")
    approved_hashes = approvals.get(entry.approved_by)
    if not entry.approved_by or approved_hashes != (entry.sha256, entry.notice_sha256):
        raise RegisterRefused(entry.id, "approval")
    try:
        date.fromisoformat(entry.approved_on)
    except ValueError:
        raise RegisterRefused(entry.id, "approval") from None
    if not all(part.strip() for part in (entry.origin, entry.upstream_revision, entry.changes)):
        raise RegisterRefused(entry.id, "provenance")


def _load_text(
    folder: Path,
    entry: Entry,
    seen: dict[Path, bytes],
    notice_paths: dict[_FileId, Path],
) -> Text:
    suffixes = (".md", ".txt")
    if not entry.file.endswith(suffixes) or not entry.notice_file.endswith(suffixes):
        raise RegisterRefused(entry.id, "path")
    path, _ = _file_path(folder, entry.file, entry.id)
    notice_path, notice_id = _file_path(folder, entry.notice_file, entry.id)
    raw = _read(path, seen, entry.id)
    if hashlib.sha256(raw).hexdigest() != entry.sha256:
        raise RegisterRefused(entry.id, "hash")
    notice = _read(notice_paths.setdefault(notice_id, notice_path), seen, entry.id)
    seen[notice_path] = notice
    if hashlib.sha256(notice).hexdigest() != entry.notice_sha256:
        raise RegisterRefused(entry.id, "notice_hash")
    try:
        return Text(entry, raw.decode("utf-8"), notice.decode("utf-8"))
    except UnicodeDecodeError:
        refusal = RegisterRefused(entry.id, "encoding")
    raise refusal


def _check_inventory(folder: Path, seen: dict[Path, bytes]) -> None:
    directories = {parent for path in seen for parent in path.parents}
    pending = [folder]
    while pending:
        for path in sorted(pending.pop().iterdir()):
            name = path.relative_to(folder).as_posix()
            kind, _ = _path_info(path, "")
            if path in directories and kind == stat.S_IFDIR:
                pending.append(path)
            elif path not in seen or kind != stat.S_IFREG:
                raise RegisterRefused(name, "unregistered")


def load(
    folder: Path = FOLDER, *, approvals: Mapping[str, tuple[str, str]] = APPROVALS
) -> Register:
    """Read the entire register or refuse it at the first failed check."""
    if _path_info(folder, "")[0] != stat.S_IFDIR:
        raise RegisterRefused("", "path")
    manifest, _ = _file_path(folder, REGISTER, "")
    seen: dict[Path, bytes] = {}
    entries = _entries(_read(manifest, seen, ""))
    _check_duplicates(entries)
    _check_identities(folder, entries)

    texts = []
    notice_paths: dict[_FileId, Path] = {}
    for entry in entries:
        _check_approval(entry, approvals)
        texts.append(_load_text(folder, entry, seen, notice_paths))
    _check_inventory(folder, seen)
    return Register(tuple(texts))


def notice_text(register: Register) -> str:
    """Render notices in register order for display beside the skill."""
    blocks = []
    for text in register.texts:
        entry = text.entry
        blocks.append(
            "\n".join(
                (
                    entry.id,
                    f"Licence: {entry.licence}",
                    f"Origin: {entry.origin}",
                    f"Revision: {entry.upstream_revision}",
                    f"Changes: {entry.changes}",
                    "",
                    text.notice.rstrip("\r\n"),
                )
            )
        )
    return "\n\n".join(blocks) + "\n" if blocks else ""
