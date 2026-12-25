"""The account store: `<folder>/accounts.db`, its migrations and the account functions.

Standard library plus deploy_workflow.platform_io and accounts.analyst_names. Times are
injected and UTC. No passcode, hash, salt or token is ever put in a message here.
"""

from __future__ import annotations

import errno
import hashlib
import json
import logging
import ntpath
import os
import shutil
import sqlite3
import stat
import sys
import tempfile
import time
import unicodedata
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePath, PureWindowsPath

from deploy_workflow import platform_io
from deploy_workflow.accounts import analyst_names

PROFILE_TYPES = ("reader", "analyst", "admin")
_BUSY_SECONDS = 30
_OTHERS_ANY = 0o077
_REMEDY = (
    "it must belong to the account that runs the application and be open to no one else"
    " (chmod 700 for the folder, 600 for the file)"
)
_UNPRINTABLE = ("Cc", "Cf", "Cs")
_IS_WINDOWS = os.name == "nt"  # one switch, so tests can reach the Windows branch on any system
_ACL_ATTRIBUTES = ("system.posix_acl_access", "system.posix_acl_default")
MAX_DISPLAY_NAME = 60
_MAX_TAG = 40
# The placeholder slice 4 shows for comments made before accounts: never given to a person.
RESERVED_DISPLAY_NAMES = frozenset({"before accounts"})

RELATIVE_FOLDER = "the account store's folder must be an absolute path"
_JOINERS = "\u200c\u200d"  # needed to spell Persian and other scripts; kept in names
_LOG = logging.getLogger(__name__)


class StoreError(ValueError):
    """The store or a request to it is not usable."""


class Conflict(StoreError):
    """A display name cannot be made unique."""


class Missing(StoreError):
    """An unknown account id."""


class ActorDisabled(StoreError):
    """The acting Admin is no longer enabled."""


class NotAdmin(StoreError):
    """The acting account is no longer an Admin."""


class LastAdmin(StoreError):
    """A mutation would leave no enabled Admin."""


class InvalidAnalystName(StoreError):
    """An analyst-name override does not use the shared manual-name grammar."""


_MIGRATION_1 = """
CREATE TABLE accounts(
    id INTEGER PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    object_id TEXT NOT NULL,
    display_name TEXT NOT NULL UNIQUE,
    email TEXT NOT NULL,
    given_name TEXT,
    family_name TEXT,
    profile_type TEXT NOT NULL CHECK (profile_type IN ('reader', 'analyst', 'admin')),
    created_at TEXT NOT NULL,
    disabled INTEGER NOT NULL DEFAULT 0 CHECK (disabled IN (0, 1)),
    UNIQUE (tenant_id, object_id)
);
CREATE TABLE sessions(
    token_hash TEXT PRIMARY KEY,
    account_id INTEGER NOT NULL REFERENCES accounts(id),
    created_at TEXT NOT NULL,
    last_used_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
CREATE TABLE passcodes(
    profile_type TEXT PRIMARY KEY CHECK (profile_type IN ('analyst', 'admin')),
    hash BLOB NOT NULL,
    salt BLOB NOT NULL,
    set_at TEXT NOT NULL
);
CREATE TABLE registration_attempts(
    object_id TEXT PRIMARY KEY,
    failed_count INTEGER NOT NULL CHECK (failed_count >= 1),
    first_failure_at TEXT NOT NULL,
    locked_until TEXT
);
"""

_MIGRATION_2 = "ALTER TABLE accounts ADD COLUMN analyst_name_override TEXT;"

# The spec's text, but for two reviewed changes: the id check also counts a NUL (GLOB stops there),
# and only sessions whose account exists are restored.
_MIGRATION_3 = """
CREATE TABLE legacy_ids_check(
    n INTEGER CONSTRAINT legacy_ids_must_be_printable_ascii CHECK (n = 0)
);
INSERT INTO legacy_ids_check
    SELECT COUNT(*) FROM accounts WHERE tenant_id GLOB '*[^ -~]*' OR object_id GLOB '*[^ -~]*'
        OR instr(tenant_id || object_id, char(0)) > 0;
DROP TABLE legacy_ids_check;
CREATE TABLE accounts_v3(
    id INTEGER PRIMARY KEY,
    identity_key TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL UNIQUE,
    email TEXT NOT NULL,
    email_key TEXT UNIQUE,
    given_name TEXT,
    family_name TEXT,
    profile_type TEXT NOT NULL CHECK (profile_type IN ('reader', 'analyst', 'admin')),
    created_at TEXT NOT NULL,
    disabled INTEGER NOT NULL DEFAULT 0 CHECK (disabled IN (0, 1)),
    analyst_name_override TEXT,
    passcode_hash BLOB,
    passcode_salt BLOB,
    passcode_set_at TEXT,
    CHECK ((passcode_hash IS NULL) = (passcode_salt IS NULL)),
    CHECK ((passcode_hash IS NULL) = (passcode_set_at IS NULL))
);
INSERT INTO accounts_v3(id, identity_key, display_name, email, email_key, given_name, family_name,
    profile_type, created_at, disabled, analyst_name_override)
SELECT a.id, json_array(a.tenant_id, a.object_id), a.display_name, a.email,
    CASE WHEN NOT (a.tenant_id = 'local' AND a.object_id = 'local-user')
          AND length(a.k) <= 254
          AND instr(a.k, '@') > 1
          AND a.loc NOT GLOB '*[^A-Za-z0-9._%+''-]*'
          AND a.dom NOT GLOB '*[^A-Za-z0-9.-]*'
          AND a.dom LIKE '%.%' AND a.dom NOT LIKE '.%' AND a.dom NOT LIKE '%.'
          AND a.dom NOT LIKE '%..%'
          AND (SELECT COUNT(*) FROM accounts AS b
               WHERE lower(trim(b.email)) = a.k
                 AND NOT (b.tenant_id = 'local' AND b.object_id = 'local-user')) = 1
         THEN a.k END,
    a.given_name, a.family_name, a.profile_type, a.created_at, a.disabled, a.analyst_name_override
FROM (SELECT *, lower(trim(email)) AS k,
             substr(trim(email), 1, instr(trim(email), '@') - 1) AS loc,
             substr(trim(email), instr(trim(email), '@') + 1) AS dom
      FROM accounts) AS a;
CREATE TABLE sessions_v3 AS SELECT * FROM sessions;
DELETE FROM sessions;
DROP TABLE accounts;
ALTER TABLE accounts_v3 RENAME TO accounts;
INSERT INTO sessions(token_hash, account_id, created_at, last_used_at, expires_at)
    SELECT token_hash, account_id, created_at, last_used_at, expires_at FROM sessions_v3
    WHERE account_id IN (SELECT id FROM accounts);
DROP TABLE sessions_v3;
CREATE TABLE invites(
    account_id INTEGER PRIMARY KEY REFERENCES accounts(id),
    code_hash BLOB NOT NULL,
    code_salt BLOB NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
CREATE TABLE devices(
    token_hash TEXT PRIMARY KEY,
    account_id INTEGER NOT NULL REFERENCES accounts(id),
    created_at TEXT NOT NULL
);
CREATE TABLE sign_in_attempts(
    bucket TEXT PRIMARY KEY,
    failed_count INTEGER NOT NULL CHECK (failed_count >= 1),
    first_failure_at TEXT NOT NULL,
    locked_until TEXT
);
"""

_MIGRATION_4 = """
UPDATE sessions SET expires_at = created_at;
DROP TABLE passcodes;
DROP TABLE registration_attempts;
"""

# Ordered; later slices append. Index i holds the script that brings the schema to version i + 1.
MIGRATIONS = [_MIGRATION_1, _MIGRATION_2, _MIGRATION_3, _MIGRATION_4]


@dataclass(frozen=True)
class Account:
    id: int
    identity_key: str
    display_name: str
    email: str
    given_name: str | None
    family_name: str | None
    profile_type: str
    created_at: datetime
    disabled: bool
    analyst_name_override: str | None = None
    email_key: str | None = None
    passcode_set_at: datetime | None = None


def pair_identity_key(tenant_id: str, object_id: str) -> str:
    """The stored legacy identity pair as compact JSON. Signal hashes it, so
    this one call is the only place the text is made."""
    return json.dumps((tenant_id, object_id), separators=(",", ":"))


LOCAL_IDENTITY_KEY = pair_identity_key("local", "local-user")
_NOT_ASCII_CHECK = "legacy_ids_must_be_printable_ascii"


def scripts_hash(version: int) -> str:
    """The sha256 of the migration scripts that bring a store to `version`, as `meta` records it."""
    digest = hashlib.sha256()
    for script in MIGRATIONS[:version]:
        digest.update(hashlib.sha256(script.encode("utf-8")).digest())
    return digest.hexdigest()


def _schema_version(db: sqlite3.Connection) -> int:
    has_meta = db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='meta'"
    ).fetchone()
    if has_meta is None:
        return 0
    row = db.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
    return int(row[0]) if row else 0


@contextmanager
def write_transaction(db: sqlite3.Connection) -> Iterator[None]:
    """Hold the write lock: commit when the block ends, roll back if it raises."""
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
        db.execute("COMMIT")
    except BaseException:
        if db.in_transaction:
            db.execute("ROLLBACK")
        raise


def _apply_migration(db: sqlite3.Connection, version: int) -> None:
    """Apply one migration under the write lock; skip it if another opener already did."""
    with write_transaction(db):
        if _schema_version(db) >= version:
            return
        db.execute("CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        if version == _BACKUP_BEFORE_VERSION:
            _backup_before_destructive(db)
        db.executescript(MIGRATIONS[version - 1])
        db.execute(
            "INSERT OR REPLACE INTO meta(key, value) VALUES ('schema_version', ?)",
            (str(version),),
        )
        db.execute(
            "INSERT OR REPLACE INTO meta(key, value) VALUES ('schema_hash', ?)",
            (scripts_hash(version),),
        )


def _made_by(db: sqlite3.Connection) -> tuple[int, str | None]:
    """The store's schema version and recorded scripts' hash, read in one statement."""
    if (
        db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='meta'").fetchone()
        is None
    ):
        return 0, None
    rows = db.execute(
        "SELECT key, value FROM meta WHERE key IN ('schema_version', 'schema_hash')"
    ).fetchall()
    held = {str(row["key"]): str(row["value"]) for row in rows}
    return int(held.get("schema_version", 0)), held.get("schema_hash")


def _check_made_here(db: sqlite3.Connection, path: Path) -> None:
    """Refuse a store of a later version or whose recorded scripts' hash is not this build's."""
    version, recorded = _made_by(db)
    if version > len(MIGRATIONS):
        raise StoreError(
            f"the account store {path} is at schema version {version}, later than this build's"
            f" {len(MIGRATIONS)}: open it with the build that made it"
        )
    if version >= 1 and recorded != scripts_hash(version):
        raise StoreError(
            f"the account store {path} at schema version {version} was made by another build"
            " whose migrations differ from this one's: open it with the build that made it"
        )


_BACKUP_BEFORE_VERSION = 4
_BACKUP_MISMATCH = (
    "the account store has an earlier copy named accounts.db.before-v4 that is not a private"
    " regular file matching it: move that old copy aside and start again"
)
_BACKUP_NOT_STANDALONE = (
    "the account store has an earlier copy named accounts.db.before-v4 that uses WAL or a"
    " journal sidecar instead of a standalone SQLite file: move that old copy aside and"
    " start again"
)


def _dump(db: sqlite3.Connection) -> str:
    """Return SQLite's canonical SQL text dump of `db` for exact content comparison."""
    return "\n".join(db.iterdump())


def _posix_open_flags() -> int:
    if _IS_WINDOWS:
        return 0
    return (
        int(getattr(os, "O_NOFOLLOW", 0))
        | int(getattr(os, "O_NONBLOCK", 0))
        | int(getattr(os, "O_CLOEXEC", 0))
    )


def _fsync_path(
    path: Path,
    *,
    expected_id: tuple[int, int] | None = None,
    mode: int | None = None,
    mismatch: str = _BACKUP_MISMATCH,
) -> None:
    """Flush `path`'s data to disk without following symlinks on POSIX."""
    # Windows needs write access to flush a file; elsewhere read-only is enough.
    flags = os.O_RDWR if _IS_WINDOWS else os.O_RDONLY
    flags |= int(getattr(os, "O_BINARY", 0)) | _posix_open_flags()
    descriptor = os.open(path, flags)
    try:
        info = os.fstat(descriptor)
        wrong_id = expected_id is not None and (info.st_dev, info.st_ino) != expected_id
        wrong_owner = not _IS_WINDOWS and info.st_uid != os.geteuid()
        if not stat.S_ISREG(info.st_mode) or wrong_id or wrong_owner:
            raise StoreError(mismatch)
        if mode is not None and not _IS_WINDOWS and hasattr(os, "fchmod"):
            os.fchmod(descriptor, mode)
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _check_backup_stat(info: os.stat_result, live_dev_ino: tuple[int, int]) -> None:
    """Verify `info` describes a regular file distinct from `live` (and private on POSIX)."""
    if not stat.S_ISREG(info.st_mode) or (info.st_dev, info.st_ino) == live_dev_ino:
        raise StoreError(_BACKUP_MISMATCH)
    if not _IS_WINDOWS and (info.st_mode & _OTHERS_ANY or info.st_uid != os.geteuid()):
        raise StoreError(_BACKUP_MISMATCH)


def _check_existing_backup_file(live: Path, backup: Path) -> tuple[int, int]:
    """Validate `backup` via `lstat` (and Linux ACLs) and return `live`'s `(st_dev, st_ino)`."""
    info = backup.lstat()
    live_info = live.stat()
    if not stat.S_ISREG(live_info.st_mode):
        raise StoreError(_BACKUP_MISMATCH)
    live_dev_ino = (live_info.st_dev, live_info.st_ino)
    _check_backup_stat(info, live_dev_ino)
    if not _IS_WINDOWS and sys.platform.startswith("linux"):
        _check_no_acl(backup, "the earlier copy of the account store", follow_symlinks=False)
    return live_dev_ino


def _copy_backup_to_temp(
    backup: Path, live_dev_ino: tuple[int, int], destination: Path
) -> tuple[int, int]:
    """Copy `backup` to `destination` without following symlinks, returning `(st_dev, st_ino)`."""
    flags = os.O_RDONLY | int(getattr(os, "O_BINARY", 0)) | _posix_open_flags()
    descriptor = os.open(backup, flags)
    try:
        info = os.fstat(descriptor)
        _check_backup_stat(info, live_dev_ino)
        backup_id = (info.st_dev, info.st_ino)
        with os.fdopen(descriptor, "rb") as source:
            descriptor = -1
            header = source.read(100)
            if len(header) < 100 or header[:16] != b"SQLite format 3\x00":
                raise StoreError(_BACKUP_MISMATCH)
            if 2 in header[18:20]:
                raise StoreError(_BACKUP_NOT_STANDALONE)
            if header[18:20] != b"\x01\x01":
                raise StoreError(_BACKUP_MISMATCH)
            dst_flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | int(getattr(os, "O_BINARY", 0))
            dst_fd = os.open(destination, dst_flags | _posix_open_flags(), 0o600)
            try:
                with os.fdopen(dst_fd, "wb") as sink:
                    dst_fd = -1
                    sink.write(header)
                    shutil.copyfileobj(source, sink)
            finally:
                if dst_fd >= 0:
                    os.close(dst_fd)
        return backup_id
    finally:
        if descriptor >= 0:
            os.close(descriptor)


def _accept_existing_backup(live: Path, backup: Path, db: sqlite3.Connection) -> tuple[int, int]:
    """Accept `backup` only when it is a standalone, private regular file matching `db`."""
    try:
        live_dev_ino = _check_existing_backup_file(live, backup)
        for suffix in ("-wal", "-shm", "-journal"):
            sidecar = backup.with_name(backup.name + suffix)
            if sidecar.exists(follow_symlinks=False) or sidecar.is_symlink():
                raise StoreError(_BACKUP_NOT_STANDALONE)
        with tempfile.TemporaryDirectory(dir=backup.parent) as tmpdir:
            snapshot = Path(tmpdir) / "backup.db"
            backup_id = _copy_backup_to_temp(backup, live_dev_ino, snapshot)
            with closing(
                sqlite3.connect(f"{snapshot.as_uri()}?mode=ro", uri=True, timeout=_BUSY_SECONDS)
            ) as copy:
                mode = copy.execute("PRAGMA journal_mode").fetchone()
                if mode is None or str(mode[0]).lower() != "delete":
                    raise StoreError(_BACKUP_NOT_STANDALONE)
                same = _dump(copy) == _dump(db)
    except (OSError, sqlite3.Error):
        raise StoreError(_BACKUP_MISMATCH) from None
    if not same:
        raise StoreError(_BACKUP_MISMATCH)
    return backup_id


_COPY_FAILED = "the account store could not be copied before its upgrade, so it was not upgraded"


def _copy_error(exc: Exception) -> StoreError:
    """Wrap a copy failure without exposing file paths or OS error details."""
    return StoreError(f"{_COPY_FAILED}: {exc.__class__.__name__}")


def _copy_live_store(live: Path, destination: sqlite3.Connection) -> None:
    """Copy the committed pre-v4 store via a second read-only connection into `destination`
    in DELETE journal mode, verifying the store is still at the expected pre-v4 schema."""
    with closing(
        sqlite3.connect(f"{live.as_uri()}?mode=ro", uri=True, timeout=_BUSY_SECONDS)
    ) as source:
        source.row_factory = sqlite3.Row
        before = _BACKUP_BEFORE_VERSION - 1
        if _made_by(source) != (before, scripts_hash(before)):
            raise StoreError("the account store changed during its upgrade: open it again")
        source.backup(destination)
    mode = destination.execute("PRAGMA journal_mode=DELETE").fetchone()
    if mode is None or str(mode[0]).lower() != "delete":
        found = repr(mode[0]) if mode is not None else "unknown"
        raise StoreError(
            f"{_COPY_FAILED}: expected DELETE journal mode for a standalone copy, got {found}"
        )


def _unlink_quiet(target: Path) -> None:
    try:
        target.unlink(missing_ok=True)
    except OSError as exc:
        _LOG.warning("could not remove staged backup %s (%s)", target.name, exc.__class__.__name__)


def _create_staged_backup(staged: Path) -> tuple[int, int]:
    """Create an exclusive staging file (mode 0o600 on POSIX) and return its `(st_dev, st_ino)`."""
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | _posix_open_flags()
    try:
        descriptor = os.open(staged, flags, 0o600)
    except OSError as exc:
        raise _copy_error(exc) from None
    try:
        try:
            info = os.fstat(descriptor)
        finally:
            os.close(descriptor)
        return (info.st_dev, info.st_ino)
    except OSError as exc:
        _unlink_quiet(staged)
        raise _copy_error(exc) from None


def _checked_live_mode(live: Path) -> int | None:
    """Return `live`'s private mode masked to `0o600` on POSIX, or `None` on Windows."""
    live_info = live.lstat()
    if not stat.S_ISREG(live_info.st_mode):
        raise _copy_error(StoreError("live store is not a regular file"))
    if _IS_WINDOWS:
        return None
    if live_info.st_uid != os.geteuid() or live_info.st_mode & _OTHERS_ANY:
        raise _copy_error(StoreError("live store is not private"))
    return live_info.st_mode & 0o600


def _cleanup_staged(staged: Path) -> None:
    for suffix in ("", "-journal", "-wal", "-shm"):
        _unlink_quiet(staged.with_name(staged.name + suffix))


def _main_db_file(db: sqlite3.Connection) -> Path | None:
    """Return the path of `db`'s `main` database file, or `None` if in-memory."""
    for row in db.execute("PRAGMA database_list"):
        if row[1] == "main":
            filename = str(row[2] or "")
            return None if not filename or filename == ":memory:" else Path(filename)
    return None


def _backup_before_destructive(db: sqlite3.Connection) -> None:
    """Under the write lock, ensure a durable standalone `accounts.db.before-v4` copy exists
    before migration 4 drops passcodes; skip in-memory or empty stores.

    An existing copy is accepted and flushed only if it is private, standalone, and matches
    `db`. Otherwise the store is copied to a staging file with `live`'s mode and hard-linked
    into place so an existing copy is never overwritten. Raises StoreError on mismatch or
    copy failure so migration 4 does not run."""
    live = _main_db_file(db)
    if live is None:
        return  # in-memory store: no file to lose
    counts = (
        db.execute("SELECT COUNT(*) FROM accounts").fetchone()[0],
        db.execute("SELECT COUNT(*) FROM passcodes").fetchone()[0],
    )
    if not any(counts):
        return  # a store with no accounts or passcodes (a fresh install) has nothing to lose
    backup = live.with_name(f"{live.name}.before-v{_BACKUP_BEFORE_VERSION}")
    try:
        if backup.exists(follow_symlinks=False) or backup.is_symlink():
            backup_id = _accept_existing_backup(live, backup, db)
            _fsync_path(backup, expected_id=backup_id)
            platform_io.fsync_directory(backup.parent)
            return
    except OSError as exc:
        raise _copy_error(exc) from None
    staged = backup.with_name(f".{backup.name}-{os.getpid()}-{time.monotonic_ns()}.tmp")
    staged_id = _create_staged_backup(staged)
    try:
        with closing(sqlite3.connect(staged, timeout=_BUSY_SECONDS)) as destination:
            _copy_live_store(live, destination)
        mode = _checked_live_mode(live)
        _fsync_path(staged, expected_id=staged_id, mode=mode, mismatch=_COPY_FAILED)
        try:
            os.link(staged, backup)
        except FileExistsError:
            backup_id = _accept_existing_backup(live, backup, db)
            _fsync_path(backup, expected_id=backup_id)
        platform_io.fsync_directory(backup.parent)
    except (OSError, sqlite3.Error) as exc:
        raise _copy_error(exc) from None
    finally:
        _cleanup_staged(staged)


def _migrate(db: sqlite3.Connection) -> None:
    # executescript leaves an explicit transaction alone only outside legacy transaction control.
    db.autocommit = True
    try:
        for version in range(1, len(MIGRATIONS) + 1):
            if _schema_version(db) < version:
                _apply_migration(db, version)
    finally:
        db.autocommit = sqlite3.LEGACY_TRANSACTION_CONTROL


def _migrate_reporting(db: sqlite3.Connection, path: Path) -> None:
    """Migrate; the one refusal migration 3 can make is reported as a StoreError."""
    try:
        _migrate(db)
    except sqlite3.IntegrityError as exc:
        if _NOT_ASCII_CHECK not in str(exc):
            raise
        raise StoreError(
            f"the account store {path} holds an account id that is not plain ASCII and cannot be"
            " upgraded: open it with the previous build"
        ) from None


def _retry_locked[T](action: Callable[[], T]) -> T:
    """Run `action`, retrying on "locked" (SQLite ignores the busy timeout for a pragma or read on
    a fresh file another opener is initialising) until the same 30 s deadline."""
    deadline = time.monotonic() + _BUSY_SECONDS
    while True:
        try:
            return action()
        except sqlite3.OperationalError as exc:
            if "locked" not in str(exc) or time.monotonic() >= deadline:
                raise
            time.sleep(0.02)


def _enable_wal(db: sqlite3.Connection) -> None:
    mode = _retry_locked(lambda: db.execute("PRAGMA journal_mode=WAL").fetchone()[0])
    if str(mode).lower() != "wal":
        raise StoreError(f"could not enable WAL mode; database reports {mode!r}")


def _check_private(target: Path, label: str) -> None:
    """On POSIX, refuse a folder or file that another user owns or can open (R16)."""
    info = target.stat()
    if info.st_mode & _OTHERS_ANY:
        raise StoreError(f"{label} {target} can be opened by other users; {_REMEDY}")
    if info.st_uid != os.geteuid():
        raise StoreError(f"{label} {target} belongs to another user; {_REMEDY}")


def _create_file(path: Path) -> None:
    """On POSIX, create the database file at 0o600 so SQLite's -wal and -shm copy that mode."""
    try:
        os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    except FileExistsError:
        return  # another opener made it first; the mode check judges it


def _create_folder(folder: Path) -> None:
    if folder.exists():
        return
    folder.parent.mkdir(parents=True, exist_ok=True)
    try:
        folder.mkdir(mode=0o700)
    except FileExistsError:
        return  # another opener made it first; the mode check below judges it
    if not _IS_WINDOWS:
        folder.chmod(0o700)  # the umask may have cleared bits from the mkdir mode, never added


def _has_acl(target: Path, *, follow_symlinks: bool = True) -> bool:
    """On Linux, whether `target` carries a POSIX ACL (an extended attribute)."""
    if not sys.platform.startswith("linux"):  # also lets mypy see listxattr, a Linux-only call
        return False
    try:
        names = os.listxattr(target, follow_symlinks=follow_symlinks)
    except OSError as exc:
        if exc.errno in (errno.ENOTSUP, errno.EOPNOTSUPP):
            # The filesystem has no extended attributes, so it cannot carry a POSIX ACL: this is
            # the answer "no ACL", not a hidden failure. Any other OSError propagates.
            return False
        raise
    return any(name in _ACL_ATTRIBUTES for name in names)


def _inside_local_appdata(folder: PurePath, local_appdata: str | None) -> bool:
    """Whether `folder` is `local_appdata` or inside it, by Windows rules (case-folded, `..`
    resolved); False for an unset, relative, drive-relative or UNC path on either side."""
    if not local_appdata:
        return False
    paths = (PureWindowsPath(local_appdata), PureWindowsPath(str(folder)))
    for path in paths:
        if not path.is_absolute() or path.drive.startswith("\\\\"):
            return False
    base, target = (
        [part.casefold() for part in PureWindowsPath(ntpath.normpath(str(path))).parts]
        for path in paths
    )
    return target[: len(base)] == base


def _check_windows_folder(folder: Path) -> None:
    local = os.environ.get("LOCALAPPDATA") or None
    real_local = os.path.realpath(local) if local else None
    if not _inside_local_appdata(PurePath(os.path.realpath(folder)), real_local):
        raise StoreError(
            "on Windows the account store's folder must be inside your own %LOCALAPPDATA%,"
            " which only you can open"
        )


def _check_no_acl(target: Path, label: str, *, follow_symlinks: bool = True) -> None:
    if _has_acl(target, follow_symlinks=follow_symlinks):
        raise StoreError(f"{label} {target} carries an access-control list; {_REMEDY}")


def open_db(folder: Path, *, create: bool = True) -> sqlite3.Connection:
    """Open (creating if needed) `<folder>/accounts.db` and apply migrations. With `create=False`
    nothing is created: a missing folder or file is a StoreError, and the file is opened
    read-write without create, so one deleted after the check is never remade. StoreError for a
    relative folder, a store others can open or that another user owns, or one this build's
    migrations did not make. ``create=False`` never creates the folder or ``accounts.db``; SQLite's
    own ``-wal``/``-shm`` files of an existing store are not counted as creating one. On Windows
    the folder must be inside the user's %LOCALAPPDATA%; on Linux a POSIX ACL on the folder or
    file is refused. macOS ACLs are not checked."""
    if not folder.is_absolute():
        raise StoreError(RELATIVE_FOLDER)
    if _IS_WINDOWS:
        _check_windows_folder(folder)
    path = folder / "accounts.db"
    if create:
        _create_folder(folder)
    elif not path.is_file():
        raise StoreError(f"there is no account store in {folder}")
    if not _IS_WINDOWS:
        _check_private(folder, "the account store's folder")
        if sys.platform.startswith("linux"):
            _check_no_acl(folder, "the account store's folder", follow_symlinks=True)
        if create:
            _create_file(path)
        _check_private(path, "the account store")
        if sys.platform.startswith("linux"):
            _check_no_acl(path, "the account store", follow_symlinks=True)
    if create:
        db = sqlite3.connect(path, timeout=_BUSY_SECONDS)
    else:
        db = sqlite3.connect(f"{path.as_uri()}?mode=rw", uri=True, timeout=_BUSY_SECONDS)
    try:
        db.row_factory = sqlite3.Row
        # Before WAL, so a refused store keeps its journal mode.
        _retry_locked(lambda: _check_made_here(db, path))
        _enable_wal(db)
        db.execute("PRAGMA foreign_keys=ON")
        _migrate_reporting(db, path)
    except BaseException:
        db.close()
        raise
    return db


def utc_text(at: datetime) -> str:
    if at.tzinfo is None or at.utcoffset() is None:
        raise StoreError("time must be timezone-aware")
    return at.astimezone(UTC).isoformat()


def _clean(text: str) -> str:
    spaced = "".join(" " if ch in "\t\n\r" else ch for ch in text)
    kept = "".join(
        ch for ch in spaced if ch in _JOINERS or unicodedata.category(ch) not in _UNPRINTABLE
    )
    joined = " ".join(unicodedata.normalize("NFC", kept).split())
    return joined if any(ch not in f"{_JOINERS} " for ch in joined) else ""


def _account(row: sqlite3.Row) -> Account:
    return Account(
        id=int(row["id"]),
        identity_key=str(row["identity_key"]),
        display_name=str(row["display_name"]),
        email=str(row["email"]),
        given_name=row["given_name"],
        family_name=row["family_name"],
        profile_type=str(row["profile_type"]),
        created_at=datetime.fromisoformat(str(row["created_at"])),
        disabled=bool(row["disabled"]),
        analyst_name_override=row["analyst_name_override"],
        email_key=row["email_key"],
        passcode_set_at=(
            None
            if row["passcode_set_at"] is None
            else datetime.fromisoformat(row["passcode_set_at"])
        ),
    )


def effective_analyst_name(account: Account) -> str | None:
    """Use a valid explicit override, otherwise derive only from the registered name claims."""
    override = account.analyst_name_override
    if override is not None:
        if len(override) <= analyst_names.SUBMITTER_AT_MOST and analyst_names.is_analyst_name(
            override
        ):
            return override
        return None
    return analyst_names.derive_analyst_name(account.given_name, account.family_name)


def account_by_id(db: sqlite3.Connection, account_id: int) -> Account | None:
    row = db.execute("SELECT * FROM accounts WHERE id=?", (account_id,)).fetchone()
    return _account(row) if row else None


def list_accounts(db: sqlite3.Connection) -> list[Account]:
    return [_account(row) for row in db.execute("SELECT * FROM accounts ORDER BY id")]


_SUMMARY_SELECT = (
    "SELECT a.id, a.display_name, a.profile_type, a.disabled, a.email, a.passcode_set_at,"
    " i.expires_at AS invite_expires_at, MAX(s.created_at) AS signed_in_at"
    " FROM accounts AS a LEFT JOIN sessions AS s ON s.account_id=a.id"
    " LEFT JOIN invites AS i ON i.account_id=a.id"
)


def account_directory(
    db: sqlite3.Connection, *, states_at: datetime | None = None
) -> list[dict[str, object]]:
    """Return the browser-safe account projection and latest sign-in time without writes.

    Given `states_at`, each row also has the Admin fields `email`, `state` and `invite_expires_at`.
    """
    _need_zone(states_at)
    rows = db.execute(f"{_SUMMARY_SELECT} GROUP BY a.id ORDER BY a.id").fetchall()
    return [_account_summary(row, states_at) for row in rows]


def _need_zone(states_at: datetime | None) -> None:
    """Refuse a `states_at` without a time zone, before any query or transaction."""
    if states_at is not None:
        utc_text(states_at)


def _state(row: sqlite3.Row, at: datetime) -> str:
    """One account's state at `at`: an invite counts until, and not at, its expiry."""
    if bool(row["disabled"]):
        return "disabled"
    if row["passcode_set_at"] is not None:
        return "active"
    expires = row["invite_expires_at"]
    if expires is not None and at < datetime.fromisoformat(expires):
        return "invited"
    return "needs_invite"


def _account_summary(row: sqlite3.Row, states_at: datetime | None) -> dict[str, object]:
    summary: dict[str, object] = {
        "id": int(row["id"]),
        "display_name": str(row["display_name"]),
        "profile_type": str(row["profile_type"]),
        "disabled": bool(row["disabled"]),
        "signed_in_at": row["signed_in_at"],
    }
    if states_at is None:
        return summary
    state = _state(row, states_at)
    summary["email"] = str(row["email"])
    summary["state"] = state
    summary["invite_expires_at"] = row["invite_expires_at"] if state == "invited" else None
    return summary


def account_summary(
    db: sqlite3.Connection, account_id: int, *, states_at: datetime | None = None
) -> dict[str, object] | None:
    """Return one safe browser projection without changing session state."""
    _need_zone(states_at)
    row = db.execute(f"{_SUMMARY_SELECT} WHERE a.id=? GROUP BY a.id", (account_id,)).fetchone()
    return None if row is None else _account_summary(row, states_at)


def _name_taken(db: sqlite3.Connection, name: str) -> bool:
    return db.execute("SELECT 1 FROM accounts WHERE display_name=?", (name,)).fetchone() is not None


def _tag_for_name(tag: str, *, keep_end: bool) -> str:
    if len(tag) <= _MAX_TAG:
        return tag
    return "…" + tag[-(_MAX_TAG - 1) :] if keep_end else tag[: _MAX_TAG - 1] + "…"


def _fitted(cleaned: str, tag: str | None) -> str:
    if tag is None:
        return cleaned[:MAX_DISPLAY_NAME].rstrip()
    suffix = f" ({tag})"
    return cleaned[: MAX_DISPLAY_NAME - len(suffix)].rstrip() + suffix


def _display_name(db: sqlite3.Connection, cleaned: str, email: str) -> str:
    """The first free of: the name; `name (local)`; `name (whole email)`, each fitted to 60."""
    stripped = _clean(email.strip())
    local = email.strip().rpartition("@")[0] if "@" in email.strip() else email.strip()
    tags = (
        None,
        _tag_for_name(_clean(local) or stripped, keep_end=False),
        _tag_for_name(stripped, keep_end=True),
    )
    for tag in tags:
        candidate = _fitted(cleaned, tag)
        reads_as = "".join(ch for ch in candidate if ch not in _JOINERS).casefold()
        if reads_as not in RESERVED_DISPLAY_NAMES and not _name_taken(db, candidate):
            return candidate
    raise Conflict(f"the display name {cleaned!r} and its two bracketed forms are taken")


def _revoke_sessions(db: sqlite3.Connection, account_id: int) -> None:
    # An empty lifetime revokes the token while retaining the sign-in timestamp.
    db.execute("UPDATE sessions SET expires_at=created_at WHERE account_id=?", (account_id,))


def _disable_account_locked(db: sqlite3.Connection, account_id: int) -> None:
    cursor = db.execute("UPDATE accounts SET disabled=1 WHERE id=?", (account_id,))
    if cursor.rowcount == 0:
        raise Missing(f"no account {account_id}")
    _revoke_sessions(db, account_id)
    # Imported here because `attempts` imports this module.
    from deploy_workflow.accounts import attempts

    db.execute("DELETE FROM invites WHERE account_id=?", (account_id,))
    attempts.forget_in(db, account_id)


def disable_account(db: sqlite3.Connection, account_id: int) -> None:
    with write_transaction(db):
        _disable_account_locked(db, account_id)


def _enable_account_locked(db: sqlite3.Connection, account_id: int) -> None:
    was_disabled = db.execute(
        "SELECT 1 FROM accounts WHERE id=? AND disabled=1", (account_id,)
    ).fetchone()
    if was_disabled is not None:
        # Older builds left sessions intact on disabled accounts.
        _revoke_sessions(db, account_id)
    cursor = db.execute("UPDATE accounts SET disabled=0 WHERE id=?", (account_id,))
    if cursor.rowcount == 0:
        raise Missing(f"no account {account_id}")


def enable_account(db: sqlite3.Connection, account_id: int) -> None:
    with write_transaction(db):
        _enable_account_locked(db, account_id)


def enable_account_as_admin(
    db: sqlite3.Connection, actor_id: int, account_id: int, *, states_at: datetime | None = None
) -> dict[str, object]:
    """Restore access while keeping the existing profile and requiring a fresh sign-in."""
    _need_zone(states_at)
    with write_transaction(db):
        _require_enabled_admin(db, actor_id)
        _enable_account_locked(db, account_id)
        summary = account_summary(db, account_id, states_at=states_at)
        if summary is None:
            raise Missing(f"no account {account_id}")
        return summary


def _require_enabled_admin(db: sqlite3.Connection, actor_id: int) -> None:
    actor = db.execute(
        "SELECT profile_type, disabled, identity_key, passcode_set_at FROM accounts WHERE id=?",
        (actor_id,),
    ).fetchone()
    if actor is None or bool(actor["disabled"]):
        raise ActorDisabled("the acting account is not enabled")
    if actor["profile_type"] != "admin":
        raise NotAdmin("the acting account is not an Admin")
    if actor["passcode_set_at"] is None and actor["identity_key"] != LOCAL_IDENTITY_KEY:
        raise NotAdmin("the acting Admin has no passcode")


def _require_admin_remains(
    db: sqlite3.Connection,
    account_id: int,
    *,
    removes_admin: bool,
    require_sign_in_admin: bool = False,
) -> None:
    target = db.execute(
        "SELECT profile_type, disabled, identity_key, passcode_set_at FROM accounts WHERE id=?",
        (account_id,),
    ).fetchone()
    if target is None:
        raise Missing(f"no account {account_id}")
    loses_enabled_admin = (
        removes_admin
        and target["profile_type"] == "admin"
        and not bool(target["disabled"])
        and (
            target["passcode_set_at"] is not None
            or (not require_sign_in_admin and target["identity_key"] == LOCAL_IDENTITY_KEY)
        )
    )
    if not loses_enabled_admin:
        return
    if require_sign_in_admin:
        enabled_admins = db.execute(
            "SELECT COUNT(*) FROM accounts"
            " WHERE profile_type='admin' AND disabled=0 AND passcode_set_at IS NOT NULL"
        ).fetchone()[0]
    else:
        enabled_admins = db.execute(
            "SELECT COUNT(*) FROM accounts"
            " WHERE profile_type='admin' AND disabled=0"
            " AND (passcode_set_at IS NOT NULL OR identity_key=?)",
            (LOCAL_IDENTITY_KEY,),
        ).fetchone()[0]
    if enabled_admins == 1:
        raise LastAdmin("keep at least one enabled Admin")


def disable_account_as_admin(
    db: sqlite3.Connection,
    actor_id: int,
    account_id: int,
    *,
    states_at: datetime | None = None,
    require_sign_in_admin: bool = False,
) -> dict[str, object]:
    """Disable an account after rechecking actor authority under the same write lock."""
    _need_zone(states_at)
    with write_transaction(db):
        _require_enabled_admin(db, actor_id)
        _require_admin_remains(
            db, account_id, removes_admin=True, require_sign_in_admin=require_sign_in_admin
        )
        _disable_account_locked(db, account_id)
        summary = account_summary(db, account_id, states_at=states_at)
        if summary is None:
            raise Missing(f"no account {account_id}")
        return summary


def set_profile_type(db: sqlite3.Connection, account_id: int, profile_type: str) -> None:
    if profile_type not in PROFILE_TYPES:
        raise StoreError(
            f"invalid profile type {profile_type!r}; expected one of {', '.join(PROFILE_TYPES)}"
        )
    with write_transaction(db):
        cursor = db.execute(
            "UPDATE accounts SET profile_type=? WHERE id=?", (profile_type, account_id)
        )
        if cursor.rowcount == 0:
            raise Missing(f"no account {account_id}")


@dataclass(frozen=True)
class _ProfileChange:
    account_id: int
    profile_type: str


def set_profile_type_as_admin(
    db: sqlite3.Connection,
    actor_id: int,
    account_id: int,
    profile_type: str,
    *,
    states_at: datetime | None = None,
) -> dict[str, object]:
    """Change a profile after rechecking actor authority under the same write lock."""
    return _set_profile_type_as_admin(
        db,
        actor_id,
        _ProfileChange(account_id, profile_type),
        states_at=states_at,
        require_sign_in_admin=False,
    )


def set_profile_type_as_sign_in_admin(
    db: sqlite3.Connection,
    actor_id: int,
    account_id: int,
    profile_type: str,
    *,
    states_at: datetime | None = None,
) -> dict[str, object]:
    """Change a profile using the sign-in Admin guard."""
    return _set_profile_type_as_admin(
        db,
        actor_id,
        _ProfileChange(account_id, profile_type),
        states_at=states_at,
        require_sign_in_admin=True,
    )


def _set_profile_type_as_admin(
    db: sqlite3.Connection,
    actor_id: int,
    change: _ProfileChange,
    *,
    states_at: datetime | None,
    require_sign_in_admin: bool,
) -> dict[str, object]:
    account_id, profile_type = change.account_id, change.profile_type
    _need_zone(states_at)
    if profile_type not in PROFILE_TYPES:
        raise StoreError(
            f"invalid profile type {profile_type!r}; expected one of {', '.join(PROFILE_TYPES)}"
        )
    with write_transaction(db):
        _require_enabled_admin(db, actor_id)
        _require_admin_remains(
            db,
            account_id,
            removes_admin=profile_type != "admin",
            require_sign_in_admin=require_sign_in_admin,
        )
        db.execute("UPDATE accounts SET profile_type=? WHERE id=?", (profile_type, account_id))
        summary = account_summary(db, account_id, states_at=states_at)
        if summary is None:
            raise Missing(f"no account {account_id}")
        return summary


def _validate_analyst_name(value: object) -> str:
    if (
        not isinstance(value, str)
        or len(value) > analyst_names.SUBMITTER_AT_MOST
        or not analyst_names.is_analyst_name(value)
    ):
        raise InvalidAnalystName(analyst_names.ANALYST_NAME_RULE)
    return value


def _set_analyst_name_locked(db: sqlite3.Connection, account_id: int, analyst_name: str) -> None:
    cursor = db.execute(
        "UPDATE accounts SET analyst_name_override=? WHERE id=?", (analyst_name, account_id)
    )
    if cursor.rowcount == 0:
        raise Missing(f"no account {account_id}")


def set_analyst_name_override(db: sqlite3.Connection, account_id: int, analyst_name: str) -> None:
    """Set an operator-approved override using the shared manual-name rule."""
    value = _validate_analyst_name(analyst_name)
    with write_transaction(db):
        _set_analyst_name_locked(db, account_id, value)


def set_analyst_name_override_as_admin(
    db: sqlite3.Connection,
    actor_id: int,
    account_id: int,
    analyst_name: str,
    *,
    states_at: datetime | None = None,
) -> dict[str, object] | None:
    """Set an override as an Admin, returning the Admin summary when given a time."""
    _need_zone(states_at)
    with write_transaction(db):
        _require_enabled_admin(db, actor_id)
        value = _validate_analyst_name(analyst_name)
        _set_analyst_name_locked(db, account_id, value)
        if states_at is None:
            return None
        return account_summary(db, account_id, states_at=states_at)


def validate_local_name(display_name: str) -> str:
    """Clean and validate the local Admin display name; StoreError if empty, long or reserved."""
    cleaned = _clean(display_name)
    if not cleaned:
        raise StoreError("the account has no name")
    if len(cleaned) > MAX_DISPLAY_NAME:
        raise StoreError(f"display name must be at most {MAX_DISPLAY_NAME} characters")
    reads_as = "".join(ch for ch in cleaned if ch not in _JOINERS).casefold()
    if reads_as in RESERVED_DISPLAY_NAMES:
        raise StoreError(f"display name {cleaned!r} is reserved")
    return cleaned


def ensure_local_admin(db: sqlite3.Connection, display_name: str, *, now: datetime) -> Account:
    """Get or create the loopback-only local Admin account under a write lock."""
    created = utc_text(now)
    cleaned = validate_local_name(display_name)
    parts = cleaned.split()
    given_name = parts[0] if len(parts) >= 2 else None
    family_name = parts[-1] if len(parts) >= 2 else None
    with write_transaction(db):
        row = db.execute(
            "SELECT * FROM accounts WHERE identity_key=?", (LOCAL_IDENTITY_KEY,)
        ).fetchone()
        existing = _account(row) if row else None
        if existing is not None:
            if existing.disabled:
                raise StoreError("the local account is disabled")
            if existing.display_name != cleaned and _name_taken(db, cleaned):
                raise Conflict(f"the display name {cleaned!r} is already taken")
            db.execute(
                "UPDATE accounts SET display_name=?, given_name=?, family_name=?,"
                " profile_type='admin' WHERE id=?",
                (cleaned, given_name, family_name, existing.id),
            )
            account = account_by_id(db, existing.id)
        else:
            if _name_taken(db, cleaned):
                raise Conflict(f"the display name {cleaned!r} is already taken")
            cursor = db.execute(
                "INSERT INTO accounts(identity_key, display_name, email, given_name,"
                " family_name, profile_type, created_at, disabled)"
                " VALUES (?, ?, 'local@localhost', ?, ?, 'admin', ?, 0)",
                (LOCAL_IDENTITY_KEY, cleaned, given_name, family_name, created),
            )
            if cursor.lastrowid is None:
                raise StoreError("the new account has no row id")
            account = account_by_id(db, cursor.lastrowid)
        if account is None:
            raise StoreError("the local account could not be read back")
    return account
