"""The RV book path rules, the read-only open and the app issuer identity (G-21: no flat file)."""

from __future__ import annotations

import os
import stat
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path

from deploy_vii.platform_io import flags, regular_open
from deploy_vii.preparation import MAX_BYTES


class MarketFileError(ValueError):
    """A rejected market input. Messages can be displayed without its path."""


_READ_FLAGS = os.O_RDONLY | flags("O_NOFOLLOW", "O_NONBLOCK", "O_CLOEXEC", "O_BINARY")


def _linked(status: os.stat_result) -> bool:
    return stat.S_ISLNK(status.st_mode) or bool(
        getattr(status, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def _require_xlsx(path: Path) -> None:
    """The one ".xlsx only" rule: an ASCII suffix that lower-cases to `.xlsx` (a suffix that only
    case-folds to it, such as a long s, is not one)."""
    suffix = path.suffix
    if not suffix.isascii() or suffix.lower() != ".xlsx":
        raise MarketFileError("Use an XLSX workbook as the RV book.")


def _require_absolute(path: Path) -> None:
    if not path.is_absolute() or ".." in path.parts:
        raise MarketFileError("Use an absolute market file path without parent traversal.")


def _require_regular(path: Path) -> None:
    """No link in the path, and a regular file at its end."""
    try:
        for item in (*reversed(path.parents), path):
            status = item.lstat()
            if _linked(status):
                raise MarketFileError("Market file paths cannot use links.")
    except FileNotFoundError as error:
        raise MarketFileError("Market file was not found.") from error
    except MarketFileError:
        raise
    except (OSError, ValueError) as error:
        raise MarketFileError("Market file path could not be read.") from error
    if not stat.S_ISREG(status.st_mode):
        raise MarketFileError("Market file must be a regular file.")


def validate_path(value: str | Path) -> Path:
    """Require an absolute, direct path to a regular XLSX file (G-21: no flat CSV is read)."""
    path = Path(value)
    _require_absolute(path)
    _require_xlsx(path)
    _require_regular(path)
    return path


def validate_rv_book_path(value: str | Path) -> Path:
    """Apply validate_path's checks; the RV book must also be an .xlsx workbook."""
    try:
        str(value).encode("utf-8")  # the path is stored and logged as text
    except UnicodeEncodeError:
        raise MarketFileError("Market file path could not be read.") from None
    path = Path(value)
    _require_xlsx(path)  # first, before any file is looked at (P-1)
    _require_absolute(path)
    _require_regular(path)
    try:
        links = path.lstat().st_nlink
    except OSError:
        raise MarketFileError("Market file path could not be read.") from None
    if links != 1:
        raise MarketFileError("Market file paths cannot use links.")
    return path


def _open_direct(path: Path) -> int:
    if os.open not in os.supports_dir_fd or not flags("O_NOFOLLOW"):
        return regular_open(path, _READ_FLAGS)
    # Keep every lookup relative to an opened directory so no changed path component
    # can turn into a followed link between validation and the final open.
    directory_flags = _READ_FLAGS | flags("O_DIRECTORY")
    with ExitStack() as stack:
        parent = os.open(path.anchor, directory_flags)
        stack.callback(os.close, parent)
        for name in path.parts[1:-1]:
            parent = os.open(name, directory_flags, dir_fd=parent)
            stack.callback(os.close, parent)
        return os.open(path.name, _READ_FLAGS, dir_fd=parent)


def _read_bytes(path: Path) -> bytes:
    with os.fdopen(_open_direct(path), "rb") as stream:
        opened = os.fstat(stream.fileno())
        if not stat.S_ISREG(opened.st_mode):
            raise MarketFileError("Market file must be a regular file.")
        if opened.st_nlink != 1:
            raise MarketFileError("Market file paths cannot use links.")
        if os.name == "nt" and not os.path.samestat(opened, validate_path(path).lstat()):
            raise MarketFileError("Market file changed during the read.")
        if opened.st_size > MAX_BYTES:
            raise MarketFileError("Market file exceeds the input size limit.")
        raw = stream.read(MAX_BYTES + 1)
        finished = os.fstat(stream.fileno())
    if (opened.st_size, opened.st_mtime_ns) != (finished.st_size, finished.st_mtime_ns):
        raise MarketFileError("Market file changed during the read.")
    if len(raw) > MAX_BYTES:
        raise MarketFileError("Market file exceeds the input size limit.")
    return raw


@dataclass(frozen=True)
class MarketIssuer:
    """A Library issuer and the identifiers held for it."""

    key: str
    name: str
    cik: str = ""
    ticker: str = ""
    aliases: tuple[str, ...] = ()


def _name(text: str) -> str:
    return text.strip().casefold()
