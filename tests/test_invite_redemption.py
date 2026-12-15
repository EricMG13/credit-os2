"""B2a answer key, part 2: counting, judging and finishing a redemption.

Rows K2.3 to K2.5 and the invite half of equal work; also the write-lock row K2.12 for an invite.
`Gate` and `hold_the_write_lock_meanwhile` are imported by `test_sign_in_flow.py`.
"""

from __future__ import annotations

import hashlib
import sqlite3
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from test_invites import (
    BEN,
    NOW,
    TRIGGERS,
    WEEK,
    Browser,
    count_of,
    invite_ben,
    key_of,
    make_active,
    open_store,
    prepared,
    redeem,
    rows_of,
    watch_scrypt,
    write,
)

from deploy_workflow.accounts import attempts, credentials, invites, sessions, store

WRONG_CODE = "0000-0000-0000"


class Gate:
    """Patches the real scrypt so the hash waits on an event, and notes when it is inside."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.inside, self.release, real = threading.Event(), threading.Event(), hashlib.scrypt

        def wait(password: bytes, **kwargs: Any) -> bytes:
            self.inside.set()
            assert self.release.wait(30)
            return real(password, **kwargs)

        monkeypatch.setattr(hashlib, "scrypt", wait)


def hold_the_write_lock_meanwhile(
    tmp_path: Path, gate: Gate, bucket: str, hashing: Callable[[], bool]
) -> None:
    """While `hashing` waits inside the hash, another connection writes within a second."""
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(hashing)
        assert gate.inside.wait(10)
        other = store.open_db(tmp_path / "store")
        try:
            started = time.monotonic()
            with store.write_transaction(other):
                other.execute("UPDATE accounts SET profile_type='analyst' WHERE id=1")
            assert time.monotonic() - started < 1  # the write was not queued behind the hash
            assert not future.done()  # and the hash is still waiting
            assert count_of(other, bucket) == 1  # the attempt was counted and committed first
        finally:
            gate.release.set()
            other.close()
        assert future.result(timeout=30) is False  # and it ended without raising


def test_no_write_lock_is_held_while_an_invite_is_judged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = open_store(tmp_path)
    invite_ben(db)
    pending = invites.begin(db, BEN, now=NOW)
    assert pending is not None
    gate = Gate(monkeypatch)
    hold_the_write_lock_meanwhile(
        tmp_path, gate, attempts.invite_bucket(BEN), lambda: invites.judge(pending, WRONG_CODE)
    )


def test_a_clean_redemption_sets_everything_and_leaves_no_count(tmp_path: Path) -> None:
    db = open_store(tmp_path)
    other = make_active(db, "Other Person", "other@example.org")
    held = sessions.mint_session(db, other.id, now=NOW)
    sibling = sessions.mint_session(db, other.id, now=NOW)
    _, invite = invite_ben(db, "analyst")
    later = NOW + timedelta(minutes=5)
    signed = redeem(db, BEN, invite.code, now=later, browser=Browser(held))
    assert signed is not None
    assert signed.account.email_key == BEN and signed.account.profile_type == "analyst"
    assert count_of(db, attempts.invite_bucket(BEN)) is None  # its own attempt went back to zero
    stored = db.execute(
        "SELECT passcode_hash, passcode_salt, passcode_set_at FROM accounts WHERE id=?",
        (signed.account.id,),
    ).fetchone()
    assert datetime.fromisoformat(stored["passcode_set_at"]) == later
    assert credentials.check_passcode(
        prepared()[0], stored["passcode_hash"], stored["passcode_salt"]
    )
    assert rows_of(db, "invites", signed.account.id) == 0
    assert sessions.TOKEN.fullmatch(signed.session)
    assert sessions.session_account(db, signed.session, now=later) == signed.account
    assert signed.device is not None and attempts.known_device(db, signed.account.id, signed.device)
    assert rows_of(db, "sessions", other.id) == 1  # the one it replaced is deleted, not revoked
    assert sessions.session_account(db, sibling, now=later) == other  # the other one lives


def test_wrong_attempts_stay_counted_and_a_lock_made_meanwhile_is_lifted(tmp_path: Path) -> None:
    db = open_store(tmp_path)
    _, invite = invite_ben(db)
    bucket = attempts.invite_bucket(BEN)
    for _ in range(3):
        assert invites.begin(db, BEN, now=NOW) is not None
    pending = invites.begin(db, BEN, now=NOW)  # the fourth attempt, a right one, in flight
    assert pending is not None and invites.judge(pending, invite.code)
    assert invites.begin(db, BEN, now=NOW) is not None  # a fifth, wrong one: now locked
    assert count_of(db, bucket) == 5 and invites.begin(db, BEN, now=NOW) is None
    signed = invites.finish(db, pending, prepared()[1], now=NOW)
    assert signed is not None and count_of(db, bucket) == 4  # five wrong attempts is the only lock
    assert invites.begin(db, BEN, now=NOW) is not None


@pytest.mark.parametrize("sent", ["unknown", "another account's", "malformed"])
def test_a_device_cookie_that_is_not_the_accounts_is_replaced(tmp_path: Path, sent: str) -> None:
    db = open_store(tmp_path)
    bo = make_active(db, "Bo Example", "bo@example.org")
    ben, invite = invite_ben(db)
    with store.write_transaction(db):
        theirs = attempts.mint_device_in(db, bo.id, now=NOW)
    token = {"unknown": "A" * 43, "another account's": theirs, "malformed": "short"}[sent]
    signed = redeem(db, BEN, invite.code, browser=Browser(device=token))
    assert signed is not None and signed.device not in (None, token)
    assert signed.device is not None and attempts.known_device(db, ben.id, signed.device)
    assert rows_of(db, "devices", ben.id) == 1 and attempts.known_device(db, bo.id, theirs)


def test_a_known_device_cookie_gets_no_second_device(tmp_path: Path) -> None:
    db = open_store(tmp_path)
    ben, invite = invite_ben(db)
    with store.write_transaction(db):
        device = attempts.mint_device_in(db, ben.id, now=NOW)
    signed = redeem(db, BEN, invite.code, browser=Browser(device=device))
    assert signed is not None and signed.device is None and rows_of(db, "devices", ben.id) == 1


def test_expiry_is_exactly_seven_days_at_every_step(tmp_path: Path) -> None:
    db = open_store(tmp_path)
    account, invite = invite_ben(db)
    assert invite.expires_at == NOW + WEEK
    bucket = attempts.invite_bucket(BEN)
    assert redeem(db, BEN, invite.code, now=NOW + WEEK) is None and count_of(db, bucket) == 1
    inside = NOW + WEEK - timedelta(seconds=1)
    pending = invites.begin(db, BEN, now=inside)  # judged in time, finished when it has expired
    assert pending is not None and invites.judge(pending, invite.code)
    assert invites.finish(db, pending, prepared()[1], now=NOW + WEEK) is None
    assert count_of(db, bucket) == 2 and rows_of(db, "invites", account.id) == 1
    assert rows_of(db, "sessions", account.id) == 0
    assert db.execute("SELECT passcode_hash FROM accounts").fetchone()[0] is None
    assert redeem(db, BEN, invite.code, now=inside) is not None


def test_two_connections_redeem_one_code_once_and_the_winner_sets_the_passcode(
    tmp_path: Path,
) -> None:
    db = open_store(tmp_path)
    account, invite = invite_ben(db)
    typed = [prepared()[0], "second-" + prepared()[0]]
    hashes = [prepared()[1], credentials.prepare_passcode(typed[1])]  # made here, not in threads
    barrier = threading.Barrier(2, timeout=30)

    def worker(which: int) -> credentials.SignedIn | None:
        conn = store.open_db(tmp_path / "store")
        try:
            pending = invites.begin(conn, BEN, now=NOW)
            assert pending is not None and invites.judge(pending, invite.code)
            barrier.wait()  # both have judged the code right before either finishes
            return invites.finish(conn, pending, hashes[which], now=NOW)
        finally:
            conn.close()

    with ThreadPoolExecutor(2) as pool:
        outcomes = [f.result(timeout=60) for f in [pool.submit(worker, 0), pool.submit(worker, 1)]]
    assert sorted(o is None for o in outcomes) == [False, True]
    won = 0 if outcomes[0] is not None else 1
    stored = db.execute("SELECT passcode_hash, passcode_salt FROM accounts").fetchone()
    assert credentials.check_passcode(typed[won], stored[0], stored[1])
    assert not credentials.check_passcode(typed[1 - won], stored[0], stored[1])
    assert rows_of(db, "invites", account.id) == 0 and rows_of(db, "sessions", account.id) == 1
    assert rows_of(db, "devices", account.id) == 1
    assert count_of(db, attempts.invite_bucket(BEN)) == 1  # the loser's count stays


def judged_invite(
    db: sqlite3.Connection,
) -> tuple[store.Account, store.Account, str, invites.PendingInvite]:
    """Ben, invited; another account signed in elsewhere; Ben's code, counted and judged right."""
    other = make_active(db, "Other Person", "other@example.org")
    ben, invite = invite_ben(db)
    pending = invites.begin(db, BEN, now=NOW)
    assert pending is not None and invites.judge(pending, invite.code)
    return other, ben, sessions.mint_session(db, other.id, now=NOW), pending


def assert_nothing_redeemed(
    db: sqlite3.Connection, other: store.Account, ben: store.Account, held: str
) -> None:
    assert rows_of(db, "invites", ben.id) == 1 and rows_of(db, "sessions", ben.id) == 0
    assert rows_of(db, "devices", ben.id) == 0
    stored = db.execute("SELECT passcode_hash FROM accounts WHERE id=?", (ben.id,)).fetchone()
    assert stored[0] is None and count_of(db, attempts.invite_bucket(BEN)) == 1
    assert sessions.session_account(db, held, now=NOW) == other  # still signed in as before


def test_an_account_disabled_before_the_last_step_is_refused(tmp_path: Path) -> None:
    db = open_store(tmp_path)
    other, ben, held, pending = judged_invite(db)
    write(db, "UPDATE accounts SET disabled=1 WHERE id=?", ben.id)  # leaves the invite row
    assert invites.finish(db, pending, prepared()[1], now=NOW, old_session=held) is None
    assert_nothing_redeemed(db, other, ben, held)


def test_a_session_that_cannot_be_made_rolls_the_whole_redemption_back(tmp_path: Path) -> None:
    db = open_store(tmp_path)
    other, ben, held, pending = judged_invite(db)
    db.execute(TRIGGERS["sessions"])
    with pytest.raises((sqlite3.Error, store.StoreError)):
        invites.finish(db, pending, prepared()[1], now=NOW, old_session=held)
    assert_nothing_redeemed(db, other, ben, held)


def scenario(db: sqlite3.Connection, kind: str) -> tuple[str, str, datetime]:
    """An email, the code typed for it and the time, for each way a redemption is refused."""
    if kind == "unknown":
        return "nobody@example.org", "7K3M-9QWX-2HPD", NOW
    account, invite = invite_ben(db)
    if kind == "disabled":
        write(db, "UPDATE accounts SET disabled=1 WHERE id=?", account.id)  # leaves the invite row
    elif kind in ("no invite", "has a passcode"):
        write(db, "DELETE FROM invites WHERE account_id=?", account.id)
        if kind == "has a passcode":
            with store.write_transaction(db):
                credentials.write_passcode_in(db, account.id, prepared()[1], now=NOW)
    elif kind == "expired":
        return BEN, invite.code, NOW + WEEK
    elif kind in ("wrong", "malformed", "surrogate"):
        return BEN, {"wrong": WRONG_CODE, "malformed": "abc"}.get(kind, "\ud800" * 12), NOW
    return BEN, invite.code, NOW  # the right code, refused for another reason


@pytest.mark.parametrize(
    "kind",
    [
        "unknown",
        "disabled",
        "no invite",
        "has a passcode",
        "expired",
        "wrong",
        "malformed",
        "surrogate",
    ],
)
def test_every_refusal_costs_one_count_and_one_hash_and_judges_false(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    db = open_store(tmp_path)
    other = make_active(db, "Other Person", "other@example.org")
    held = sessions.mint_session(db, other.id, now=NOW)
    email, code, now = scenario(db, kind)
    calls = watch_scrypt(monkeypatch)
    pending = invites.begin(db, key_of(email), now=now)
    assert pending is not None and calls == []  # the count step hashes nothing
    assert count_of(db, attempts.invite_bucket(key_of(email))) == 1
    assert invites.judge(pending, code) is False and len(calls) == 1  # one hash, never a match
    assert redeem(db, email, code, now=now, browser=Browser(held)) is None
    assert sessions.session_account(db, held, now=NOW) == other  # a refusal keeps the old session


def test_a_locked_bucket_answers_without_judging(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = open_store(tmp_path)
    for _ in range(5):
        attempts.count(db, attempts.invite_bucket(BEN), now=NOW)
    calls = watch_scrypt(monkeypatch)
    assert invites.begin(db, BEN, now=NOW + timedelta(minutes=59)) is None and calls == []
    assert invites.begin(db, BEN, now=NOW + timedelta(minutes=61)) is not None
