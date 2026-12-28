"""Remove /tmp's POSIX access-control lists when the container starts.

A Codespace's /tmp carries one, every folder made there inherits it, and the account store
refuses a folder with an access-control list, so the tests that make one fail.

Fail-open policy: if the root folder is absent, not a directory, or a symlink, log to stderr
and exit 0; during traversal, log and skip raced or unprivileged subdirectories in shared /tmp.
Unexpected root-open or xattr errors propagate rather than being hidden.
"""

from __future__ import annotations

import errno
import os
import sys

DEFAULT_ACL = "system.posix_acl_default"
ACCESS_ACL = "system.posix_acl_access"
ACL_ATTRIBUTES = (DEFAULT_ACL, ACCESS_ACL)
# Cap recursion and open fd count on deeply nested shared-tmp trees.
MAX_DEPTH = 32
_IGNORED_XATTR_ERRNOS: frozenset[int] = frozenset(
    {errno.ENOTSUP, errno.EOPNOTSUPP, errno.ENOENT, errno.ENOTDIR, errno.ENODATA}
)
_IGNORED_OPEN_ERRNOS: frozenset[int] = frozenset(
    {errno.ELOOP, errno.ENOENT, errno.ENOTDIR, errno.EACCES, errno.EPERM}
)
_IGNORED_ROOT_OPEN_ERRNOS: frozenset[int] = frozenset({errno.ELOOP, errno.ENOENT, errno.ENOTDIR})


def _default_folder() -> str:
    return os.path.join(os.sep, "tmp")


def _normalize_target(folder: str) -> str:
    if not folder:
        return folder
    return folder.rstrip(os.sep) or os.sep


def _clear_fd_acls(dir_fd: int) -> None:
    if not sys.platform.startswith("linux"):  # lets mypy see listxattr/removexattr
        return
    try:
        attrs = os.listxattr(dir_fd)
    except OSError as exc:
        if exc.errno not in _IGNORED_XATTR_ERRNOS:
            raise
        return
    for attr in ACL_ATTRIBUTES:
        if attr not in attrs:
            continue
        try:
            os.removexattr(dir_fd, attr)
        except OSError as exc:
            if exc.errno not in _IGNORED_XATTR_ERRNOS:
                raise


def _child_dir_names(dir_fd: int) -> list[str]:
    names: list[str] = []
    try:
        with os.scandir(dir_fd) as entries:
            for entry in entries:
                try:
                    if not entry.is_symlink() and entry.is_dir(follow_symlinks=False):
                        names.append(entry.name)
                except OSError as exc:
                    if exc.errno not in _IGNORED_OPEN_ERRNOS:
                        raise
                    print(f"clear-tmp-acl: skipped {entry.name}: {exc}", file=sys.stderr)
    except OSError as exc:
        if exc.errno not in _IGNORED_OPEN_ERRNOS:
            raise
        print(f"clear-tmp-acl: skipped directory scan: {exc}", file=sys.stderr)
    return names


def _walk_and_clear(dir_fd: int, open_flags: int, depth: int = 0) -> None:
    _clear_fd_acls(dir_fd)
    if depth >= MAX_DEPTH:
        if _child_dir_names(dir_fd):
            msg = f"clear-tmp-acl: max depth {MAX_DEPTH} reached; skipping deeper subdirs"
            print(msg, file=sys.stderr)
        return
    for name in _child_dir_names(dir_fd):
        try:
            child_fd = os.open(name, open_flags, dir_fd=dir_fd)
        except OSError as exc:
            if exc.errno not in _IGNORED_OPEN_ERRNOS:
                raise
            print(f"clear-tmp-acl: skipped {name}: {exc}", file=sys.stderr)
            continue
        try:
            _walk_and_clear(child_fd, open_flags, depth + 1)
        finally:
            os.close(child_fd)


def main(folder: str | None = None) -> int:
    """Clear POSIX ACL extended attributes on `folder` and its subdirectories.

    Fails open (logs to stderr and returns 0) when `folder` is absent, not a directory,
    or a symlink; logs and skips transient/unprivileged subdirectories; re-raises other
    root-open or xattr failures so they are never silently hidden.
    """
    if not sys.platform.startswith("linux"):
        return 0
    target = _normalize_target(folder if folder is not None else _default_folder())
    open_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    try:
        root_fd = os.open(target, open_flags)
    except OSError as exc:
        print(f"clear-tmp-acl: cannot open {target}: {exc}", file=sys.stderr)
        if exc.errno in _IGNORED_ROOT_OPEN_ERRNOS:
            return 0
        raise
    try:
        _walk_and_clear(root_fd, open_flags)
    finally:
        os.close(root_fd)
    return 0


if __name__ == "__main__":
    if len(sys.argv) > 2:
        print("Usage: clear-tmp-acl.py [folder]", file=sys.stderr)
        raise SystemExit(2)
    raise SystemExit(main(sys.argv[1] if len(sys.argv) == 2 else None))
