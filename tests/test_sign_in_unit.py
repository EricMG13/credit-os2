"""Unit tests for the sign-in steps (fix round 1 of change 4). Each names the mistake it catches."""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path

import pytest
from test_invites import (
    NOW,
    invite_ben,
    make_active,
    open_store,
    prepared,
    rows_of,
    snapshot_rows,
)
from test_reset_unit import NAIVE, blocked

from deploy_workflow.accounts import attempts, credentials, invites, store

EMAIL = "ann@example.org"
DEVICE = "A" * 43  # well formed, belongs to no one


@pytest.mark.parametrize("known", [True, False])
def test_finish_sign_in_refuses_a_clock_without_a_zone_before_anything(
    tmp_path: Path, known: bool
) -> None:
    # Mistake caught: the clock is looked at only after the nothing-to-check answer, or never.
    db = open_store(tmp_path / "s")
    make_active(db, "Ann Example", EMAIL)
    pending = credentials.begin_sign_in(db, EMAIL if known else "no@example.org", now=NOW)
    assert pending is not None
    before = snapshot_rows(db)
    with pytest.raises(store.StoreError):
        credentials.finish_sign_in(db, pending, now=NAIVE)
    assert snapshot_rows(db) == before and not db.in_transaction


def test_finish_sign_in_documents_when_it_may_be_called() -> None:
    doc = credentials.finish_sign_in.__doc__ or ""
    for words in ("just before this call", "once", "only after `judge_sign_in`", "raised"):
        assert words in doc


def test_a_finish_that_waited_for_the_lock_while_the_account_was_reset_is_refused(
    tmp_path: Path,
) -> None:
    # Mistake caught: the stored hash is read before the write lock is taken.
    folder = tmp_path / "s"
    db = store.open_db(folder)
    ann = make_active(db, "Ann Example", EMAIL)
    pending = credentials.begin_sign_in(db, EMAIL, now=NOW)
    assert pending is not None and credentials.judge_sign_in(pending, prepared()[0])
    made = invites._make_invite(NOW)
    result = blocked(
        folder,
        db,
        lambda c: invites._reset_locked(c, ann.id, made),
        lambda c: credentials.finish_sign_in(c, pending, now=NOW),
    )
    assert result is None and rows_of(db, "sessions", ann.id) == 0
    assert rows_of(db, "devices", ann.id) == 0


def test_a_begin_that_waited_for_the_lock_while_the_account_was_reset_finds_nothing(
    tmp_path: Path,
) -> None:
    # Mistake caught: the account is read before the write lock is taken.
    folder = tmp_path / "s"
    db = store.open_db(folder)
    ann = make_active(db, "Ann Example", EMAIL)
    made = invites._make_invite(NOW)
    result = blocked(
        folder,
        db,
        lambda c: invites._reset_locked(c, ann.id, made),
        lambda c: credentials.begin_sign_in(c, EMAIL, now=NOW),
    )
    assert isinstance(result, credentials.PendingSignIn) and result.account_id is None
    assert not credentials.judge_sign_in(result, prepared()[0])


def _device_statements(db: sqlite3.Connection, email: str) -> list[str]:
    seen: list[str] = []
    db.set_trace_callback(seen.append)
    try:
        assert credentials.begin_sign_in(db, email, device=DEVICE, now=NOW) is not None
    finally:
        db.set_trace_callback(None)
    shape = [re.sub(r"'[^']*'|\b\d+\b", "?", q) for q in seen]
    return [q for q in shape if "devices" in q]


def test_an_unknown_email_makes_the_same_device_lookup_as_a_known_one(tmp_path: Path) -> None:
    # Mistake caught: the lookup is skipped when the email is unknown, which a timer could tell.
    db = open_store(tmp_path / "s")
    make_active(db, "Ann Example", EMAIL)
    known = _device_statements(db, EMAIL)
    unknown = _device_statements(db, "nobody@example.org")
    assert known and known == unknown


def test_an_account_whose_passcode_is_twelve_marks_does_not_open_to_text_outside_the_rule(
    tmp_path: Path,
) -> None:
    # Mistake caught: the stand-in for out-of-rule text is itself a valid passcode.
    db = open_store(tmp_path / "s")
    ann = make_active(db, "Ann Example", EMAIL)
    credentials.set_passcode(db, ann.id, "!" * 12, now=NOW)
    pending = credentials.begin_sign_in(db, EMAIL, now=NOW)
    assert pending is not None
    assert not credentials.judge_sign_in(pending, "abc")
    assert not credentials.judge_sign_in(pending, "x" * 1025)
    assert not credentials.judge_sign_in(pending, "!" * 11)
    assert credentials.judge_sign_in(pending, "!" * 12)


def test_the_stand_in_for_out_of_rule_text_is_itself_out_of_the_rule() -> None:
    # Mistake caught: a stand-in long enough to be a real passcode, so its comment is untrue.
    assert len(credentials._NOT_A_PASSCODE) < credentials.MIN_LENGTH


def test_judging_goes_through_the_hash_helper_and_the_constant_time_compare(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Mistake caught: a second scrypt call that skips the four-at-once limit, or a `==` compare.
    db = open_store(tmp_path / "s")
    make_active(db, "Ann Example", EMAIL)
    pending = credentials.begin_sign_in(db, EMAIL, now=NOW)
    assert pending is not None
    hashed: list[int] = []
    compared: list[int] = []
    real_hash, real_compare = credentials.hash_passcode, credentials.hmac.compare_digest
    monkeypatch.setattr(
        credentials, "hash_passcode", lambda p, s: (hashed.append(1), real_hash(p, s))[1]
    )
    monkeypatch.setattr(
        credentials.hmac,
        "compare_digest",
        lambda a, b: (compared.append(1), real_compare(a, b))[1],
    )
    assert credentials.judge_sign_in(pending, prepared()[0])
    assert hashed == [1] and compared == [1]


@pytest.mark.parametrize("column", ["passcode_hash", "passcode_salt"])
def test_a_change_to_either_the_hash_or_the_salt_alone_is_refused(
    tmp_path: Path, column: str
) -> None:
    # Mistake caught: the finish refuses only when both the hash and the salt differ.
    db = open_store(tmp_path / "s")
    ann = make_active(db, "Ann Example", EMAIL)
    pending = credentials.begin_sign_in(db, EMAIL, now=NOW)
    assert pending is not None and credentials.judge_sign_in(pending, prepared()[0])
    with store.write_transaction(db):
        db.execute(f"UPDATE accounts SET {column}=x'01' WHERE id=?", (ann.id,))
    assert credentials.finish_sign_in(db, pending, now=NOW) is None
    assert rows_of(db, "sessions", ann.id) == 0


def test_a_passcode_of_exactly_the_longest_length_opens_and_one_more_does_not(
    tmp_path: Path,
) -> None:
    # Mistake caught: the upper limit of the rule is off by one in the judging step.
    db = open_store(tmp_path / "s")
    ann = make_active(db, "Ann Example", EMAIL)
    longest = "a" * credentials.MAX_LENGTH
    credentials.set_passcode(db, ann.id, longest, now=NOW)
    pending = credentials.begin_sign_in(db, EMAIL, now=NOW)
    assert pending is not None
    assert credentials.judge_sign_in(pending, longest)
    assert not credentials.judge_sign_in(pending, longest + "a")


def test_an_unknown_email_is_counted_as_a_new_browser_even_for_another_accounts_device(
    tmp_path: Path,
) -> None:
    # Mistake caught: the stand-in account id of an unknown email is a real account's id.
    db = open_store(tmp_path / "s")
    ann = make_active(db, "Ann Example", EMAIL)
    with store.write_transaction(db):
        token = attempts.mint_device_in(db, ann.id, now=NOW)
    other = "nobody@example.org"
    pending = credentials.begin_sign_in(db, other, device=token, now=NOW)
    assert pending is not None and pending.account_id is None
    assert pending.receipt.bucket == attempts.new_bucket(other)


@pytest.mark.parametrize(
    ("length", "error"), [(11, credentials.PasscodeTooShort), (1025, credentials.PasscodeTooLong)]
)
def test_a_passcode_of_the_wrong_length_says_which_by_its_type(
    length: int, error: type[store.StoreError]
) -> None:
    # Mistake caught: one error for both, so a caller must repeat the rule or read the message.
    with pytest.raises(error):
        credentials.prepare_passcode("p" * length)


@pytest.mark.parametrize("typed", [None, "wrong-passcode"])
def test_a_sign_in_that_was_not_matched_cannot_be_finished(
    tmp_path: Path, typed: str | None
) -> None:
    # Mistake caught: `finish_sign_in` trusts its caller, so skipping the judge signs anyone in.
    db = open_store(tmp_path / "s")
    make_active(db, "Ann Example", EMAIL)
    pending = credentials.begin_sign_in(db, EMAIL, now=NOW)
    assert pending is not None
    if typed is not None:
        assert not credentials.judge_sign_in(pending, typed)
    before = snapshot_rows(db)
    with pytest.raises(store.StoreError, match="match"):
        credentials.finish_sign_in(db, pending, now=NOW)
    assert snapshot_rows(db) == before


def test_an_invite_that_was_not_matched_cannot_be_finished(tmp_path: Path) -> None:
    # Mistake caught: `finish` trusts its caller, so any known email could be redeemed.
    db = open_store(tmp_path / "s")
    invite_ben(db)
    pending = invites.begin(db, "ben@example.org", now=NOW)
    assert pending is not None
    before = snapshot_rows(db)
    for _ in range(2):  # never judged, then judged wrong
        with pytest.raises(store.StoreError, match="match"):
            invites.finish(db, pending, prepared()[1], now=NOW)
        assert not invites.judge(pending, "0000-0000-0000")
    assert snapshot_rows(db) == before
