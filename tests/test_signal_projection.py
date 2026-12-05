from __future__ import annotations

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from threading import Event
from unittest.mock import Mock
from urllib.parse import urlsplit

import pytest

from deploy_workflow.market_file import MarketIssuer
from deploy_workflow.signal import issuers, store
from react_frontend import market, screens, signal_host
from react_frontend.coverage_engine import signal_projection as sp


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
    desk.update_pinned_signal_identities((), generation=5)
    reopened = market.Desk(tmp_path)
    reopened.update_pinned_signal_identities(old, generation=4)
    assert reopened.pinned_signal_identities() == ()


def test_reader_never_submits_a_third_wedged_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    reader, release = sp.SignalProjectionReader(), Event()
    submit = Mock(wraps=reader._executor.submit)
    monkeypatch.setattr(reader._executor, "submit", submit)

    def load(_: Path) -> None:
        release.wait(2)

    try:
        for _ in range(4):
            assert reader.read(tmp_path, deadline_s=0.1, reader_fn=load).state == "locked"
        assert submit.call_count == 2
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
