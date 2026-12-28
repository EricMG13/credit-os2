"""Coverage logs a repeating store failure once per streak: ERROR with traceback on the first
failure of an exception type, DEBUG on repeats, ERROR again on a new type, one INFO on recovery.
The streak lives on the desk the reply is built through; the reply is the same whatever is logged.
Store failures are simulated by patching the read to raise."""

from __future__ import annotations

import logging
import sqlite3
from pathlib import Path
from typing import Any

import pytest
from test_coverage_service import _desk, _publication

from react_frontend import coverage, coverage_market
from react_frontend import market as market_desk
from react_frontend import screens as screen_service

MARKET_MESSAGE = "market store could not be read"
NEWS_MESSAGE = "Signal store could not be read for News"


class _Desk:
    """A desk whose snapshot read is under the test's control."""

    def __init__(self) -> None:
        self.error: Exception | None = None

    def snapshot(self) -> dict[str, Any]:
        if self.error is not None:
            raise self.error
        return {}

    def bands(self) -> dict[str, tuple[float, float]]:
        return {}


def _records(caplog: pytest.LogCaptureFixture, text: str) -> list[logging.LogRecord]:
    return [r for r in caplog.records if text in r.getMessage()]


def _call_market(desk: _Desk) -> tuple[Any, str | None]:
    return coverage._market(desk, {"catalogue": {"real": []}}, None, {}, ())  # type: ignore[arg-type]


def test_market_failures_log_one_error_then_debug_then_one_info_on_recovery(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    desk = _Desk()
    desk.error = sqlite3.OperationalError("database is locked")
    caplog.set_level(logging.DEBUG)
    for _ in range(3):
        assert _call_market(desk) == (None, coverage.MARKET_UNAVAILABLE)
    failed = _records(caplog, MARKET_MESSAGE)
    assert [r.levelno for r in failed] == [logging.ERROR, logging.DEBUG, logging.DEBUG]
    assert failed[0].exc_info is not None
    desk.error = None
    monkeypatch.setattr(market_desk, "issuer_identities", lambda *_: [])
    monkeypatch.setattr(coverage_market, "market_reply", lambda *_: {"issuers": {}})
    assert _call_market(desk) == ({"issuers": {}}, None)
    back = _records(caplog, "market store is readable again")
    assert len(back) == 1 and back[0].levelno == logging.INFO
    assert "after 3 failed" in back[0].getMessage()
    desk.error = sqlite3.OperationalError("database is locked")
    _call_market(desk)
    assert [r.levelno for r in _records(caplog, MARKET_MESSAGE)][-1] == logging.ERROR


def test_a_new_market_error_type_logs_its_traceback(caplog: pytest.LogCaptureFixture) -> None:
    desk = _Desk()
    caplog.set_level(logging.DEBUG)
    desk.error = OSError("disk gone")
    _call_market(desk)
    _call_market(desk)
    desk.error = sqlite3.DatabaseError("malformed")
    _call_market(desk)
    failed = _records(caplog, MARKET_MESSAGE)
    assert [r.levelno for r in failed] == [logging.ERROR, logging.DEBUG, logging.ERROR]
    assert failed[2].exc_info is not None and "DatabaseError" in failed[2].getMessage()


def test_two_desks_keep_independent_market_streaks(caplog: pytest.LogCaptureFixture) -> None:
    one, two = _Desk(), _Desk()
    one.error = two.error = OSError("disk gone")
    caplog.set_level(logging.DEBUG)
    _call_market(one)
    _call_market(two)
    assert [r.levelno for r in _records(caplog, MARKET_MESSAGE)] == [logging.ERROR, logging.ERROR]


def _bare_publication() -> dict[str, Any]:
    return {"catalogue": {"real": []}, "workspace": {"runs": {}}}


def test_news_failures_log_one_error_then_debug_then_one_info_on_recovery(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    desk = _Desk()
    failing = {"on": True}

    def read(*_: object) -> None:
        if failing["on"]:
            raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(screen_service, "signal_news", read)
    caplog.set_level(logging.DEBUG)
    for _ in range(3):
        assert coverage._news(_bare_publication(), tmp_path, desk) == (  # type: ignore[arg-type]
            None,
            coverage.NEWS_UNAVAILABLE,
        )
    failed = _records(caplog, NEWS_MESSAGE)
    assert [r.levelno for r in failed] == [logging.ERROR, logging.DEBUG, logging.DEBUG]
    assert failed[0].exc_info is not None
    failing["on"] = False
    assert coverage._news(_bare_publication(), tmp_path, desk) == (None, None)  # type: ignore[arg-type]
    back = _records(caplog, "Signal store is readable again")
    assert len(back) == 1 and "after 3 failed" in back[0].getMessage()


def test_market_and_news_streaks_on_one_desk_do_not_share_state(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    desk = _Desk()
    desk.error = OSError("disk gone")

    def broken(*_: object) -> None:
        raise OSError("disk gone")

    monkeypatch.setattr(screen_service, "signal_news", broken)
    caplog.set_level(logging.DEBUG)
    _call_market(desk)
    coverage._news(_bare_publication(), tmp_path, desk)  # type: ignore[arg-type]
    assert [r.levelno for r in _records(caplog, MARKET_MESSAGE)] == [logging.ERROR]
    assert [r.levelno for r in _records(caplog, NEWS_MESSAGE)] == [logging.ERROR]


def _levels(caplog: pytest.LogCaptureFixture, text: str) -> list[int]:
    return [r.levelno for r in caplog.records if text in r.getMessage()]


def test_news_streak_through_coverage_with_real_desk(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    desk = _desk(tmp_path, read=False)
    assert isinstance(desk, market_desk.Desk)
    on = {"v": True}

    def read(*_: object) -> None:
        if on["v"]:
            raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(screen_service, "signal_news", read)
    caplog.set_level(logging.DEBUG)
    replies = [coverage.coverage(_publication(), desk=desk, signal_root=tmp_path) for _ in range(3)]
    for r in replies:
        assert r is not None and r["newsError"] == coverage.NEWS_UNAVAILABLE and "news" not in r
    assert _levels(caplog, NEWS_MESSAGE) == [logging.ERROR, logging.DEBUG, logging.DEBUG]
    on["v"] = False
    ok = coverage.coverage(_publication(), desk=desk, signal_root=tmp_path)
    assert ok is not None and "newsError" not in ok
    assert (
        len([r for r in caplog.records if "Signal store is readable again" in r.getMessage()]) == 1
    )


def test_market_streak_through_coverage_with_real_desk(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    desk = _desk(tmp_path, read=False)

    def boom(self: object) -> None:
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(market_desk.Desk, "snapshot", boom)
    caplog.set_level(logging.DEBUG)
    for _ in range(3):
        r = coverage.coverage(_publication(), desk=desk, signal_root=None)
        assert (
            r is not None
            and r["market"] is None
            and r["marketError"] == coverage.MARKET_UNAVAILABLE
        )
    assert _levels(caplog, MARKET_MESSAGE) == [logging.ERROR, logging.DEBUG, logging.DEBUG]


def test_deskless_news_still_logs_every_call(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def broken(*_: object) -> None:
        raise OSError("gone")

    monkeypatch.setattr(screen_service, "signal_news", broken)
    caplog.set_level(logging.DEBUG)
    for _ in range(3):
        r = coverage.coverage(_publication(), signal_root=tmp_path)
        assert r is not None and r["newsError"] == coverage.NEWS_UNAVAILABLE and r["market"] is None
    assert _levels(caplog, NEWS_MESSAGE) == [logging.ERROR] * 3
