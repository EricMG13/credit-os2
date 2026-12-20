"""Acceptance examples for the verified copy before the IQ chat migration."""

import errno
import logging
import os
import sqlite3
import stat
from contextlib import closing
from datetime import UTC, datetime
from stat import S_IMODE

import pytest

from deploy_workflow.accounts.store import StoreError
from deploy_workflow.iq import chat_backup, install
from deploy_workflow.iq.chat_backup import BACKUP, CopyFailed, table_digests, verified_copy
from deploy_workflow.iq.store import FILE, NewInput, Store, StoreRefused


@pytest.fixture
def live(tmp_path, monkeypatch):
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    tmp_path.chmod(0o700)
    store = Store(tmp_path)
    now = datetime(2025, 10, 2, 9, tzinfo=UTC)
    store.add(
        "id:xp",
        NewInput("note", 1, "Spoke to management", "P1", "2025-06-30", "p1", "public", "public"),
        now=now,
    )
    store.add_run_mark(
        "Q1", 2, run_as_of="2025-09-30", run_digest="q1", run_case_kind="private", now=now
    )
    return tmp_path / FILE


def _read(path, statement, *, mode="ro"):
    with closing(sqlite3.connect(path.as_uri() + f"?mode={mode}", uri=True)) as db:
        return db.execute(statement).fetchall()


def _digests(path):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db, db:
        db.execute("BEGIN")
        return table_digests(db)


def _write(path, *statements):
    with closing(sqlite3.connect(path)) as db, db:
        for statement in statements:
            db.execute(statement)


def _assert_refused_and_unchanged(live, backup):
    before = (live.read_bytes(), backup.read_bytes())
    with pytest.raises(CopyFailed):
        verified_copy(live)
    assert (live.read_bytes(), backup.read_bytes()) == before


def test_copy_is_private_exclusive_and_in_delete_mode(live, monkeypatch):
    real_link = os.link
    links = []

    def link(source, destination):
        assert not destination.exists()
        if os.name != "nt":
            assert S_IMODE(source.stat().st_mode) == 0o600
        links.append((source, destination))
        real_link(source, destination)

    monkeypatch.setattr(os, "link", link)
    backup = verified_copy(live)

    assert backup == live.with_name("iq.db.before-chat-1")
    assert len(links) == 1
    staged, destination = links[0]
    assert destination == backup
    assert staged != live
    assert not staged.exists()
    assert backup.is_file()
    if os.name != "nt":
        assert S_IMODE(backup.stat().st_mode) == 0o600
    assert _read(backup, "PRAGMA journal_mode") == [("delete",)]
    assert not backup.with_name(backup.name + "-wal").exists()
    assert not backup.with_name(backup.name + "-shm").exists()


def test_copy_equals_the_live_file_table_by_table(live):
    backup = verified_copy(live)
    digests = _digests(backup)

    assert set(digests) == {
        "sqlite_master",
        "sqlite_sequence",
        "meta",
        "topics",
        "topic_moves",
        "inputs",
        "run_marks",
        "theme_claims",
        "theme_drawn",
    }
    assert digests == _digests(live)
    assert _read(backup, "SELECT key, rev FROM topics") == [("id:xp", 1)]
    assert _read(backup, "SELECT id, text FROM inputs") == [(1, "Spoke to management")]
    assert _read(backup, "SELECT run_id, n, author_id FROM run_marks") == [("Q1", 1, 2)]


def test_a_same_count_different_content_copy_is_refused(live):
    backup = verified_copy(live)
    _write(backup, "UPDATE inputs SET text = 'Different note' WHERE id = 1")

    assert _read(backup, "SELECT COUNT(*) FROM inputs") == [(1,)]
    assert _read(backup, "SELECT id, text FROM inputs") == [(1, "Different note")]
    assert _read(live, "SELECT id, text FROM inputs") == [(1, "Spoke to management")]
    _assert_refused_and_unchanged(live, backup)


@pytest.mark.parametrize("difference", ["sequence", "foreign_key"])
def test_foreign_keys_and_sequence_are_compared(live, difference):
    backup = verified_copy(live)
    if difference == "sequence":
        _write(backup, "UPDATE sqlite_sequence SET seq = 9 WHERE name = 'inputs'")
        assert _read(backup, "SELECT seq FROM sqlite_sequence WHERE name = 'inputs'") == [(9,)]
        changed_table = "sqlite_sequence"
    else:
        _write(
            backup,
            "PRAGMA writable_schema = ON",
            "UPDATE sqlite_master SET sql = replace(sql, 'REFERENCES topics(id)',"
            " 'REFERENCES inputs(id)') WHERE name = 'topic_moves'",
        )
        foreign_keys = _read(backup, "PRAGMA foreign_key_list(topic_moves)")
        assert {row[2] for row in foreign_keys} == {"inputs"}
        assert _read(backup, "SELECT COUNT(*) FROM topic_moves") == [(0,)]
        changed_table = "topic_moves"

    assert _digests(backup)[changed_table] != _digests(live)[changed_table]
    _assert_refused_and_unchanged(live, backup)


def test_an_existing_matching_copy_is_kept(live):
    backup = verified_copy(live)
    original = (backup.stat().st_ino, backup.read_bytes())

    assert verified_copy(live) == backup
    assert (backup.stat().st_ino, backup.read_bytes()) == original


def test_a_copy_that_fails_integrity_is_refused(live):
    backup = verified_copy(live)
    for path in (live, backup):
        _write(
            path,
            "PRAGMA ignore_check_constraints = ON",
            "UPDATE run_marks SET state = 'invalid'",
        )

    assert _read(backup, "PRAGMA integrity_check", mode="rw") == [
        ("CHECK constraint failed in run_marks",)
    ]
    assert _digests(backup) == _digests(live)
    _assert_refused_and_unchanged(live, backup)


@pytest.mark.parametrize("operation", ["link", "directory sync"])
def test_a_failure_leaves_no_staged_file(live, monkeypatch, operation):
    def fail(*_args):
        raise OSError("Synthetic filesystem detail")

    if operation == "link":
        monkeypatch.setattr(os, "link", fail)
    else:
        monkeypatch.setattr(chat_backup.platform_io, "fsync_directory", fail)
    with closing(sqlite3.connect(live)) as installer, installer:
        installer.execute("BEGIN IMMEDIATE")
        before = set(live.parent.iterdir())
        original = live.read_bytes()

        with pytest.raises(CopyFailed) as failure:
            verified_copy(live)

        assert "Synthetic filesystem detail" not in str(failure.value)
        assert set(live.parent.iterdir()) == before
        assert live.read_bytes() == original
        assert not live.with_name(BACKUP).exists()


def test_a_copy_failure_is_not_a_refusal(live):
    backup = live.with_name(BACKUP)
    backup.write_bytes(b"Foreign file")
    backup.chmod(0o600)

    with pytest.raises(CopyFailed) as failure:
        verified_copy(live)
    assert isinstance(failure.value, StoreError)
    assert not isinstance(failure.value, StoreRefused)
    assert backup.read_bytes() == b"Foreign file"


@pytest.mark.parametrize("mode", ["wal", "delete"])
def test_copy_runs_while_another_connection_holds_the_write_lock(live, mode):
    with closing(sqlite3.connect(live)) as installer, installer:
        assert installer.execute("PRAGMA journal_mode = " + mode).fetchall() == [(mode,)]
        installer.execute("BEGIN IMMEDIATE")
        backup = verified_copy(live)

        assert installer.in_transaction
        assert _digests(backup) == _digests(live)


@pytest.mark.skipif(os.name == "nt", reason="Simulates the Windows FlushFileBuffers rule")
def test_the_copy_never_fsyncs_a_read_only_handle(live, monkeypatch):
    import fcntl

    real_fsync = os.fsync

    def windows_fsync(fd):
        mode = os.fstat(fd).st_mode
        if stat.S_ISREG(mode) and fcntl.fcntl(fd, fcntl.F_GETFL) & os.O_ACCMODE == os.O_RDONLY:
            raise OSError(errno.EBADF, "Bad file descriptor")
        real_fsync(fd)

    monkeypatch.setattr(os, "fsync", windows_fsync)
    with closing(sqlite3.connect(live)) as installer, installer:
        installer.execute("BEGIN IMMEDIATE")
        backup = verified_copy(live)
        assert verified_copy(live) == backup


@pytest.mark.skipif(os.name != "nt", reason="Windows file sync")
def test_verified_copy_syncs_on_windows(live):
    with closing(sqlite3.connect(live)) as installer, installer:
        installer.execute("BEGIN IMMEDIATE")
        backup = verified_copy(live)
        assert _read(backup, "SELECT text FROM inputs") == [("Spoke to management",)]


def test_a_wal_header_backup_is_refused_without_new_files(live):
    backup = verified_copy(live)
    _write(backup, "PRAGMA journal_mode = WAL")
    assert not backup.with_name(backup.name + "-wal").exists()
    with closing(sqlite3.connect(live)) as installer, installer:
        installer.execute("BEGIN IMMEDIATE")
        before = set(live.parent.iterdir())
        with pytest.raises(CopyFailed):
            verified_copy(live)
        assert set(live.parent.iterdir()) == before


def test_refusing_a_wal_mode_backup_adds_no_file(live):
    backup = live.with_name(BACKUP)
    backup.write_bytes(live.read_bytes())
    backup.chmod(0o600)
    assert backup.read_bytes()[18:20] == b"\x02\x02"
    with closing(sqlite3.connect(live)) as installer, installer:
        installer.execute("BEGIN IMMEDIATE")
        before = set(live.parent.iterdir())
        _assert_refused_and_unchanged(live, backup)
        assert set(live.parent.iterdir()) == before


@pytest.mark.parametrize("suffix", ["-journal", "-wal", "-shm"])
def test_a_backup_sidecar_prevents_linking(live, monkeypatch, suffix):
    sidecar = live.with_name(BACKUP + suffix)
    sidecar.write_bytes(b"Existing sidecar")
    linked = []
    real_link = os.link

    def link(source, destination):
        linked.append(destination)
        real_link(source, destination)

    monkeypatch.setattr(os, "link", link)
    with closing(sqlite3.connect(live)) as installer, installer:
        installer.execute("BEGIN IMMEDIATE")
        before = set(live.parent.iterdir())
        with pytest.raises(CopyFailed):
            verified_copy(live)
        assert not linked
        assert set(live.parent.iterdir()) == before
        assert sidecar.read_bytes() == b"Existing sidecar"


def test_a_copy_failure_is_logged_without_the_path(live, monkeypatch, caplog):
    def fail(*_args):
        raise OSError(errno.ENOSPC, "No space left on device", str(live))

    monkeypatch.setattr(os, "link", fail)
    with caplog.at_level(logging.DEBUG), pytest.raises(CopyFailed) as failure:
        verified_copy(live)

    assert any("OSError" in r.getMessage() or "ENOSPC" in r.getMessage() for r in caplog.records)
    assert all(
        str(live) not in r.getMessage() and live.name not in r.getMessage() for r in caplog.records
    )
    (record,) = caplog.records
    assert record.levelno == logging.WARNING
    assert str(errno.ENOSPC) in record.getMessage()
    assert "No space left on device" not in record.getMessage()
    assert record.exc_info is None
    assert failure.value.__suppress_context__


def test_transient_unlink_failure_leaves_no_stage(live, monkeypatch):
    real_unlink = type(live).unlink
    failed = False

    def unlink(path, *args, **kwargs):
        nonlocal failed
        if path.name.startswith(f".{BACKUP}-") and not failed:
            failed = True
            raise PermissionError("temporary sharing violation")
        return real_unlink(path, *args, **kwargs)

    with closing(sqlite3.connect(live)) as installer, installer:
        installer.execute("BEGIN IMMEDIATE")
        before = set(live.parent.iterdir())
        monkeypatch.setattr(type(live), "unlink", unlink)
        with pytest.raises(CopyFailed):
            verified_copy(live)
        assert failed
        assert set(live.parent.iterdir()) == before


def test_copy_includes_rows_still_in_the_wal(live):
    with closing(sqlite3.connect(live)) as installer:
        installer.execute("UPDATE inputs SET text = 'Only in the WAL' WHERE id = 1")
        installer.commit()
        assert live.with_name(live.name + "-wal").stat().st_size > 0
        installer.execute("BEGIN IMMEDIATE")
        backup = verified_copy(live)
        assert _read(backup, "SELECT id, text FROM inputs") == [(1, "Only in the WAL")]
        installer.rollback()


def _break_check(live, backup):
    for path in (live, backup):
        _write(
            path,
            "PRAGMA ignore_check_constraints = ON",
            "UPDATE run_marks SET state = 'invalid'",
        )


def _open_read_only(path):
    # What SQLite's unix VFS does when it cannot open the file O_RDWR.
    return sqlite3.connect(path.absolute().as_uri() + "?mode=ro", uri=True, timeout=30)


def test_a_copy_opened_read_only_is_refused(live, monkeypatch):
    backup = verified_copy(live)
    _break_check(live, backup)
    monkeypatch.setattr(install, "_read_write", _open_read_only)

    _assert_refused_and_unchanged(live, backup)
    expected = _digests(live)
    with pytest.raises(CopyFailed, match="for writing"):
        chat_backup._verify(backup, live, expected)
    assert not list(live.parent.glob(f"{BACKUP}-*"))


@pytest.mark.parametrize("existing", [False, True])
def test_the_live_file_is_only_opened_read_only(live, monkeypatch, existing):
    if existing:
        verified_copy(live)
    real = sqlite3.connect
    opened = []

    def record(database, *args, **kwargs):
        opened.append(str(database))
        return real(database, *args, **kwargs)

    monkeypatch.setattr(chat_backup.sqlite3, "connect", record)
    verified_copy(live)

    to_live = [target for target in opened if live.name in target and BACKUP not in target]
    assert to_live
    assert all(target.endswith("?mode=ro") for target in to_live)
    read_write = [target for target in opened if target.endswith("?mode=rw")]
    assert read_write
    assert all(BACKUP in target.rpartition("/")[2] for target in read_write)


def test_the_writability_check_changes_nothing(live):
    backup = verified_copy(live)
    expected = _digests(live)
    before = (backup.read_bytes(), backup.stat().st_mtime_ns)

    chat_backup._verify(backup, live, expected)
    with closing(chat_backup._read_write(backup)) as db:
        picked = db.execute(
            "SELECT name FROM main.sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        ).fetchone()
        quoted = chat_backup._identifier(picked[0])
        assert db.execute("SELECT count(*) FROM main." + quoted).fetchone()[0] > 0
        chat_backup._require_writable(db)
        assert db.total_changes == 0

    assert (backup.read_bytes(), backup.stat().st_mtime_ns) == before
    assert not list(live.parent.glob(f"{BACKUP}-*"))


class _DeleteRaises:
    """A connection whose reads work and whose DELETE raises the given error."""

    def __init__(self, db, error):
        self._db = db
        self._error = error

    def execute(self, sql, *args):
        if sql.startswith("DELETE"):
            raise self._error
        return self._db.execute(sql, *args)

    def rollback(self):
        self._db.rollback()


def _operational(code):
    error = sqlite3.OperationalError("raised by the test")
    error.sqlite_errorcode = code
    return error


@pytest.mark.parametrize(
    "code",
    [
        sqlite3.SQLITE_READONLY,
        sqlite3.SQLITE_READONLY | (4 << 8),  # SQLITE_READONLY_DBMOVED
        sqlite3.SQLITE_READONLY | (5 << 8),  # SQLITE_READONLY_CANTINIT
    ],
)
def test_any_read_only_result_code_is_refused(live, code):
    backup = verified_copy(live)
    with closing(chat_backup._read_write(backup)) as db, pytest.raises(CopyFailed) as refused:
        chat_backup._require_writable(_DeleteRaises(db, _operational(code)))
    assert refused.value.__cause__ is None


def test_another_sqlite_error_passes_through_unchanged(live):
    backup = verified_copy(live)
    error = _operational(sqlite3.SQLITE_ERROR)
    with (
        closing(chat_backup._read_write(backup)) as db,
        pytest.raises(sqlite3.OperationalError) as raised,
    ):
        chat_backup._require_writable(_DeleteRaises(db, error))
    assert raised.value is error


@pytest.mark.parametrize("statement", [None, "CREATE VIEW only_view AS SELECT 1"])
def test_a_copy_holding_no_table_is_refused(tmp_path, statement):
    path = tmp_path / "empty.db"
    with closing(sqlite3.connect(path)) as db:
        if statement:
            db.execute(statement)
        with pytest.raises(CopyFailed, match="no table"):
            chat_backup._require_writable(db)
