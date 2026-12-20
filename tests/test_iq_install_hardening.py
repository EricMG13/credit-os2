"""Hardening regression tests for iq/install.py and iq/alerts_schema.py."""

from __future__ import annotations

import errno
import os
import sqlite3
import stat
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest
from iq_install_fixtures import (
    PROBE_BACKUP,
    PROBE_DDL,
    hand_install_probe,
    make_slice_0,
    probe,
    sql,
)

from deploy_workflow.iq import alerts_schema, chat_backup, install
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.store import FILE, StoreRefused


@pytest.fixture
def live(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    return make_slice_0(tmp_path)


def _make_stale_backup(live: Path, name: str = PROBE_BACKUP) -> Path:
    backup = install.verified_copy(live, name)
    sql(live, "INSERT INTO meta VALUES ('stale_note', 'updated')")
    return backup


def _live_digests(live: Path) -> dict[str, str]:
    with closing(sqlite3.connect(f"{live.as_uri()}?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        return install.table_digests(db)


def _spy_digests(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    calls = [0]
    real_digests = install.table_digests

    def count(db: sqlite3.Connection) -> dict[str, str]:
        calls[0] += 1
        return real_digests(db)

    monkeypatch.setattr(install, "table_digests", count)
    return calls


def test_stale_backup_stays_intact_if_staging_replacement_fails(
    live: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    backup = _make_stale_backup(live)
    prior = backup.read_bytes()
    real_verify = install._verify

    def fail_staged(path: Path, live_path: Path, expected: dict[str, str]) -> None:
        if path != backup:
            raise sqlite3.OperationalError("staging verification failed")
        real_verify(path, live_path, expected)

    monkeypatch.setattr(install, "_verify", fail_staged)
    with pytest.raises(install.CopyFailed):
        install.ensure(live.parent, probe())
    assert backup.read_bytes() == prior


@pytest.mark.parametrize("use_chat_store", [False, True])
def test_stale_backup_replacement_computes_digests_three_times_and_swaps_atomically(
    live: Path, monkeypatch: pytest.MonkeyPatch, use_chat_store: bool
) -> None:
    name = chat_backup.BACKUP if use_chat_store else PROBE_BACKUP
    backup = _make_stale_backup(live, name)
    prior = backup.read_bytes()
    calls = _spy_digests(monkeypatch)
    real_replace = os.replace
    saw_replace: list[bool] = []

    def spy_replace(src: str | os.PathLike[str], dst: str | os.PathLike[str]) -> None:
        if Path(dst) == backup:
            intact = backup.exists(follow_symlinks=False) and backup.read_bytes() == prior
            saw_replace.append(intact)
        real_replace(src, dst)

    monkeypatch.setattr(os, "replace", spy_replace)
    ChatStore(live.parent) if use_chat_store else install.ensure(live.parent, probe())
    assert calls == [3]
    assert saw_replace == [True]
    assert backup.read_bytes() != prior
    assert not list(live.parent.glob(f".{name}.stale-*"))


def test_chat_store_matching_backup_computes_digests_twice(
    live: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    chat_backup.verified_copy(live)
    calls = _spy_digests(monkeypatch)
    ChatStore(live.parent)
    assert calls == [2]


def test_stale_backup_custom_copy_restores_on_failure_and_replaces_on_success(live: Path) -> None:
    backup = _make_stale_backup(live)
    prior = backup.read_bytes()

    def failing_copy(_live: Path) -> Path:
        raise install.CopyFailed("synthetic copy failure")

    with pytest.raises(install.CopyFailed, match="synthetic copy failure"):
        install.ensure(live.parent, probe(), copy=failing_copy)
    assert backup.read_bytes() == prior
    assert not list(live.parent.glob(f".{PROBE_BACKUP}.stale-*"))

    install.ensure(live.parent, probe(), copy=lambda p: install.verified_copy(p, PROBE_BACKUP))
    assert backup.read_bytes() != prior
    assert not list(live.parent.glob(f".{PROBE_BACKUP}.stale-*"))


def test_stale_backup_uses_monkeypatched_verified_copy_without_copy_arg(
    live: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    backup = _make_stale_backup(live)
    prior = backup.read_bytes()
    real_verified_copy = install.verified_copy
    calls: list[tuple[Path, str]] = []

    def spy_verified_copy(path: Path, backup_name: str) -> Path:
        calls.append((path, backup_name))
        return real_verified_copy(path, backup_name)

    monkeypatch.setattr(install, "verified_copy", spy_verified_copy)
    install.ensure(live.parent, probe())
    assert calls == [(live, PROBE_BACKUP)]
    assert backup.read_bytes() != prior
    assert not list(live.parent.glob(f".{PROBE_BACKUP}.stale-*"))


def test_custom_copy_move_aside_and_restore_fsync_and_errors(
    live: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    backup = _make_stale_backup(live)
    prior = backup.read_bytes()
    syncs: list[Path] = []
    real_sync = install.platform_io.fsync_directory
    real_replace = os.replace

    def failing_copy(_live: Path) -> Path:
        raise install.CopyFailed("synthetic copy failure")

    with monkeypatch.context() as patch:
        patch.setattr(
            install.platform_io, "fsync_directory", lambda p: syncs.append(p) or real_sync(p)
        )
        with pytest.raises(install.CopyFailed, match="synthetic copy failure"):
            install.ensure(live.parent, probe(), copy=failing_copy)
    assert syncs.count(live.parent) == 2

    def fail_sync(_path: Path) -> None:
        raise OSError(errno.EIO, "io error", str(live))

    with monkeypatch.context() as patch:
        patch.setattr(install.platform_io, "fsync_directory", fail_sync)
        with pytest.raises(install.CopyFailed, match="made or verified"):
            install.ensure(live.parent, probe(), copy=failing_copy)
    assert backup.read_bytes() == prior and not list(live.parent.glob(f".{PROBE_BACKUP}.stale-*"))

    def fail_restore(src: str | os.PathLike[str], dst: str | os.PathLike[str]) -> None:
        if Path(dst) == backup:
            raise PermissionError(13, "denied", str(backup))
        real_replace(src, dst)

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", fail_restore)
        with pytest.raises(install.CopyFailed, match="made or verified"):
            install.ensure(live.parent, probe(), copy=failing_copy)
    for leftover in live.parent.glob(f".{PROBE_BACKUP}.stale-*"):
        real_replace(leftover, backup)

    caplog.clear()
    wal = backup.with_name(PROBE_BACKUP + "-wal")
    with pytest.raises(install.CopyFailed, match="standalone"):
        install.ensure(
            live.parent,
            probe(),
            copy=lambda _p: wal.write_bytes(b"wal") and (_ for _ in ()).throw(RuntimeError()),
        )
    assert not backup.exists(follow_symlinks=False)
    (stranded,) = list(live.parent.glob(f".{PROBE_BACKUP}.stale-*.tmp"))
    assert stranded.read_bytes() == prior
    assert ".stale-*.tmp" in caplog.text
    assert str(live.parent) not in caplog.text and "iq.db" not in caplog.text
    wal.unlink(missing_ok=True)
    stranded.unlink(missing_ok=True)


def test_corrupt_or_unreadable_backup_raises_copy_failed_before_custom_copy(live: Path) -> None:
    backup = live.with_name(PROBE_BACKUP)
    backup.write_bytes(b"not a sqlite file")
    backup.chmod(0o600)
    calls: list[Path] = []
    with pytest.raises(install.CopyFailed):
        install.ensure(live.parent, probe(), copy=lambda p: calls.append(p) or backup)
    assert calls == [] and backup.read_bytes() == b"not a sqlite file"
    if os.name != "nt":
        backup.unlink()
        backup = _make_stale_backup(live)
        backup.chmod(0o000)
        try:
            with pytest.raises(install.CopyFailed):
                install.ensure(live.parent, probe(), copy=lambda p: calls.append(p) or backup)
            assert calls == []
        finally:
            backup.chmod(0o600)


def test_backup_check_oserror_does_not_leak_path(
    live: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    backup = live.with_name(PROBE_BACKUP)
    real_samefile = Path.samefile

    def fail_samefile(self: Path, other: Path) -> bool:
        if self == backup:
            raise PermissionError(13, "denied", str(live))
        return real_samefile(self, other)

    monkeypatch.setattr(Path, "samefile", fail_samefile)
    with pytest.raises(install.CopyFailed, match="not the family's backup") as caught:
        install.ensure(live.parent, probe(), copy=lambda p: install.verified_copy(p, PROBE_BACKUP))
    assert caught.value.__cause__ is None
    assert str(live.parent) not in str(caught.value) and str(live.parent) not in caplog.text


@pytest.mark.skipif(os.name == "nt", reason="POSIX O_NOFOLLOW")
def test_verify_and_sync_file_nofollow_symlink_and_eloop(
    live: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    backup = install.verified_copy(live, PROBE_BACKUP)
    expected = _live_digests(live)
    seen_flags: list[int] = []
    real_open = os.open

    def spy_open(path: str | os.PathLike[str], flags: int, mode: int = 0o777) -> int:
        if Path(path) == backup:
            seen_flags.append(flags)
        return real_open(path, flags, mode)

    with monkeypatch.context() as patch:
        patch.setattr(os, "open", spy_open)
        install._verify(backup, live, expected)
        install._sync_file(backup)
    assert len(seen_flags) == 2 and all(flags & os.O_NOFOLLOW for flags in seen_flags)

    link = live.with_name("link-backup.db")
    link.symlink_to(backup)
    with pytest.raises(install.CopyFailed):
        install._verify(link, live, expected)
    with pytest.raises(install.CopyFailed):
        install._sync_file(link)

    def raise_eloop(path: str | os.PathLike[str], flags: int, mode: int = 0o777) -> int:
        if Path(path) == backup:
            raise OSError(errno.ELOOP, "Too many levels of symbolic links")
        return real_open(path, flags, mode)

    monkeypatch.setattr(os, "open", raise_eloop)
    with pytest.raises(install.CopyFailed):
        install._verify(backup, live, expected)
    with pytest.raises(install.CopyFailed):
        install._sync_file(backup)


def test_verify_guards_identity_single_connection_and_reparse_point(
    live: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    backup = install.verified_copy(live, PROBE_BACKUP)
    expected = _live_digests(live)
    real_rw = install._read_write
    wal = backup.with_name(backup.name + "-wal")

    with monkeypatch.context() as patch:
        patch.setattr(install, "_readonly", lambda _p: (_ for _ in ()).throw(AssertionError("ro")))
        install._verify(backup, live, expected)

    with monkeypatch.context() as patch:
        patch.setattr(install, "_read_write", lambda p: wal.write_bytes(b"wal") and real_rw(p))
        with pytest.raises(install.CopyFailed, match="standalone"):
            install._verify(backup, live, expected)
    wal.unlink()

    if os.name != "nt":

        def swap_inode(path: Path) -> sqlite3.Connection:
            path.unlink()
            path.write_bytes(b"swapped")
            path.chmod(0o600)
            return real_rw(path)

        with monkeypatch.context() as patch:
            patch.setattr(install, "_read_write", swap_inode)
            with pytest.raises(install.CopyFailed, match="separate regular file"):
                install._verify(backup, live, expected)

    real_lstat = Path.lstat
    reparse = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)

    def fake_lstat(self: Path) -> object:
        if self == backup:
            return SimpleNamespace(st_mode=stat.S_IFREG | 0o600, st_file_attributes=reparse)
        return real_lstat(self)

    monkeypatch.setattr(os, "name", "nt")
    monkeypatch.setattr(Path, "lstat", fake_lstat)
    with pytest.raises(install.CopyFailed, match="separate regular file"):
        install._open_regular(backup, os.O_RDONLY)


@pytest.mark.skipif(os.name == "nt", reason="POSIX folder permissions")
def test_verified_copy_refuses_unprivate_parent_folder(live: Path) -> None:
    live.parent.chmod(0o755)
    try:
        with pytest.raises(StoreRefused) as caught:
            install.verified_copy(live, PROBE_BACKUP)
        assert caught.value.reason == "not_private"
    finally:
        live.parent.chmod(0o700)


@pytest.mark.skipif(os.name == "nt", reason="POSIX symlinks")
def test_accepted_journal_check_uses_follow_symlinks_false_and_scrubs_oserror(
    live: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    hand_install_probe(live)
    wal_link = Path(f"{live}-wal")
    wal_link.symlink_to(live.with_name("missing-target"))
    modes: list[str] = []
    real_connect = install.connect

    def spy_connect(path: Path, mode: str = "rw", *, preserve_wal: bool = False):
        modes.append(mode)
        wal_link.unlink(missing_ok=True)
        return real_connect(path, mode, preserve_wal=preserve_wal)

    with monkeypatch.context() as patch:
        patch.setattr(install, "connect", spy_connect)
        assert install._accepted(live, probe()) is True
    assert modes == ["ro"]

    real_exists = Path.exists

    def fail_wal(self: Path, *, follow_symlinks: bool = True) -> bool:
        if self.name == f"{FILE}-wal":
            raise PermissionError(13, "denied", str(live))
        return real_exists(self, follow_symlinks=follow_symlinks)

    monkeypatch.setattr(Path, "exists", fail_wal)
    with pytest.raises(StoreRefused) as caught:
        install._accepted(live, probe())
    assert caught.value.reason == "cannot_open" and str(live.parent) not in str(caught.value)


def test_family_freezes_mutable_ddl_and_rejects_non_sequence_ddl() -> None:
    mutable = list(PROBE_DDL)
    family = install.Family(name="probe", version=1, ddl=mutable)
    mutable.append("CREATE TABLE added_later (x INTEGER)")
    assert isinstance(family.ddl, tuple) and family.ddl == PROBE_DDL
    for bad in ("CREATE TABLE a (x)", bytearray(b"CREATE TABLE a (x)"), {"a": 1}, {"a"}):
        with pytest.raises(TypeError):
            install.Family(name="probe", version=1, ddl=bad)


def test_require_writable_handles_missing_sqlite_errorcode(live: Path) -> None:
    backup = install.verified_copy(live, PROBE_BACKUP)

    class _ErrorWithoutCode:
        def __init__(self, db: sqlite3.Connection) -> None:
            self._db = db

        def execute(self, sql_text: str, *args: object) -> sqlite3.Cursor:
            if sql_text.startswith("DELETE"):
                raise sqlite3.OperationalError("generic operational error")
            return self._db.execute(sql_text, *args)

    with (
        closing(install._read_write(backup)) as db,
        pytest.raises(sqlite3.OperationalError, match="generic operational error"),
    ):
        install._require_writable(_ErrorWithoutCode(db))


def test_alerts_schema_cut_rejects_unterminated_sql() -> None:
    with pytest.raises(ValueError, match="Unterminated SQL"):
        alerts_schema._cut("CREATE TABLE a (x INTEGER); CREATE TABLE b (y INTEGER)")
