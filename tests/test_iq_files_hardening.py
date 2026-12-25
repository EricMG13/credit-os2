"""Regression tests for IQ files hardening (B10-05..B10-09, B10-14, B15-F3, B15-F4, B15-F11)."""

import hashlib
import json
import os
from datetime import UTC, datetime
from pathlib import Path

import pytest

from deploy_workflow.iq import chat, files, spend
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


def _session(store, *, label="public"):
    with store.write() as db:
        return chat.new_session(db, 1, MODEL, context_bytes=0, label=label, now=NOW)


def _attach(store, folder, session_id, data=b"Example P", **changes):
    with store.read() as db:
        rev = changes["rev"] if "rev" in changes else chat.session(db, session_id).rev
    arguments = {
        "rev": rev,
        "name": "Example P.txt",
        "data": data,
        "mark": "public",
        "replaces": None,
        "accept_private": False,
        "now": NOW,
    }
    return files.attach(store, folder, session_id, **{**arguments, **changes})


def test_stored_bytes_preserves_damaged_file_on_corrupt_bytes(store, folder):
    s = _session(store)
    stored = _attach(store, folder, s.id, b"Example P")
    (folder / "iq-files" / s.id / stored.sha256).write_bytes(b"corrupted")
    with pytest.raises(files.DamagedFile, match="damaged"):
        files.stored_bytes(folder, stored)


def test_stored_bytes_preserves_damaged_file_on_bad_metadata(store, folder):
    s = _session(store)
    stored = _attach(store, folder, s.id, b"Example P")
    bad_sha = files.StoredFile(
        id=stored.id,
        session_id=stored.session_id,
        name=stored.name,
        sha256="not-a-sha256",
        size=stored.size,
        mark=stored.mark,
        replaces=stored.replaces,
        state=stored.state,
    )
    with pytest.raises(files.DamagedFile, match="damaged"):
        files.stored_bytes(folder, bad_sha)


def test_stored_bytes_keeps_plain_oserror_when_missing(store, folder):
    s = _session(store)
    stored = _attach(store, folder, s.id, b"Example P")
    (folder / "iq-files" / s.id / stored.sha256).unlink()
    with pytest.raises(OSError, match="damaged") as raised:
        files.stored_bytes(folder, stored)
    assert not isinstance(raised.value, files.DamagedFile)
    assert str(folder) not in str(raised.value)


def test_attach_prechecks_label_would_rise_before_disk_write(store, folder, monkeypatch):
    s = _session(store, label="public")

    def fail_store(*_args, **_kwargs):
        raise AssertionError("_store_bytes must not be called on pre-check refusal")

    monkeypatch.setattr(files, "_store_bytes", fail_store)
    with pytest.raises(spend.LabelWouldRise):
        _attach(store, folder, s.id, b"Example P", mark="private", accept_private=False)
    assert not (folder / "iq-files").exists()


def test_attach_prechecks_replacement_errors_before_disk_write(store, folder, monkeypatch):
    s = _session(store, label="private")
    first = _attach(store, folder, s.id, b"Example P", mark="private")
    _attach(store, folder, s.id, b"Example Q", mark="private", replaces=first.id)
    private_two = _attach(store, folder, s.id, b"Example R", mark="private")

    def fail_store(*_args, **_kwargs):
        raise AssertionError("_store_bytes must not be called on replacement refusal")

    monkeypatch.setattr(files, "_store_bytes", fail_store)
    with pytest.raises(files.StaleReplacement):
        _attach(store, folder, s.id, b"Example N", mark="private", replaces=first.id)
    with pytest.raises(files.MarkLowered):
        _attach(store, folder, s.id, b"Example N", mark="public", replaces=private_two.id)
    with pytest.raises(chat.Missing):
        _attach(store, folder, s.id, b"Example N", mark="public", replaces=99999)


def test_attach_rechecks_replacement_authoritatively_in_write_lock(store, folder, monkeypatch):
    s = _session(store)
    first = _attach(store, folder, s.id, b"Example P")
    real_store = files._store_bytes

    def race_stale(*args):
        real_store(*args)
        with store.write() as db:
            db.execute("UPDATE files SET state = 'replaced' WHERE id = ?", (first.id,))

    monkeypatch.setattr(files, "_store_bytes", race_stale)
    with pytest.raises(files.StaleReplacement):
        _attach(store, folder, s.id, b"Example N", replaces=first.id)


def test_sweep_continues_when_session_dir_vanishes_before_stat(store, folder, monkeypatch):
    s = _session(store)
    vanishing = folder / "iq-files" / "vanishing-session"
    vanishing.mkdir(parents=True)
    orphan_dir = folder / "iq-files" / s.id
    orphan_dir.mkdir(parents=True)
    sha = hashlib.sha256(b"Example P").hexdigest()
    (orphan_dir / sha).write_bytes(b"Example P")

    real_scandir = os.scandir

    class _Listed:
        def __init__(self, path):
            with real_scandir(path) as it:
                self._entries = list(it)
            if os.fspath(path) == os.fspath(folder / "iq-files"):
                vanishing.rmdir()

        def __enter__(self):
            return iter(self._entries)

        def __exit__(self, *exc):
            return False

    monkeypatch.setattr(files.os, "scandir", _Listed)
    assert files.sweep_unreferenced(store, folder) == 1
    assert not (orphan_dir / sha).exists()


def _aged_session_folder(store, folder):
    s = _session(store)
    place = folder / "iq-files" / s.id
    place.mkdir(parents=True)
    old_part = place / ".stale.part"
    old_part.write_bytes(b"old")
    old_time = os.stat(place).st_mtime - 2 * files._GRACE_SECONDS
    os.utime(old_part, (old_time, old_time))
    os.utime(place, (old_time, old_time))
    return s, place


def test_attach_retries_when_sweep_removes_aged_session_folder(store, folder, monkeypatch):
    s, place = _aged_session_folder(store, folder)
    real_write_temp = files._write_temporary
    calls = 0

    def sweep_before_mkstemp(target_place, data):
        nonlocal calls
        calls += 1
        if calls == 1:
            files.sweep_unreferenced(store, folder)
            assert not target_place.exists()
        return real_write_temp(target_place, data)

    monkeypatch.setattr(files, "_write_temporary", sweep_before_mkstemp)
    stored = _attach(store, folder, s.id, b"Example P")
    assert calls == 2
    assert place.is_dir()
    assert files.stored_bytes(folder, stored) == b"Example P"


def test_attach_retries_when_sweep_removes_folder_before_lstat(store, folder, monkeypatch):
    s, place = _aged_session_folder(store, folder)
    real_require_directory = files._require_directory
    raced = False

    def sweep_before_lstat(path):
        nonlocal raced
        if path == place and not raced:
            raced = True
            files.sweep_unreferenced(store, folder)
            assert not place.exists()
        return real_require_directory(path)

    monkeypatch.setattr(files, "_require_directory", sweep_before_lstat)
    stored = _attach(store, folder, s.id, b"Example P")
    assert raced
    assert place.is_dir()
    assert files.stored_bytes(folder, stored) == b"Example P"


def test_sweep_unreferenced_scrubs_root_stat_oserror(store, folder, monkeypatch):
    root = folder / "iq-files"
    real_is_dir = Path.is_dir

    def deny_root(self):
        if self == root:
            raise PermissionError(13, "Example U", str(root))
        return real_is_dir(self)

    monkeypatch.setattr(Path, "is_dir", deny_root)
    with pytest.raises(OSError) as raised:
        files.sweep_unreferenced(store, folder)
    assert raised.value.errno == 13
    assert str(folder) not in str(raised.value)
    assert "Example U" not in str(raised.value)


def test_sweep_unreferenced_rejects_symlink_root_before_stat(store, folder, monkeypatch):
    target = folder / "target-dir"
    target.mkdir()
    root = folder / "iq-files"
    try:
        root.symlink_to(target, target_is_directory=True)
    except OSError:
        monkeypatch.setattr(Path, "is_symlink", lambda self: self == root)
    real_is_dir = Path.is_dir

    def deny_root(self):
        if self == root:
            raise PermissionError(13, "Example U", str(root))
        return real_is_dir(self)

    monkeypatch.setattr(Path, "is_dir", deny_root)
    assert files.sweep_unreferenced(store, folder) == 0


@pytest.mark.parametrize(
    "name",
    [
        "CON .a.txt",
        "nul  .tar.gz",
        "COM1 .x.pdf",
        "a<b.txt",
        "a>b.txt",
        'a"b.txt',
        "a|b.txt",
        "a?b.txt",
        "a*b.txt",
    ],
)
def test_check_name_rejects_windows_reserved_spaced_stems_and_bad_chars(store, folder, name):
    s = _session(store)
    with pytest.raises(ValueError, match="name"):
        _attach(store, folder, s.id, name=name)
    assert not (folder / "iq-files").exists()


def test_flag_answers_ignores_boolean_file_id_equal_to_one(store, folder):
    s = _session(store)
    first = _attach(store, folder, s.id, b"Example P")
    assert first.id == 1
    with store.write() as db:
        s_one = chat.session(db, s.id)
        _, bool_ans = chat.add_turn(db, s_one, text="Q1", pins=(), raise_private=False, now=NOW)
        bool_cites = json.dumps([{"source": "s", "run": None, "as_of": None, "file_id": True}])
        db.execute(
            "UPDATE messages SET state = 'complete', cites = ? WHERE id = ?",
            (bool_cites, bool_ans.id),
        )
        s_two = chat.session(db, s.id)
        _, int_ans = chat.add_turn(db, s_two, text="Q2", pins=(), raise_private=False, now=NOW)
        int_cites = json.dumps([{"source": "s", "run": None, "as_of": None, "file_id": 1}])
        db.execute(
            "UPDATE messages SET state = 'complete', cites = ? WHERE id = ?",
            (int_cites, int_ans.id),
        )
    _attach(store, folder, s.id, b"Example N", replaces=first.id)
    query = "SELECT flags FROM messages WHERE id = ?"
    with store.read() as db:
        bool_row = db.execute(query, (bool_ans.id,)).fetchone()
        int_row = db.execute(query, (int_ans.id,)).fetchone()
    assert json.loads(bool_row["flags"]) == []
    assert files.REPLACED_FLAG in json.loads(int_row["flags"])
