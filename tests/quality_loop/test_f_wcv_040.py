"""F-WCV-040 (D-WCV-001): the report reply carries the temperature bands the admin saved, so a
report page can judge its figures by them (redo spec 2026-11-30, section 1.5). The expected pairs
are the ones typed here."""

from __future__ import annotations

import json
import logging
import sqlite3
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pytest
from test_library_rv_wiring_answer_key import _layout

from react_frontend import _connected_reply
from react_frontend.market import Desk, Options

BANDS = {
    "leverage": (3.0, 4.0),
    "cover": (4.0, 3.0),
    "fcf_debt": (6.0, 1.0),
    "liquidity": (2.0, 1.2),
    "covenant_headroom": (25.0, 10.0),
}


def _snapshot(tmp_path: Path, **wiring: Any) -> dict[str, Any]:
    layout = _layout(tmp_path)
    reply = _connected_reply(layout, urlsplit("/connected/snapshot"), {}, {}, **wiring)
    assert reply is not None and reply.status == 200
    assert isinstance(reply.body, bytes)
    return json.loads(reply.body)  # type: ignore[no-any-return]


def test_the_report_reply_carries_the_saved_bands(tmp_path: Path) -> None:
    desk = Desk(tmp_path / "desk")
    desk.configure(Options(bands=dict(BANDS)))
    sent = _snapshot(tmp_path, market_desk=desk)["creditBands"]
    assert sent == {key: list(pair) for key, pair in BANDS.items()}


def test_without_a_desk_the_reply_names_no_bands(tmp_path: Path) -> None:
    assert "creditBands" not in _snapshot(tmp_path)


def test_unchanged_bands_leave_the_reply_as_published(tmp_path: Path) -> None:
    assert "creditBands" not in _snapshot(tmp_path, market_desk=Desk(tmp_path / "desk"))


class _BrokenDesk:
    def bands(self) -> dict[str, tuple[float, float]]:
        raise sqlite3.OperationalError("database is locked")


def test_an_unreadable_market_store_still_serves_the_report_and_is_logged(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.ERROR):
        body = _snapshot(tmp_path, market_desk=_BrokenDesk())
    assert "creditBands" not in body and body["workspace"]["runs"] is not None
    assert "the temperature bands could not be read" in caplog.text
