"""``sessions.refresh`` (K2.9) and ``auth_gate.sets_session_cookie`` (K3a.4, the deciding part).

Real store, the clock handed in, writes counted from the connection. ``SESSION_LENGTH`` is read,
never restated."""

import hashlib
import sqlite3
import threading
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta, timezone
from functools import partial
from pathlib import Path
from typing import Any

import pytest
from account_fixtures import get_or_make_account

from deploy_workflow import http_base
from deploy_workflow.accounts import sessions, store
from deploy_workflow.accounts.store import utc_text
from react_frontend import auth_gate

BASE = datetime(2026, 3, 1, 12, 0, 0, tzinfo=UTC)
HOUR = timedelta(hours=1)
MICRO = timedelta(microseconds=1)
NAME = "credit_os_session"


@pytest.fixture
def db(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = store.open_db(tmp_path / "accounts")
    yield connection
    connection.close()


def new_session(db: sqlite3.Connection, created: datetime, email: str = "a@example.org") -> str:
    account = get_or_make_account(db, "A. Kovac", email, now=created)
    return sessions.mint_session(db, account.id, now=created)


def times(db: sqlite3.Connection, token: str) -> tuple[str, str, str]:
    row = db.execute(
        "SELECT created_at, last_used_at, expires_at FROM sessions WHERE token_hash=?",
        (hashlib.sha256(token.encode()).hexdigest(),),
    ).fetchone()
    return row["created_at"], row["last_used_at"], row["expires_at"]


def counted(db: sqlite3.Connection, call: Callable[[], bool]) -> tuple[bool, int, int]:
    """The answer, the rows changed and the data statements run, read off the connection."""
    seen: list[str] = []
    db.set_trace_callback(seen.append)
    before = db.total_changes
    try:
        answer = call()
    finally:
        db.set_trace_callback(None)
    writes = [s for s in seen if s.lstrip().upper().startswith(("UPDATE", "INSERT", "DELETE"))]
    return answer, db.total_changes - before, len(writes)


def assert_untouched(db: sqlite3.Connection, token: str, now: datetime) -> None:
    before = times(db, token)
    assert counted(db, lambda: sessions.refresh(db, token, now=now)) == (False, 0, 0)
    assert times(db, token) == before


def test_the_constants() -> None:
    assert sessions.REFRESH_AFTER == HOUR


@pytest.mark.parametrize("micro", [0, 500000], ids=["whole-second", "with-fraction"])
@pytest.mark.parametrize(
    ("age", "writes"),
    [
        (timedelta(minutes=59), False),
        (HOUR - MICRO, False),
        (HOUR, True),
        (HOUR + MICRO, True),
        (timedelta(minutes=61), True),
    ],
    ids=["59m", "60m-1us", "60m", "60m+1us", "61m"],
)
def test_refresh_writes_once_from_an_hour_of_age(
    db: sqlite3.Connection, micro: int, age: timedelta, writes: bool
) -> None:
    created = BASE.replace(microsecond=micro)
    token = new_session(db, created)
    before, now = times(db, token), created + age
    answer, changed, statements = counted(db, lambda: sessions.refresh(db, token, now=now))
    assert (answer, changed, statements) == ((True, 1, 1) if writes else (False, 0, 0))
    made, used, expires = times(db, token)
    assert made == before[0]
    if writes:
        assert datetime.fromisoformat(used) == now
        assert datetime.fromisoformat(expires) == now + sessions.SESSION_LENGTH
    else:
        assert (made, used, expires) == before


def test_refresh_reads_an_instant_not_a_wall_clock(db: sqlite3.Connection) -> None:
    token = new_session(db, BASE)
    now = (BASE + timedelta(minutes=61)).astimezone(timezone(timedelta(hours=5, minutes=30)))
    assert sessions.refresh(db, token, now=now) is True
    assert datetime.fromisoformat(times(db, token)[2]) == BASE + timedelta(minutes=61) + (
        sessions.SESSION_LENGTH
    )


def test_a_second_call_at_the_same_minute_is_refused(db: sqlite3.Connection) -> None:
    token = new_session(db, BASE)
    now = BASE + timedelta(minutes=61)
    assert sessions.refresh(db, token, now=now) is True
    assert counted(db, lambda: sessions.refresh(db, token, now=now)) == (False, 0, 0)
    assert sessions.refresh(db, token, now=now + timedelta(minutes=59)) is False
    assert sessions.refresh(db, token, now=now + HOUR) is True


def test_a_last_use_after_now_writes_nothing(db: sqlite3.Connection) -> None:
    token = new_session(db, BASE)
    assert_untouched(db, token, BASE - timedelta(minutes=61))
    assert_untouched(db, token, BASE - HOUR - sessions.SESSION_LENGTH)


def test_an_expired_row_is_not_revived(db: sqlite3.Connection) -> None:
    token = new_session(db, BASE)
    expiry = BASE + sessions.SESSION_LENGTH
    assert_untouched(db, token, expiry)
    assert_untouched(db, token, expiry + MICRO)  # text order would call this still live
    west = timezone(timedelta(hours=-8))  # the same instant, written with another offset
    assert_untouched(db, token, (expiry + MICRO).astimezone(west))
    assert_untouched(db, token, expiry + timedelta(days=1))
    assert sessions.refresh(db, token, now=expiry - MICRO) is True  # still live a moment before


def test_a_fraction_in_the_stored_time_does_not_change_the_answer(db: sqlite3.Connection) -> None:
    half = BASE.replace(microsecond=500000)
    token = new_session(db, half)  # stored with a fraction; the clocks below have none
    assert_untouched(db, token, BASE + HOUR)  # 59 minutes 59.5 seconds old
    assert_untouched(db, token, BASE + sessions.SESSION_LENGTH + timedelta(seconds=1))
    assert sessions.refresh(db, token, now=BASE + HOUR + timedelta(seconds=1)) is True
    whole = new_session(db, BASE, "b@example.org")  # stored without one; the clock has one
    assert_untouched(db, whole, BASE + sessions.SESSION_LENGTH + MICRO)
    assert sessions.refresh(db, whole, now=BASE + sessions.SESSION_LENGTH - MICRO) is True


def test_a_revoked_row_is_not_revived(db: sqlite3.Connection) -> None:
    token = new_session(db, BASE)
    db.execute("UPDATE sessions SET expires_at=created_at")
    db.commit()
    assert_untouched(db, token, BASE + timedelta(minutes=61))
    # revoked and not yet "expired" by the clock: only the revocation rule can refuse it
    later = utc_text(BASE + timedelta(days=10))
    db.execute("UPDATE sessions SET created_at=?, expires_at=?", (later, later))
    db.commit()
    assert_untouched(db, token, BASE + timedelta(minutes=61))


def test_a_disabled_account_is_not_revived(db: sqlite3.Connection) -> None:
    token = new_session(db, BASE)
    db.execute("UPDATE accounts SET disabled=1")  # only the account: the session row is live
    db.commit()
    assert_untouched(db, token, BASE + timedelta(minutes=61))


def test_a_token_that_is_not_a_session_writes_nothing(db: sqlite3.Connection) -> None:
    new_session(db, BASE)
    now = BASE + timedelta(minutes=61)
    for token in ("", "short", "x" * 43, "!" * 43, "x" * 44):
        assert counted(db, partial(sessions.refresh, db, token, now=now)) == (False, 0, 0)


def test_a_naive_clock_is_refused_and_writes_nothing(db: sqlite3.Connection) -> None:
    token = new_session(db, BASE)
    before = times(db, token)
    with pytest.raises(store.StoreError):
        sessions.refresh(db, token, now=datetime(2026, 3, 1, 14, 0))
    assert times(db, token) == before


def test_only_the_named_session_is_renewed(db: sqlite3.Connection) -> None:
    mine = new_session(db, BASE)
    twin = new_session(db, BASE)  # the same account, another browser
    other = new_session(db, BASE, "b@example.org")
    kept = {token: times(db, token) for token in (twin, other)}
    assert sessions.refresh(db, mine, now=BASE + timedelta(minutes=61)) is True
    assert {token: times(db, token) for token in (twin, other)} == kept
    account = sessions.session_account(db, mine, now=BASE + timedelta(minutes=62))
    assert account is not None
    assert account.email == "a@example.org"  # the token did not change


def test_of_two_requests_at_minute_61_exactly_one_writes(tmp_path: Path) -> None:
    folder = tmp_path / "accounts"
    setup = store.open_db(folder)
    tokens = [new_session(setup, BASE) for _ in range(25)]
    setup.close()
    now = BASE + timedelta(minutes=61)
    for token in tokens:
        answers: list[bool] = []
        barrier = threading.Barrier(2)

        def request(
            token: str = token,
            answers: list[bool] = answers,
            barrier: threading.Barrier = barrier,
        ) -> None:
            own = store.open_db(folder)
            try:
                barrier.wait(timeout=10)
                answers.append(sessions.refresh(own, token, now=now))
            finally:
                own.close()

        threads = [threading.Thread(target=request) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert sorted(answers) == [False, True]


# -- who sets the cookie: the deciding function ------------------------------------------------

OWN = f"{NAME}=" + "t" * 43 + "; HttpOnly; Path=/; Max-Age=60"
CLEARED = f"{NAME}=; Max-Age=0; Path=/"
DEVICE = "credit_os_device=" + "d" * 43 + "; Path=/"


@pytest.mark.parametrize(
    ("make", "name", "sets"),
    [
        (lambda: http_base.Reply(200, b""), NAME, False),
        (lambda: http_base.Reply(200, b"", cookies=(OWN,)), NAME, True),
        (lambda: http_base.Reply(200, b"", cookies=(CLEARED,)), NAME, True),
        (lambda: http_base.Reply(200, b"", cookies=(DEVICE, OWN)), NAME, True),
        (lambda: http_base.Reply(200, b"", cookies=(DEVICE,)), NAME, False),
        (lambda: http_base.Reply(204, b"", {"Set-Cookie": CLEARED}), NAME, True),
        (lambda: http_base.Reply(204, b"", {"set-cookie": OWN}), NAME, True),
        (lambda: http_base.Reply(204, b"", {"SET-COOKIE": OWN}), NAME, True),
        (lambda: http_base.Reply(204, b"", {"Set-Cookie": DEVICE}), NAME, False),
        (lambda: http_base.Reply(200, b"", {"X-Note": OWN}), NAME, False),
        (lambda: http_base.Reply(200, b"", cookies=(f"x{OWN}",)), NAME, False),
        (lambda: http_base.Reply(200, b"", cookies=(f"{NAME}_extra=1; Path=/",)), NAME, False),
        (lambda: http_base.Reply(200, b"", {"Set-Cookie": f"{NAME}_extra=1"}), NAME, False),
        (lambda: http_base.Reply(200, b"", cookies=(f"__Host-{OWN}",)), NAME, False),
        (lambda: http_base.Reply(200, b"", cookies=(f"__Host-{OWN}",)), f"__Host-{NAME}", True),
        (lambda: http_base.Reply(200, b"", cookies=(OWN,)), f"__Host-{NAME}", False),
    ],
)
def test_the_reply_that_sets_the_cookie_is_found(
    make: Callable[[], http_base.Reply], name: str, sets: bool
) -> None:
    assert auth_gate.sets_session_cookie(make(), name) is sets


def test_session_account_stays_read_only_at_minute_61(db: sqlite3.Connection) -> None:
    token = new_session(db, BASE)
    now = BASE + timedelta(minutes=61)
    found = counted(db, lambda: sessions.session_account(db, token, now=now) is not None)
    assert found == (True, 0, 0)


@pytest.mark.parametrize(
    "change",
    ["UPDATE sessions SET expires_at=created_at", "UPDATE accounts SET disabled=1"],
    ids=["session revoked", "account disabled"],
)
def test_the_read_happens_inside_the_write_lock(tmp_path: Path, change: str) -> None:
    """The change is held uncommitted by another connection until ``refresh`` has begun its first
    locking statement; a refresh that read the row before the lock would revive it."""
    folder = tmp_path / "accounts"
    holder = store.open_db(folder)
    token = new_session(holder, BASE)
    before = times(holder, token)
    locking = threading.Event()
    answers: list[bool] = []

    def request() -> None:
        reader = store.open_db(folder)
        reader.set_trace_callback(
            lambda sql: (
                locking.set()
                if sql.lstrip().upper().startswith(("BEGIN IMMEDIATE", "BEGIN EXCLUSIVE", "UPDATE"))
                else None
            )
        )
        try:
            answers.append(sessions.refresh(reader, token, now=BASE + timedelta(minutes=61)))
        finally:
            reader.close()

    holder.execute("BEGIN IMMEDIATE")
    holder.execute(change)
    thread = threading.Thread(target=request)
    thread.start()
    assert locking.wait(timeout=10)
    holder.execute("COMMIT")
    thread.join(timeout=20)
    assert not thread.is_alive()
    assert answers == [False]
    after = times(holder, token)
    assert after[1] == before[1]  # last use not moved
    assert datetime.fromisoformat(after[2]) <= datetime.fromisoformat(before[2])  # not extended
    holder.close()


@pytest.mark.parametrize(
    ("make", "expected"),
    [
        (lambda: http_base.Reply(200, b"", {"Set-Cookie": f" {OWN}"}), True),
        (lambda: http_base.Reply(200, b"", {"set-cookie": f"\t{CLEARED}"}), True),
        (lambda: http_base.Reply(200, b"", cookies=(f"  {OWN}",)), True),
        (lambda: http_base.Reply(200, b"", {"Set-Cookie": f" x{OWN}"}), False),
    ],
)
def test_sets_session_cookie_strips_leading_whitespace(
    make: Callable[[], http_base.Reply], expected: bool
) -> None:
    assert auth_gate.sets_session_cookie(make(), NAME) is expected


def test_refresh_due_returns_false_for_revoked_expired_or_disabled_sessions(
    db: sqlite3.Connection,
) -> None:
    def trace_due(token: str, now: datetime) -> tuple[bool, list[str]]:
        seen: list[str] = []
        db.set_trace_callback(seen.append)
        before = db.total_changes
        try:
            due = sessions.refresh_due(db, token, now=now)
        finally:
            db.set_trace_callback(None)
        assert db.total_changes == before
        return due, seen

    revoked = new_session(db, BASE, "revoked@example.org")
    revoked_hash = hashlib.sha256(revoked.encode()).hexdigest()
    db.execute("UPDATE sessions SET expires_at=created_at WHERE token_hash=?", (revoked_hash,))
    db.commit()
    due_revoked, sql_revoked = trace_due(revoked, BASE + timedelta(minutes=61))
    assert due_revoked is False
    assert not any(s.lstrip().upper().startswith("BEGIN") for s in sql_revoked)

    # revoked and not yet "expired" by the clock: only s.expires_at != s.created_at refuses it
    later = utc_text(BASE + timedelta(days=10))
    db.execute(
        "UPDATE sessions SET created_at=?, expires_at=? WHERE token_hash=?",
        (later, later, revoked_hash),
    )
    db.commit()
    due_revoked_future, sql_revoked_future = trace_due(revoked, BASE + timedelta(minutes=61))
    assert due_revoked_future is False
    assert not any(s.lstrip().upper().startswith("BEGIN") for s in sql_revoked_future)

    expired = new_session(db, BASE, "expired@example.org")
    expiry = BASE + sessions.SESSION_LENGTH
    west = timezone(timedelta(hours=-8))
    for when in (expiry, expiry + MICRO, (expiry + MICRO).astimezone(west)):
        due_expired, sql_expired = trace_due(expired, when)
        assert due_expired is False
        assert not any(s.lstrip().upper().startswith("BEGIN") for s in sql_expired)

    disabled = new_session(db, BASE, "disabled@example.org")
    db.execute("UPDATE accounts SET disabled=1 WHERE email='disabled@example.org'")
    db.commit()
    due_disabled, sql_disabled = trace_due(disabled, BASE + timedelta(minutes=61))
    assert due_disabled is False
    assert not any(s.lstrip().upper().startswith("BEGIN") for s in sql_disabled)


@pytest.mark.parametrize(
    "bad",
    [OWN, OWN.encode("ascii"), bytearray(OWN.encode("ascii")), {OWN: "1"}],
)
def test_reply_rejects_bare_str_or_bytes_cookies(bad: Any) -> None:
    with pytest.raises(TypeError):
        http_base.Reply(200, b"", cookies=bad)
