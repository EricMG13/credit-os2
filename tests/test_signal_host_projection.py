"""SignalHost Coverage projection publisher, freshness boundary, and daemon pool tests."""

from __future__ import annotations

import errno
import json
import sqlite3
import threading
import time
from concurrent.futures import Future
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest import mock

import pytest

from deploy_workflow.signal import store
from deploy_workflow.signal.feeds import Entry
from react_frontend import signal_host
from react_frontend.coverage_engine import signal_projection
from react_frontend.signal_host import SignalHost, reconcile_coverage_projection

NOW = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
STAMP = NOW.isoformat()


def _seed_store(root: Path) -> tuple[int, str]:
    with closing(store.open_db(root)) as db:
        news_id = store.propose_source(db, "Wire", "news", "https://wire.org/rss", "owner")
        store.set_source_state(db, news_id, "approved")
        store.add_story(db, news_id, Entry("Public item", "https://wire.org/1", NOW, "Pub"), NOW)
        vendor_sid, vendor_story = store.fresh_id(db, "sources"), store.fresh_id(db, "stories")
        with store._write_transaction(db):
            db.execute(
                "INSERT INTO sources(id,name,kind,url,state,proposed_by,created_at,"
                "shared_excerpt_permitted,ai_permitted) VALUES(?,'Vendor','vendor_email',"
                "'vendor-email://bloomberg.net','approved','owner',?,1,1)",
                (vendor_sid, STAMP),
            )
            db.execute(
                "INSERT INTO stories(id,source_id,title,link,link_key,title_key,published_at,"
                "fetched_at,summary,display_only_url,fetch_eligible)"
                " VALUES(?,?,'Vendor item','','urn:v:1','vendor item',?,?,'Vendor excerpt',"
                "'https://creditsights.com/d/1',0)",
                (vendor_story, vendor_sid, STAMP, STAMP),
            )
            db.execute(
                "INSERT INTO story_ai VALUES(?,'written','Why',3,'[\"HY\"]','news',"
                "NULL,'[]','c',?,'2026-12',0)",
                (vendor_story, STAMP),
            )
        return vendor_sid, str(store.get_meta(db, "store_id"))


def _add_story(root: Path, source_id: int, suffix: str) -> None:
    with closing(store.open_db(root)) as db:
        store.add_story(
            db,
            source_id,
            Entry(
                f"Public update {suffix}", f"https://wire.org/{suffix}", NOW, f"Summary {suffix}"
            ),
            NOW,
        )


def _kinds(projection: dict[str, object]) -> list[str]:
    stories = projection["stories"]
    assert isinstance(stories, list)
    return [str(story["kind"]) for story in stories]


@pytest.mark.parametrize("flag", ["shared_excerpt_permitted", "ai_permitted"])
def test_vendor_projection_withholds_summary_and_title_only_why_when_flag_is_off(
    tmp_path: Path, flag: str
) -> None:
    sid, _ = _seed_store(tmp_path)
    host = SignalHost(
        tmp_path, environ={}, projection_path=tmp_path / "cov.json", publish_vendor_to_coverage=True
    )
    try:
        before = host.publish_coverage_projection()
        assert before is not None
        [vendor] = [row for row in before["stories"] if row["kind"] == store.VENDOR_EMAIL]
        assert (vendor["summary"], vendor["why"]) == ("Vendor excerpt", "Why")
        with closing(store.open_db(tmp_path)) as db:
            store.set_source_policy(db, sid, **{flag: False})

        after = host.publish_coverage_projection()
        assert after is not None
        [vendor] = [row for row in after["stories"] if row["kind"] == store.VENDOR_EMAIL]
        assert (vendor["summary"], vendor["why"]) == ("", None)
    finally:
        host.close()


def test_publish_replaces_current_cached_projection_with_old_vendor_why(tmp_path: Path) -> None:
    sid, _ = _seed_store(tmp_path)
    with closing(store.open_db(tmp_path)) as db:
        store.set_source_policy(db, sid, shared_excerpt_permitted=False)

    path = tmp_path / "cov.json"
    host = SignalHost(tmp_path, environ={}, projection_path=path, publish_vendor_to_coverage=True)
    try:
        current = host.publish_coverage_projection()
        assert current is not None
        [vendor] = [row for row in current["stories"] if row["kind"] == store.VENDOR_EMAIL]
        vendor["why"] = "Why"
        path.write_text(json.dumps(current), encoding="utf-8")
        result = host.publish_coverage_projection()
        assert result is not None
        [vendor] = [row for row in result["stories"] if row["kind"] == store.VENDOR_EMAIL]
        assert vendor["why"] is None
        assert json.loads(path.read_text(encoding="utf-8")) == result
    finally:
        host.close()


def test_projection_publish_cutover_spoof_and_epochs(tmp_path: Path) -> None:
    assert SignalHost(tmp_path, environ={}).publish_coverage_projection() is None
    vendor_sid, store_id = _seed_store(tmp_path)
    proj_path = tmp_path / "cov.json"
    default_host = SignalHost(tmp_path, environ={}, projection_path=proj_path)
    vendor_host = SignalHost(
        tmp_path, environ={}, projection_path=proj_path, publish_vendor_to_coverage=True
    )
    no_pub_host = SignalHost(tmp_path, environ={}, publish_vendor_to_coverage=True)
    assert not default_host.publish_vendor_to_coverage and default_host._freshness_executor is None

    pub_default = default_host.publish_coverage_projection()
    assert pub_default is not None and not pub_default["hasVendorEmail"]
    assert _kinds(pub_default) == ["news"]
    with mock.patch("sqlite3.connect", side_effect=AssertionError("must not open SQLite")):
        assert reconcile_coverage_projection(default_host, pub_default).signal_state == "ok"
    assert default_host._freshness_executor is None

    # Cutover False -> True -> False without unlinking, then recover()
    pub_vendor = vendor_host.publish_coverage_projection()
    assert pub_vendor is not None and pub_vendor["hasVendorEmail"]
    assert len(pub_vendor["stories"]) == 2
    pub_back_off = default_host.publish_coverage_projection()
    assert pub_back_off is not None and pub_back_off["hasVendorEmail"] is False
    assert _kinds(json.loads(proj_path.read_text(encoding="utf-8"))) == ["news"]
    vendor_host.recover()
    pub_vendor = json.loads(proj_path.read_text(encoding="utf-8"))
    assert reconcile_coverage_projection(vendor_host, pub_vendor).signal_state == "ok"
    assert reconcile_coverage_projection(None, pub_vendor).signal_state == "stale"

    # Spoofed hasVendorEmail=False & foreign storeId fail closed; publisher resets foreign storeId
    for host in (None, no_pub_host):
        res = reconcile_coverage_projection(host, {**pub_vendor, "hasVendorEmail": False})
        assert res.signal_state == "stale" and _kinds(res.projection) == ["news"]
    foreign = {**pub_vendor, "storeId": "0123456789abcdef", "signalGeneration": 9, "policyEpoch": 9}
    assert reconcile_coverage_projection(vendor_host, foreign).signal_state == "stale"
    proj_path.write_text(json.dumps(foreign), encoding="utf-8")
    assert (vendor_host.publish_coverage_projection() or {})["storeId"] == store_id

    # CLI revocations fail closed; stale policyEpoch with gen=999 overwritten; bad fails closed
    with closing(store.open_db(tmp_path)) as db:
        for flag in ({"ai_permitted": False}, {"shared_excerpt_permitted": False}):
            store.set_source_policy(db, vendor_sid, **flag)
            res = reconcile_coverage_projection(no_pub_host, pub_vendor)
            assert res.signal_state == "stale" and _kinds(res.projection) == ["news"]
        live_epoch = int(store.get_meta(db, "policy_epoch") or 0)
    proj_path.write_text(json.dumps({**pub_vendor, "signalGeneration": 999, "policyEpoch": 0}))
    assert (vendor_host.publish_coverage_projection() or {})["policyEpoch"] == live_epoch
    bad = {"storeId": store_id, "signalGeneration": [1], "policyEpoch": None}
    proj_path.write_text(json.dumps(bad), encoding="utf-8")
    assert (vendor_host.publish_coverage_projection() or {})["storeId"] == store_id
    for key in ("stories", "issuers"):
        proj_path.write_text(json.dumps({**pub_vendor, key: None}), encoding="utf-8")
        repaired = vendor_host.publish_coverage_projection() or {}
        assert isinstance(repaired.get(key), list)
    future_proj = json.dumps({**pub_vendor, "policyEpoch": live_epoch + 10})
    proj_path.write_text(future_proj, encoding="utf-8")
    assert (vendor_host.publish_coverage_projection() or {})["policyEpoch"] == live_epoch
    assert (
        vendor_host.reconcile_projection({**pub_vendor, "policyEpoch": None}).signal_state
        == "stale"
    )

    empty_root = tmp_path / "empty"
    res_missing = reconcile_coverage_projection(SignalHost(empty_root, environ={}), pub_vendor)
    assert res_missing.signal_state == "stale" and _kinds(res_missing.projection) == ["news"]
    assert not (empty_root / "signal").exists()


def test_freshness_executor_timeout_daemon_and_cancel(tmp_path: Path) -> None:
    _seed_store(tmp_path)
    host = SignalHost(tmp_path, environ={}, publish_vendor_to_coverage=True)
    both_entered, release = threading.Event(), threading.Event()
    calls_lock, calls = threading.Lock(), 0

    def slow_meta(_db_path: Path) -> tuple[str | None, int | None, int | None]:
        nonlocal calls
        with calls_lock:
            calls += 1
            if calls >= 2:
                both_entered.set()
        release.wait(timeout=1.0)
        return ("s", 0, 0)

    def run_check() -> None:
        host.verify_projection_freshness("s", 0, timeout_ms=20.0)

    with mock.patch.object(signal_host, "_read_meta_freshness", side_effect=slow_meta):
        workers = [threading.Thread(target=run_check) for _ in range(2)]
        for worker in workers:
            worker.start()
        assert both_entered.wait(timeout=1.0)
        started = time.monotonic()
        timed = host.verify_projection_freshness("s", 0, timeout_ms=20.0)
        assert timed.timed_out is True and (time.monotonic() - started) * 1000.0 <= 250.0
        sig_threads = [t for t in threading.enumerate() if t.name.startswith("sig")]
        assert sig_threads and all(t.daemon for t in sig_threads)
        release.set()
        for worker in workers:
            worker.join(timeout=2.0)
    assert host._freshness_executor is not None
    host._freshness_executor.shutdown(wait=True)
    assert calls == 2


def test_daemon_pool_worker_survives_exceptions_and_linearizes_shutdown(tmp_path: Path) -> None:
    pool = signal_host._DaemonPool(max_workers=2, prefix="unit")
    try:
        for _ in range(3):
            fut = pool.submit(lambda: (_ for _ in ()).throw(IndexError("boom")))
            with pytest.raises(IndexError):
                fut.result(timeout=1.0)
        assert pool.submit(lambda: "ok").result(timeout=1.0) == "ok"
    finally:
        pool.shutdown(wait=True)

    race_pool = signal_host._DaemonPool(max_workers=1, prefix="lin")
    assert race_pool.submit(lambda: 1).result(timeout=1.0) == 1
    real_q: Any = race_pool._tasks
    entered, release = threading.Event(), threading.Event()

    class _InterceptQueue:
        get = real_q.get

        def put(self, item: Any) -> None:
            if item is not None and not entered.is_set():
                entered.set()
                release.wait(timeout=0.3)
            real_q.put(item)

    pool_any: Any = race_pool
    pool_any._tasks = _InterceptQueue()
    results: list[Future[str]] = []
    t_sub = threading.Thread(target=lambda: results.append(race_pool.submit(lambda: "done")))
    t_shut = threading.Thread(target=race_pool.shutdown, kwargs={"wait": True})
    t_sub.start()
    assert entered.wait(timeout=1.0)
    t_shut.start()
    release.set()
    t_sub.join(timeout=2.0)
    t_shut.join(timeout=2.0)
    assert results[0].result(timeout=1.0) == "done"
    host = SignalHost(tmp_path, environ={})
    with mock.patch.object(signal_host, "_read_meta_freshness", side_effect=RuntimeError("boom")):
        assert host.verify_projection_freshness("s", 0).fresh is False


def test_recover_logs_derived_projection_failure_but_keeps_store_recovery(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    _seed_store(tmp_path)
    blocker = tmp_path / "existing-file"
    blocker.write_text("fixture", encoding="utf-8")
    host = SignalHost(tmp_path, environ={}, projection_path=blocker / "coverage.json")

    caplog.set_level("WARNING")
    host.recover()

    with closing(store.open_db(tmp_path)) as db:
        assert store.get_meta(db, "store_id")
    assert any(
        "Coverage Signal projection refresh failed unexpectedly" in record.getMessage()
        for record in caplog.records
    )


def test_running_closes_lazy_freshness_workers_on_context_exit(tmp_path: Path) -> None:
    host = SignalHost(
        tmp_path,
        environ={},
        projection_path=tmp_path / "coverage.json",
        publish_vendor_to_coverage=True,
    )

    with signal_host.running(host, tick=3600.0):
        assert host.verify_projection_freshness("wrong-store", 0).fresh is False
        executor = host._freshness_executor
        assert executor is not None and executor._threads

    assert executor._closed
    for worker in executor._threads:
        worker.join(timeout=1.0)
    assert all(not worker.is_alive() for worker in executor._threads)
    assert host.verify_projection_freshness("wrong-store", 0).fresh is False
    assert host._republish_bounded(time.monotonic() + 0.2) is None


def test_same_store_backup_restore_replaces_newer_projection_generation(tmp_path: Path) -> None:
    source_id, store_id = _seed_store(tmp_path)
    signal_db_path = tmp_path / "signal" / "signal.db"
    snapshot_path = tmp_path / "baseline-snapshot.db"
    with sqlite3.connect(signal_db_path) as live, sqlite3.connect(snapshot_path) as snapshot:
        live.row_factory = sqlite3.Row
        snapshot.row_factory = sqlite3.Row
        live.backup(snapshot)
        base_generation = int(store.get_meta(live, "signal_generation") or 0)
    assert store_id

    cache_path = tmp_path / "coverage.json"
    host = SignalHost(tmp_path, environ={}, projection_path=cache_path)
    _add_story(tmp_path, source_id, "later")
    newer = host.publish_coverage_projection()
    assert newer is not None
    assert int(newer["signalGeneration"]) > base_generation

    with sqlite3.connect(signal_db_path) as live, sqlite3.connect(snapshot_path) as snapshot:
        live.row_factory = sqlite3.Row
        snapshot.row_factory = sqlite3.Row
        snapshot.backup(live)
    with closing(store.open_db(tmp_path)) as db:
        assert store.get_meta(db, "store_id") == store_id
        restored_generation = int(store.get_meta(db, "signal_generation") or 0)
    assert restored_generation == base_generation

    restored = host.publish_coverage_projection()
    assert restored is not None
    assert restored["signalGeneration"] == restored_generation
    assert (
        json.loads(cache_path.read_text(encoding="utf-8"))["signalGeneration"]
        == restored_generation
    )


def test_daemon_pool_teardown_cancels_queued_work_without_joining_inflight() -> None:
    pool = signal_host._DaemonPool(max_workers=1, prefix="teardown")
    entered, release = threading.Event(), threading.Event()

    def blocked() -> None:
        entered.set()
        release.wait(timeout=2.0)

    inflight = pool.submit(blocked)
    assert entered.wait(timeout=1.0)
    queued = pool.submit(lambda: "must be cancelled")

    started = time.monotonic()
    pool.shutdown(wait=False, cancel_futures=True)
    assert (time.monotonic() - started) < 0.25
    assert queued.cancelled()
    assert not inflight.done()

    release.set()
    assert inflight.result(timeout=1.0) is None
    for worker in pool._threads:
        worker.join(timeout=1.0)
    assert all(not worker.is_alive() for worker in pool._threads)


def test_host_close_cancels_queued_projection_work_without_waiting(tmp_path: Path) -> None:
    host = SignalHost(tmp_path, environ={}, projection_path=tmp_path / "projection.json")
    pool = host._executor()
    release = threading.Event()
    first_started = threading.Event()
    second_started = threading.Event()
    completed = threading.Event()

    def block(started: threading.Event) -> None:
        started.set()
        assert release.wait(5)

    first = pool.submit(block, first_started)
    second = pool.submit(block, second_started)
    assert first_started.wait(1)
    assert second_started.wait(1)
    queued = pool.submit(lambda: None)

    def close() -> None:
        host.close()
        completed.set()

    closer = threading.Thread(target=close, daemon=True)
    closer.start()
    try:
        assert completed.wait(1), "worker completion must not gate host shutdown"
        assert queued.cancelled()
    finally:
        release.set()
        closer.join(2)
        first.result(timeout=2)
        second.result(timeout=2)

    assert not closer.is_alive()
    assert host._freshness_executor is None
    assert host.verify_projection_freshness("unused-store", 1).fresh is False
    assert host._freshness_executor is None


class _WindowsPermissionError(PermissionError):
    def __init__(self, winerror: int) -> None:
        super().__init__(errno.EACCES, "simulated Windows replacement denial")
        self.winerror = winerror


@pytest.fixture
def projection_retry_sleeps(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    elapsed = 0.0
    sleeps: list[float] = []

    def sleep(seconds: float) -> None:
        nonlocal elapsed
        sleeps.append(seconds)
        elapsed += seconds

    monkeypatch.setattr(signal_projection, "monotonic", lambda: elapsed)
    monkeypatch.setattr(signal_projection, "sleep", sleep, raising=False)
    return sleeps


@pytest.mark.parametrize("winerror", [5, 32, 33])
def test_projection_atomic_write_retries_transient_lock(
    tmp_path: Path, projection_retry_sleeps: list[float], winerror: int
) -> None:
    path = tmp_path / "coverage.json"
    path.write_text('{"stories": []}', encoding="utf-8")
    candidate = {"stories": [{"title": "Café"}]}
    lock = _WindowsPermissionError(winerror)
    with mock.patch.object(
        signal_projection.os,
        "replace",
        wraps=signal_projection.os.replace,
        side_effect=[lock, lock, lock, mock.DEFAULT],
    ) as replace:
        signal_host._write_projection_atomic(path, candidate)

    assert replace.call_count == 4
    assert len(projection_retry_sleeps) == 3
    for delay, limit in zip(projection_retry_sleeps, (0.01, 0.02, 0.04), strict=True):
        assert 0 < delay <= limit
    assert path.read_text(encoding="utf-8") == '{"stories": [{"title": "Café"}]}'
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize(
    "denial",
    [
        PermissionError(errno.EACCES, "simulated POSIX access denial"),
        PermissionError(errno.EPERM, "simulated POSIX operation denial"),
        _WindowsPermissionError(1314),
    ],
    ids=["posix-eacces", "posix-eperm", "other-winerror"],
)
def test_projection_atomic_write_does_not_retry_other_permission_errors(
    tmp_path: Path, projection_retry_sleeps: list[float], denial: PermissionError
) -> None:
    path = tmp_path / "coverage.json"
    path.write_text('{"stories": []}', encoding="utf-8")

    with (
        mock.patch.object(signal_projection.os, "replace", side_effect=[denial]) as replace,
        pytest.raises(PermissionError) as error,
    ):
        signal_host._write_projection_atomic(path, {"stories": ["new"]})

    assert error.value is denial
    replace.assert_called_once()
    assert projection_retry_sleeps == []
    assert path.read_text(encoding="utf-8") == '{"stories": []}'
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize("max_retry_ms", [35, 1500])
def test_projection_atomic_write_cleans_up_when_retry_budget_expires(
    tmp_path: Path, projection_retry_sleeps: list[float], max_retry_ms: int
) -> None:
    path = tmp_path / "coverage.json"
    previous = '{"stories": []}'
    path.write_text(previous, encoding="utf-8")
    lock = _WindowsPermissionError(32)
    attempt_times: list[float] = []

    def keep_locked(_source: Path, _target: Path) -> None:
        attempt_times.append(signal_projection.monotonic())
        assert len(attempt_times) <= 100
        raise lock

    with (
        mock.patch.object(signal_projection.os, "replace", side_effect=keep_locked),
        pytest.raises(PermissionError) as error,
    ):
        signal_host._write_projection_atomic(path, {"stories": ["new"]}, max_retry_ms=max_retry_ms)

    deadline = max_retry_ms / 1000.0
    assert error.value is lock
    assert 1 < len(attempt_times) <= 100
    assert len(attempt_times) == len(projection_retry_sleeps) + 1
    assert attempt_times[-1] == pytest.approx(deadline)
    assert all(0 < delay <= 0.1 for delay in projection_retry_sleeps)
    assert sum(projection_retry_sleeps) == pytest.approx(deadline)
    assert path.read_text(encoding="utf-8") == previous
    assert list(tmp_path.iterdir()) == [path]


def test_coverage_signal_publisher_retries_windows_lock(
    tmp_path: Path, projection_retry_sleeps: list[float]
) -> None:
    publisher = signal_projection.SignalProjectionPublisher(tmp_path)
    path = signal_projection.projection_path(tmp_path)
    news = {"issuer": {"count7d": 1}}

    with mock.patch.object(
        signal_projection.os,
        "replace",
        wraps=signal_projection.os.replace,
        side_effect=[_WindowsPermissionError(32), mock.DEFAULT],
    ) as replace:
        assert publisher.publish_candidate(1, {"news": news})

    assert replace.call_count == 2
    assert len(projection_retry_sleeps) == 1
    published = json.loads(path.read_text(encoding="utf-8"))
    assert (published["generation"], published["news"]) == (1, news)
    assert list(path.parent.iterdir()) == [path]


def test_coverage_signal_publisher_fails_fast_on_posix_permission_error(
    tmp_path: Path, projection_retry_sleeps: list[float]
) -> None:
    publisher = signal_projection.SignalProjectionPublisher(tmp_path)
    path = signal_projection.projection_path(tmp_path)
    denial = PermissionError(errno.EACCES, "simulated POSIX access denial")

    with (
        mock.patch.object(signal_projection.os, "replace", side_effect=[denial]) as replace,
        pytest.raises(PermissionError) as error,
    ):
        publisher.publish_candidate(1, {})

    assert error.value is denial
    replace.assert_called_once()
    assert projection_retry_sleeps == []
    assert list(path.parent.iterdir()) == []


@pytest.mark.parametrize("freeze_clock", [False, True], ids=["deadline", "attempt-limit"])
def test_coverage_signal_publisher_cleans_up_on_retry_exhaustion(
    tmp_path: Path,
    projection_retry_sleeps: list[float],
    monkeypatch: pytest.MonkeyPatch,
    freeze_clock: bool,
) -> None:
    if freeze_clock:
        monkeypatch.setattr(signal_projection, "monotonic", lambda: 0.0)
    publisher = signal_projection.SignalProjectionPublisher(tmp_path)
    path = signal_projection.projection_path(tmp_path)
    assert publisher.publish_candidate(1, {})
    previous = path.read_bytes()
    lock = _WindowsPermissionError(32)

    with (
        mock.patch.object(signal_projection.os, "replace", side_effect=[lock] * 100) as replace,
        pytest.raises(PermissionError) as error,
    ):
        publisher.publish_candidate(2, {})

    assert error.value is lock
    assert replace.call_count == len(projection_retry_sleeps) + 1
    if freeze_clock:
        assert replace.call_count == 100
    else:
        assert sum(projection_retry_sleeps) == pytest.approx(1.5)
    assert path.read_bytes() == previous
    assert list(path.parent.iterdir()) == [path]
    assert publisher.publish_candidate(2, {})


def test_reconcile_withholds_vendor_rows_revoked_during_projection_retry(
    tmp_path: Path, projection_retry_sleeps: list[float]
) -> None:
    vendor_sid, _ = _seed_store(tmp_path)
    path = tmp_path / "coverage.json"
    host = SignalHost(tmp_path, environ={}, projection_path=path, publish_vendor_to_coverage=True)
    replace_file = signal_projection.os.replace
    locked = True

    def replace_after_revocation(source: Path, target: Path) -> None:
        nonlocal locked
        if locked:
            locked = False
            with closing(store.open_db(tmp_path)) as db:
                store.set_source_state(db, vendor_sid, "paused")
            raise _WindowsPermissionError(32)
        replace_file(source, target)

    try:
        before = host.publish_coverage_projection()
        assert before is not None and before["hasVendorEmail"] is True
        # Force a republish that reads the vendor row before the source is paused.
        with closing(store.open_db(tmp_path)) as db, store._write_transaction(db):
            store.bump_signal_generation(db)

        with mock.patch.object(
            signal_projection.os, "replace", side_effect=replace_after_revocation
        ) as replace:
            result = reconcile_coverage_projection(host, before, timeout_ms=2000)

        assert replace.call_count == 2
        assert len(projection_retry_sleeps) == 1
        cached = json.loads(path.read_text(encoding="utf-8"))
        assert cached["signalGeneration"] > before["signalGeneration"]
        assert cached["policyEpoch"] == before["policyEpoch"]
        assert cached["hasVendorEmail"] is True
        assert result.signal_state == "stale"
        assert result.projection["hasVendorEmail"] is False
        assert _kinds(result.projection) == ["news"]
    finally:
        host.close()
