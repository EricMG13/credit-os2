import sqlite3
from collections.abc import Callable
from concurrent.futures import Future
from contextlib import closing
from decimal import Decimal
from pathlib import Path
from threading import Event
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


def test_pin_io_runs_outside_the_snapshot_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    desk = market.Desk(tmp_path)
    exists, refuse_links = Path.exists, market._refuse_links
    checked: list[tuple[str, bool]] = []

    def check_exists(path: Path) -> bool:
        if path == desk._store:
            checked.append(("exists", desk._pin_lock.locked()))
        return exists(path)

    def check_links(path: Path) -> None:
        if path == desk._store:
            checked.append(("links", desk._pin_lock.locked()))
        refuse_links(path)

    monkeypatch.setattr(Path, "exists", check_exists)
    monkeypatch.setattr(market, "_refuse_links", check_links)
    pins = (MarketIssuer("issuer", "Issuer"),)
    desk.update_pinned_signal_identities(())
    desk.update_pinned_signal_identities(pins)
    assert desk.pinned_signal_identities() == pins
    assert set(checked) == {("exists", False), ("links", False)}

    target = desk._store.rename(desk._store.with_suffix(".saved"))
    desk._store.symlink_to(target)
    with pytest.raises(sqlite3.DatabaseError, match="cannot use links"):
        desk.pinned_signal_identities()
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

    def timed_submit(
        load: Callable[..., signal_projection.SignalProjection | None], *args: Path
    ) -> Future[signal_projection.SignalProjection | None]:
        nonlocal now
        now = elapsed
        return submit(load, *args)

    wait = Mock(wraps=signal_projection.wait)
    monkeypatch.setattr(signal_projection, "monotonic", lambda: now)
    monkeypatch.setattr(signal_projection, "wait", wait)
    monkeypatch.setattr(reader._executor, "submit", timed_submit)
    try:
        reader.read(tmp_path, reader_fn=lambda _: None)
        assert wait.call_args.kwargs["timeout"] == pytest.approx(remaining)
    finally:
        reader.close()


def test_signal_close_disconnects_a_running_read(tmp_path: Path) -> None:
    projection = signal_projection.SignalProjection(1, "2026-12-05T12:00:00Z", {}, (), 0)

    def close_during_load(_: Path) -> signal_projection.SignalProjection:
        reader.close()
        return projection

    with closing(signal_projection.SignalProjectionReader()) as reader:
        assert reader.read(tmp_path, reader_fn=lambda _: projection).state == "empty"
        assert reader.read(tmp_path, reader_fn=close_during_load).state == "disconnected"
        assert reader.read(tmp_path).state == "disconnected"
