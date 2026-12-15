from __future__ import annotations

import sqlite3
from concurrent.futures import Future, ThreadPoolExecutor, wait
from contextlib import closing
from pathlib import Path
from threading import Barrier, Event, Lock
from time import monotonic, sleep
from typing import Any
from unittest.mock import Mock
from urllib.parse import urlsplit

import pytest

from deploy_workflow.market_file import MarketIssuer
from deploy_workflow.signal import issuers, store
from react_frontend import market, screens, signal_host
from react_frontend.coverage_engine import signal_projection as sp

_PUB = {
    "workspace": {"runs": {"a": {"folder": "r1", "issuerKey": "k1"}}},
    "catalogue": {"real": [{"id": "r1", "name": "Alpha"}]},
}


def test_projection_refresh_triggers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    host = signal_host.SignalHost(tmp_path, environ={})
    passed, refreshed = Event(), Event()
    publish = Mock(side_effect=refreshed.set)
    monkeypatch.setattr(host, "publish_projection", publish)
    monkeypatch.setattr(signal_host.service, "answer", Mock(return_value=Mock(status=201)))
    handler = Mock(command="POST", account=None)
    handler.headers.get_all.return_value = None
    assert host.answer(handler, urlsplit("/signal/api/issuers")).status == 201
    publish.assert_called_once_with()

    with closing(store.open_db(tmp_path)) as db:
        issuer = issuers.add_issuer(db, issuers.Form("Alpha"), "owner")
    handler.json_body.return_value = {"issuer": issuer, "libraryKey": "k1"}
    admin = Mock(id=1, disabled=False, profile_type="admin")
    lib = Mock(return_value=[issuers.LibraryIssuer("k1", "Alpha")])
    link_url = urlsplit(screens.LINKS)
    screens.links_reply(handler, link_url, admin, tmp_path, lib, on_link_change=publish)
    assert publish.call_count == 2

    refreshed.clear()
    monkeypatch.setattr(host.loop, "run_once", lambda _: passed.set())
    with signal_host.running(host):
        assert refreshed.wait(2) and passed.is_set()
    both = market.issuer_identities(_PUB, tmp_path, pinned=(MarketIssuer("k1", "Alpha"),))
    assert len(both) == 2
    for err in (TypeError, KeyError):
        bad_host = signal_host.SignalHost(tmp_path, environ={}, library=Mock(side_effect=err("x")))
        assert bad_host.publish_projection() is None


def test_newer_projection_wins_when_older_thread_finishes_last(tmp_path: Path) -> None:
    publisher, release = sp.SignalProjectionPublisher(tmp_path), Event()
    newer = sp.SignalProjectionPublisher(tmp_path)
    assert (publisher.next_generation(), newer.next_generation()) == (1, 2)
    with ThreadPoolExecutor(1) as worker:
        older = worker.submit(lambda: (release.wait(2), publisher.publish_candidate(1, {}))[1])
        assert newer.publish_candidate(2, {})
        release.set()
        assert older.result(timeout=2) is False


def test_pins_reject_stale_generation_even_after_empty_publication(tmp_path: Path) -> None:
    desk = market.Desk(tmp_path)
    old, new = (MarketIssuer("k1", "Old"),), (MarketIssuer("k1", "New"),)
    desk.update_pinned_signal_identities(new, generation=4)
    desk.update_pinned_signal_identities(old, generation=3)
    assert market.Desk(tmp_path).pinned_signal_identities() == new
    with closing(sqlite3.connect(tmp_path / "_engine" / "market.sqlite")) as db, db:
        db.execute("UPDATE pinned_signal_identities SET aliases_json = '{'")
    with pytest.raises(sqlite3.DatabaseError):
        market.Desk(tmp_path).pinned_signal_identities()
    desk.update_pinned_signal_identities((), generation=5)
    reopened = market.Desk(tmp_path)
    reopened.update_pinned_signal_identities(old, generation=4)
    assert reopened.pinned_signal_identities() == ()


@pytest.mark.parametrize("delay", ["pin write", "warm metadata", "cold stat", "cold lock"])
def test_outage_pins_fit_the_caller_deadline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, delay: str
) -> None:
    desk, reader = market.Desk(tmp_path), sp.SignalProjectionReader()
    target, holder, writing, release = desk, None, Event(), Event()
    library, pin = MarketIssuer("k1", "Alpha"), MarketIssuer("k1", "Linked")
    clock, stat = desk._clock, Path.stat

    def slow_clock():
        writing.set()
        sleep(0.360)
        return clock()

    def slow_stat(path, **kwargs):
        if path == desk._store and kwargs.get("follow_symlinks", True):
            sleep(0.090)
        return stat(path, **kwargs)

    with ThreadPoolExecutor(1) as worker:
        try:
            if delay == "pin write":
                monkeypatch.setattr(desk, "_clock", slow_clock)
                writer = worker.submit(desk.update_pinned_signal_identities, (pin,), generation=1)
                assert writing.wait(1)
            else:
                desk.update_pinned_signal_identities((pin,), generation=1)
                if delay in {"cold stat", "cold lock"}:
                    desk.close()
                    target = market.Desk(tmp_path)
                if delay in {"warm metadata", "cold stat"}:
                    monkeypatch.setattr(Path, "stat", slow_stat)
                elif delay == "cold lock":
                    holder = sqlite3.connect(desk._store, isolation_level=None)
                    holder.execute("BEGIN EXCLUSIVE")
            start = monotonic()
            identities = sp.issuer_identities_with_pin(
                _PUB,
                signal_root=None,
                market_desk=target,
                signal_reader=reader,
                projection_path=sp.projection_path(tmp_path),
                reader_fn=lambda _: (release.wait(1), None)[1],
            )
            assert monotonic() - start <= 0.250
            if delay == "pin write":
                writer.result(timeout=1)
            assert identities == ((library, pin) if delay == "warm metadata" else (library,))
        finally:
            release.set()
            if holder is not None:
                holder.execute("ROLLBACK")
                holder.close()
            reader.close()
            target.close()


class _LoadLog:
    """Records each submitted future and each `load()` start, and the most loads running at once."""

    def __init__(
        self, reader: sp.SignalProjectionReader, release: Event, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self.futures: list[Future[Any]] = []
        self.lock, self.starts, self.running, self.most_running = Lock(), 0, 0, 0
        self.two_running = Event()
        self._release, real_submit = release, reader._executor.submit

        def record(*args: Any, **kwargs: Any) -> Future[Any]:
            self.futures.append(real_submit(*args, **kwargs))
            return self.futures[-1]

        self.submit = Mock(side_effect=record)
        monkeypatch.setattr(reader._executor, "submit", self.submit)

    def load(self, _: Path) -> None:
        with self.lock:
            self.starts += 1
            self.running += 1
            self.most_running = max(self.most_running, self.running)
            if self.running == 2:
                self.two_running.set()
        try:
            # A dead-man bound only: `finally` in each test sets `release`.
            self._release.wait(30)
        finally:
            with self.lock:
                self.running -= 1

    def not_cancelled(self) -> list[Future[Any]]:
        return [job for job in self.futures if not job.cancelled()]

    def assert_two_loads_ran(self) -> None:
        with self.lock:
            assert self.starts == 2
            assert self.most_running == 2

    def assert_each_future_loaded_or_was_cancelled(self) -> None:
        with self.lock:
            assert self.most_running <= 2
            assert len(self.not_cancelled()) == self.starts


def _four_locked_reads(reader: sp.SignalProjectionReader, log: _LoadLog, path: Path) -> None:
    assert reader.read(path, deadline_s=0.040, reader_fn=log.load).state == "locked"
    assert log.submit.call_count == 0
    for _ in range(4):
        assert reader.read(path, deadline_s=0.1, reader_fn=log.load).state == "locked"


def test_reader_cancels_every_queued_read_while_both_workers_are_held(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    reader, release, hold = sp.SignalProjectionReader(), Event(), Event()
    started, drained = (Event(), Event()), Barrier(2)

    def block(running: Event) -> None:
        running.set()
        hold.wait(30)

    try:
        # Occupy both workers through the real executor before the reads are counted.
        blockers = [reader._executor.submit(block, running) for running in started]
        log = _LoadLog(reader, release, monkeypatch)
        assert all(running.wait(30) for running in started)
        _four_locked_reads(reader, log, tmp_path)
        # Both workers were held, so each submitted job sat in the queue and was cancelled.
        assert len(log.futures) == 4
        assert all(job.cancelled() for job in log.futures)
        hold.set()
        done, not_done = wait(blockers, timeout=30)
        assert not not_done
        for blocker in done:
            blocker.result()
        # Drain both workers: each reaches the barrier only after skipping the cancelled entries.
        sentinels = [
            ThreadPoolExecutor.submit(reader._executor, drained.wait, 30) for _ in range(2)
        ]
        done, not_done = wait(sentinels, timeout=30)
        assert not not_done
        for sentinel in done:
            sentinel.result()
        with log.lock:
            assert log.starts == 0
        log.assert_each_future_loaded_or_was_cancelled()
    finally:
        hold.set()
        release.set()
        drained.abort()
        reader.close()


def test_reader_never_runs_a_third_wedged_load(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    reader, release = sp.SignalProjectionReader(), Event()
    try:
        log = _LoadLog(reader, release, monkeypatch)
        # Bounded reads until two loads are submitted and not cancelled.
        for _ in range(50):
            if len(log.not_cancelled()) == 2:
                break
            assert reader.read(tmp_path, deadline_s=0.1, reader_fn=log.load).state == "locked"
        assert len(log.not_cancelled()) == 2, "two reads never stayed submitted"
        assert log.two_running.wait(30), "two loads never ran at once"
        submitted = len(log.futures)
        for _ in range(3):
            assert reader.read(tmp_path, deadline_s=0.1, reader_fn=log.load).state == "locked"
        assert len(log.futures) == submitted
        log.assert_two_loads_ran()
        release.set()
        done, not_done = wait(log.not_cancelled(), timeout=30)
        assert not not_done
        for job in done:
            job.result()
        log.assert_two_loads_ran()
        log.assert_each_future_loaded_or_was_cancelled()
    finally:
        release.set()
        reader.close()


def test_pin_read_does_not_migrate_older_v2(tmp_path: Path) -> None:
    path = tmp_path / "_engine" / "market.sqlite"
    path.parent.mkdir()
    with closing(sqlite3.connect(path)) as db:
        db.execute("PRAGMA user_version = 2")
        assert market.Desk(tmp_path).pinned_signal_identities() == ()
        assert not db.execute("SELECT name FROM sqlite_master").fetchall()


@pytest.mark.parametrize("blocked", ["exists", "refuse_links"])
def test_pin_lock_is_free_while_the_store_is_checked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, blocked: str
) -> None:
    desk = market.Desk(tmp_path)
    desk.update_pinned_signal_identities((MarketIssuer("k1", "Linked"),), generation=1)
    entered, release = Event(), Event()
    exists, refuse = Path.exists, market._refuse_links

    def hold() -> None:
        entered.set()
        assert release.wait(5)

    def slow_exists(path: Path, **kwargs):
        if path == desk._store:
            hold()
        return exists(path, **kwargs)

    def slow_refuse(path: Path) -> None:
        hold()
        refuse(path)

    monkeypatch.setattr(Path, "exists", slow_exists) if blocked == "exists" else None
    monkeypatch.setattr(market, "_refuse_links", slow_refuse) if blocked == "refuse_links" else None
    with ThreadPoolExecutor(1) as worker:
        try:
            reading = worker.submit(desk.pinned_signal_identities)
            assert entered.wait(1)
            free = desk._pin_lock.acquire(timeout=0.5)
            if free:
                desk._pin_lock.release()
            assert free, "the pin lock is held across store I/O"
        finally:
            release.set()
        assert reading.result(timeout=2) == (MarketIssuer("k1", "Linked"),)
    desk.close()


def test_pin_wait_counts_the_time_spent_acquiring_the_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    desk, release, held, freed = market.Desk(tmp_path), Event(), Event(), Event()
    monkeypatch.setattr(desk, "query_history", lambda *_, **__: release.wait(5))

    def hold_lock() -> None:
        with desk._pin_lock:
            held.set()
            freed.wait(0.15)

    with ThreadPoolExecutor(1) as worker:
        holder = worker.submit(hold_lock)
        assert held.wait(1)
        start = monotonic()
        desk.pinned_signal_identities(deadline_s=0.2)
        elapsed = monotonic() - start
        release.set()
        holder.result(timeout=1)
    desk.close()
    assert elapsed <= 0.25, f"waited {elapsed:.3f}s on a 0.2s deadline"


def test_reader_wait_counts_the_time_spent_submitting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    reader, release = sp.SignalProjectionReader(), Event()
    submit = reader._executor.submit

    def slow_submit(*args, **kwargs):
        sleep(0.1)
        return submit(*args, **kwargs)

    monkeypatch.setattr(reader._executor, "submit", slow_submit)
    try:
        start = monotonic()
        result = reader.read(tmp_path, deadline_s=0.25, reader_fn=lambda _: release.wait(2))
        elapsed = monotonic() - start
    finally:
        release.set()
        reader.close()
    assert result.state == "locked"
    assert elapsed <= 0.25, f"read took {elapsed:.3f}s on a 0.25s deadline"


def test_reader_close_releases_a_waiting_read_and_refuses_new_work(tmp_path: Path) -> None:
    reader, entered, release = sp.SignalProjectionReader(), Event(), Event()
    loads = Mock(side_effect=lambda _: (entered.set(), release.wait(2))[1])
    try:
        with ThreadPoolExecutor(1) as worker:
            waiting = worker.submit(reader.read, tmp_path, deadline_s=1.0, reader_fn=loads)
            assert entered.wait(1)
            reader.close()
            start = monotonic()
            result = waiting.result(timeout=2)
            assert monotonic() - start < 0.1, "close left the read blocked"
        assert result.state == "disconnected"
        assert reader.read(tmp_path, reader_fn=loads).state == "disconnected"
        assert loads.call_count == 1
    finally:
        release.set()


def test_desk_close_releases_a_waiting_pin_read_and_refuses_new_work(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    desk, entered, release = market.Desk(tmp_path), Event(), Event()
    monkeypatch.setattr(desk, "query_history", lambda *_, **__: (entered.set(), release.wait(5))[1])
    try:
        with ThreadPoolExecutor(1) as worker:
            waiting = worker.submit(desk.pinned_signal_identities, deadline_s=2.0)
            assert entered.wait(1)
            desk.close()
            start = monotonic()
            assert waiting.result(timeout=3) == ()
            assert monotonic() - start < 0.5, "close left the pin read blocked"
        assert desk.pinned_signal_identities(deadline_s=2.0) == ()
    finally:
        release.set()
