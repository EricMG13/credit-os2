"""Acceptance examples for attached files in the IQ chat store."""

import hashlib
import json
import os
import stat
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime
from threading import Barrier

import pytest

from deploy_workflow.iq import chat, files, spend
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.store import Store

NOW = datetime(2026, 12, 17, 9, tzinfo=UTC)
MODEL = "copilot-luna-xhigh"
WAIT = 5
ROUNDS = 100


class Dropped(BaseException):
    """Stands for the process dropping right after the commit."""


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


def _rev(store, session_id):
    with store.read() as db:
        return chat.session(db, session_id).rev


def _attach(store, folder, session_id, data=b"Example P", **changes):
    arguments = {
        "rev": _rev(store, session_id),
        "name": "Example P.txt",
        "data": data,
        "mark": "public",
        "replaces": None,
        "accept_private": False,
        "now": NOW,
    }
    return files.attach(store, folder, session_id, **{**arguments, **changes})


def _rows(store, session_id):
    with store.read() as db:
        return files.files_of(db, session_id)


def _on_disk(folder):
    root = folder / "iq-files"
    if not root.exists():
        return []
    return sorted(p for p in root.rglob("*") if p.is_file())


def _answer(store, session_id, *file_ids):
    with store.write() as db:
        s = chat.session(db, session_id)
        _, answer = chat.add_turn(db, s, text="Q", pins=(), raise_private=False, now=NOW)
        cites = [{"source": "s", "run": None, "as_of": None, "file_id": n} for n in file_ids]
        db.execute(
            "UPDATE messages SET state = 'complete', cites = ? WHERE id = ?",
            (json.dumps(cites), answer.id),
        )
    return answer.id


def _flags(store, message_id):
    with store.read() as db:
        row = db.execute("SELECT flags FROM messages WHERE id = ?", (message_id,)).fetchone()
    return json.loads(row["flags"])


def _notices(store, session_id, body=None):
    with store.read() as db:
        rows = db.execute(
            "SELECT body FROM events WHERE session_id = ? AND kind = 'notice'", (session_id,)
        ).fetchall()
    return [row["body"] for row in rows if body is None or row["body"] == body]


@contextmanager
def _around_commit(store, before=None, after=None):
    real = store.write

    @contextmanager
    def write():
        with real() as db:
            yield db
            if before is not None:
                before()
        if after is not None:
            after()

    store.write = write
    try:
        yield
    finally:
        del store.write


@pytest.mark.parametrize("mark", [None, "", "secret"])
def test_1a_8_a_file_with_no_mark_stores_nothing(store, folder, mark):
    s = _session(store)
    with pytest.raises(files.Unmarked):
        _attach(store, folder, s.id, mark=mark)
    assert _rows(store, s.id) == ()
    assert _on_disk(folder) == []


def test_a_public_file_on_a_public_session(store, folder):
    s = _session(store)
    stored = _attach(store, folder, s.id, b"Example P")
    sha = hashlib.sha256(b"Example P").hexdigest()
    path = folder / "iq-files" / s.id / sha
    assert path.read_bytes() == b"Example P"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    assert stat.S_IMODE(path.parent.parent.stat().st_mode) == 0o700
    assert (stored.sha256, stored.size, stored.mark, stored.state) == (
        sha,
        len(b"Example P"),
        "public",
        "attached",
    )
    assert _rows(store, s.id) == (stored,)
    assert _rev(store, s.id) == s.rev + 1
    assert files.stored_bytes(folder, stored) == b"Example P"


def test_a_private_mark_on_a_public_session_needs_the_accept(store, folder):
    s = _session(store)
    with pytest.raises(spend.LabelWouldRise):
        _attach(store, folder, s.id, mark="private")
    assert _rows(store, s.id) == ()
    with store.read() as db:
        assert chat.session(db, s.id).label == "public"
        assert chat.session(db, s.id).rev == s.rev
    stored = _attach(store, folder, s.id, mark="private", accept_private=True)
    assert _rows(store, s.id) == (stored,)
    with store.read() as db:
        after = chat.session(db, s.id)
    assert (after.label, after.rev) == ("private", s.rev + 1)
    assert _notices(store, s.id, "This chat is now private.") == ["This chat is now private."]


def test_a_stale_rev_stores_no_row(store, folder):
    s = _session(store)
    with pytest.raises(chat.RevConflict):
        _attach(store, folder, s.id, rev=s.rev + 5)
    assert _rows(store, s.id) == ()
    assert [p for p in _on_disk(folder) if p.name.endswith(".part")] == []
    assert _rev(store, s.id) == s.rev


def test_a_replacement_flags_the_answers_that_cited_it(store, folder):
    s = _session(store)
    first = _attach(store, folder, s.id, b"Example P")
    other = _attach(store, folder, s.id, b"Example Q", name="Example Q.txt")
    cited = _answer(store, s.id, first.id)
    elsewhere = _answer(store, s.id, other.id)
    second = _attach(store, folder, s.id, b"Example N", replaces=first.id)
    by_id = {row.id: row for row in _rows(store, s.id)}
    assert by_id[first.id].state == "replaced"
    assert by_id[second.id].replaces == first.id
    assert by_id[second.id].state == "attached"
    assert by_id[other.id].state == "attached"
    assert files.REPLACED_FLAG in _flags(store, cited)
    assert _flags(store, elsewhere) == []
    assert len(_notices(store, s.id)) == 1


def test_a_cross_session_replacement_is_refused(store, folder):
    mine, theirs = _session(store), _session(store)
    foreign = _attach(store, folder, theirs.id, b"Example Q")
    with pytest.raises(chat.Missing):
        _attach(store, folder, mine.id, b"Example N", replaces=foreign.id)
    assert _rows(store, mine.id) == ()
    assert _rows(store, theirs.id) == (foreign,)


def test_a_stale_replacement_is_refused(store, folder):
    s = _session(store)
    first = _attach(store, folder, s.id, b"Example P")
    _attach(store, folder, s.id, b"Example Q", replaces=first.id)
    before = _rows(store, s.id)
    with pytest.raises(files.StaleReplacement):
        _attach(store, folder, s.id, b"Example N", replaces=first.id)
    assert _rows(store, s.id) == before


def test_overlapping_replacements(store, folder):
    for _ in range(ROUNDS):
        s = _session(store)
        first = _attach(store, folder, s.id, b"Example P")
        rev = _rev(store, s.id)
        barrier = Barrier(2, timeout=WAIT)

        def replace(data, s=s, first=first, rev=rev, barrier=barrier):
            barrier.wait()
            try:
                return _attach(store, folder, s.id, data, rev=rev, replaces=first.id)
            except chat.RevConflict as error:
                return error

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(replace, (b"Example Q", b"Example N")))
        assert sum(isinstance(r, files.StoredFile) for r in results) == 1
        assert sum(isinstance(r, chat.RevConflict) for r in results) == 1
        rows = _rows(store, s.id)
        assert [r.state for r in rows].count("replaced") == 1
        assert len(rows) == 2 + 0 and [r.replaces for r in rows].count(first.id) == 1


def test_a_mark_is_never_lowered(store, folder):
    s = _session(store, label="private")
    first = _attach(store, folder, s.id, b"Example P", mark="private")
    with pytest.raises(files.MarkLowered):
        _attach(store, folder, s.id, b"Example Q", mark="public", replaces=first.id)
    assert _rows(store, s.id) == (first,)


def test_the_bytes_are_in_place_before_the_row_commits(store, folder):
    s = _session(store)
    seen = []
    sha = hashlib.sha256(b"Example P").hexdigest()

    def record():
        path = folder / "iq-files" / s.id / sha
        seen.append(path.read_bytes() if path.exists() else None)

    with _around_commit(store, before=record):
        _attach(store, folder, s.id, b"Example P")
    assert seen == [b"Example P"]


def test_interrupted_after_the_rename_and_before_the_commit(store, folder):
    s = _session(store)

    def fail():
        raise RuntimeError

    with _around_commit(store, before=fail), pytest.raises(RuntimeError):
        _attach(store, folder, s.id, b"Example P")
    assert _rows(store, s.id) == ()
    sha = hashlib.sha256(b"Example P").hexdigest()
    path = folder / "iq-files" / s.id / sha
    assert path.read_bytes() == b"Example P"
    assert files.sweep_unreferenced(store, folder) == 1
    assert _on_disk(folder) == []


def test_interrupted_after_the_commit(store, folder):
    s = _session(store)

    def drop():
        raise Dropped

    with _around_commit(store, after=drop), pytest.raises(Dropped):
        _attach(store, folder, s.id, b"Example P")
    (row,) = _rows(store, s.id)
    assert files.stored_bytes(folder, row) == b"Example P"
    assert files.sweep_unreferenced(store, folder) == 0
    assert files.stored_bytes(folder, row) == b"Example P"


def test_a_rename_failure_stores_nothing(store, folder, monkeypatch):
    s = _session(store)

    def refuse(*_):
        raise OSError(5, "Example U disk")

    monkeypatch.setattr(os, "replace", refuse)
    with pytest.raises(OSError, match="could not be stored") as raised:
        _attach(store, folder, s.id, b"Example P")
    assert "Example U" not in str(raised.value)
    assert _rows(store, s.id) == ()
    assert _on_disk(folder) == []


def test_the_same_bytes_twice_share_one_file(store, folder):
    s = _session(store)
    one = _attach(store, folder, s.id, b"Example P")
    two = _attach(store, folder, s.id, b"Example P", replaces=one.id)
    assert one.sha256 == two.sha256
    assert len(_rows(store, s.id)) == 2
    assert len(_on_disk(folder)) == 1
    assert files.sweep_unreferenced(store, folder) == 0
    with store.write() as db:
        db.execute("UPDATE files SET state = 'replaced' WHERE id = ?", (two.id,))
    assert files.sweep_unreferenced(store, folder) == 0
    assert len(_on_disk(folder)) == 1


def test_sweep_removes_temporary_files(store, folder):
    s = _session(store)
    stored = _attach(store, folder, s.id, b"Example P")
    leftover = folder / "iq-files" / s.id / ".killed.part"
    leftover.write_bytes(b"Example Q")
    assert files.sweep_unreferenced(store, folder) == 1
    assert not leftover.exists()
    assert files.stored_bytes(folder, stored) == b"Example P"


@pytest.mark.parametrize(
    "name",
    [
        "../x",
        "a/b",
        "a\x00b",
        "a\nb",
        "a\x1fb",
        "..",
        "",
        "a\x85b.txt",
        "a\u2028b.txt",
        "a\u202eb.txt",
        "a .txt",
        "a.",
        " x",
        "a.txt ",
    ],
)
def test_a_file_name_cannot_leave_the_folder(store, folder, name):
    s = _session(store)
    with pytest.raises(ValueError, match="name"):
        _attach(store, folder, s.id, name=name)
    assert _rows(store, s.id) == ()
    assert _on_disk(folder) == []


def test_a_file_over_the_limit_is_refused(store, folder):
    s = _session(store)
    with pytest.raises(ValueError, match="limit"):
        _attach(store, folder, s.id, b"x" * (files.MAX_BYTES + 1))
    assert _rows(store, s.id) == ()
    assert _on_disk(folder) == []
    assert _attach(store, folder, s.id, b"x" * files.MAX_BYTES).size == files.MAX_BYTES


def _spoil_sweep(monkeypatch, error):
    def refuse(*_):
        raise error

    monkeypatch.setattr(os, "unlink", refuse)


def test_the_sweeps_errors_carry_no_path(store, folder, monkeypatch):
    s = _session(store)
    sha = hashlib.sha256(b"Example P").hexdigest()
    (folder / "iq-files" / s.id).mkdir(parents=True)
    (folder / "iq-files" / s.id / sha).write_bytes(b"Example P")
    where = str(folder / "iq-files" / s.id / sha)
    _spoil_sweep(monkeypatch, PermissionError(13, "Example U", where))
    with pytest.raises(OSError) as raised:
        files.sweep_unreferenced(store, folder)
    text = str(raised.value) + repr(raised.value.args)
    assert raised.value.errno == 13
    for secret in (s.id, sha, str(folder), "Example U"):
        assert secret not in text


def test_a_file_already_gone_is_not_counted_or_raised(store, folder, monkeypatch):
    s = _session(store)
    sha = hashlib.sha256(b"Example P").hexdigest()
    (folder / "iq-files" / s.id).mkdir(parents=True)
    (folder / "iq-files" / s.id / sha).write_bytes(b"Example P")
    _spoil_sweep(monkeypatch, FileNotFoundError(2, "Example U", "x"))
    assert files.sweep_unreferenced(store, folder) == 0


def test_a_sweep_between_the_rename_and_the_row_stores_no_row(store, folder, monkeypatch):
    s = _session(store)
    real = files._store_bytes

    def store_then_sweep(*arguments):
        real(*arguments)
        files.sweep_unreferenced(store, folder)

    monkeypatch.setattr(files, "_store_bytes", store_then_sweep)
    with pytest.raises(OSError, match="could not be stored"):
        _attach(store, folder, s.id, b"Example P")
    assert _rows(store, s.id) == ()
    assert _on_disk(folder) == []


def test_the_sweep_holds_the_write_lock(store, folder):
    s = _session(store)
    _attach(store, folder, s.id, b"Example P")
    held = []
    real = store.write

    @contextmanager
    def write():
        held.append(True)
        with real() as db:
            yield db

    store.write = write
    try:
        files.sweep_unreferenced(store, folder)
    finally:
        del store.write
    assert held == [True]


@pytest.mark.parametrize(
    "changes", [{"replaces": "1"}, {"accept_private": "false"}, {"rev": True}, {"replaces": True}]
)
def test_a_wrong_type_stores_nothing(store, folder, changes):
    s = _session(store)
    with pytest.raises(TypeError):
        _attach(store, folder, s.id, **changes)
    assert _rows(store, s.id) == ()
    assert _on_disk(folder) == []


def test_the_sweep_removes_an_empty_session_folder(store, folder):
    with pytest.raises(chat.Missing):
        files.attach(
            store,
            folder,
            "unknown-session",
            rev=1,
            name="Example P.txt",
            data=b"Example P",
            mark="public",
            replaces=None,
            accept_private=False,
            now=NOW,
        )
    assert len(_on_disk(folder)) == 1
    assert files.sweep_unreferenced(store, folder) == 1
    assert _on_disk(folder) == []
    assert not (folder / "iq-files" / "unknown-session").exists()
