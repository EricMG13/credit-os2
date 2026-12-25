"""Regression tests for merged-PR review findings 12, 13 and 14 (group I)."""

import hashlib
import os
from datetime import UTC, datetime

import pytest

from deploy_workflow.iq import chat, files
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.store import Store

NOW = datetime(2026, 12, 17, 9, tzinfo=UTC)
MODEL = "copilot-luna-xhigh"


@pytest.fixture
def folder(tmp_path, monkeypatch):
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    tmp_path.chmod(0o700)
    Store(tmp_path)
    return tmp_path


@pytest.fixture
def store(folder):
    return ChatStore(folder)


def _session(store):
    with store.write() as db:
        return chat.new_session(db, 1, MODEL, context_bytes=0, label="public", now=NOW)


def _attach(store, folder, session_id, data, rev=None):
    if rev is None:
        with store.read() as db:
            rev = chat.session(db, session_id).rev
    return files.attach(
        store,
        folder,
        session_id,
        rev=rev,
        name="Example P.txt",
        data=data,
        mark="public",
        replaces=None,
        accept_private=False,
        now=NOW,
    )


def _age(path, seconds):
    old = os.stat(path).st_mtime - seconds
    os.utime(path, (old, old))


def test_12_the_sweep_leaves_a_fresh_part_file_and_a_fresh_empty_folder(store, folder):
    s = _session(store)
    place = folder / "iq-files" / s.id
    place.mkdir(parents=True)
    staged = place / ".live.part"
    staged.write_bytes(b"Example Q")
    assert files.sweep_unreferenced(store, folder) == 0
    assert staged.exists()
    staged.unlink()
    assert files.sweep_unreferenced(store, folder) == 0
    assert place.is_dir()


def test_12_the_sweep_removes_an_old_part_file_and_then_the_empty_folder(store, folder):
    s = _session(store)
    place = folder / "iq-files" / s.id
    place.mkdir(parents=True)
    staged = place / ".dead.part"
    staged.write_bytes(b"Example Q")
    for path in (staged, place):
        _age(path, 2 * files._GRACE_SECONDS)
    assert files.sweep_unreferenced(store, folder) == 1
    assert not place.exists()


def test_13_a_damaged_unreferenced_file_is_healed_by_a_new_attach(store, folder):
    s = _session(store)
    sha = hashlib.sha256(b"Example P").hexdigest()
    place = folder / "iq-files" / s.id
    place.mkdir(parents=True)
    (place / sha).write_bytes(b"truncated")
    stored = _attach(store, folder, s.id, b"Example P")
    assert files.stored_bytes(folder, stored) == b"Example P"


def test_13_a_damaged_referenced_file_raises_a_distinct_error(store, folder):
    s = _session(store)
    stored = _attach(store, folder, s.id, b"Example P")
    (folder / "iq-files" / s.id / stored.sha256).write_bytes(b"truncated")
    with pytest.raises(files.DamagedFile, match="damaged"):
        _attach(store, folder, s.id, b"Example P")
    assert (folder / "iq-files" / s.id / stored.sha256).read_bytes() == b"truncated"


def test_14_an_unknown_chat_writes_no_bytes(store, folder):
    with pytest.raises(chat.Missing):
        _attach(store, folder, "unknown-session", b"x" * 1024, rev=1)
    assert not (folder / "iq-files").exists()


def test_14_a_stale_revision_writes_no_bytes(store, folder):
    s = _session(store)
    with pytest.raises(chat.RevConflict):
        _attach(store, folder, s.id, b"Example P", rev=s.rev + 5)
    assert not (folder / "iq-files").exists()


def test_sweep_tolerates_a_part_file_that_vanishes_after_listing(store, folder, monkeypatch):
    s = _session(store)
    place = folder / "iq-files" / s.id
    place.mkdir(parents=True)
    staged = place / ".live.part"
    staged.write_bytes(b"Example Q")
    real = os.scandir

    class _Listed:
        def __init__(self, path):
            with real(path) as it:
                self._entries = list(it)
            if os.fspath(path) == os.fspath(place):
                staged.unlink()  # the attach's os.replace or final unlink lands here

        def __enter__(self):
            return iter(self._entries)

        def __exit__(self, *exc):
            return False

    monkeypatch.setattr(files.os, "scandir", _Listed)
    assert files.sweep_unreferenced(store, folder) == 0


def test_an_unreadable_existing_file_is_not_called_damaged(store, folder, monkeypatch):
    s = _session(store)
    sha = hashlib.sha256(b"Example P").hexdigest()
    place = folder / "iq-files" / s.id
    place.mkdir(parents=True)
    (place / sha).write_bytes(b"Example P")
    real = os.open

    def deny(path, *arguments, **keywords):
        if os.fspath(path).endswith(sha):
            raise PermissionError(13, "Example U")
        return real(path, *arguments, **keywords)

    monkeypatch.setattr(files.os, "open", deny)
    with pytest.raises(OSError, match="could not be stored") as raised:
        _attach(store, folder, s.id, b"Example P")
    assert not isinstance(raised.value, files.DamagedFile)
    assert raised.value.errno == 13
    assert (place / sha).read_bytes() == b"Example P"
