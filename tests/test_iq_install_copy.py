"""The verified copy takes its backup name from its caller (PR 1a-48)."""

import errno
import importlib
import logging
import os
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from stat import S_IMODE

import pytest

from deploy_workflow.iq.store import FILE, NewInput, Store

PROBE = "iq.db.before-probe-1"
OTHER = "iq.db.before-other-1"
CHAT = "iq.db.before-chat-1"


@pytest.fixture
def install():
    return importlib.import_module("deploy_workflow.iq.install")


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


def _digests(install, path):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db, db:
        db.execute("BEGIN")
        return install.table_digests(db)


def _image(path):
    return (path.stat().st_ino, path.read_bytes())


def _journal_mode(path):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        return db.execute("PRAGMA journal_mode").fetchall()


def test_the_copy_takes_the_name_it_is_given(install, live):
    backup = install.verified_copy(live, PROBE)

    assert backup == live.with_name(PROBE)
    if os.name != "nt":
        assert S_IMODE(backup.stat().st_mode) == 0o600
    assert _journal_mode(backup) == [("delete",)]
    assert _digests(install, backup) == _digests(install, live)
    assert not live.with_name(CHAT).exists()


def test_two_names_are_two_files(install, live):
    first = install.verified_copy(live, PROBE)
    before = _image(first)
    second = install.verified_copy(live, OTHER)

    assert first != second
    assert first.stat().st_ino != second.stat().st_ino
    assert _digests(install, first) == _digests(install, live)
    assert _digests(install, second) == _digests(install, live)
    assert _image(first) == before


def test_the_staged_file_carries_the_backup_name(install, live, monkeypatch):
    real_link = os.link
    links = []

    def link(source, destination):
        links.append(source)
        real_link(source, destination)

    monkeypatch.setattr(os, "link", link)
    install.verified_copy(live, PROBE)

    (staged,) = links
    assert staged.name.startswith(f".{PROBE}-")
    assert staged.name.endswith(".tmp")
    assert not staged.exists()
    assert not list(live.parent.glob(f".{PROBE}-*"))


def test_an_existing_copy_of_other_content_is_copy_failed(install, live):
    from deploy_workflow.iq.store import StoreRefused

    backup = install.verified_copy(live, PROBE)
    with closing(sqlite3.connect(backup)) as db, db:
        db.execute("UPDATE inputs SET text = 'Spoke to managemenT'")
    backup.chmod(0o600)
    assert _journal_mode(backup) == [("delete",)]
    before = (_image(live), _image(backup))

    with pytest.raises(install.CopyFailed) as failure:
        install.verified_copy(live, PROBE)
    assert not isinstance(failure.value, StoreRefused)
    assert (_image(live), _image(backup)) == before


def test_a_backup_made_in_the_race_is_verified(install, live, monkeypatch):
    backup = live.with_name(PROBE)
    real_link = os.link

    def link(source, destination):
        backup.write_bytes(b"Foreign file")
        backup.chmod(0o600)
        real_link(source, destination)

    monkeypatch.setattr(os, "link", link)
    with pytest.raises(install.CopyFailed):
        install.verified_copy(live, PROBE)

    assert backup.read_bytes() == b"Foreign file"
    assert not list(live.parent.glob(f".{PROBE}-*"))


@pytest.mark.skipif(os.name == "nt", reason="POSIX modes and links")
def test_a_backup_others_can_read_is_copy_failed(install, live):
    backup = install.verified_copy(live, PROBE)
    backup.chmod(0o644)
    before = _image(backup)

    with pytest.raises(install.CopyFailed):
        install.verified_copy(live, PROBE)
    assert _image(backup) == before


@pytest.mark.skipif(os.name == "nt", reason="POSIX modes and links")
def test_a_symlink_at_the_name_is_copy_failed(install, live):
    target = install.verified_copy(live, OTHER)
    link = live.with_name(PROBE)
    link.symlink_to(target)
    before = _image(target)

    with pytest.raises(install.CopyFailed):
        install.verified_copy(live, PROBE)
    assert link.is_symlink()
    assert link.readlink() == target
    assert _image(target) == before


@pytest.mark.skipif(os.name == "nt", reason="POSIX modes and links")
def test_a_hard_link_to_the_live_file_is_copy_failed(install, live):
    # Only a DELETE-mode file passes the other checks, so the link is the one thing that fails.
    with closing(sqlite3.connect(live)) as db:
        assert db.execute("PRAGMA journal_mode = DELETE").fetchone() == ("delete",)
    backup = live.with_name(PROBE)
    os.link(live, backup)
    before = _image(live)

    with pytest.raises(install.CopyFailed):
        install.verified_copy(live, PROBE)
    assert _image(live) == before
    assert backup.samefile(live)


def test_a_copy_opened_read_only_is_refused(install, live, monkeypatch):
    install.verified_copy(live, PROBE)

    def open_read_only(path):
        return sqlite3.connect(path.absolute().as_uri() + "?mode=ro", uri=True, timeout=30)

    monkeypatch.setattr(install, "_read_write", open_read_only)

    with pytest.raises(install.CopyFailed, match="for writing"):
        install.verified_copy(live, PROBE)


def test_a_copy_failure_log_names_no_file(install, live, monkeypatch, caplog):
    def fail(*_args):
        raise OSError(errno.ENOSPC, "No space left on device", str(live))

    monkeypatch.setattr(os, "link", fail)
    with caplog.at_level(logging.DEBUG), pytest.raises(install.CopyFailed):
        install.verified_copy(live, PROBE)

    (record,) = caplog.records
    assert record.levelno == logging.WARNING
    assert str(errno.ENOSPC) in record.getMessage()
    assert "iq.db" not in record.getMessage()
    assert "probe" not in record.getMessage()


def test_chat_backup_is_installs(install, live):
    from deploy_workflow.iq import chat_backup

    for name in (
        "CopyFailed",
        "table_digests",
        "_verify",
        "_read_write",
        "_identifier",
        "_require_writable",
    ):
        assert getattr(chat_backup, name) is getattr(install, name)
    assert chat_backup.BACKUP == CHAT
    assert chat_backup.verified_copy(live) == live.with_name(CHAT)
