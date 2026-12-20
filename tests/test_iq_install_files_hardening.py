"""Hardening regression tests for iq/install.py, iq/files.py and iq/alerts_schema.py."""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest
from iq_install_fixtures import (
    PROBE_BACKUP,
    PROBE_DDL,
    hand_install_probe,
    make_slice_0,
    probe,
    sql,
)

from deploy_workflow.iq import alerts_schema, chat, files, install, spend
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.store import Store

NOW = datetime(2026, 12, 17, 9, tzinfo=UTC)
MODEL = "copilot-luna-xhigh"


@pytest.fixture
def live(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    return make_slice_0(tmp_path)


@pytest.fixture
def chat_store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ChatStore:
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    tmp_path.chmod(0o700)
    Store(tmp_path)
    return ChatStore(tmp_path)


def _make_stale_backup(live: Path) -> Path:
    backup = install.verified_copy(live, PROBE_BACKUP)
    sql(live, "INSERT INTO meta VALUES ('stale_note', 'updated')")
    return backup


def _attach(
    chat_store: ChatStore, folder: Path, session_id: str, rev: int, **changes: object
) -> files.StoredFile:
    args: dict[str, object] = {
        "rev": rev,
        "name": "note.txt",
        "data": b"Example P",
        "mark": "public",
        "replaces": None,
        "accept_private": False,
        "now": NOW,
    }
    return files.attach(chat_store, folder, session_id, **(args | changes))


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


def test_stale_backup_replacement_computes_digests_once_and_swaps_atomically(
    live: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    backup = _make_stale_backup(live)
    prior = backup.read_bytes()
    digest_calls = 0
    real_digests = install.table_digests
    real_replace = os.replace
    saw_replace: list[bool] = []

    def count_digests(db: sqlite3.Connection) -> dict[str, str]:
        nonlocal digest_calls
        digest_calls += 1
        return real_digests(db)

    def spy_replace(src: str | os.PathLike[str], dst: str | os.PathLike[str]) -> None:
        if Path(dst) == backup:
            intact = backup.exists(follow_symlinks=False) and backup.read_bytes() == prior
            saw_replace.append(intact)
        real_replace(src, dst)

    monkeypatch.setattr(install, "table_digests", count_digests)
    monkeypatch.setattr(os, "replace", spy_replace)
    install.ensure(live.parent, probe())

    # 1: live in _verified_copy, 2: old backup (_BackupStale), 3: staged replacement.
    assert digest_calls == 3
    assert saw_replace == [True]
    assert backup.read_bytes() != prior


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


def test_corrupt_or_unreadable_backup_raises_copy_failed_before_custom_copy(live: Path) -> None:
    backup = live.with_name(PROBE_BACKUP)
    backup.write_bytes(b"not a sqlite file")
    backup.chmod(0o600)
    calls: list[Path] = []

    with pytest.raises(install.CopyFailed):
        install.ensure(live.parent, probe(), copy=lambda p: calls.append(p) or backup)
    assert calls == []
    assert backup.read_bytes() == b"not a sqlite file"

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
    assert str(live.parent) not in str(caught.value)
    assert str(live.parent) not in caplog.text


@pytest.mark.skipif(os.name == "nt", reason="POSIX O_NOFOLLOW")
def test_verify_and_sync_file_open_with_o_nofollow(
    live: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    backup = install.verified_copy(live, PROBE_BACKUP)
    with closing(sqlite3.connect(f"{live.as_uri()}?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        expected = install.table_digests(db)

    seen_flags: list[int] = []
    real_open = os.open

    def spy_open(path: str | os.PathLike[str], flags: int, mode: int = 0o777) -> int:
        if Path(path) == backup:
            seen_flags.append(flags)
        return real_open(path, flags, mode)

    monkeypatch.setattr(os, "open", spy_open)
    install._verify(backup, live, expected)
    install._sync_file(backup)
    assert len(seen_flags) == 2
    assert all(flags & os.O_NOFOLLOW for flags in seen_flags)


@pytest.mark.skipif(os.name == "nt", reason="POSIX symlinks")
def test_accepted_journal_check_uses_follow_symlinks_false(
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

    monkeypatch.setattr(install, "connect", spy_connect)
    assert install._accepted(live, probe()) is True
    assert modes == ["ro"]


def test_family_freezes_mutable_ddl_and_rejects_string_ddl() -> None:
    mutable = list(PROBE_DDL)
    family = install.Family(name="probe", version=1, ddl=mutable)
    mutable.append("CREATE TABLE added_later (x INTEGER)")
    assert isinstance(family.ddl, tuple)
    assert family.ddl == PROBE_DDL

    with pytest.raises(TypeError):
        install.Family(name="probe", version=1, ddl="CREATE TABLE probe_a (x)")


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


def test_stored_bytes_preserves_damaged_file_exception(
    tmp_path: Path, chat_store: ChatStore
) -> None:
    with chat_store.write() as db:
        session = chat.new_session(db, 1, MODEL, context_bytes=0, label="public", now=NOW)
    stored = _attach(chat_store, tmp_path, session.id, session.rev)
    (tmp_path / files.FILES / session.id / stored.sha256).write_bytes(b"corrupted")

    with pytest.raises(files.DamagedFile):
        files.stored_bytes(tmp_path, stored)
    bad = files.StoredFile(
        stored.id, "../bad", stored.name, stored.sha256, stored.size, stored.mark, None, "attached"
    )
    with pytest.raises(files.DamagedFile):
        files.stored_bytes(tmp_path, bad)


def test_attach_prechecks_label_and_replacement_before_writing_bytes(
    tmp_path: Path, chat_store: ChatStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    with chat_store.write() as db:
        pub_s = chat.new_session(db, 1, MODEL, context_bytes=0, label="public", now=NOW)
        priv_s = chat.new_session(db, 1, MODEL, context_bytes=0, label="private", now=NOW)
        other_s = chat.new_session(db, 1, MODEL, context_bytes=0, label="public", now=NOW)

    priv_f = _attach(chat_store, tmp_path, priv_s.id, priv_s.rev, data=b"priv", mark="private")
    pub_f = _attach(chat_store, tmp_path, other_s.id, other_s.rev, data=b"other")
    _attach(chat_store, tmp_path, other_s.id, other_s.rev + 1, data=b"other2", replaces=pub_f.id)

    def fail_store(*_args: object) -> None:
        raise AssertionError("bytes written before precheck")

    monkeypatch.setattr(files, "_store_bytes", fail_store)
    with pytest.raises(spend.LabelWouldRise):
        _attach(chat_store, tmp_path, pub_s.id, pub_s.rev, mark="private")
    with pytest.raises(files.MarkLowered):
        _attach(chat_store, tmp_path, priv_s.id, priv_s.rev + 1, mark="public", replaces=priv_f.id)
    with pytest.raises(files.StaleReplacement):
        _attach(chat_store, tmp_path, other_s.id, other_s.rev + 2, replaces=pub_f.id)
    with pytest.raises(chat.Missing):
        _attach(chat_store, tmp_path, pub_s.id, pub_s.rev, replaces=pub_f.id)
    assert not (tmp_path / files.FILES / pub_s.id).exists()


def test_publish_retries_when_sweep_removes_aged_empty_session_folder(
    tmp_path: Path, chat_store: ChatStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    with chat_store.write() as db:
        session = chat.new_session(db, 1, MODEL, context_bytes=0, label="public", now=NOW)
    (tmp_path / files.FILES / session.id).mkdir(parents=True)
    real_write = files._write_temporary
    raced = False

    def race_rmdir(folder: Path, data: bytes) -> Path:
        nonlocal raced
        if not raced:
            raced = True
            os.rmdir(folder)
        return real_write(folder, data)

    monkeypatch.setattr(files, "_write_temporary", race_rmdir)
    stored = _attach(chat_store, tmp_path, session.id, session.rev)
    assert raced is True
    assert files.stored_bytes(tmp_path, stored) == b"Example P"


def test_sweep_tolerates_vanishing_dir_stat_and_scrubs_root_oserror(
    tmp_path: Path, chat_store: ChatStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    with chat_store.write() as db:
        session = chat.new_session(db, 1, MODEL, context_bytes=0, label="public", now=NOW)
    (tmp_path / files.FILES / session.id).mkdir(parents=True)
    real_scandir = os.scandir

    class _VanishedEntry:
        def __init__(self, entry: os.DirEntry[str]) -> None:
            self.name, self.path, self._entry = entry.name, entry.path, entry

        def is_dir(self, *, follow_symlinks: bool = True) -> bool:
            return self._entry.is_dir(follow_symlinks=follow_symlinks)

        def stat(self, *, follow_symlinks: bool = True) -> os.stat_result:
            raise FileNotFoundError(2, "gone", self.path)

    class _ScandirWrapper:
        def __init__(self, path: os.PathLike[str] | str) -> None:
            self._cm = real_scandir(path)

        def __enter__(self) -> list[_VanishedEntry]:
            return [_VanishedEntry(e) for e in self._cm.__enter__()]

        def __exit__(self, *args: object) -> bool | None:
            return self._cm.__exit__(*args)

    with monkeypatch.context() as patch:
        patch.setattr(files.os, "scandir", _ScandirWrapper)
        assert files.sweep_unreferenced(chat_store, tmp_path) == 0

    secret = str(tmp_path / "iq-files")

    def fail_is_dir(_self: Path) -> bool:
        raise PermissionError(13, "denied", secret)

    monkeypatch.setattr(Path, "is_dir", fail_is_dir)
    with pytest.raises(OSError) as raised:
        files.sweep_unreferenced(chat_store, tmp_path)
    assert raised.value.errno == 13
    assert secret not in str(raised.value)


@pytest.mark.parametrize(
    "name",
    ["CON .txt.bak", "NUL  .a.b", "LPT1 .pdf", "a<b.txt", "a>b.txt"]
    + ['a"b.txt', "a|b.txt", "a?b.txt", "a*b.txt"],
)
def test_check_name_rejects_reserved_spaces_and_windows_chars(name: str) -> None:
    with pytest.raises(ValueError, match="name"):
        files._check_name(name)


def test_flag_answers_ignores_boolean_file_id(tmp_path: Path, chat_store: ChatStore) -> None:
    with chat_store.write() as db:
        session = chat.new_session(db, 1, MODEL, context_bytes=0, label="public", now=NOW)
    first = _attach(chat_store, tmp_path, session.id, session.rev, name="first.txt")
    with chat_store.write() as db:
        current = chat.session(db, session.id)
        _, answer = chat.add_turn(db, current, text="Q", pins=(), raise_private=False, now=NOW)
        cites = json.dumps([{"source": "s", "run": None, "as_of": None, "file_id": True}])
        db.execute(
            "UPDATE messages SET state = 'complete', cites = ? WHERE id = ?",
            (cites, answer.id),
        )
        rev_before = chat.session(db, session.id).rev

    _attach(chat_store, tmp_path, session.id, rev_before, name="second.txt", replaces=first.id)
    with chat_store.read() as db:
        flags = json.loads(
            db.execute("SELECT flags FROM messages WHERE id = ?", (answer.id,)).fetchone()["flags"]
        )
        notices = db.execute(
            "SELECT body FROM events WHERE session_id = ? AND kind = 'notice'", (session.id,)
        ).fetchall()
    assert files.REPLACED_FLAG not in flags
    assert notices == []


def test_alerts_schema_cut_rejects_unterminated_sql() -> None:
    with pytest.raises(ValueError, match="Unterminated SQL"):
        alerts_schema._cut("CREATE TABLE a (x INTEGER); CREATE TABLE b (y INTEGER)")
