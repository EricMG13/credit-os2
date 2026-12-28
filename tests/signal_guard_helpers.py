"""Shared store/ledger helpers for the Signal AI guard tests (ai_pass and digest)."""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import signal_ai_fakes as fakes

from deploy_workflow.signal import ai_ledger, store
from deploy_workflow.signal.feeds import Entry

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)


def _db(root: Path) -> sqlite3.Connection:
    conn = store.open_db(root)
    ai_ledger.set_cap(conn, Decimal(15), NOW)
    return conn


def _pub(db: sqlite3.Connection, title: str, mins: int = 1) -> tuple[int, int]:
    sid = store.propose_source(db, f"Pub-{title}", "news", f"https://p.org/{title}", "o")
    store.set_source_state(db, sid, "approved")
    when = NOW - timedelta(minutes=mins)
    store.add_story(db, sid, Entry(title, f"https://p.org/{title}/1", when, "Pub."), when)
    return sid, int(db.execute("SELECT MAX(id) FROM stories").fetchone()[0])


def _ven_story(db: sqlite3.Connection, sid: int, title: str, body: str, mins: int = 2) -> int:
    st_id, ts = store.fresh_id(db, "stories"), (NOW - timedelta(minutes=mins)).isoformat()
    with store._write_transaction(db):
        db.execute(
            "INSERT INTO stories(id,source_id,title,link,link_key,title_key,published_at,"
            "fetched_at,summary,display_only_url,fetch_eligible)"
            " VALUES(?,?,?,'',?,?,?,?,?,'https://cs.com/1',0)",
            (st_id, sid, title, f"urn:v:{sid}:{st_id}", title.lower(), ts, ts, body),
        )
    return st_id


def _ven(db: sqlite3.Connection, dom: str, title: str, body: str, mins: int = 2) -> tuple[int, int]:
    sid, ts = store.fresh_id(db, "sources"), (NOW - timedelta(minutes=mins)).isoformat()
    with store._write_transaction(db):
        db.execute(
            "INSERT INTO sources(id,name,kind,url,state,proposed_by,created_at,"
            "shared_excerpt_permitted,ai_permitted)"
            " VALUES(?,?,'vendor_email',?,'approved','o',?,1,1)",
            (sid, dom, f"vendor-email://{dom}", ts),
        )
    return sid, _ven_story(db, sid, title, body, mins)


def _items(req: Any, skip: int = 2) -> list[dict[str, Any]]:
    return [json.loads(line) for line in req.messages[1].text.splitlines()[skip:-1]]


def _ans(req: Any) -> Any:
    return fakes.ok(fakes.labels_reply([fakes.label(int(item["id"])) for item in _items(req)]))


class _BarrierHandle:
    """Counts caller waits so normal exit joins before aborting without hanging if skipped."""

    def __init__(self, barrier: threading.Barrier) -> None:
        self._barrier = barrier
        self.waits = 0

    def wait(self) -> int:
        self.waits += 1
        return self._barrier.wait()

    def abort(self) -> None:
        self._barrier.abort()


@contextmanager
def _barrier(root: Path, sid: int, kind: str) -> Iterator[_BarrierHandle]:
    bar = threading.Barrier(2, timeout=5.0)
    err: list[Exception] = []
    handle = _BarrierHandle(bar)
    field = "ai_permitted" if kind == "ai" else "shared_excerpt_permitted"

    def worker() -> None:
        try:
            bar.wait()
            with closing(store.open_db(root)) as conn:
                store.set_source_policy(conn, sid, **{field: False})
            bar.wait()
        except (threading.BrokenBarrierError, sqlite3.Error, store.StoreError) as exc:
            err.append(exc)

    thread = threading.Thread(target=worker)
    thread.start()
    try:
        yield handle
        if handle.waits >= 2:
            thread.join(timeout=5.0)
    finally:
        bar.abort()
        thread.join(timeout=5.0)
    assert not thread.is_alive()
    assert err == []
