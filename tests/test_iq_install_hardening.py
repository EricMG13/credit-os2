"""Hardening regression tests for iq/install.py and iq/alerts_schema.py."""

from __future__ import annotations

import errno
import os
import sqlite3
import stat
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from typing import NoReturn

import iq_install_fixtures as fx
import pytest

from deploy_workflow.iq import alerts_schema, chat_backup, install
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.store import FILE, StoreRefused


@pytest.fixture
def live(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    return fx.make_slice_0(tmp_path)


def _make_stale_backup(live: Path, name: str = fx.PROBE_BACKUP) -> Path:
    backup = install.verified_copy(live, name)
    fx.sql(live, "INSERT INTO meta VALUES ('stale_note', 'updated')")
    return backup


def _live_digests(live: Path) -> dict[str, str]:
    with closing(sqlite3.connect(f"{live.as_uri()}?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        return install.table_digests(db)


def _raise(error: BaseException) -> NoReturn:
    raise error


def _stales(live: Path, name: str = fx.PROBE_BACKUP) -> list[Path]:
    return list(live.parent.glob(f".{name}.stale-*"))


def _ensure(live: Path, copy: object = None) -> None:
    install.ensure(live.parent, fx.probe(), copy=copy)


def _fail_replace_to(backup: Path):
    real = os.replace
    return lambda s, d: (
        _raise(PermissionError(13, "denied", str(backup))) if Path(d) == backup else real(s, d)
    )


def _spy_digests(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    calls, real = [0], install.table_digests
    monkeypatch.setattr(
        install, "table_digests", lambda db: calls.__setitem__(0, calls[0] + 1) or real(db)
    )
    return calls


def test_stale_backup_stays_intact_if_staging_replacement_fails(
    live: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    backup = _make_stale_backup(live)
    prior, real_verify = backup.read_bytes(), install._verify
    monkeypatch.setattr(
        install,
        "_verify",
        lambda p, lp, exp: (
            _raise(sqlite3.OperationalError("staging")) if p != backup else real_verify(p, lp, exp)
        ),
    )
    with pytest.raises(install.CopyFailed):
        _ensure(live)
    assert backup.read_bytes() == prior


@pytest.mark.parametrize("use_chat_store", [False, True])
def test_stale_backup_replacement_computes_digests_three_times_and_swaps_atomically(
    live: Path, monkeypatch: pytest.MonkeyPatch, use_chat_store: bool
) -> None:
    name = chat_backup.BACKUP if use_chat_store else fx.PROBE_BACKUP
    backup = _make_stale_backup(live, name)
    prior, calls, real_replace, saw = backup.read_bytes(), _spy_digests(monkeypatch), os.replace, []

    def spy_replace(s: str | os.PathLike[str], d: str | os.PathLike[str]) -> None:
        if Path(d) == backup:
            saw.append(backup.exists(follow_symlinks=False) and backup.read_bytes() == prior)
        real_replace(s, d)

    monkeypatch.setattr(os, "replace", spy_replace)
    ChatStore(live.parent) if use_chat_store else _ensure(live)
    assert calls == [3] and saw == [True] and backup.read_bytes() != prior
    assert not _stales(live, name)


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
    with pytest.raises(install.CopyFailed, match="synthetic copy failure"):
        _ensure(live, _fail_copy)
    assert backup.read_bytes() == prior and not _stales(live)
    _ensure(live, lambda p: install.verified_copy(p, fx.PROBE_BACKUP))
    assert backup.read_bytes() != prior and not _stales(live)


def test_stale_backup_uses_monkeypatched_verified_copy_without_copy_arg(
    live: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    backup = _make_stale_backup(live)
    prior, real_vc, calls = backup.read_bytes(), install.verified_copy, []
    monkeypatch.setattr(
        install, "verified_copy", lambda p, n: calls.append((p, n)) or real_vc(p, n)
    )
    _ensure(live)
    assert calls == [(live, fx.PROBE_BACKUP)] and backup.read_bytes() != prior
    assert not _stales(live)


def _fail_copy(_live: Path) -> Path:
    raise install.CopyFailed("synthetic copy failure")


def _restore_stale(live: Path, backup: Path, wal: Path) -> None:
    wal.unlink(missing_ok=True)
    for leftover in live.parent.glob(f".{fx.PROBE_BACKUP}.stale-*"):
        os.replace(leftover, backup)


def test_custom_copy_move_aside_and_restore_fsync_and_errors(
    live: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    backup = _make_stale_backup(live)
    prior, syncs, io = backup.read_bytes(), [], install.platform_io
    real_sync, wal = io.fsync_directory, backup.with_name(fx.PROBE_BACKUP + "-wal")
    with monkeypatch.context() as m:
        m.setattr(io, "fsync_directory", lambda p: syncs.append(p) or real_sync(p))
        with pytest.raises(install.CopyFailed, match="synthetic copy failure"):
            _ensure(live, _fail_copy)
    assert syncs.count(live.parent) == 2

    with monkeypatch.context() as m:
        m.setattr(io, "fsync_directory", lambda _p: _raise(OSError(errno.EIO, "io", str(live))))
        with pytest.raises(install.CopyFailed, match="made or verified"):
            _ensure(live, _fail_copy)
    assert backup.read_bytes() == prior and not _stales(live)

    caplog.clear()
    with monkeypatch.context() as m:
        m.setattr(os, "replace", _fail_replace_to(backup))
        with pytest.raises(install.CopyFailed, match="made or verified") as caught:
            _ensure(live, _fail_copy)
    assert ".stale-*.tmp" in caplog.text and isinstance(caught.value.__cause__, install.CopyFailed)
    _restore_stale(live, backup, wal)

    caplog.clear()
    with pytest.raises(install.CopyFailed, match="standalone"):
        _ensure(live, lambda _p: wal.write_bytes(b"wal") and _raise(RuntimeError()))
    (stranded,) = _stales(live)
    assert not backup.exists(follow_symlinks=False) and stranded.read_bytes() == prior
    assert ".stale-*.tmp" in caplog.text and str(live.parent) not in caplog.text
    assert "iq.db" not in caplog.text
    _restore_stale(live, backup, wal)


def test_move_aside_rollback_and_post_replace_restore_preserves_refusal(
    live: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    backup = _make_stale_backup(live)
    prior, wal = backup.read_bytes(), backup.with_name(fx.PROBE_BACKUP + "-wal")
    io, syncs = install.platform_io, [0]
    real_sync = io.fsync_directory

    def sync_then_wal(path: Path) -> None:
        syncs[0] += 1
        real_sync(path)
        if syncs[0] == 2:
            wal.write_bytes(b"wal")

    def sync_err(_p: Path, add_wal: bool = False) -> None:
        if add_wal:
            wal.write_bytes(b"wal")
        raise OSError(errno.EIO, "io", str(live))

    for add_wal, msg in ((True, "standalone"), (False, "made or verified")):
        caplog.clear()
        with monkeypatch.context() as m:
            m.setattr(io, "fsync_directory", lambda p, w=add_wal: sync_err(p, w))
            if not add_wal:
                m.setattr(os, "replace", _fail_replace_to(backup))
            with pytest.raises(install.CopyFailed, match=msg):
                _ensure(live, lambda p: p)
        assert ".stale-*.tmp" in caplog.text and str(live.parent) not in caplog.text
        assert not backup.exists(follow_symlinks=False)
        _restore_stale(live, backup, wal)

    for attr, target, fn in (
        (io, "fsync_directory", sync_then_wal),
        (os, "replace", _fail_replace_to(backup)),
    ):
        caplog.clear()
        with monkeypatch.context() as m:
            m.setattr(attr, target, fn)
            with pytest.raises(StoreRefused) as caught:
                _ensure(live, lambda _p: _raise(StoreRefused("not_private", "bad")))
        assert caught.value.reason == "not_private" and ".stale-*.tmp" in caplog.text
        _restore_stale(live, backup, wal)
    assert syncs[0] == 2 and backup.read_bytes() == prior


def test_corrupt_or_unreadable_backup_raises_copy_failed_before_custom_copy(live: Path) -> None:
    backup, calls = live.with_name(fx.PROBE_BACKUP), []
    backup.write_bytes(b"not a sqlite file")
    backup.chmod(0o600)
    with pytest.raises(install.CopyFailed):
        _ensure(live, lambda p: calls.append(p) or backup)
    assert calls == [] and backup.read_bytes() == b"not a sqlite file"
    if os.name != "nt":
        backup.unlink()
        backup = _make_stale_backup(live)
        backup.chmod(0o000)
        try:
            with pytest.raises(install.CopyFailed):
                _ensure(live, lambda p: calls.append(p) or backup)
        finally:
            backup.chmod(0o600)
        assert calls == []


def test_backup_check_oserror_does_not_leak_path(
    live: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    backup, real_sf = live.with_name(fx.PROBE_BACKUP), Path.samefile
    monkeypatch.setattr(
        Path,
        "samefile",
        lambda s, o: _raise(PermissionError(13, "", str(live))) if s == backup else real_sf(s, o),
    )
    with pytest.raises(install.CopyFailed, match="not the family's backup") as caught:
        _ensure(live, lambda p: install.verified_copy(p, fx.PROBE_BACKUP))
    assert caught.value.__cause__ is None and str(live.parent) not in str(caught.value)
    assert str(live.parent) not in caplog.text


@pytest.mark.skipif(os.name == "nt", reason="POSIX O_NOFOLLOW")
def test_verify_and_sync_file_nofollow_symlink_and_eloop(
    live: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    backup = install.verified_copy(live, fx.PROBE_BACKUP)
    expected, seen, real_open = _live_digests(live), [], os.open

    def spy_open(p: str | os.PathLike[str], f: int, mode: int = 0o777) -> int:
        return (seen.append(f) if Path(p) == backup else None) or real_open(p, f, mode)

    def eloop(p: str | os.PathLike[str], f: int, mode: int = 0o777) -> int:
        return _raise(OSError(errno.ELOOP, "ELOOP")) if Path(p) == backup else real_open(p, f, mode)

    with monkeypatch.context() as m:
        m.setattr(os, "open", spy_open)
        install._verify(backup, live, expected)
        install._sync_file(backup)
    assert len(seen) == 2 and all(flags & os.O_NOFOLLOW for flags in seen)
    link = live.with_name("link-backup.db")
    link.symlink_to(backup)
    for target in (link, backup):
        if target == backup:
            monkeypatch.setattr(os, "open", eloop)
        with pytest.raises(install.CopyFailed):
            install._verify(target, live, expected)
        with pytest.raises(install.CopyFailed):
            install._sync_file(target)


def test_verify_guards_identity_single_connection_and_reparse_point(
    live: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    backup = install.verified_copy(live, fx.PROBE_BACKUP)
    expected, real_rw = _live_digests(live), install._read_write
    wal = backup.with_name(backup.name + "-wal")
    with monkeypatch.context() as m:
        m.setattr(install, "_readonly", lambda _p: _raise(AssertionError("ro")))
        install._verify(backup, live, expected)
    with monkeypatch.context() as m:
        m.setattr(install, "_read_write", lambda p: wal.write_bytes(b"wal") and real_rw(p))
        with pytest.raises(install.CopyFailed, match="standalone"):
            install._verify(backup, live, expected)
    wal.unlink()
    if os.name != "nt":
        with monkeypatch.context() as m:
            m.setattr(
                install,
                "_read_write",
                lambda p: (p.unlink(), p.write_bytes(b"x"), p.chmod(0o600), real_rw(p))[3],
            )
            with pytest.raises(install.CopyFailed, match="separate regular file"):
                install._verify(backup, live, expected)
    real_lstat, reparse = Path.lstat, getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    monkeypatch.setattr(os, "name", "nt")
    monkeypatch.setattr(
        Path,
        "lstat",
        lambda self: (
            SimpleNamespace(st_mode=stat.S_IFREG | 0o600, st_file_attributes=reparse)
            if self == backup
            else real_lstat(self)
        ),
    )
    with pytest.raises(install.CopyFailed, match="separate regular file"):
        install._open_regular(backup, os.O_RDONLY)


@pytest.mark.skipif(os.name == "nt", reason="POSIX folder permissions")
def test_verified_copy_refuses_unprivate_parent_folder(live: Path) -> None:
    live.parent.chmod(0o755)
    try:
        with pytest.raises(StoreRefused) as caught:
            install.verified_copy(live, fx.PROBE_BACKUP)
        assert caught.value.reason == "not_private"
    finally:
        live.parent.chmod(0o700)


@pytest.mark.skipif(os.name == "nt", reason="POSIX symlinks")
def test_accepted_journal_check_uses_follow_symlinks_false_and_scrubs_oserror(
    live: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fx.hand_install_probe(live)
    wal_link = Path(f"{live}-wal")
    wal_link.symlink_to(live.with_name("missing-target"))
    modes, real_connect, real_exists = [], install.connect, Path.exists

    def spy(p: Path, mode: str = "rw", *, preserve_wal: bool = False):
        modes.append(mode)
        wal_link.unlink(missing_ok=True)
        return real_connect(p, mode, preserve_wal=preserve_wal)

    def fail_wal(s: Path, *, follow_symlinks: bool = True) -> bool:
        if s.name == f"{FILE}-wal":
            raise PermissionError(13, "x", str(live))
        return real_exists(s, follow_symlinks=follow_symlinks)

    with monkeypatch.context() as m:
        m.setattr(install, "connect", spy)
        assert install._accepted(live, fx.probe()) is True and modes == ["ro"]
    monkeypatch.setattr(Path, "exists", fail_wal)
    with pytest.raises(StoreRefused) as caught:
        install._accepted(live, fx.probe())
    assert caught.value.reason == "cannot_open" and str(live.parent) not in str(caught.value)


def test_family_freezes_mutable_ddl_and_rejects_non_sequence_ddl() -> None:
    mutable = list(fx.PROBE_DDL)
    family = install.Family(name="probe", version=1, ddl=mutable)
    mutable.append("CREATE TABLE added_later (x INTEGER)")
    assert isinstance(family.ddl, tuple) and family.ddl == fx.PROBE_DDL
    for bad in ("CREATE TABLE a (x)", bytearray(b"CREATE TABLE a (x)"), {"a": 1}, {"a"}):
        with pytest.raises(TypeError):
            install.Family(name="probe", version=1, ddl=bad)


def test_require_writable_handles_missing_sqlite_errorcode(live: Path) -> None:
    backup = install.verified_copy(live, fx.PROBE_BACKUP)
    with closing(install._read_write(backup)) as db:
        fake = SimpleNamespace(
            execute=lambda s, *a: (
                _raise(sqlite3.OperationalError("generic"))
                if s.startswith("DELETE")
                else db.execute(s, *a)
            )
        )
        with pytest.raises(sqlite3.OperationalError, match="generic"):
            install._require_writable(fake)


def test_alerts_schema_cut_rejects_unterminated_sql() -> None:
    with pytest.raises(ValueError, match="Unterminated SQL"):
        alerts_schema._cut("CREATE TABLE a (x INTEGER); CREATE TABLE b (y INTEGER)")
