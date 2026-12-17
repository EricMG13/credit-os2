"""Unit tests for resets, the Admin states and disable (fix round 1 of changes 3 and 4).

Each test names the mistake it catches. Another connection is used only with a held write lock.
"""

from __future__ import annotations

import sqlite3
import threading
import time
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from account_fixtures import legacy_account
from test_invites import (
    NOW,
    WEEK,
    invite_ben,
    make_active,
    open_store,
    rows_of,
    snapshot_rows,
    watch_scrypt,
)

from deploy_workflow.accounts import attempts, credentials, invites, sessions, store

NAIVE = datetime(2026, 12, 14, 9, 0)  # no time zone
LATER = NOW + timedelta(minutes=10)


def blocked(
    folder: Path,
    db: sqlite3.Connection,
    change: Callable[[sqlite3.Connection], object],
    action: Callable[[sqlite3.Connection], object],
) -> object:
    """Run `action` on a second connection that waits on the write lock `db` holds; `change`
    is made and committed first. Returns the action's answer, or the name of what it raised."""
    out: list[object] = []
    arrived = threading.Event()

    def go() -> None:
        other = store.open_db(folder)
        other.set_trace_callback(lambda q: arrived.set() if q.startswith("BEGIN") else None)
        try:
            out.append(action(other))
        except (store.StoreError, sqlite3.Error) as exc:
            out.append(type(exc).__name__)
        finally:
            other.close()

    worker = threading.Thread(target=go)
    with store.write_transaction(db):
        worker.start()
        assert arrived.wait(60) and not out  # it is waiting on the lock, not finished
        time.sleep(0.05)
        assert not out
        change(db)
    worker.join(60)
    assert len(out) == 1
    return out[0]


def test_a_states_at_without_a_zone_is_refused_by_all_five_before_anything_happens(
    tmp_path: Path,
) -> None:
    # Mistake caught: no check, so with nobody invited a naive time is never compared and passes.
    db = open_store(tmp_path / "s")
    admin = make_active(db, "Ada Admin", "ada@example.org", "admin")
    ann = make_active(db, "Ann Example", "ann@example.org")
    calls: dict[str, Callable[[], object]] = {
        "directory": lambda: store.account_directory(db, states_at=NAIVE),
        "summary": lambda: store.account_summary(db, ann.id, states_at=NAIVE),
        "enable": lambda: store.enable_account_as_admin(db, admin.id, ann.id, states_at=NAIVE),
        "disable": lambda: store.disable_account_as_admin(db, admin.id, ann.id, states_at=NAIVE),
        "profile": lambda: store.set_profile_type_as_admin(
            db, admin.id, ann.id, "analyst", states_at=NAIVE
        ),
    }
    before = snapshot_rows(db)
    for name, call in calls.items():
        issued: list[str] = []
        db.set_trace_callback(issued.append)
        try:
            with pytest.raises(store.StoreError, match="timezone"):
                call()
        finally:
            db.set_trace_callback(None)
        assert issued == [], name  # refused before any query or transaction
    assert snapshot_rows(db) == before  # nothing was done before the refusal


@pytest.mark.parametrize("form", ["core", "admin"])
def test_a_reset_with_a_clock_without_a_zone_hashes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, form: str
) -> None:
    # Mistake caught: the code is made and hashed before the clock is looked at.
    db = open_store(tmp_path / "s")
    admin = make_active(db, "Ada Admin", "ada@example.org", "admin")
    ann = make_active(db, "Ann Example", "ann@example.org")
    calls = watch_scrypt(monkeypatch)
    with pytest.raises(store.StoreError):
        if form == "core":
            invites.reset(db, ann.id, now=NAIVE)
        else:
            invites.reset_as_admin(db, admin.id, ann.id, now=NAIVE)
    assert calls == []


@pytest.mark.parametrize("form", ["core", "admin"])
def test_a_reset_hashes_once_outside_any_transaction_through_the_one_helper(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, form: str
) -> None:
    # Mistake caught: hashing inside the write lock, or with a second copy of the scrypt call.
    db = open_store(tmp_path / "s")
    admin = make_active(db, "Ada Admin", "ada@example.org", "admin")
    ann = make_active(db, "Ann Example", "ann@example.org")
    seen: list[bool] = []
    real = credentials.hash_passcode

    def watch(passcode: str, salt: bytes) -> bytes:
        seen.append(db.in_transaction)
        return real(passcode, salt)

    monkeypatch.setattr(credentials, "hash_passcode", watch)
    if form == "core":
        invites.reset(db, ann.id, now=LATER)
    else:
        invites.reset_as_admin(db, admin.id, ann.id, now=LATER)
    assert seen == [False]


def test_a_reset_by_an_admin_disabled_while_it_waited_for_the_lock_is_refused(
    tmp_path: Path,
) -> None:
    # Mistake caught: the actor is read before the write lock, so a stale Admin can still reset.
    folder = tmp_path / "s"
    db = store.open_db(folder)
    admin = make_active(db, "Ada Admin", "ada@example.org", "admin")
    ann = make_active(db, "Ann Example", "ann@example.org")
    held = sessions.mint_session(db, ann.id, now=NOW)
    expected: list[list[tuple[object, ...]]] = []

    def disable_actor(conn: sqlite3.Connection) -> None:
        store._disable_account_locked(conn, admin.id)
        expected.append(snapshot_rows(conn))

    result = blocked(
        folder, db, disable_actor, lambda c: invites.reset_as_admin(c, admin.id, ann.id, now=LATER)
    )
    assert result == "ActorDisabled"
    assert snapshot_rows(db) == expected[0]  # Ann: passcode, session and invite as they were
    assert sessions.session_account(db, held, now=LATER) == ann


def test_a_disable_that_fails_part_way_changes_nothing(tmp_path: Path) -> None:
    # Mistake caught: the revoke is committed before the invite and devices are deleted.
    db = open_store(tmp_path / "s")
    ann, _ = invite_ben(db)
    make_active(db, "Ada Admin", "ada@example.org", "admin")
    held = sessions.mint_session(db, ann.id, now=NOW)
    with store.write_transaction(db):
        device = attempts.mint_device_in(db, ann.id, now=NOW)
    before = snapshot_rows(db)
    db.execute(
        "CREATE TRIGGER injected BEFORE DELETE ON devices BEGIN SELECT RAISE(ABORT,'x'); END"
    )
    with pytest.raises(sqlite3.Error):
        store.disable_account(db, ann.id)
    assert snapshot_rows(db) == before
    account = store.account_by_id(db, ann.id)
    assert account is not None and not account.disabled
    assert sessions.session_account(db, held, now=NOW) == account
    assert rows_of(db, "invites", ann.id) == 1 and attempts.known_device(db, ann.id, device)


def test_an_expired_invite_is_needs_invite_with_no_date(tmp_path: Path) -> None:
    # Mistake caught: the date is shown for any invite row, or an expired one still counts.
    db = open_store(tmp_path / "s")
    ben, invite = invite_ben(db)
    at = NOW + WEEK
    assert invite.expires_at == at
    row = store.account_summary(db, ben.id, states_at=at)
    assert row is not None and row["state"] == "needs_invite" and row["invite_expires_at"] is None
    listed = [r for r in store.account_directory(db, states_at=at) if r["id"] == ben.id]
    assert listed == [row]


def test_an_unauthorised_actor_is_refused_as_such_whatever_else_is_wrong(tmp_path: Path) -> None:
    # Mistake caught: the target or the email is judged before the actor.
    db = open_store(tmp_path / "s")
    reader = make_active(db, "Rae Reader", "rae@example.org")
    ann = make_active(db, "Ann Example", "ann@example.org")
    gone = make_active(db, "Dee Disabled", "dee@example.org")
    store.disable_account(db, gone.id)
    old = legacy_account(
        db, tenant_id="t", object_id="o", name="Old One", email="old@example.org",
        given_name=None, family_name=None, now=NOW,
    )  # fmt: skip
    before = snapshot_rows(db)
    with pytest.raises(store.NotAdmin):  # the email is in use
        invites.create_account_as_admin(
            db, reader.id, name="Ann Two", email=" ANN@example.org", profile_type="reader", now=NOW
        )
    for target in (9999, gone.id, old.id, ann.id):  # missing, disabled, no email, fine
        with pytest.raises(store.NotAdmin):
            invites.reset_as_admin(db, reader.id, target, now=LATER)
    assert snapshot_rows(db) == before


def test_the_directory_shows_which_accounts_are_disabled(tmp_path: Path) -> None:
    # Mistake caught: the `disabled` key is the same for every account.
    db = open_store(tmp_path / "s")
    make_active(db, "Ann Example", "ann@example.org")
    dee = make_active(db, "Dee Disabled", "dee@example.org")
    store.disable_account(db, dee.id)
    shown = {r["display_name"]: r["disabled"] for r in store.account_directory(db)}
    assert shown == {"Ann Example": False, "Dee Disabled": True}
