"""BACKEND-P-002: an authenticated request opens the accounts store once, and nothing is cached.

Oracle (written by hand, not computed from the code under test): one authenticated GET is one
open of ``accounts.db`` (it was two: gate lookup, then renewal read). A session ended, an account
disabled or a session expired by another store handle (as the host CLI does) is refused by the very
next request (docs/rulings/2026-12-14-front-page-and-invite-passcodes.md, D-A3, D1050).
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from test_auth_gate import (
    ME,
    cookie,
    mint,
    send,
    serving,
    web,  # noqa: F401  (fixture)
)
from test_auth_gate import root as root  # noqa: PLC0414  (fixture)

from deploy_workflow.accounts import sessions, store
from react_frontend import Server, auth_gate


class Counter:
    def __init__(self) -> None:
        self.opens = 0
        self.statements = 0


@pytest.fixture
def counter(monkeypatch: pytest.MonkeyPatch) -> Counter:
    seen = Counter()
    real = sqlite3.connect

    def counting(*args: object, **kwargs: object) -> sqlite3.Connection:
        db = real(*args, **kwargs)  # type: ignore[call-overload]
        seen.opens += 1

        def trace(_statement: str) -> None:
            seen.statements += 1

        db.set_trace_callback(trace)
        return db

    monkeypatch.setattr(sqlite3, "connect", counting)
    return seen


@pytest.fixture
def served(root: Path, web: Path, tmp_path: Path) -> Iterator[tuple[Server, Path]]:  # noqa: F811
    accounts = tmp_path / "accounts-store"
    with serving(root, web, sign_in=True, accounts_dir=accounts) as server:
        yield server, accounts


@pytest.mark.parametrize("path", ["/auth/me", "/connected/reports"])
def test_one_authenticated_get_is_one_open_of_the_store(
    served: tuple[Server, Path], counter: Counter, path: str
) -> None:
    server, accounts = served
    token = mint(accounts)
    assert send(server, path, cookies=cookie(token))[0] == 200  # warm
    counter.opens = counter.statements = 0
    assert send(server, path, cookies=cookie(token))[0] == 200
    assert counter.opens == 1
    # The open preamble (about 12 statements) is paid once, not twice: well under the old 27.
    assert 0 < counter.statements < 20


def _revoke(accounts: Path, how: Callable[[sqlite3.Connection, str], None], token: str) -> None:
    db = store.open_db(accounts)  # a separate handle, as the host CLI's process would hold
    try:
        how(db, token)
    finally:
        db.close()


def test_a_session_ended_elsewhere_is_refused_by_the_next_request(
    served: tuple[Server, Path],
) -> None:
    server, accounts = served
    token = mint(accounts)
    assert json.loads(send(server, "/auth/me", cookies=cookie(token))[1]) == ME
    _revoke(accounts, lambda db, t: sessions.end_session(db, t), token)
    assert send(server, "/connected/reports", cookies=cookie(token))[0] == 401
    assert json.loads(send(server, "/auth/me", cookies=cookie(token))[1]) == {"account": None}


def test_an_account_disabled_elsewhere_is_refused_by_the_next_request(
    served: tuple[Server, Path],
) -> None:
    server, accounts = served
    token = mint(accounts)
    assert send(server, "/connected/reports", cookies=cookie(token))[0] == 200
    _revoke(accounts, lambda db, _t: store.disable_account(db, 1), token)
    assert send(server, "/connected/reports", cookies=cookie(token))[0] == 401


def test_a_session_is_refused_at_exactly_its_expiry_second(
    served: tuple[Server, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    server, accounts = served
    token = mint(accounts)
    db = store.open_db(accounts)
    try:
        row = db.execute("SELECT expires_at FROM sessions").fetchone()
    finally:
        db.close()
    expiry = datetime.fromisoformat(str(row["expires_at"]))
    clock = {"now": expiry}

    class Clock(datetime):
        @classmethod
        def now(cls, tz: object = None) -> Clock:  # type: ignore[override]
            return clock["now"]  # type: ignore[return-value]

    monkeypatch.setattr(auth_gate, "datetime", Clock)
    assert send(server, "/connected/reports", cookies=cookie(token))[0] == 401
    assert datetime.now(UTC) < expiry  # the real clock never reached it: only the gate's did
