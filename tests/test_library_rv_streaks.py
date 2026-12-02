"""The Library `rv` reader keeps one failure streak per store (market, Signal), so a failure of
one store straight after the other's is still logged loudly, and each store's recovery logs its
own INFO. Reads the log at the surface where it is seen; reuses the answer key's helpers."""

from __future__ import annotations

import logging
import sqlite3
from pathlib import Path

import pytest
from test_library_rv_wiring_answer_key import _desk, _FaultDesk, _library_errors

from react_frontend import library_cards
from react_frontend import market as market_desk

LOGGER = "react_frontend.library_cards"


def _infos(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [
        r.getMessage() for r in caplog.records if r.name == LOGGER and r.levelno == logging.INFO
    ]


def _signal_fails(monkeypatch: pytest.MonkeyPatch, fails: bool) -> None:
    def identities(publication: object, signal_root: object) -> dict[str, object]:
        if fails:
            raise sqlite3.OperationalError("database is locked")
        return {}

    monkeypatch.setattr(market_desk, "issuer_identities", identities)


def test_each_store_has_its_own_streak(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    desk = _FaultDesk(_desk(tmp_path))
    caplog.set_level(logging.DEBUG)
    publication: dict[str, object] = {}

    desk.error = sqlite3.OperationalError("database is locked")
    assert library_cards.library_rv(desk, publication, None)["desk"] == "unreadable"
    assert len(_library_errors(caplog)) == 1

    # The market store reads again, the Signal store fails with the same exception type: its
    # first failure is its own streak's, so it is logged at ERROR, naming Signal.
    desk.error = None
    _signal_fails(monkeypatch, True)
    assert library_cards.library_rv(desk, publication, None)["desk"] == "unreadable"
    errors = _library_errors(caplog)
    assert len(errors) == 2
    assert "Signal" in errors[1].getMessage()

    # The market read succeeded on that call, so its INFO is logged there, not withheld.
    infos = _infos(caplog)
    assert len(infos) == 1
    assert "market" in infos[0]
    assert "Signal" not in infos[0]

    # The market store fails again: a first failure after a success, so ERROR, not DEBUG.
    desk.error = sqlite3.OperationalError("database is locked")
    library_cards.library_rv(desk, publication, None)
    assert len(_library_errors(caplog)) == 3

    # It reads again while the Signal failure repeats: the repeat is quiet, the market INFO logs.
    desk.error = None
    library_cards.library_rv(desk, publication, None)
    assert len(_library_errors(caplog)) == 3
    assert len(_infos(caplog)) == 2

    # Both stores read: the Signal INFO follows.
    _signal_fails(monkeypatch, False)
    assert library_cards.library_rv(desk, publication, None)["desk"] == "configured"
    infos = _infos(caplog)
    assert len(infos) == 3
    assert sum("Signal" in m for m in infos) == 1
    assert sum("market" in m and "Signal" not in m for m in infos) == 2
