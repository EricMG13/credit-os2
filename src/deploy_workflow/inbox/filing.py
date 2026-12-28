"""Filing: safe folder names, one issuer folder per issuer ID, reports copied without overwrite."""

from __future__ import annotations

import json
import os
import re
import unicodedata
from pathlib import Path

from deploy_workflow import platform_io
from deploy_workflow.inbox.layout import Layout

REGISTRY_NAME = "issuers.json"
_UNSAFE = re.compile(r'[\\/:*?"<>|]')
_RESERVED = re.compile(r"(?:con|prn|aux|nul|com[1-9]|lpt[1-9])", re.IGNORECASE)


def safe_name(text: str, limit: int = 80) -> str:
    """A name that is safe as a folder or file name on Windows, macOS and Linux."""
    text = "".join(" " if unicodedata.category(c) == "Cc" else c for c in text)
    cleaned = " ".join(_UNSAFE.sub(" ", text).split()).rstrip(". ")
    cleaned = cleaned[:limit].rstrip(". ")
    if not cleaned or _RESERVED.fullmatch(cleaned.split(".", 1)[0].strip()):
        return "_" + cleaned
    return cleaned


def _same_name(name: str) -> str:
    """The form in which two names are one folder on a case- and normalisation-insensitive disk."""
    return unicodedata.normalize("NFC", name).casefold()


def _registry_path(layout: Layout) -> Path:
    return layout.state / REGISTRY_NAME


def _load(layout: Layout) -> dict[str, str]:
    path = _registry_path(layout)
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in data.items()
    ):
        raise ValueError(f"{path} is not a map of issuer ID to folder name")
    return data


def _save(layout: Layout, registry: dict[str, str]) -> None:
    text = json.dumps(registry, ensure_ascii=False, indent=2, sort_keys=True)
    platform_io.write_atomic(_registry_path(layout), text, sync=True)


def _checked_issuer_folder(layout: Layout, name: str) -> Path:
    if (
        not name
        or name in (".", "..")
        or "/" in name
        or "\\" in name
        or "\x00" in name
        or Path(name).parts != (name,)
        or Path(name).drive
    ):
        raise ValueError(f"{name!r} is not a plain folder directly under the issuers folder")
    if layout.issuers.is_symlink():
        raise ValueError(f"{layout.issuers} is not a plain folder")
    folder = layout.issuers / name
    if folder.parent != layout.issuers or folder.is_symlink():
        raise ValueError(f"{folder} is not a plain folder directly under the issuers folder")
    if os.path.lexists(folder) and folder.resolve().parent != layout.issuers.resolve():
        raise ValueError(f"{folder} is not a plain folder directly under the issuers folder")
    return folder


def _verify_folder_unchanged(folder: Path, folder_fd: int | None) -> None:
    if folder_fd is None:
        if folder.is_symlink():
            raise ValueError(f"{folder} is not a plain folder directly under the issuers folder")
        return
    try:
        current = os.stat(folder, follow_symlinks=False)
        opened = os.fstat(folder_fd)
    except OSError as error:
        raise ValueError(f"{folder} changed during filing") from error
    if (current.st_dev, current.st_ino) != (opened.st_dev, opened.st_ino):
        raise ValueError(f"{folder} changed during filing")


def _open_issuer_folder(layout: Layout, folder: Path) -> int | None:
    if layout.issuers.is_symlink():
        raise ValueError(f"{layout.issuers} is not a plain folder")
    layout.issuers.mkdir(parents=True, exist_ok=True)
    if folder.parent != layout.issuers:
        raise ValueError(f"{folder} is not a plain folder directly under the issuers folder")
    _checked_issuer_folder(layout, folder.name)
    if os.open not in os.supports_dir_fd or os.mkdir not in os.supports_dir_fd:
        folder.mkdir(exist_ok=True)
        if (
            folder.is_symlink()
            or not folder.is_dir()
            or folder.resolve().parent != layout.issuers.resolve()
        ):
            raise ValueError(f"{folder} is not a plain folder directly under the issuers folder")
        return None
    dir_flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        issuers_fd = os.open(layout.issuers, dir_flags)
    except OSError as error:
        raise ValueError(f"{layout.issuers} is not a plain folder") from error
    try:
        return _open_child_folder(layout, issuers_fd, folder, dir_flags)
    finally:
        os.close(issuers_fd)


def _open_child_folder(layout: Layout, issuers_fd: int, folder: Path, dir_flags: int) -> int:
    try:
        os.mkdir(folder.name, dir_fd=issuers_fd)
    except FileExistsError:
        pass
    try:
        folder_fd = os.open(folder.name, dir_flags, dir_fd=issuers_fd)
    except OSError as error:
        raise ValueError(
            f"{folder} is not a plain folder directly under the issuers folder"
        ) from error
    try:
        if folder.is_symlink() or folder.resolve().parent != layout.issuers.resolve():
            raise ValueError(f"{folder} is not a plain folder directly under the issuers folder")
        by_parent = os.stat(folder.name, dir_fd=issuers_fd, follow_symlinks=False)
        by_fd = os.fstat(folder_fd)
        if (by_parent.st_dev, by_parent.st_ino) != (by_fd.st_dev, by_fd.st_ino):
            raise ValueError(f"{folder} changed while opening")
    except BaseException:
        os.close(folder_fd)
        raise
    return folder_fd


def issuer_folder(layout: Layout, issuer_id: str, issuer_name: str) -> tuple[Path, bool]:
    """The issuer's folder, fixed by the first run for that ID; and whether the name now differs."""
    registry = _load(layout)
    # Cut the name, never the ID: the ID is what keeps two issuers' folders apart. Cleaning only
    # shortens a name, so the joined text stays within the limit.
    room = max(0, 80 - len(f" ({issuer_id})"))
    wanted = safe_name(f"{issuer_name[:room]} ({issuer_id})")
    fixed = registry.get(issuer_id)
    if fixed is not None:
        folder = _checked_issuer_folder(layout, fixed)
        differs = fixed != wanted and re.fullmatch(re.escape(wanted) + r" \d+", fixed) is None
        return folder, differs
    taken = {_same_name(name) for name in registry.values()}
    name, number = wanted, 1
    while _same_name(name) in taken or os.path.lexists(layout.issuers / name):
        number += 1
        name = f"{wanted} {number}"
    registry[issuer_id] = name
    _save(layout, registry)
    return layout.issuers / name, False


def file_report(  # noqa: PLR0913 - signature fixed by the build plan; callers pass keywords
    layout: Layout,
    report: Path,
    *,
    issuer_id: str,
    issuer_name: str,
    as_of: str,
    pathway: str,
    claimed: frozenset[Path] = frozenset(),
) -> Path:
    """Copy ``report`` into the issuer's folder under a name that is never already in use.

    A file already there for this as-of date and pathway with the same bytes, and not in
    ``claimed`` (files another run's record names), is reused: a stop between filing and saving
    the record must not file the same report twice."""
    folder, _ = issuer_folder(layout, issuer_id, issuer_name)
    folder_fd = _open_issuer_folder(layout, folder)
    try:
        stem = f"{safe_name(as_of)} {safe_name(pathway)}"
        data = report.read_bytes()
        _verify_folder_unchanged(folder, folder_fd)
        entries = sorted(os.listdir(folder_fd if folder_fd is not None else folder))
        for name in entries:
            path = folder / name
            if (
                re.fullmatch(re.escape(stem) + r"(-\d+)?\.html", name)
                and path not in claimed
                and path.is_file()
                and not path.is_symlink()
                and path.read_bytes() == data
            ):
                return path
        number = 1
        while True:
            _verify_folder_unchanged(folder, folder_fd)
            target = folder / (f"{stem}.html" if number == 1 else f"{stem}-{number}.html")
            try:
                with target.open("xb") as handle:
                    try:
                        handle.write(data)
                    except BaseException:
                        handle.close()
                        target.unlink(missing_ok=True)  # No partial report is left behind.
                        raise
            except FileExistsError:
                number += 1
                continue
            return target
    finally:
        if folder_fd is not None:
            os.close(folder_fd)
