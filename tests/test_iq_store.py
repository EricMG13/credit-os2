"""Store acceptance examples from IQ slice 0, Task 2."""

import os
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, suppress
from datetime import UTC, datetime
from functools import partial
from threading import Barrier
from unittest.mock import Mock

import pytest

from deploy_workflow.accounts import store as accounts
from deploy_workflow.accounts.store import StoreError
from deploy_workflow.iq import store as iq_store
from deploy_workflow.iq.store import (
    Missing,
    NewInput,
    RevisionConflict,
    Store,
    StoreRefused,
    TopicConflict,
)

NOW = datetime(2025, 10, 2, 9, tzinfo=UTC)
SOURCE, TARGET = "name:Example P", "id:xp"
NOTE, REASON = "Spoke to management", "Wrong issuer"


@pytest.fixture
def path(tmp_path, monkeypatch):
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    tmp_path.chmod(0o700)
    return tmp_path / "iq.db"


@pytest.fixture
def store(path):
    return Store(path.parent)


def _sql(path, statement):
    with closing(sqlite3.connect(path)) as db, db:
        return db.execute(statement).fetchall()


def _add(store, key=SOURCE, author=1, kind="note"):
    text = NOTE if kind == "note" else None
    new = NewInput(kind, author, text, "P1", "2025-06-30", "digest", "public", "public")
    return store.add(key, new, now=NOW)


def _mark(store, run="Q1", author=1):
    date, digest = "2025-09-30", "private-digest"
    return store.add_run_mark(
        run, author, run_as_of=date, run_digest=digest, run_case_kind="private", now=NOW
    )


def _withdraw(store, row, rev=1):
    return store.withdraw(row.id, rev=rev, actor_id=1, reason=REASON, now=NOW)


def _withdraw_mark(store, run="Q1", n=1, rev=1):
    return store.withdraw_run_mark(run, n, rev=rev, actor_id=1, reason=None, now=NOW)


def _move(store, source=1, *, key=TARGET, rev=1, target=None):
    return store.move_inputs(
        source, key, source_rev=rev, target=target, actor_id=3, reason=REASON, now=NOW
    )


def _together(first, second):
    barrier = Barrier(2, timeout=5)

    def run(action):
        barrier.wait()
        try:
            return action()
        except (RevisionConflict, TopicConflict) as error:
            return error

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(run, action) for action in (first, second)]
        return [future.result(timeout=10) for future in futures]


def _trace(monkeypatch, callback):
    connect = sqlite3.connect

    def traced(*args, **kwargs):
        db = connect(*args, **kwargs)
        db.set_trace_callback(callback)
        return db

    monkeypatch.setattr(sqlite3, "connect", traced)


def _refused_and_kept(path, reason):
    original = path.read_bytes(), path.stat().st_mode, set(path.parent.iterdir())
    with pytest.raises(StoreRefused, check=lambda error: error.reason == reason):
        Store(path.parent)
    assert (path.read_bytes(), path.stat().st_mode, set(path.parent.iterdir())) == original


def test_new_file_is_version_1_and_private(path, store):
    assert _sql(path, "SELECT value FROM meta WHERE key = 'schema_version'") == [("2",)]
    if os.name != "nt":
        assert path.stat().st_mode & 0o777 == 0o600


def test_foreign_file_is_refused_and_kept(path):
    _sql(path, "CREATE TABLE x (id INTEGER)")
    path.chmod(0o600)
    _refused_and_kept(path, "not_this_build")


def test_wal_file_with_a_meta_view_is_refused_and_kept(path):
    assert _sql(path, "PRAGMA journal_mode = WAL") == [("wal",)]
    _sql(path, "CREATE VIEW meta AS SELECT key, value FROM missing_table")
    path.chmod(0o600)
    _refused_and_kept(path, "not_this_build")


def test_unknown_version_is_refused_and_kept(path, store):
    assert _sql(path, "PRAGMA journal_mode") == [("wal",)]
    _sql(path, "UPDATE meta SET value = '3' WHERE key = 'schema_version'")
    _refused_and_kept(path, "unknown_version")


@pytest.mark.skipif(os.name == "nt", reason="POSIX permission bits")
def test_folder_open_to_others_is_refused(path):
    path.parent.chmod(0o755)
    with pytest.raises(StoreRefused, check=lambda error: error.reason == "not_private"):
        Store(path.parent)
    assert not path.exists()


@pytest.mark.skipif(os.name == "nt", reason="POSIX permission bits")
def test_file_open_to_others_is_refused_and_kept(path, store):
    path.chmod(0o644)
    _refused_and_kept(path, "not_private")


def test_file_that_is_not_a_database_is_refused_and_kept(path):
    path.write_bytes(b"not a database")
    path.chmod(0o600)
    _refused_and_kept(path, "cannot_open")


def test_a_refusal_is_a_store_error_and_nothing_else_is_wrapped(path, monkeypatch):
    assert issubclass(StoreRefused, StoreError)
    failure = MemoryError("simulated allocation failure")
    monkeypatch.setattr(sqlite3, "connect", Mock(side_effect=failure))
    with pytest.raises(MemoryError, match="simulated allocation failure"):
        Store(path.parent)


def test_a_journal_a_reader_cannot_replay_is_cannot_open(path):
    killed = (  # dies inside a write that spilled to the file: a hot journal remains
        "import os, sqlite3, sys; os.umask(0o077); db = sqlite3.connect(sys.argv[1])\n"
        "db.executescript('PRAGMA cache_size = 2; BEGIN; CREATE TABLE t (x);"
        " INSERT INTO t VALUES (zeroblob(65536))'); os._exit(9)"
    )
    subprocess.run([sys.executable, "-c", killed, str(path)], check=False)
    _refused_and_kept(path, "cannot_open")


def test_a_refusal_keeps_another_connections_write_lock(path):
    claim = "import sqlite3,sys; sqlite3.connect(sys.argv[1], timeout=0).execute('BEGIN IMMEDIATE')"
    with closing(sqlite3.connect(path, isolation_level=None)) as writer:  # no read_bytes() here
        writer.executescript("CREATE TABLE x (id INTEGER); BEGIN IMMEDIATE")
        path.chmod(0o600)
        assert pytest.raises(StoreRefused, Store, path.parent).value.reason == "not_this_build"
        out = subprocess.run([sys.executable, "-c", claim, path], capture_output=True, check=False)
    assert b"database is locked" in out.stderr


def test_failed_schema_creation_can_retry(path, monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(iq_store, "_STATEMENTS", (*iq_store._STATEMENTS, "BROKEN SQL"))
        with pytest.raises(sqlite3.OperationalError, match='near "BROKEN"'):
            Store(path.parent)
    assert _sql(path, "SELECT name FROM sqlite_master") == []
    Store(path.parent)


@pytest.mark.parametrize("initial", ["missing", "zero-byte", "header-only"])
def test_two_openers_finish_an_empty_store(path, initial):
    if initial != "missing":
        path.touch(mode=0o600)
    if initial == "header-only":
        _sql(path, "PRAGMA user_version = 1")
    open_store = partial(Store, path.parent)
    first, second = _together(open_store, open_store)
    assert _add(first)[0].id == 1
    assert second.snapshot(frozenset()) == first.snapshot(frozenset())


def test_withdrawn_is_terminal(store):
    row, _ = _add(store)
    _mark(store)
    withdrawals = ((1, partial(_withdraw, store, row)), ("r1", partial(_withdraw_mark, store)))
    first = tuple(withdraw() for _, withdraw in withdrawals)
    for input_id, withdraw in withdrawals:
        with pytest.raises(RevisionConflict) as caught:
            withdraw(rev=2)
        assert vars(caught.value) == {"input_id": input_id, "rev": 2, "state": "withdrawn"}
    snap = store.snapshot(frozenset({"Q1"}))
    assert (*snap.inputs, *snap.run_marks) == first


def test_invalid_encoding_retains_no_user_text(store):
    row, _ = _add(store)
    _mark(store)
    bad = "Unpaired surrogate\ud800"
    new = NewInput("note", 1, bad, "P1", None, "digest", "public", "public")
    reason = {"actor_id": 1, "reason": bad, "now": NOW}
    actions = (
        partial(store.add, SOURCE, new, now=NOW),
        partial(store.withdraw, row.id, rev=1, **reason),
        partial(store.withdraw_run_mark, "Q1", 1, rev=1, **reason),
        partial(store.move_inputs, 1, TARGET, source_rev=1, target=None, **reason),
    )
    before = store.snapshot(frozenset({"Q1"}))
    for action in actions:
        with pytest.raises(ValueError, match="invalid Unicode") as caught:
            action()
        assert type(caught.value) is ValueError
        assert bad not in caught.value.args and caught.value.__context__ is None
    assert store.snapshot(frozenset({"Q1"})) == before


def test_two_first_writes_and_other_mutations_begin_immediate(store, monkeypatch):
    statements = []
    _trace(monkeypatch, statements.append)
    row, _ = _add(store)
    _withdraw(store, row)
    _move(store)
    _mark(store)
    _withdraw_mark(store)
    writes = [sql for sql in statements if not sql.startswith("PRAGMA ")]
    starts = [0, *(i + 1 for i, sql in enumerate(writes) if sql == "COMMIT")]
    assert len(starts) == 6
    for start in starts[:-1]:
        assert writes[start] == "BEGIN IMMEDIATE" and writes[start + 1].startswith("SELECT ")


def test_first_reviewed_is_created_and_the_second_returns_it(store):
    row, created = _add(store, kind="reviewed")
    assert created is True and (row.id, row.rev) == (1, 1)
    assert _add(store, kind="reviewed") == (row, False)
    assert _add(store, key=TARGET, kind="reviewed") == (row, False)
    snap = store.snapshot(frozenset())
    assert snap.inputs == (row,)
    assert {key: topic.rev for key, topic in snap.topics.items()} == {SOURCE: 1}


def test_withdraw_stale_rev_raises_id_rev_state(store):
    row, _ = _add(store)
    with pytest.raises(RevisionConflict) as caught:
        _withdraw(store, row, rev=0)
    assert (caught.value.input_id, caught.value.rev, caught.value.state) == (1, 1, "published")
    assert store.snapshot(frozenset()).inputs == (row,)


def test_revision_conflict_holds_no_text_or_reason(store):
    row, _ = _add(store)
    _withdraw(store, row)
    with pytest.raises(RevisionConflict) as caught:
        _withdraw(store, row)
    error = caught.value
    assert vars(error) == {"input_id": 1, "rev": 2, "state": "withdrawn"}
    messages = (str(error), repr(error.args))
    assert all(secret not in message for secret in (NOTE, REASON) for message in messages)


def test_two_threads_withdraw_once(store):
    row, _ = _add(store)
    results = _together(lambda: _withdraw(store, row), lambda: _withdraw(store, row))
    errors = [result for result in results if isinstance(result, RevisionConflict)]
    assert len(errors) == 1
    assert (errors[0].input_id, errors[0].rev, errors[0].state) == (1, 2, "withdrawn")
    (saved,) = store.snapshot(frozenset()).inputs
    assert saved in results
    assert (saved.rev, saved.state) == (2, "withdrawn")
    assert (saved.withdrawn_by, saved.withdrawn_reason) == (1, REASON)


def test_two_first_writes_make_one_topic(store):
    _together(lambda: _add(store), lambda: _add(store, author=2))
    snap = store.snapshot(frozenset())
    assert {key: (row.id, row.rev) for key, row in snap.topics.items()} == {SOURCE: (1, 2)}
    assert [(row.id, row.topic_id) for row in snap.inputs] == [(1, 1), (2, 1)]
    assert {row.author_id for row in snap.inputs} == {1, 2}


def test_a_topic_keeps_its_one_key(store, path):
    row, _ = _add(store)
    keys = "SELECT id, key FROM topics ORDER BY id"
    assert _sql(path, keys) == [(1, SOURCE)]
    _withdraw(store, row)
    _move(store)
    assert _sql(path, keys) == [(1, SOURCE), (2, TARGET)]
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        _sql(path, "INSERT INTO topics (kind, key, rev) VALUES ('issuer', 'id:xp', 1)")


def test_move_to_an_issuer_with_no_topic(store):
    _add(store)
    _add(store, author=2)
    dest = _move(store, rev=2)
    snap = store.snapshot(frozenset())
    assert (dest.id, dest.key, dest.rev) == (2, "id:xp", 1)
    assert (snap.topics[SOURCE].id, snap.topics[SOURCE].rev) == (1, 3)
    assert [(row.id, row.topic_id) for row in snap.inputs] == [(1, 2), (2, 2)]


def test_move_into_an_existing_topic(store, path):
    row, _ = _add(store)
    _add(store, author=2)
    _withdraw(store, row)
    _add(store, TARGET)
    dest = _move(store, rev=2, target=(2, 1))
    snap = store.snapshot(frozenset())
    assert (dest.id, dest.rev, snap.topics[SOURCE].rev) == (2, 2, 3)
    assert [(r.id, r.topic_id, r.state, r.rev) for r in snap.inputs] == [
        (1, 2, "withdrawn", 3),
        (2, 2, "published", 2),
        (3, 2, "published", 1),
    ]
    assert _sql(
        path,
        "SELECT from_topic_id, to_topic_id, source_rev, target_rev, actor_id, reason, at, "
        "input_ids FROM topic_moves",
    ) == [(1, 2, 2, 1, 3, REASON, "2025-10-02T09:00:00+00:00", "[1, 2]")]


def test_move_stale_source_rev_is_refused(store, path):
    _add(store)
    before = store.snapshot(frozenset())
    with pytest.raises(TopicConflict) as caught:
        _move(store, rev=0)
    assert (caught.value.source, caught.value.target) == ((1, 1), None)
    assert store.snapshot(frozenset()) == before
    assert _sql(path, "SELECT * FROM topic_moves") == []


@pytest.mark.parametrize("target", [(2, 1), None, (1, 2)])
def test_move_stale_target_is_refused(store, path, target):
    _add(store)
    _add(store, TARGET)
    _add(store, TARGET, author=2)
    before = store.snapshot(frozenset())
    with pytest.raises(TopicConflict) as caught:
        _move(store, target=target)
    assert vars(caught.value) == {"source": (1, 1), "target": (2, 2)}
    assert store.snapshot(frozenset()) == before
    assert _sql(path, "SELECT * FROM topic_moves") == []


def test_two_threads_move_once(store):
    for round_index in range(10):
        source_key = f"run:P{round_index}"
        target_key = f"run:Q{round_index}"
        _add(store, source_key)
        source_id = 2 * round_index + 1
        move = partial(_move, store, source_id, key=target_key)
        results = _together(move, move)
        errors = [result for result in results if isinstance(result, TopicConflict)]
        assert len(errors) == 1
        assert errors[0].source == (source_id, 2)
        assert errors[0].target == (source_id + 1, 1)
        assert store.snapshot(frozenset()).topics[target_key] in results


def test_move_of_an_unknown_topic_is_missing(store):
    with pytest.raises(Missing):
        _move(store, 999)


def test_move_checks_revision_before_emptiness(store):
    _add(store)
    _move(store)
    with pytest.raises(TopicConflict) as caught:
        _move(store, target=(2, 1))
    assert caught.value.source == (1, 2)
    with pytest.raises(Missing):
        _move(store, rev=2, target=(2, 1))
    with pytest.raises(TopicConflict) as caught:
        _move(store, rev=2, target=(2, 0))
    assert caught.value.target == (2, 1)


def test_snapshot_is_one_read_transaction(store, monkeypatch):
    statements = []
    _trace(monkeypatch, statements.append)
    store.snapshot(frozenset({"Q1"}))
    bounds = [sql for sql in statements if sql in {"BEGIN", "COMMIT", "ROLLBACK"}]
    assert bounds == ["BEGIN", "COMMIT"]


def test_snapshot_never_straddles_a_move(store, monkeypatch):
    _add(store)
    _add(store, author=2)
    moves = []

    def trace(sql):
        if sql == "SELECT * FROM inputs ORDER BY id" and not moves:
            moves.append(_move(store, rev=2))

    _trace(monkeypatch, trace)
    before = store.snapshot(frozenset())
    assert len(moves) == 1
    after = store.snapshot(frozenset())
    assert [(item.id, item.topic_id) for item in before.inputs] == [(1, 1), (2, 1)]
    assert {key: topic.rev for key, topic in before.topics.items()} == {SOURCE: 2}
    assert [(item.id, item.topic_id) for item in after.inputs] == [(1, 2), (2, 2)]
    assert (after.topics[SOURCE].rev, after.topics[TARGET].rev) == (3, 1)


def test_reads_issue_no_write_statement(store, monkeypatch):
    _add(store)
    _mark(store)
    statements = []
    _trace(monkeypatch, statements.append)
    store.snapshot(frozenset({"Q1"}))
    writes = {"INSERT", "UPDATE", "DELETE", "CREATE", "REPLACE"}
    assert not writes.intersection(sql.split()[0].upper() for sql in statements)


def test_snapshot_holds_run_marks_of_the_named_runs_only(store):
    _add(store)
    _mark(store, "Q1")
    _mark(store, "N1")
    _mark(store, "U1")
    _withdraw_mark(store, "U1")
    cases = [
        ({"Q1"}, [("Q1", 1, "published")]),
        ({"Q1", "U1"}, [("Q1", 1, "published"), ("U1", 1, "withdrawn")]),
        (set(), []),
        ({"X9"}, []),
    ]
    baseline = store.snapshot(frozenset())
    for runs, expected in cases:
        snap = store.snapshot(frozenset(runs))
        assert [(mark.run_id, mark.n, mark.state) for mark in snap.run_marks] == expected
        assert (snap.topics, snap.inputs) == (baseline.topics, baseline.inputs)
    with pytest.raises(TypeError):
        store.snapshot()


def test_nothing_is_ever_deleted(store, path):
    tables = ("topics", "inputs", "topic_moves", "run_marks")

    def counts():
        return tuple(_sql(path, f"SELECT COUNT(*) FROM {table}")[0][0] for table in tables)

    row, _ = _add(store)
    _mark(store)
    assert counts() == (1, 1, 0, 1)
    _withdraw(store, row)
    _withdraw_mark(store)
    assert counts() == (1, 1, 0, 1)
    _move(store)
    assert counts() == (2, 1, 1, 1)


def test_run_mark_touches_no_other_table(store, path):
    _add(store)

    def public_rows():
        tables = ("topics", "inputs", "topic_moves", "sqlite_sequence")
        return tuple(_sql(path, f"SELECT * FROM {table}") for table in tables)

    before = public_rows()
    _mark(store)
    assert public_rows() == before
    _withdraw_mark(store)
    assert public_rows() == before


def test_run_mark_numbers_count_within_the_run(store):
    assert _mark(store)[0].n == 1
    assert _mark(store, author=2)[0].n == 2
    assert _mark(store, "N1")[0].n == 1


def test_first_run_mark_is_created_and_the_second_returns_it(store):
    row, created = _mark(store)
    assert created is True and (row.n, row.rev) == (1, 1)
    assert _mark(store) == (row, False)
    assert store.snapshot(frozenset({"Q1"})).run_marks == (row,)


def test_withdraw_run_mark_stale_rev_and_unknown(store):
    row, _ = _mark(store)
    with pytest.raises(RevisionConflict) as caught:
        _withdraw_mark(store, rev=0)
    assert (caught.value.input_id, caught.value.rev, caught.value.state) == ("r1", 1, "published")
    for run, n in (("Q1", 9), ("P2", 1)):
        with pytest.raises(Missing):
            _withdraw_mark(store, run, n)
    assert store.snapshot(frozenset({"Q1"})).run_marks == (row,)


def test_input_ids_do_not_depend_on_run_marks(store, tmp_path):
    other = tmp_path / "other"
    other.mkdir(mode=0o700)
    _mark(store)
    _mark(store, author=2)
    _mark(store, "N1")
    assert _add(store)[0].id == _add(Store(other))[0].id == 1


@pytest.mark.skipif(os.name == "nt", reason="POSIX permission bits")
def test_relative_folder_is_not_private(path, monkeypatch):
    monkeypatch.chdir(path.parent)
    with pytest.raises(StoreRefused, check=lambda error: error.reason == "not_private"):
        Store(type(path)("."))


@pytest.mark.skipif(os.name == "nt", reason="POSIX permission bits")
def test_symlinked_folder_is_not_private(path, tmp_path_factory):
    link = tmp_path_factory.mktemp("links") / "link"
    link.symlink_to(path.parent, target_is_directory=True)
    with pytest.raises(StoreRefused, check=lambda error: error.reason == "not_private"):
        Store(link)
    assert not path.exists()


def test_version_1_with_another_hash_is_not_this_build(path, store):
    _sql(path, "UPDATE meta SET value = 'other' WHERE key = 'schema_hash'")
    _refused_and_kept(path, "not_this_build")


def test_last_surrogate_is_refused(store):
    new = NewInput("note", 1, "a\udfff", "P1", None, "digest", None, "public")
    with pytest.raises(ValueError, match="invalid Unicode"):
        store.add(SOURCE, new, now=NOW)


@pytest.mark.skipif(os.name == "nt", reason="POSIX permission bits")
@pytest.mark.parametrize("end", ["-wal", "-shm"])
def test_a_lone_sidecar_opens_read_only_first(path, store, end, monkeypatch):
    path.with_name(f"{path.name}{end}").touch(mode=0o600)
    seen = []
    connect = sqlite3.connect

    def traced(*args, **kwargs):
        seen.append(args[0])
        return connect(*args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", traced)
    with suppress(StoreRefused):
        Store(path.parent)
    assert seen and seen[0].endswith("mode=ro")


@pytest.mark.skipif(os.name == "nt", reason="POSIX permission bits")
def test_acl_on_store_file_is_not_private(path, store, monkeypatch):
    monkeypatch.setattr(
        accounts, "_has_acl", lambda target, *, follow_symlinks=True: target == path
    )
    with pytest.raises(StoreRefused, check=lambda error: error.reason == "not_private"):
        Store(path.parent)
