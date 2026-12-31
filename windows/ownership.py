"""Coordinate installation updates and writer processes with kernel locks."""

from __future__ import annotations

import logging
import os
import stat
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from threading import Lock
from uuid import uuid4

from deploy_vii import platform_io
from windows import bootstrap

_PAIR_ENV = "CREDIT_OS_INSTALL_LEASE_PAIR"
_OPEN = "Credit OS or a run is still open. Let the run finish, then close Credit OS."
_UPDATING = "An update is in progress. Try again when it exits."
_CHANGED = "The selected release changed. Reopen Credit OS from its shortcut."
_REDIRECTED = "Installation or state storage is redirected. Ask the maintainer."
_process_lock = Lock()
_held: dict[tuple[Path, str], int] = {}


class LeaseRefused(ValueError):
    """Installation ownership is unavailable."""


class _Contended(LeaseRefused):
    """A different handle holds the kernel lock."""


def is_reparse_point(info: os.stat_result) -> bool:
    return bool(getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def directory(path: Path) -> Path:
    """Require an absolute directory with no redirected path components."""
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or is_reparse_point(info) or path.resolve() != path:
        raise LeaseRefused(_REDIRECTED)
    return path


def _open_locked(path: Path, flags: int, refusal: str, wait: float = 0) -> int:
    fd = platform_io.regular_open(path, os.O_RDWR | flags)
    try:
        if os.fstat(fd).st_nlink != 1:
            raise LeaseRefused(_REDIRECTED)
        deadline = time.monotonic() + wait
        while True:
            try:
                platform_io.locks.flock(fd, platform_io.locks.LOCK_EX | platform_io.locks.LOCK_NB)
                return fd
            except BlockingIOError as error:
                if (remaining := deadline - time.monotonic()) <= 0:
                    raise _Contended(refusal) from error
                time.sleep(min(remaining, 0.05))
    except BaseException:
        os.close(fd)
        raise


@contextmanager
def locked(path: Path, refusal: str, *, wait: float = 0, create: bool = False) -> Iterator[None]:
    """Take an exclusive, non-inheritable lock on a regular file."""
    fd = _open_locked(path, os.O_CREAT if create else 0, refusal, wait)
    try:
        yield
    finally:
        try:
            platform_io.locks.flock(fd, platform_io.locks.LOCK_UN)
        finally:
            os.close(fd)


def _lease_paths(folder: Path) -> Iterator[Path]:
    return (path for path in folder.iterdir() if path.suffix == ".lease")


@contextmanager
def update_owner(home: Path, wait: float = 0) -> Iterator[None]:
    """Serialize ownership and reap unheld lease files before yielding."""
    leases = directory(home) / ".leases"
    leases.mkdir(exist_ok=True)
    with locked(directory(leases) / "update.lock", _UPDATING, wait=wait, create=True):
        for path in _lease_paths(leases):
            try:
                with locked(path, _OPEN):
                    pass
            except _Contended:
                continue
            try:
                path.unlink()  # Windows requires the probe handle to close before deletion.
            except OSError:
                logging.getLogger(__name__).warning("Could not remove an unheld lease.")
        yield


def prove_idle(home: Path) -> None:
    """While holding update ownership, require every writer lease to be unheld."""
    for path in _lease_paths(home / ".leases"):
        with locked(path, _OPEN):
            pass


def hold_writer(release: Path, digest: str) -> None:
    """Acquire this process's lease before opening persistent state."""
    if release.parent.name != "releases":
        raise LeaseRefused(_CHANGED)
    key = (release, digest)
    with _process_lock:
        if _held:
            if key not in _held:
                raise LeaseRefused(_CHANGED)
            return
        home = directory(release).parents[1]
        with update_owner(home, wait=8):
            try:
                marker = bootstrap.read_pair(home)
            except bootstrap.StartRefused as error:
                raise LeaseRefused(str(error)) from error
            if (marker["release_folder"], marker["archive_sha256"]) != (release.name, digest):
                raise LeaseRefused(_CHANGED)
            path = home / ".leases" / f"{uuid4().hex}.lease"
            # Keep the descriptor open until the kernel closes it at process exit.
            _held[key] = _open_locked(path, os.O_CREAT | os.O_EXCL, _OPEN)
            os.environ[_PAIR_ENV] = digest
