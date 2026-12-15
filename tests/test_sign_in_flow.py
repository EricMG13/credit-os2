"""B2b answer key, part 4: the sign-in steps, count, judge, finish (rows K2.10 to K2.12).

Equal work for every refusal, the known-browser buckets, a credential changed between the steps,
a failure inside the last step, and no hash made while the write lock is held.
"""

from __future__ import annotations

import logging
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from test_invite_redemption import Gate, hold_the_write_lock_meanwhile
from test_invites import (
    BEN,
    NEW_BROWSER,
    NOW,
    TRIGGERS,
    Browser,
    count_of,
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

EMAIL = "ann@example.org"
WRONG = "not-the-passcode-0"


def sign_in(
    db: sqlite3.Connection,
    typed: str,
    *,
    email: str = EMAIL,
    now: datetime = NOW,
    browser: Browser = NEW_BROWSER,
) -> credentials.SignedIn | None:
    """The three steps of a sign-in; None when any step refuses."""
    pending = credentials.begin_sign_in(db, key_of(email), device=browser.device, now=now)
    if pending is None or not credentials.judge_sign_in(pending, typed):
        return None
    return credentials.finish_sign_in(
        db, pending, now=now, old_session=browser.session, device=browser.device
    )


def test_a_correct_sign_in_leaves_the_count_as_found_and_swaps_only_its_session(
    tmp_path: Path,
) -> None:
    db = open_store(tmp_path)
    ann = make_active(db, "Ann Example", EMAIL)
    held = sessions.mint_session(db, ann.id, now=NOW)
    sibling = sessions.mint_session(db, ann.id, now=NOW)
    assert sign_in(db, WRONG) is None and sign_in(db, WRONG) is None
    later = NOW + timedelta(minutes=1)
    signed = sign_in(db, prepared()[0], browser=Browser(held), now=later)
    assert signed is not None and signed.account == ann
    assert count_of(db, attempts.new_bucket(EMAIL)) == 2  # the wrong ones stay
    assert sessions.session_account(db, held, now=later) is None
    assert sessions.session_account(db, sibling, now=later) == ann  # her other browser lives
    assert sessions.session_account(db, signed.session, now=later) == ann
    assert rows_of(db, "sessions", ann.id) == 2  # sibling and new: the old row is deleted
    assert signed.device is not None and attempts.known_device(db, ann.id, signed.device)
    assert credentials.knows_browser(db, EMAIL, signed.device)


def test_five_wrong_attempts_are_the_only_lock_even_when_one_is_in_flight(tmp_path: Path) -> None:
    db = open_store(tmp_path)
    make_active(db, "Ann Example", EMAIL)
    bucket = attempts.new_bucket(EMAIL)
    for _ in range(3):
        assert credentials.begin_sign_in(db, EMAIL, now=NOW) is not None
    pending = credentials.begin_sign_in(db, EMAIL, now=NOW)  # the fourth, a right one, in flight
    assert pending is not None and credentials.judge_sign_in(pending, prepared()[0])
    assert credentials.begin_sign_in(db, EMAIL, now=NOW) is not None  # a fifth, wrong: locked
    assert count_of(db, bucket) == 5 and credentials.begin_sign_in(db, EMAIL, now=NOW) is None
    assert credentials.finish_sign_in(db, pending, now=NOW) is not None
    assert count_of(db, bucket) == 4 and credentials.begin_sign_in(db, EMAIL, now=NOW) is not None


def test_a_known_browser_signs_in_while_strangers_hold_the_new_browser_bucket(
    tmp_path: Path,
) -> None:
    db = open_store(tmp_path)
    ann = make_active(db, "Ann Example", EMAIL)
    first = sign_in(db, prepared()[0])
    assert first is not None and first.device is not None
    mine = Browser(device=first.device)
    for _ in range(5):
        assert sign_in(db, WRONG) is None
    assert credentials.begin_sign_in(db, EMAIL, now=NOW) is None  # a new browser is locked out
    signed = sign_in(db, prepared()[0], browser=mine)
    assert signed is not None and signed.device is None  # it already holds a device cookie
    assert count_of(db, attempts.device_bucket(first.device)) is None
    assert rows_of(db, "devices", ann.id) == 1
    assert sign_in(db, WRONG, browser=mine) is None
    assert count_of(db, attempts.device_bucket(first.device)) == 1
    assert count_of(db, attempts.new_bucket(EMAIL)) == 5


@pytest.mark.parametrize("sent", ["unknown", "another account's", "malformed", "revoked"])
def test_a_device_cookie_that_is_not_the_accounts_counts_as_a_new_browser(
    tmp_path: Path, sent: str
) -> None:
    db = open_store(tmp_path)
    ann = make_active(db, "Ann Example", EMAIL)
    bo = make_active(db, "Bo Example", "bo@example.org")
    old = sign_in(db, prepared()[0])  # Ann's own device, revoked below
    assert old is not None and old.device is not None
    with store.write_transaction(db):
        theirs = attempts.mint_device_in(db, bo.id, now=NOW)
    store.disable_account(db, ann.id)  # forgets her devices
    store.enable_account(db, ann.id)
    token = {"unknown": "A" * 43, "another account's": theirs, "malformed": "short"}.get(
        sent, old.device
    )
    stranger = Browser(device=token)
    for _ in range(5):
        assert sign_in(db, WRONG, browser=stranger) is None
    assert count_of(db, attempts.new_bucket(EMAIL)) == 5  # counted as a new browser
    assert count_of(db, attempts.device_bucket(token)) is None
    assert credentials.begin_sign_in(db, EMAIL, device=token, now=NOW) is None  # and locked
    write(db, "DELETE FROM sign_in_attempts")
    signed = sign_in(db, prepared()[0], browser=stranger)
    assert signed is not None and signed.device not in (None, token)
    assert signed.device is not None and attempts.known_device(db, ann.id, signed.device)
    assert attempts.known_device(db, bo.id, theirs) and rows_of(db, "devices", bo.id) == 1


def test_knows_browser_is_a_read_for_the_named_email_only(tmp_path: Path) -> None:
    db = open_store(tmp_path)
    ann = make_active(db, "Ann Example", EMAIL)
    bo = make_active(db, "Bo Example", "bo@example.org")
    with store.write_transaction(db):
        mine = attempts.mint_device_in(db, ann.id, now=NOW)
        theirs = attempts.mint_device_in(db, bo.id, now=NOW)
    changes = db.total_changes
    assert credentials.knows_browser(db, EMAIL, mine)
    for email, token in (
        (EMAIL, theirs),
        ("bo@example.org", mine),
        ("nobody@example.org", mine),
        (EMAIL, "short"),
    ):
        assert not credentials.knows_browser(db, email, token)
    assert db.total_changes == changes and not db.in_transaction


@pytest.mark.parametrize(
    "kind",
    ["unknown", "disabled", "no passcode", "wrong", "short", "long", "surrogate"],
)
def test_every_refusal_costs_one_count_and_one_hash_and_judges_false(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    db = open_store(tmp_path)
    ann = make_active(db, "Ann Example", EMAIL)
    typed = {"short": "abc", "long": "x" * 1025, "surrogate": "\ud800" * 12}.get(kind, WRONG)
    email = "nobody@example.org" if kind == "unknown" else EMAIL
    if kind == "disabled":
        write(db, "UPDATE accounts SET disabled=1")
        typed = prepared()[0]  # even the right passcode
    elif kind == "no passcode":
        sql = "UPDATE accounts SET passcode_hash=NULL, passcode_salt=NULL, passcode_set_at=NULL"
        write(db, sql)
        typed = prepared()[0]
    calls = watch_scrypt(monkeypatch)
    pending = credentials.begin_sign_in(db, key_of(email), now=NOW)
    assert pending is not None and calls == []  # the count step hashes nothing
    assert count_of(db, attempts.new_bucket(key_of(email))) == 1
    assert credentials.judge_sign_in(pending, typed) is False and len(calls) == 1
    assert sign_in(db, typed, email=email) is None and rows_of(db, "sessions", ann.id) == 0


def test_a_locked_bucket_answers_without_judging(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = open_store(tmp_path)
    make_active(db, "Ann Example", EMAIL)
    for _ in range(5):
        assert sign_in(db, WRONG) is None
    calls = watch_scrypt(monkeypatch)
    assert credentials.begin_sign_in(db, EMAIL, now=NOW + timedelta(minutes=59)) is None
    assert calls == [] and sign_in(db, prepared()[0], now=NOW + timedelta(minutes=61)) is not None


def change_passcode(db: sqlite3.Connection, ann: store.Account) -> None:
    other = credentials.prepare_passcode(WRONG + "-and-longer")
    with store.write_transaction(db):
        credentials.write_passcode_in(db, ann.id, other, now=NOW)


def reset_it(db: sqlite3.Connection, ann: store.Account) -> None:
    invites.reset(db, ann.id, now=NOW)


def disable_it(db: sqlite3.Connection, ann: store.Account) -> None:
    store.disable_account(db, ann.id)


@pytest.mark.parametrize(
    ("change", "count_after", "old_survives"),
    [(reset_it, None, False), (disable_it, 1, False), (change_passcode, 1, True)],
)
def test_a_credential_changed_between_the_steps_is_refused_and_stays_counted(
    tmp_path: Path, change: Any, count_after: int | None, old_survives: bool
) -> None:
    db = open_store(tmp_path)
    ann = make_active(db, "Ann Example", EMAIL)
    held = sessions.mint_session(db, ann.id, now=NOW)
    pending = credentials.begin_sign_in(db, EMAIL, now=NOW)  # reads the hash that goes stale
    assert pending is not None and credentials.judge_sign_in(pending, prepared()[0])
    change(db, ann)
    assert credentials.finish_sign_in(db, pending, now=NOW, old_session=held) is None
    # A reset deletes the bucket itself; the refused finish must not make or change it.
    assert count_of(db, attempts.new_bucket(EMAIL)) == count_after
    assert rows_of(db, "sessions", ann.id) == 1  # no new session
    assert (sessions.session_account(db, held, now=NOW) is not None) == old_survives


def test_an_unrelated_change_between_the_steps_does_not_refuse(tmp_path: Path) -> None:
    db = open_store(tmp_path)
    ann = make_active(db, "Ann Example", EMAIL)
    pending = credentials.begin_sign_in(db, EMAIL, now=NOW)
    assert pending is not None and credentials.judge_sign_in(pending, prepared()[0])
    store.set_profile_type(db, ann.id, "analyst")
    assert credentials.finish_sign_in(db, pending, now=NOW) is not None


def test_a_failure_inside_the_last_step_leaves_the_count_the_session_and_no_device(
    tmp_path: Path,
) -> None:
    db = open_store(tmp_path)
    ann = make_active(db, "Ann Example", EMAIL)
    held = sessions.mint_session(db, ann.id, now=NOW)
    pending = credentials.begin_sign_in(db, EMAIL, now=NOW)
    assert pending is not None and credentials.judge_sign_in(pending, prepared()[0])
    db.execute(TRIGGERS["sessions"])
    with pytest.raises((sqlite3.Error, store.StoreError)):
        credentials.finish_sign_in(db, pending, now=NOW, old_session=held)
    assert count_of(db, attempts.new_bucket(EMAIL)) == 1  # still counted as a failure
    assert sessions.session_account(db, held, now=NOW) == ann
    assert rows_of(db, "sessions", ann.id) == 1 and rows_of(db, "devices", ann.id) == 0


def test_no_log_message_or_repr_shows_a_secret(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    db = open_store(tmp_path)
    ann = make_active(db, "Ann Example", EMAIL)
    held = sessions.mint_session(db, ann.id, now=NOW)
    with caplog.at_level(logging.DEBUG):
        pending = credentials.begin_sign_in(db, EMAIL, now=NOW)
        assert pending is not None and credentials.judge_sign_in(pending, prepared()[0])
        signed = credentials.finish_sign_in(db, pending, now=NOW, old_session=held)
        wrong = credentials.begin_sign_in(db, EMAIL, now=NOW)  # a pending is judged once
        assert wrong is not None and credentials.judge_sign_in(wrong, WRONG) is False
    assert signed is not None and signed.device is not None
    stored = db.execute("SELECT passcode_hash, passcode_salt FROM accounts").fetchone()
    hidden = [prepared()[0], WRONG, signed.session, signed.device, held]
    for blob in tuple(stored):
        hidden += [repr(blob)[2:-1], blob.hex()]
    assert "SignedIn" in repr(signed)  # the control: the repr is not empty
    for text in (repr(pending), repr(signed), caplog.text):
        assert not [s for s in hidden if s in text]


def test_no_write_lock_is_held_while_a_sign_in_is_judged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = open_store(tmp_path)
    make_active(db, "Ann Example", EMAIL)
    pending = credentials.begin_sign_in(db, EMAIL, now=NOW)
    assert pending is not None
    gate = Gate(monkeypatch)
    hold_the_write_lock_meanwhile(
        tmp_path,
        gate,
        attempts.new_bucket(EMAIL),
        lambda: credentials.judge_sign_in(pending, WRONG),
    )


def test_wrong_passcodes_for_an_unknown_email_lock_it_until_the_admin_invites_it(
    tmp_path: Path,
) -> None:
    db = open_store(tmp_path)
    admin = make_active(db, "Ada Admin", "ada@example.org", "admin")
    padded = "  Ben@Example.org "
    cy = attempts.new_bucket("cy@example.org")
    attempts.count(db, cy, now=NOW)
    for _ in range(5):
        assert sign_in(db, WRONG, email=padded) is None
    assert credentials.begin_sign_in(db, BEN, now=NOW) is None
    assert count_of(db, attempts.new_bucket(BEN)) == 5
    _, invite = invites.create_account_as_admin(
        db, admin.id, name="Ben Example", email=padded, profile_type="reader", now=NOW
    )
    assert count_of(db, attempts.new_bucket(BEN)) is None
    assert count_of(db, cy) == 1  # someone else's attempts stay
    assert redeem(db, BEN, invite.code) is not None  # the new code redeems at once
    assert credentials.begin_sign_in(db, BEN, now=NOW) is not None
