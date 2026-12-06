import sqlite3
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor, wait
from contextlib import ExitStack, closing
from decimal import Decimal
from errno import EACCES
from os import stat_result
from pathlib import Path
from threading import Barrier, BoundedSemaphore, Event, current_thread, main_thread
from unittest.mock import Mock

import pytest

from deploy_workflow.market_file import MarketIssuer
from react_frontend import market
from react_frontend.coverage_engine import service_projections, signal_projection


def test_delta_uses_rv_currency_only_for_rv_fields() -> None:
    units = {"cp1.ratio.working_capital": "millions", "rv.Coupon": "%"}
    row = {
        "units": units,
        "cp1": {"ratio": {"working_capital": 250}},
        "rv": {"Currency": "USD", "Coupon": 5},
    }
    benchmark = dict(
        row, cp1={"ratio": {"working_capital": 100}}, rv={"Currency": "USD", "Coupon": 3}
    )
    assert service_projections.delta(row, benchmark, None) == {"rv.Coupon": Decimal(2)}


@pytest.mark.parametrize("cached", [False, True])
def test_market_read_rejects_links_before_following_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cached: bool
) -> None:
    desk = market.Desk(tmp_path)
    stat, refuse_links = Path.stat, market._refuse_links
    checked: list[tuple[str, bool]] = []

    def check_stat(path: Path, *, follow_symlinks: bool = True) -> stat_result:
        if path == desk._store and follow_symlinks:
            checked.append(("exists", desk._pin_lock.locked()))
            if path.is_symlink():
                raise PermissionError(EACCES, "Permission denied")
        return stat(path, follow_symlinks=follow_symlinks)

    def check_links(path: Path) -> None:
        if path == desk._store:
            checked.append(("links", desk._pin_lock.locked()))
        refuse_links(path)

    pins = (MarketIssuer("issuer", "Issuer"),)
    desk.update_pinned_signal_identities(pins)
    monkeypatch.setattr(Path, "stat", check_stat)
    monkeypatch.setattr(market, "_refuse_links", check_links)

    def read() -> object:
        return desk.pinned_signal_identities() if cached else desk.query_history(bool)

    assert read() == (pins if cached else True)
    assert set(checked) == {("exists", False), ("links", False)}

    target = desk._store.rename(desk._store.with_suffix(".saved"))
    desk._store.symlink_to(target)
    with pytest.raises(sqlite3.DatabaseError, match=r"^The market store path cannot use links\.$"):
        read()
    with pytest.raises(sqlite3.DatabaseError, match="cannot use links"):
        desk.update_pinned_signal_identities(pins)


@pytest.mark.parametrize(("elapsed", "remaining"), [(0.125, 0.125), (0.375, 0.0)])
def test_pin_wait_uses_remaining_budget(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, elapsed: float, remaining: float
) -> None:
    desk, done = market.Desk(tmp_path), Event()
    clock = iter((0.0, elapsed))
    monkeypatch.setattr(market, "monotonic", lambda: next(clock), raising=False)
    monkeypatch.setattr(desk, "_pin_inflight", done)
    wait = Mock(wraps=done.wait)
    done.set()
    monkeypatch.setattr(done, "wait", wait)
    assert desk.pinned_signal_identities(deadline_s=0.25) == ()
    wait.assert_called_once_with(remaining)


@pytest.mark.parametrize(("elapsed", "remaining"), [(0.0625, 0.1375), (0.375, 0.0)])
def test_signal_wait_counts_submit_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, elapsed: float, remaining: float
) -> None:
    reader = signal_projection.SignalProjectionReader()
    submit = reader._executor.submit
    now = 0.0

    def timed_submit(load: Callable[[Path], object], path: Path) -> Future[object]:
        nonlocal now
        now = elapsed
        return submit(load, path)

    wait = Mock(wraps=signal_projection.wait)
    monkeypatch.setattr(signal_projection, "monotonic", lambda: now)
    monkeypatch.setattr(signal_projection, "wait", wait)
    monkeypatch.setattr(reader._executor, "submit", timed_submit)
    with closing(reader):
        reader.read(tmp_path, reader_fn=lambda _: None)
        assert wait.call_args.kwargs["timeout"] == pytest.approx(remaining)


def test_signal_close_disconnects_a_running_read(tmp_path: Path) -> None:
    projection = signal_projection.SignalProjection(1, "2026-12-05T12:00:00Z", {}, (), 0)

    def close_during_load(_: Path) -> signal_projection.SignalProjection:
        reader.close()
        return projection

    with closing(signal_projection.SignalProjectionReader()) as reader:
        assert reader.read(tmp_path, reader_fn=lambda _: projection).state == "empty"
        assert reader.read(tmp_path, reader_fn=close_during_load).state == "disconnected"
        assert reader.read(tmp_path).state == "disconnected"


def test_signal_successful_reads_release_permits(tmp_path: Path) -> None:
    projections = [signal_projection.SignalProjection(i, "", {}, (), 0) for i in (1, 2, 3)]
    load = Mock(side_effect=projections)
    with closing(signal_projection.SignalProjectionReader()) as reader:
        for projection in projections:
            result = reader.read(tmp_path, reader_fn=load)
            assert (result.state, result.projection) == ("empty", projection)
            # Future waiters can wake before the worker finishes its callbacks.
            list(reader._executor.map(Barrier(2).wait, (5, 5)))
    assert load.call_count == 3


def test_signal_close_cancels_queued_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    busy, release = Barrier(3), Event()
    reader = signal_projection.SignalProjectionReader()

    def load_busy(_: Path) -> None:
        busy.wait(timeout=5)
        assert release.wait(5)

    def close_at_wait(futures: list[Future[object]], *, timeout: float) -> object:
        if current_thread() is main_thread():
            reader.close()
            assert futures[0].cancelled()
            timeout = 0  # Shutdown cancellation does not notify concurrent.futures.wait.
        return wait(futures, timeout=timeout)

    monkeypatch.setattr(signal_projection, "wait", close_at_wait)
    with ThreadPoolExecutor(2) as callers, closing(reader), ExitStack() as cleanup:
        cleanup.callback(release.set)
        monkeypatch.setattr(reader, "_slots", BoundedSemaphore(3))  # Admit one queued read.
        for _ in range(2):
            callers.submit(reader.read, tmp_path, reader_fn=load_busy)
        busy.wait(timeout=5)
        load_queued = Mock(return_value=None)
        result = reader.read(tmp_path, reader_fn=load_queued)
        assert (result.state, result.projection) == ("disconnected", None)
        load_queued.assert_not_called()
