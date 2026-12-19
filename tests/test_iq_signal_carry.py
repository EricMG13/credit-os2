"""Frozen acceptance examples for IQ's retained Signal permissions."""

from __future__ import annotations

import inspect
import logging
import sqlite3
from collections.abc import Callable
from contextlib import closing
from dataclasses import MISSING, fields, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from iq_1b_fixtures import iq_db, sid

from deploy_workflow.iq import signal_carry as carry
from deploy_workflow.signal import ai_ledger, store

NOW = datetime(2026, 12, 17, 9, tzinfo=UTC)
CAUSE = "a source is no longer permitted"
URL = "https://news.example.test/example-p"
OTHER_URL = "https://news.example.test/example-q"
SESSION = carry.Holder("session", sid(1))


def _admit(db: sqlite3.Connection, url: str = URL) -> carry.Carried:
    source_id = store.propose_source(db, "Example P", "news", url, "owner")
    store.set_source_state(db, source_id, "approved")
    row = store.set_source_policy(db, source_id, ai_permitted=True)
    source = ai_ledger.AdmittedSource(
        source_id, "news", url, False, row["ai_epoch"], row["excerpt_epoch"]
    )
    return carry.from_admitted(source, ai_ledger.store_id(db))


def _revoke(db: sqlite3.Connection, source: carry.Carried) -> None:
    store.set_source_policy(db, source.source_id, ai_permitted=False)


def _db_path(root: Path) -> Path:
    return root / "signal" / "signal.db"


def test_carry_and_carried_round_trip(tmp_path: Path) -> None:
    with closing(store.open_db(tmp_path)) as signal, iq_db() as db:
        a, b = _admit(signal), _admit(signal, OTHER_URL)
        admitted = ai_ledger.AdmittedSource(a.source_id, "news", URL, False, 1, 1)
        assert carry.from_admitted(admitted, ai_ledger.store_id(signal)).admitted() == admitted
        draft = carry.Holder("draft", 2)
        carry.carry(db, SESSION, (b, a, b), now=NOW)
        carry.carry(db, draft, (a,), now=NOW)
        carry.carry(db, SESSION, (a,), now=NOW)
        assert carry.carried(db, (draft, SESSION)) == (b, a)
        assert carry.carried(db, (draft,)) == (a,)
        assert db.execute("SELECT count(*) FROM signal_carry").fetchone()[0] == 3
        db.rollback()
        assert carry.carried(db, (draft, SESSION)) == ()


def test_from_admitted_rejects_a_wrong_type_source_with_type_error(tmp_path: Path) -> None:
    bad: Any = "not an admitted source"
    with (
        closing(store.open_db(tmp_path)) as signal,
        pytest.raises(Exception, match="invalid Signal source record") as exc,
    ):
        carry.from_admitted(bad, ai_ledger.store_id(signal))
    assert type(exc.value) is TypeError


def test_store_id_is_required_and_16_hex() -> None:
    bad_ids: tuple[Any, ...] = ("", "a" * 15, "A" * 16, None, 123)
    for bad in bad_ids:
        with pytest.raises(ValueError):
            carry.Carried(1, "news", URL, False, 0, 0, bad)
    with iq_db() as db:
        for bad in (None, "x"):
            with pytest.raises(sqlite3.IntegrityError):
                db.execute(
                    "INSERT INTO signal_carry VALUES ('session',?,1,'news',?,0,0,0,?,?)",
                    (sid(1), URL, bad, NOW.isoformat()),
                )


def test_a_tool_result_must_state_its_sources() -> None:
    assert all(
        f.default is MISSING and f.default_factory is MISSING for f in fields(carry.ToolResult)
    )
    constructor: Any = carry.ToolResult
    with pytest.raises(TypeError):
        constructor("public", "answer")
    with pytest.raises(TypeError):
        constructor("public", "answer", ())


def test_1b_4_revoked_ai_permission_refuses_the_next_send(tmp_path: Path) -> None:
    with closing(store.open_db(tmp_path)) as db:
        source = _admit(db)
        carry.before_send(tmp_path, (source,))
        _revoke(db, source)
        with pytest.raises(carry.NoLongerPermitted) as refused:
            carry.before_send(tmp_path, (source,))
        assert refused.value.confirmed is True
        assert str(refused.value) == CAUSE


def test_regrant_pause_and_removal_refuse(tmp_path: Path) -> None:
    with closing(store.open_db(tmp_path)) as db:
        source = _admit(db)
        _revoke(db, source)
        live = store.set_source_policy(db, source.source_id, ai_permitted=True)
        assert live["ai_epoch"] == source.ai_epoch + 1
        with pytest.raises(carry.NoLongerPermitted):
            carry.before_send(tmp_path, (source,))
        refreshed = replace(source, ai_epoch=live["ai_epoch"])
        carry.before_send(tmp_path, (refreshed,))
        store.set_source_state(db, source.source_id, "paused")
        with pytest.raises(carry.NoLongerPermitted):
            carry.before_send(tmp_path, (refreshed,))
        store.set_source_state(db, source.source_id, "approved")
        carry.before_send(tmp_path, (refreshed,))
        store.remove_source(db, source.source_id, with_stories=True)
        with pytest.raises(carry.NoLongerPermitted):
            carry.before_send(tmp_path, (refreshed,))


def test_excerpt_epoch_counts_only_when_the_excerpt_was_used(tmp_path: Path) -> None:
    with closing(store.open_db(tmp_path)) as db:
        source = _admit(db)
        used = replace(source, used_excerpt=True)
        carry.before_send(tmp_path, (used,))
        store.set_source_policy(db, source.source_id, shared_excerpt_permitted=False)
        live = store.set_source_policy(db, source.source_id, shared_excerpt_permitted=True)
        assert live["excerpt_epoch"] == source.excerpt_epoch + 1
        with pytest.raises(carry.NoLongerPermitted):
            carry.before_send(tmp_path, (used,))
        carry.before_send(tmp_path, (source,))


def _verify_trace(
    monkeypatch: pytest.MonkeyPatch,
) -> list[tuple[str | None, tuple[ai_ledger.AdmittedSource, ...]]]:
    trace: list[tuple[str | None, tuple[ai_ledger.AdmittedSource, ...]]] = []
    real = ai_ledger.verify_sources

    def record(
        db: sqlite3.Connection, expected: str | None, sources: tuple[ai_ledger.AdmittedSource, ...]
    ) -> None:
        trace.append((expected, sources))
        real(db, expected, sources)

    monkeypatch.setattr(ai_ledger, "verify_sources", record)
    return trace


def test_check_never_passes_none_as_expected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with closing(store.open_db(tmp_path)) as db:
        expected = ai_ledger.store_id(db)
        source = _admit(db)
    trace = _verify_trace(monkeypatch)
    carry.before_send(tmp_path, (source,))
    admitted = ai_ledger.AdmittedSource(source.source_id, "news", URL, False, 1, 1)
    assert trace == [(expected, (admitted,))]
    assert "expected" not in inspect.signature(carry.check).parameters


def test_check_rejects_invalid_sources_before_verifying(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with closing(store.open_db(tmp_path)) as db:
        source = _admit(db)
    object.__setattr__(source, "store_id", None)
    trace = _verify_trace(monkeypatch)
    statements: list[str] = []
    with closing(carry.open_signal_ro(tmp_path)) as reader:
        reader.set_trace_callback(statements.append)
        for invalid in (source, ()):
            sources: Any = (invalid,)
            with pytest.raises(ValueError):
                carry.check(reader, sources)
        assert not reader.in_transaction
    assert trace == []
    assert statements == []


def test_mixed_stores_are_grouped_by_stored_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    roots = (tmp_path / "first", tmp_path / "second")
    with closing(store.open_db(roots[0])) as first, closing(store.open_db(roots[1])) as second:
        expected = {URL: ai_ledger.store_id(first), OTHER_URL: ai_ledger.store_id(second)}
        a, b = _admit(first), _admit(second, OTHER_URL)
    assert expected[URL] != expected[OTHER_URL]
    trace = _verify_trace(monkeypatch)
    for sources in ((a, b), (b, a)):
        trace.clear()
        with pytest.raises(carry.NoLongerPermitted) as refused:
            carry.before_send(roots[0], sources)
        assert refused.value.confirmed is True
        assert trace
        for store_id, group in trace:
            assert group
            assert {expected[src.source_url] for src in group} == {store_id}


def test_a_check_reads_one_permission_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with closing(store.open_db(tmp_path)) as setup:
        a, b = _admit(setup), _admit(setup, OTHER_URL)
        store.set_source_state(setup, b.source_id, "paused")
    real = ai_ledger.source_entitled
    seen: list[tuple[int, bool]] = []
    wrote = False
    with closing(sqlite3.connect(_db_path(tmp_path), timeout=0)) as writer:
        writer.row_factory = sqlite3.Row

        def swap(
            db: sqlite3.Connection,
            live: str | None,
            expected: str | None,
            src: ai_ledger.AdmittedSource,
        ) -> bool:
            nonlocal wrote
            permitted = real(db, live, expected, src)
            seen.append((src.source_id, permitted))
            if src.source_id == a.source_id:
                try:
                    store.set_source_state(writer, a.source_id, "paused")
                    store.set_source_state(writer, b.source_id, "approved")
                except sqlite3.OperationalError:
                    pass
                else:
                    wrote = True
            return permitted

        with closing(carry.open_signal_ro(tmp_path)) as reader:
            carry.check(reader, (a,))
            assert not reader.in_transaction
            with monkeypatch.context() as patch:
                patch.setattr(ai_ledger, "source_entitled", swap)
                with pytest.raises(carry.NoLongerPermitted):
                    carry.check(reader, (a, b))
            assert seen == [(a.source_id, True), (b.source_id, False)]
            assert not reader.in_transaction
            if wrote:
                states = writer.execute("SELECT state FROM sources ORDER BY id")
                assert [row["state"] for row in states] == ["paused", "approved"]

            def fail_read(db: sqlite3.Connection, *_: object) -> None:
                db.execute("SELECT * FROM absent_table")

            monkeypatch.setattr(ai_ledger, "verify_sources", fail_read)
            with pytest.raises(sqlite3.OperationalError):
                carry.check(reader, (a,))
            assert not reader.in_transaction


def test_sg_2_replaced_store_with_equal_rows_refuses(tmp_path: Path) -> None:
    original, replacement = tmp_path / "original", tmp_path / "replacement"
    with closing(store.open_db(original)) as old, closing(store.open_db(replacement)) as new:
        source, another = _admit(old), _admit(new)
        sql = (
            "SELECT id, kind, url, state, ai_permitted, shared_excerpt_permitted,"
            " ai_epoch, excerpt_epoch FROM sources"
        )
        assert old.execute(sql).fetchall() == new.execute(sql).fetchall()
        assert source.admitted() == another.admitted()
        assert source.store_id != another.store_id
    carry.before_send(original, (source,))
    _db_path(replacement).replace(_db_path(original))
    with pytest.raises(carry.NoLongerPermitted) as refused:
        carry.before_send(original, (source,))
    assert refused.value.confirmed is True
    assert carry.before_release(original, (source,)) == carry.Withhold(CAUSE, True)


def test_a_store_that_cannot_vouch_refuses(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    root = tmp_path / "missing"
    source = carry.Carried(1, "news", URL, False, 0, 0, "0123456789abcdef")
    with pytest.raises(carry.NoLongerPermitted) as missing:
        carry.before_send(root, (source,))
    assert missing.value.confirmed is False
    assert not (root / "signal").exists()
    assert not _db_path(root).exists()

    with closing(store.open_db(tmp_path)) as db:
        source = _admit(db)
    with closing(sqlite3.connect(_db_path(tmp_path))) as db, db:
        db.execute("DELETE FROM meta WHERE key = 'store_id'")
    with pytest.raises(carry.NoLongerPermitted) as absent_id:
        carry.before_send(tmp_path, (source,))
    assert absent_id.value.confirmed is True
    assert carry.before_release(tmp_path, (source,)) == carry.Withhold(CAUSE, True)

    _db_path(tmp_path).write_bytes(b"not a database")
    with pytest.raises(carry.NoLongerPermitted) as broken:
        carry.before_send(tmp_path, (source,))
    assert broken.value.confirmed is False
    assert len(caplog.records) == 1
    assert caplog.records[0].levelno == logging.ERROR
    assert URL not in caplog.text


@pytest.mark.parametrize("loop", [False, True], ids=["parent-file", "symlink-loop"])
def test_unreadable_store_paths_are_refused(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, *, loop: bool
) -> None:
    source = carry.Carried(1, "news", URL, False, 0, 0, "0123456789abcdef")
    path = _db_path(tmp_path)
    if loop:
        path.parent.mkdir()
        path.symlink_to(path.name)
    else:
        path.parent.write_bytes(b"not a directory")
    with pytest.raises(carry.NoLongerPermitted) as refused:
        carry.before_send(tmp_path, (source,))
    assert refused.value.confirmed is False
    assert refused.value.args == (CAUSE,)
    assert refused.value.__suppress_context__ is True
    assert carry.before_release(tmp_path, (source,)) == carry.Withhold(CAUSE, False)
    assert [record.levelno for record in caplog.records] == [logging.ERROR, logging.ERROR]
    assert str(tmp_path) not in caplog.text


def test_no_record_reads_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def unexpected(_root: Path) -> sqlite3.Connection:
        pytest.fail("the Signal store was opened for an empty check")

    monkeypatch.setattr(carry, "open_signal_ro", unexpected)
    carry.before_send(tmp_path, ())
    assert carry.before_release(tmp_path, ()) == carry.Release()
    assert list(tmp_path.iterdir()) == []


def test_a_cleanly_closed_store_is_still_read(tmp_path: Path) -> None:
    with closing(store.open_db(tmp_path)) as db:
        source = _admit(db)
    assert sorted(p.name for p in _db_path(tmp_path).parent.glob("signal.db*")) == ["signal.db"]
    carry.before_send(tmp_path, (source,))
    with closing(store.open_db(tmp_path)) as db:
        _revoke(db, source)
    assert sorted(p.name for p in _db_path(tmp_path).parent.glob("signal.db*")) == ["signal.db"]
    with pytest.raises(carry.NoLongerPermitted) as refused:
        carry.before_send(tmp_path, (source,))
    assert refused.value.confirmed is True


def test_sg_1_revoked_before_release_is_withheld(tmp_path: Path) -> None:
    released: list[str] = []
    with closing(store.open_db(tmp_path)) as signal, iq_db() as db:
        carry.carry(db, SESSION, (_admit(signal),), now=NOW)
        db.commit()
        sources = carry.carried(db, (SESSION,))
        carry.before_send(tmp_path, sources)
        _revoke(signal, sources[0])
        decision = carry.before_release(tmp_path, sources)
        if isinstance(decision, carry.Release):
            released.append("Example P covenant")
        assert decision == carry.Withhold(CAUSE, True)
        assert released == []
        with pytest.raises(carry.NoLongerPermitted):
            carry.before_send(tmp_path, sources)


def test_before_release_covers_the_tools_new_sources(tmp_path: Path) -> None:
    with closing(store.open_db(tmp_path)) as signal, iq_db() as db:
        a, b = _admit(signal), _admit(signal, OTHER_URL)
        carry.carry(db, SESSION, (a,), now=NOW)
        db.commit()
        carry.carry(db, SESSION, (b,), now=NOW)
        db.commit()
        records = carry.carried(db, (SESSION,))
        assert records == (a, b)
        assert carry.before_release(tmp_path, records) == carry.Release()
        _revoke(signal, b)
        assert carry.before_release(tmp_path, (a,)) == carry.Release()
        assert carry.before_release(tmp_path, records) == carry.Withhold(CAUSE, True)


def test_message_and_draft_holders_inherit_the_sessions_records(tmp_path: Path) -> None:
    with closing(store.open_db(tmp_path)) as signal, iq_db() as db:
        a, b = _admit(signal), _admit(signal, OTHER_URL)
        carry.carry(db, SESSION, (a, b), now=NOW)
        message = carry.Holder("message", 1)
        draft = carry.Holder("draft", 1)
        later = carry.Holder("message", 2)
        for holder in (message, draft, later):
            assert carry.copy(db, SESSION, holder, now=NOW) == 2
            assert carry.carried(db, (holder,)) == (a, b)
        _revoke(signal, b)
        with pytest.raises(carry.NoLongerPermitted):
            carry.before_send(tmp_path, carry.carried(db, (draft,)))


def test_1b_5_records_survive_a_restart(tmp_path: Path) -> None:
    path = tmp_path / "iq.db"
    with closing(store.open_db(tmp_path)) as signal, iq_db(path) as db:
        source = _admit(signal)
        carry.carry(db, SESSION, (source,), now=NOW)
        db.commit()
    with closing(store.open_db(tmp_path)) as signal, closing(sqlite3.connect(path)) as db:
        records = carry.carried(db, (SESSION,))
        assert records == (source,)
        carry.before_send(tmp_path, records)
        _revoke(signal, source)
        with pytest.raises(carry.NoLongerPermitted):
            carry.before_send(tmp_path, records)


def test_1b_6_a_fork_made_earlier_is_refused(tmp_path: Path) -> None:
    fork = carry.Holder("session", sid(2))
    with closing(store.open_db(tmp_path)) as signal, iq_db() as db:
        source = _admit(signal)
        carry.carry(db, SESSION, (source,), now=NOW)
        assert carry.copy(db, SESSION, fork, now=NOW) == 1
        assert carry.copy(db, SESSION, fork, now=NOW) == 0
        assert carry.carried(db, (fork,)) == (source,)
        _revoke(signal, source)
        for holder in (fork, SESSION):
            with pytest.raises(carry.NoLongerPermitted):
                carry.before_send(tmp_path, carry.carried(db, (holder,)))


def test_a_closed_session_is_recorded_once(tmp_path: Path) -> None:
    path = tmp_path / "iq.db"
    with iq_db(path) as db:
        assert not carry.closed(db, sid(1))
        carry.close(db, sid(1), 2, now=NOW)
        assert carry.closed(db, sid(1))
        carry.close(db, sid(1), 3, now=NOW)
        assert not carry.closed(db, sid(2))
        db.commit()
    with closing(sqlite3.connect(path)) as db:
        assert carry.closed(db, sid(1))
        expected = [(sid(1), 2, "2026-12-17T09:00:00+00:00")]
        assert db.execute("SELECT * FROM signal_closed").fetchall() == expected
        for sql in ("UPDATE signal_closed SET message_id = 3", "DELETE FROM signal_closed"):
            with pytest.raises(sqlite3.IntegrityError):
                db.execute(sql)
        assert db.execute("SELECT * FROM signal_closed").fetchall() == expected


def test_carry_table_is_append_only() -> None:
    with iq_db() as db:
        source = carry.Carried(1, "news", URL, False, 0, 0, "0123456789abcdef")
        carry.carry(db, SESSION, (source,), now=NOW)
        for sql in ("UPDATE signal_carry SET holder_id = 2", "DELETE FROM signal_carry"):
            with pytest.raises(sqlite3.IntegrityError):
                db.execute(sql)
        assert carry.carried(db, (SESSION,)) == (source,)
    module = inspect.getsource(carry).upper()
    assert "UPDATE" not in module
    assert "DELETE" not in module


def test_nothing_of_signal_is_on_before_sg_3() -> None:
    assert carry.SG3_WITNESSED is False
    assert carry.WITHHELD_TOOLS == frozenset({"signal_search", "signal_item", "rv_book_rows"})
    for name in ("signal_search", "signal_item", "rv_book_rows"):
        assert carry.registrable(name) is False
    assert carry.registrable("find_issuer") is True
    tainted = (
        carry.Holder("memory", 2),
        carry.Holder("draft", 2),
        carry.Holder("message", 2),
        SESSION,
    )
    first, second = carry.Holder("session", sid(4)), carry.Holder("draft", 3)
    with iq_db() as db:
        source = carry.Carried(1, "news", URL, False, 0, 0, "0123456789abcdef")
        for holder in tainted:
            carry.carry(db, holder, (source,), now=NOW)
        assert carry.loadable(db, (first, *tainted, second)) == (first, second)


def test_the_cause_holds_no_source_detail(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    secret_id = 192837465
    store_id = "0123456789abcdef"
    source = carry.Carried(secret_id, "news", URL, True, 0, 0, store_id)
    with closing(store.open_db(tmp_path)):
        pass
    secrets = (URL, str(secret_id), store_id)

    def fail_as(error_type: Callable[[str], Exception]) -> None:
        def fail(*_: object) -> None:
            raise error_type(" ".join(secrets))

        monkeypatch.setattr(ai_ledger, "verify_sources", fail)

    cases = ((ai_ledger.SourceRevoked, True), (sqlite3.OperationalError, False))
    for error_type, confirmed in cases:
        fail_as(error_type)
        with pytest.raises(carry.NoLongerPermitted) as refused:
            carry.before_send(tmp_path, (source,))
        assert str(refused.value) == CAUSE
        assert refused.value.args == (CAUSE,)
        assert refused.value.confirmed is confirmed
        decision = carry.before_release(tmp_path, (source,))
        assert isinstance(decision, carry.Withhold)
        assert decision.cause == CAUSE
        assert decision.confirmed is confirmed
        assert all(secret not in caplog.text for secret in secrets)
    assert [record.levelno for record in caplog.records] == [logging.ERROR, logging.ERROR]


def test_check_non_carried_source_is_type_and_value_error(tmp_path: Path) -> None:
    with closing(store.open_db(tmp_path)):
        pass
    with closing(carry.open_signal_ro(tmp_path)) as reader:
        sources: Any = (object(),)
        with pytest.raises(TypeError, match="invalid Signal source record") as raised:
            carry.check(reader, sources)
        assert isinstance(raised.value, ValueError)
        assert not reader.in_transaction
