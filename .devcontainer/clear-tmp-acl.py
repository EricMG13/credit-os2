"""Remove /tmp's POSIX access-control lists when the container starts.

A Codespace's /tmp carries one, every folder made there inherits it, and the account store
refuses a folder with an access-control list, so the tests that make one fail.
"""

from __future__ import annotations

import errno
import os
import sys
from collections import deque
from collections.abc import Iterator

DEFAULT_ACL = "system.posix_acl_default"
ACCESS_ACL = "system.posix_acl_access"
ACL_ATTRIBUTES = (DEFAULT_ACL, ACCESS_ACL)
MAX_DEPTH = 32
_IGNORED_ERRNOS: frozenset[int] = frozenset(
    {errno.ENOTSUP, errno.EOPNOTSUPP, errno.ENOENT, errno.ENOTDIR, errno.ENODATA}
)


def _default_folder() -> str:
    return os.path.join(os.sep, "tmp")


def _subdirectories(folder: str) -> list[str]:
    try:
        with os.scandir(folder) as entries:
            children: list[str] = []
            for entry in entries:
                try:
                    if entry.is_dir(follow_symlinks=False):
                        children.append(entry.path)
                except OSError as exc:
                    if exc.errno not in _IGNORED_ERRNOS:
                        raise
            return children
    except OSError as exc:
        if exc.errno not in _IGNORED_ERRNOS:
            raise
        return []


def _iter_dirs(root: str, max_depth: int = MAX_DEPTH) -> Iterator[str]:
    """Yield `root` and non-symlink subdirectories up to `max_depth` levels deep."""
    queue: deque[tuple[str, int]] = deque([(root, 0)])
    while queue:
        current, depth = queue.popleft()
        yield current
        if depth >= max_depth:
            continue
        for child in _subdirectories(current):
            queue.append((child, depth + 1))


def _clear_path_acls(path: str) -> None:
    if not sys.platform.startswith("linux"):  # lets mypy see listxattr/removexattr
        return
    try:
        attrs = os.listxattr(path, follow_symlinks=False)
    except OSError as exc:
        if exc.errno not in _IGNORED_ERRNOS:
            raise
        return
    for attr in ACL_ATTRIBUTES:
        if attr in attrs:
            try:
                os.removexattr(path, attr, follow_symlinks=False)
            except OSError as exc:
                if exc.errno not in _IGNORED_ERRNOS:
                    raise


def main(folder: str | None = None) -> int:
    """Clear POSIX ACL extended attributes on `folder` and its subdirectories."""
    if not sys.platform.startswith("linux"):
        return 0
    target = folder if folder is not None else _default_folder()
    if os.path.islink(target):
        return 0
    for path in _iter_dirs(target):
        _clear_path_acls(path)
    return 0


if __name__ == "__main__":
    if len(sys.argv) > 2:
        print("Usage: clear-tmp-acl.py [folder]", file=sys.stderr)
        raise SystemExit(2)
    raise SystemExit(main(sys.argv[1] if len(sys.argv) == 2 else None))
