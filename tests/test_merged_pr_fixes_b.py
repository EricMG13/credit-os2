"""Regression tests for merged-PR review findings #3 (#945), #4 (D1561), and #5 (#792)."""

from __future__ import annotations

import errno
import os
import shutil
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from test_passcode_cutover import write_front

import react_frontend
from deploy_workflow.accounts import store
from deploy_workflow.run_start import service

_ZONE_NOW = datetime(2026, 12, 18, tzinfo=UTC)


def test_env_var_sign_in_is_announced_at_startup(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text(
        '<html><head><meta http-equiv="Content-Security-Policy" content="connect-src \'none\'">'
        "</head><body>Workspace</body></html>",
        encoding="utf-8",
    )
    write_front(web)
    root = tmp_path / "shared"
    root.mkdir()

    def stop(_scheduler: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(service, "_loop", stop)
    folder = tmp_path / "private-store"
    with pytest.raises(KeyboardInterrupt):
        react_frontend.serve(root, web=web, environ={"CREDIT_OS_ACCOUNTS_DIR": str(folder)})
    assert "sign-in is on because CREDIT_OS_ACCOUNTS_DIR is set" in capsys.readouterr().err


def _make_v3_store(folder: Path) -> Path:
    folder.mkdir(mode=0o700)
    path = folder / "accounts.db"
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.autocommit = True
    for version in range(1, 4):
        db.executescript(store.MIGRATIONS[version - 1])
        db.execute("CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        db.execute("INSERT OR REPLACE INTO meta VALUES ('schema_version', ?)", (str(version),))
        db.execute(
            "INSERT OR REPLACE INTO meta VALUES ('schema_hash', ?)", (store.scripts_hash(version),)
        )
    db.close()
    path.chmod(0o600)
    return path


def _add_passcode(path: Path, profile: str = "admin") -> None:
    db = sqlite3.connect(path)
    db.execute("INSERT INTO passcodes VALUES (?, x'01', x'02', '2026-12-18T00:00:00Z')", (profile,))
    db.commit()
    db.close()


def _v3_with_passcode(tmp_path: Path, profile: str = "admin") -> tuple[Path, Path]:
    folder = tmp_path / "accounts"
    path = _make_v3_store(folder)
    _add_passcode(path, profile)
    return folder, path


def _passcode_rows(path: Path) -> list[tuple[str]]:
    with closing(sqlite3.connect(path)) as db:
        return db.execute("SELECT profile_type FROM passcodes").fetchall()


def _version(path: Path) -> str:
    with closing(sqlite3.connect(path)) as db:
        return str(db.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0])


@pytest.mark.skipif(os.name == "nt", reason="POSIX modes")
def test_migration_4_keeps_a_private_copy_of_the_v3_store(tmp_path: Path) -> None:
    folder, _path = _v3_with_passcode(tmp_path)
    # A subprocess with a timeout: a copy taken from the migrating connection never finishes.
    done = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import sys; from pathlib import Path; from deploy_workflow.accounts import store;"
                " store.open_db(Path(sys.argv[1])).close()"
            ),
            str(folder),
        ],
        timeout=60,
        check=False,
    )
    assert done.returncode == 0
    backup = folder / "accounts.db.before-v4"
    assert backup.stat().st_mode & 0o777 == 0o600
    assert _version(backup) == "3"
    assert _passcode_rows(backup) == [("admin",)]


@pytest.mark.skipif(os.name == "nt", reason="POSIX modes")
def test_migration_4_is_refused_when_the_copy_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder, path = _v3_with_passcode(tmp_path)

    def fail(*_args: object, **_kwargs: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(store.os, "link", fail)
    with pytest.raises(store.StoreError, match="could not be copied"):
        store.open_db(folder)
    assert _version(path) == "3"
    assert list(folder.glob(".accounts.db.before-v4-*")) == []


@pytest.mark.skipif(os.name == "nt", reason="POSIX modes")
def test_the_copy_includes_passcodes_still_in_the_wal(tmp_path: Path) -> None:
    folder = tmp_path / "accounts"
    path = _make_v3_store(folder)
    with closing(sqlite3.connect(path)) as writer:
        writer.execute("PRAGMA journal_mode=WAL")
        writer.execute("PRAGMA wal_autocheckpoint=0")
        writer.execute(
            "INSERT INTO passcodes VALUES ('admin', x'01', x'02', '2026-12-18T00:00:00Z')"
        )
        writer.commit()  # the row lives in the -wal file; this connection stays open
        store.open_db(folder).close()
    assert _passcode_rows(folder / "accounts.db.before-v4") == [("admin",)]


def test_the_windows_flush_opens_the_copy_for_writing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder, path = _v3_with_passcode(tmp_path)
    flags_by_fd: dict[int, int] = {}
    real_open, real_fsync = os.open, os.fsync

    def recording_open(
        target: str | os.PathLike[str], flags: int, mode: int = 0o777, dir_fd: int | None = None
    ) -> int:
        if dir_fd is None:
            fd = real_open(target, flags, mode)
        else:
            fd = real_open(target, flags, mode, dir_fd=dir_fd)
        flags_by_fd[fd] = flags
        return fd

    def windows_fsync(fd: int) -> None:
        if fd in flags_by_fd and not flags_by_fd[fd] & os.O_RDWR:
            raise OSError(errno.EBADF, "Bad file descriptor")
        real_fsync(fd)

    monkeypatch.setattr(store, "_IS_WINDOWS", True)
    monkeypatch.setattr(store, "_inside_local_appdata", lambda _where, _base: True)
    monkeypatch.setattr(store.platform_io, "fsync_directory", lambda _folder: None)
    monkeypatch.setattr(store.os, "open", recording_open)
    monkeypatch.setattr(store.os, "fsync", windows_fsync)
    store.open_db(folder).close()
    assert _version(path) == "4"


@pytest.mark.skipif(os.name == "nt", reason="POSIX modes")
def test_a_flush_error_on_a_leftover_copy_is_a_store_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder, path, _backup = _v3_with_backup(tmp_path)

    def fail(_fd: int) -> None:
        raise OSError(errno.EIO, "I/O error")

    monkeypatch.setattr(store.os, "fsync", fail)
    with pytest.raises(store.StoreError, match="could not be copied"):
        store.open_db(folder)
    assert _version(path) == "3"


@pytest.mark.skipif(os.name == "nt", reason="POSIX modes")
def test_a_stale_copy_is_refused_not_kept(tmp_path: Path) -> None:
    folder, path = _v3_with_passcode(tmp_path, "admin")
    store.open_db(folder).close()
    backup = folder / "accounts.db.before-v4"
    for suffix in ("-wal", "-shm"):
        Path(str(path) + suffix).unlink(missing_ok=True)
    shutil.copy2(backup, path)  # README rollback by copying; the copy stays
    _add_passcode(path, "analyst")  # set after the rollback
    with pytest.raises(store.StoreError, match="move that old copy aside"):
        store.open_db(folder)
    assert _version(path) == "3"
    assert _passcode_rows(path) == [("admin",), ("analyst",)]


@pytest.mark.parametrize("kind", ["directory", "empty"])
def test_a_directory_or_empty_file_at_the_copy_path_is_refused(tmp_path: Path, kind: str) -> None:
    folder, path = _v3_with_passcode(tmp_path)
    target = folder / "accounts.db.before-v4"
    if kind == "directory":
        target.mkdir()
    else:
        target.write_bytes(b"")
    with pytest.raises(store.StoreError, match="move that old copy aside"):
        store.open_db(folder)
    assert _version(path) == "3"


@pytest.mark.skipif(os.name == "nt", reason="POSIX modes")
def test_a_later_opener_never_overwrites_the_v3_copy(tmp_path: Path) -> None:
    folder, _path = _v3_with_passcode(tmp_path)
    store.open_db(folder).close()
    store.open_db(folder).close()  # a second opener sees version 4: no new copy is taken
    assert _version(folder / "accounts.db.before-v4") == "3"


def test_a_matching_leftover_copy_is_accepted(tmp_path: Path) -> None:
    """A crash after the copy but before the commit leaves a copy equal to the store."""
    folder, path, _backup = _v3_with_backup(tmp_path)
    store.open_db(folder).close()
    assert _version(path) == "4"


def _v3_with_backup(tmp_path: Path) -> tuple[Path, Path, Path]:
    folder, path = _v3_with_passcode(tmp_path)
    backup = folder / "accounts.db.before-v4"
    with closing(sqlite3.connect(path)) as live, closing(sqlite3.connect(backup)) as dest:
        live.backup(dest)
    backup.chmod(0o600)
    return folder, path, backup


@pytest.mark.skipif(os.name == "nt", reason="POSIX links and modes")
def test_a_hard_link_to_the_live_store_at_the_backup_path_is_refused(tmp_path: Path) -> None:
    folder, path = _v3_with_passcode(tmp_path)
    os.link(path, folder / "accounts.db.before-v4")
    with pytest.raises(store.StoreError, match="move that old copy aside"):
        store.open_db(folder)
    assert _version(path) == "3"


@pytest.mark.skipif(os.name == "nt", reason="POSIX modes")
def test_linux_acl_on_an_existing_backup_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder, path, backup = _v3_with_backup(tmp_path)
    calls: list[tuple[str, bool]] = []
    flagged = backup

    def fake_listxattr(target: Path, *, follow_symlinks: bool = True) -> list[str]:
        calls.append((target.name, follow_symlinks))
        hit = target == flagged or (flagged == backup and target.name == backup.name)
        return ["system.posix_acl_access"] if hit and follow_symlinks == (flagged != backup) else []

    monkeypatch.setattr(store.sys, "platform", "linux")
    monkeypatch.setattr(store.os, "listxattr", fake_listxattr, raising=False)
    with pytest.raises(store.StoreError, match="access-control list"):
        store.open_db(folder)
    assert calls == [(folder.name, True), ("accounts.db", True), ("accounts.db.before-v4", False)]
    sym_folder, real_db = tmp_path / "sym-accounts", tmp_path / "real.db"
    sym_folder.symlink_to(folder)
    path.rename(real_db)
    path.symlink_to(real_db)
    for flagged in (sym_folder, path):
        with pytest.raises(store.StoreError, match="access-control list"):
            store.open_db(sym_folder if flagged == sym_folder else folder)
    assert calls[-3:] == [(sym_folder.name, True), (folder.name, True), ("accounts.db", True)]
    assert all(type(flag) is bool for _, flag in calls) and _version(real_db) == "3"


@pytest.mark.skipif(os.name == "nt", reason="POSIX modes")
@pytest.mark.parametrize("suffix", ["-wal", "-shm", "-journal"])
def test_an_existing_backup_with_sidecar_file_is_refused(tmp_path: Path, suffix: str) -> None:
    folder, path, backup = _v3_with_backup(tmp_path)
    backup.with_name(backup.name + suffix).write_bytes(b"")
    with pytest.raises(
        store.StoreError, match="WAL or a journal sidecar.*move that old copy aside"
    ):
        store.open_db(folder)
    assert _version(path) == "3"


@pytest.mark.skipif(os.name == "nt", reason="POSIX modes")
def test_a_wal_mode_existing_backup_is_refused(tmp_path: Path) -> None:
    folder, path, backup = _v3_with_backup(tmp_path)
    wal_backup = sqlite3.connect(backup)
    wal_backup.execute("PRAGMA journal_mode=WAL")
    wal_backup.close()
    backup.chmod(0o600)
    sidecars = ("-wal", "-shm", "-journal")
    assert not any(backup.with_name(backup.name + s).exists() for s in sidecars)
    with pytest.raises(
        store.StoreError, match="WAL or a journal sidecar.*move that old copy aside"
    ):
        store.open_db(folder)
    assert not any(backup.with_name(backup.name + s).exists() for s in sidecars)
    assert _version(path) == "3"


@pytest.mark.skipif(not hasattr(os, "O_NOFOLLOW"), reason="requires O_NOFOLLOW")
def test_fsync_and_backup_copy_use_o_nofollow_and_private_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder, path, backup = _v3_with_backup(tmp_path)
    opened: list[int] = []
    seen_uris: list[object] = []
    real_open, real_connect = os.open, sqlite3.connect

    def recording_open(
        file: str | os.PathLike[str], flags: int, mode: int = 0o777, dir_fd: int | None = None
    ) -> int:
        if file == backup and dir_fd is None:
            opened.append(flags)
        if dir_fd is None:
            return real_open(file, flags, mode)
        return real_open(file, flags, mode, dir_fd=dir_fd)

    def recording_connect(
        dst: str | os.PathLike[str], *args: Any, **kwargs: Any
    ) -> sqlite3.Connection:
        seen_uris.append(dst)
        return real_connect(dst, *args, **kwargs)

    monkeypatch.setattr(store, "_IS_WINDOWS", False)
    monkeypatch.setattr(store.os, "open", recording_open)
    monkeypatch.setattr(store.sqlite3, "connect", recording_connect)
    store._fsync_path(backup)
    store.open_db(folder).close()
    assert _version(path) == "4"
    req = os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_CLOEXEC", 0)
    assert len(opened) == 3 and all(flags & req == req for flags in opened)
    prefix = backup.parent.as_uri()
    assert any(
        isinstance(u, str) and u.startswith(prefix) and u.endswith("/backup.db?mode=ro")
        for u in seen_uris
    )
    assert not any(backup.as_uri() in str(u) for u in seen_uris)


def _record_fsync(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    flushed: list[Path] = []
    real_fsync_path = store._fsync_path

    def recording_fsync_path(target: Path, **kwargs: Any) -> None:
        flushed.append(target)
        real_fsync_path(target, **kwargs)

    monkeypatch.setattr(store, "_fsync_path", recording_fsync_path)
    return flushed


@pytest.mark.skipif(os.name == "nt", reason="POSIX modes")
def test_race_on_link_accepts_matching_backup_and_fsyncs_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder, path = _v3_with_passcode(tmp_path)
    flushed = _record_fsync(monkeypatch)

    def racing_link(src: str | os.PathLike[str], dst: str | os.PathLike[str]) -> None:
        shutil.copyfile(src, dst)
        Path(dst).chmod(0o600)
        raise FileExistsError(errno.EEXIST, "File exists", str(dst))

    monkeypatch.setattr(store.os, "link", racing_link)
    store.open_db(folder).close()
    assert _version(path) == "4"
    assert folder / "accounts.db.before-v4" in flushed


@pytest.mark.skipif(os.name == "nt", reason="POSIX modes")
def test_race_on_link_refuses_mismatched_backup_without_fsyncing_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder, path = _v3_with_passcode(tmp_path)
    flushed = _record_fsync(monkeypatch)

    def racing_link(_src: str | os.PathLike[str], dst: str | os.PathLike[str]) -> None:
        Path(dst).write_bytes(b"stale")
        Path(dst).chmod(0o600)
        raise FileExistsError(errno.EEXIST, "File exists", str(dst))

    monkeypatch.setattr(store.os, "link", racing_link)
    with pytest.raises(store.StoreError, match="move that old copy aside"):
        store.open_db(folder)
    assert _version(path) == "3"
    assert folder / "accounts.db.before-v4" not in flushed


@pytest.mark.skipif(os.name == "nt", reason="POSIX FIFO and modes")
def test_fsync_and_live_mode_reject_fifo_swapped_id_and_widen(tmp_path: Path) -> None:
    fifo = tmp_path / "pipe"
    os.mkfifo(fifo, 0o600)
    with pytest.raises(store.StoreError):
        store._fsync_path(fifo)
    folder, path = _v3_with_passcode(tmp_path)
    path.chmod(0o700)
    store.open_db(folder).close()
    backup = folder / "accounts.db.before-v4"
    assert (backup.stat().st_mode & 0o777) == 0o600
    with pytest.raises(store.StoreError):
        store._fsync_path(backup, expected_id=(-1, -1))
    wide = tmp_path / "wide.db"
    wide.write_bytes(b"x")
    wide.chmod(0o644)
    with pytest.raises(store.StoreError, match="could not be copied"):
        store._checked_live_mode(wide)


def test_main_db_file_selects_main_entry_and_skips_in_memory(tmp_path: Path) -> None:
    with closing(sqlite3.connect(":memory:")) as mem:
        assert store._main_db_file(mem) is None
    main_path = tmp_path / "main.db"
    other_path = tmp_path / "other.db"
    with closing(sqlite3.connect(main_path)) as conn:
        conn.execute("ATTACH DATABASE ? AS other", (str(other_path),))
        assert store._main_db_file(conn) == main_path


def test_unbuilt_front_page_error_names_the_env_var(tmp_path: Path) -> None:
    root = tmp_path / "shared"
    root.mkdir()
    web = tmp_path / "web"
    web.mkdir()
    with pytest.raises(ValueError, match="sign-in is on because CREDIT_OS_ACCOUNTS_DIR is set"):
        react_frontend.serve(
            root, web=web, environ={"CREDIT_OS_ACCOUNTS_DIR": str(tmp_path / "private-store")}
        )


def _local_admin_store(tmp_path: Path) -> tuple[sqlite3.Connection, store.Account]:
    db = store.open_db(tmp_path / "accounts")
    local = store.ensure_local_admin(db, "Local Admin", now=datetime(2026, 12, 18, tzinfo=UTC))
    return db, local


def _row(db: sqlite3.Connection, account_id: int) -> tuple[str, int]:
    row = db.execute(
        "SELECT profile_type, disabled FROM accounts WHERE id=?", (account_id,)
    ).fetchone()
    return (row["profile_type"], row["disabled"])


def _add_passcode_admin(db: sqlite3.Connection) -> int:
    with store.write_transaction(db):
        cur = db.execute(
            "INSERT INTO accounts(identity_key, display_name, email, email_key, profile_type,"
            " created_at, passcode_hash, passcode_salt, passcode_set_at)"
            " VALUES ('test:second', 'Second Admin', 'second@example.org',"
            " 'second@example.org', 'admin', '2026-12-18T00:00:00Z', x'01', x'02',"
            " '2026-12-18T00:00:00Z')"
        )
        assert cur.lastrowid is not None
        return int(cur.lastrowid)


def test_the_local_admin_cannot_disable_or_demote_itself_as_the_last_admin(
    tmp_path: Path,
) -> None:
    db, local = _local_admin_store(tmp_path)
    with closing(db):
        with pytest.raises(store.LastAdmin):
            store.disable_account_as_admin(db, local.id, local.id, states_at=_ZONE_NOW)
        with pytest.raises(store.LastAdmin):
            store.set_profile_type_as_admin(db, local.id, local.id, "reader", states_at=_ZONE_NOW)
        assert _row(db, local.id) == ("admin", 0)


def test_the_local_admin_may_be_disabled_when_a_passcode_admin_remains(tmp_path: Path) -> None:
    db, local = _local_admin_store(tmp_path)
    with closing(db):
        _add_passcode_admin(db)
        store.disable_account_as_admin(db, local.id, local.id, states_at=_ZONE_NOW)
        assert _row(db, local.id) == ("admin", 1)


def test_last_passcode_admin_may_be_disabled_or_demoted_when_local_admin_remains(
    tmp_path: Path,
) -> None:
    db, local = _local_admin_store(tmp_path)
    with closing(db):
        second_id = _add_passcode_admin(db)
        store.disable_account_as_admin(db, local.id, second_id, states_at=_ZONE_NOW)
        assert _row(db, second_id) == ("admin", 1)
        store.enable_account_as_admin(db, local.id, second_id, states_at=_ZONE_NOW)
        store.set_profile_type_as_admin(db, local.id, second_id, "reader", states_at=_ZONE_NOW)
        assert _row(db, second_id) == ("reader", 0)
        with pytest.raises(store.LastAdmin):
            store.disable_account_as_admin(db, local.id, local.id, states_at=_ZONE_NOW)
