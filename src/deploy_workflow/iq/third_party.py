"""Read approved third-party skill texts and their separate notices."""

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


def _path_kind(path: Path, entry: str) -> int:
    try:
        info = path.lstat()
    except (FileNotFoundError, ValueError):
        raise RegisterRefused(entry, "path") from None
    if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        return stat.S_IFLNK
    return stat.S_IFMT(info.st_mode)


def _file_path(folder: Path, name: str, entry: str) -> Path:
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
        if _path_kind(folder, entry) != stat.S_IFDIR:
            raise RegisterRefused(entry, "path")
    path = folder / parts[-1]
    if _path_kind(path, entry) != stat.S_IFREG:
        raise RegisterRefused(entry, "path")
    return path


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


def _entries(raw: bytes) -> list[Entry]:
    try:
        value: object = json.loads(raw.decode("utf-8"))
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
        if entry.id in ids or entry.file in files or entry.file in notices:
            raise RegisterRefused(entry.id, "duplicate")
        ids.add(entry.id)
        files.add(entry.file)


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


def _load_text(folder: Path, entry: Entry, seen: dict[Path, bytes]) -> Text:
    suffixes = (".md", ".txt")
    if not entry.file.endswith(suffixes) or not entry.notice_file.endswith(suffixes):
        raise RegisterRefused(entry.id, "path")
    path = _file_path(folder, entry.file, entry.id)
    notice_path = _file_path(folder, entry.notice_file, entry.id)
    raw = _read(path, seen, entry.id)
    if hashlib.sha256(raw).hexdigest() != entry.sha256:
        raise RegisterRefused(entry.id, "hash")
    notice = _read(notice_path, seen, entry.id)
    if hashlib.sha256(notice).hexdigest() != entry.notice_sha256:
        raise RegisterRefused(entry.id, "notice_hash")
    try:
        return Text(entry, raw.decode("utf-8"), notice.decode("utf-8"))
    except UnicodeDecodeError:
        raise RegisterRefused(entry.id, "encoding") from None


def _check_inventory(folder: Path, seen: dict[Path, bytes]) -> None:
    directories = {parent for path in seen for parent in path.parents}
    pending = [folder]
    while pending:
        for path in sorted(pending.pop().iterdir()):
            name = path.relative_to(folder).as_posix()
            kind = _path_kind(path, "")
            if path in directories and kind == stat.S_IFDIR:
                pending.append(path)
            elif path not in seen or kind != stat.S_IFREG:
                raise RegisterRefused(name, "unregistered")


def load(
    folder: Path = FOLDER, *, approvals: Mapping[str, tuple[str, str]] = APPROVALS
) -> Register:
    """Read the entire register or refuse it at the first failed check."""
    if _path_kind(folder, "") != stat.S_IFDIR:
        raise RegisterRefused("", "path")
    manifest = _file_path(folder, REGISTER, "")
    seen: dict[Path, bytes] = {}
    entries = _entries(_read(manifest, seen, ""))
    _check_duplicates(entries)

    texts = []
    for entry in entries:
        _check_approval(entry, approvals)
        texts.append(_load_text(folder, entry, seen))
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
