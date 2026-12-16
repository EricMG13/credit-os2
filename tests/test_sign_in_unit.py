"""Unit tests for the sign-in steps (fix round 1 of change 4). Each names the mistake it catches."""

from __future__ import annotations

import re
import sqlite3
import threading
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from test_invites import (
    NOW,
    WEEK,
    invite_ben,
    make_active,
    open_store,
    prepared,
    rows_of,
    snapshot_rows,
)
from test_reset_unit import NAIVE, blocked

from deploy_workflow.accounts import attempts, credentials, invites, sessions, store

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
    for typed, opens in (("abc", False), ("x" * 1025, False), ("!" * 11, False), ("!" * 12, True)):
        pending = credentials.begin_sign_in(db, EMAIL, now=NOW)  # a pending is judged once
        assert pending is not None
        assert credentials.judge_sign_in(pending, typed) is opens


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
    for typed, opens in ((longest, True), (longest + "a", False)):
        pending = credentials.begin_sign_in(db, EMAIL, now=NOW)  # a pending is judged once
        assert pending is not None
        assert credentials.judge_sign_in(pending, typed) is opens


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
    with pytest.raises(store.StoreError, match="match"):  # never judged
        invites.finish(db, pending, prepared()[1], now=NOW)
    assert not invites.judge(pending, "0000-0000-0000")
    with pytest.raises(store.StoreError, match="match"):  # judged wrong
        invites.finish(db, pending, prepared()[1], now=NOW)
    assert snapshot_rows(db) == before


def _judged_sign_in(db: sqlite3.Connection) -> credentials.PendingSignIn:
    pending = credentials.begin_sign_in(db, EMAIL, now=NOW)
    assert pending is not None and credentials.judge_sign_in(pending, prepared()[0])
    return pending


def _judged_invite(db: sqlite3.Connection) -> invites.PendingInvite:
    _, invite = invite_ben(db)
    pending = invites.begin(db, "ben@example.org", now=NOW)
    assert pending is not None and invites.judge(pending, invite.code)
    return pending


def test_a_sign_in_finishes_once_and_a_second_finish_mints_no_second_session(
    tmp_path: Path,
) -> None:
    # Mistake caught: `matched` stays True after a finish, so the same pending signs in again.
    db = open_store(tmp_path / "s")
    ann = make_active(db, "Ann Example", EMAIL)
    pending = _judged_sign_in(db)
    assert credentials.finish_sign_in(db, pending, now=NOW) is not None
    with pytest.raises(store.StoreError, match="match"):
        credentials.finish_sign_in(db, pending, now=NOW)
    assert rows_of(db, "sessions", ann.id) == 1


def test_a_sign_in_refused_for_a_disabled_account_cannot_be_finished_after_it_is_enabled(
    tmp_path: Path,
) -> None:
    # Mistake caught: a refusal (None) leaves `matched` True, so enabling the account revives it.
    db = open_store(tmp_path / "s")
    ann = make_active(db, "Ann Example", EMAIL)
    pending = _judged_sign_in(db)
    store.disable_account(db, ann.id)
    assert credentials.finish_sign_in(db, pending, now=NOW) is None
    store.enable_account(db, ann.id)
    with pytest.raises(store.StoreError, match="match"):
        credentials.finish_sign_in(db, pending, now=NOW)
    assert rows_of(db, "sessions", ann.id) == 0


def test_an_invite_finishes_once_and_a_second_finish_mints_no_second_session(
    tmp_path: Path,
) -> None:
    # Mistake caught: `matched` stays True after `finish`, so the same pending redeems again.
    db = open_store(tmp_path / "s")
    pending = _judged_invite(db)
    assert invites.finish(db, pending, prepared()[1], now=NOW) is not None
    with pytest.raises(store.StoreError, match="match"):
        invites.finish(db, pending, prepared()[1], now=NOW)
    assert db.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 1


def test_an_invite_refused_for_a_disabled_account_cannot_be_finished_after_it_is_enabled(
    tmp_path: Path,
) -> None:
    # Mistake caught: a refusal (None) leaves `matched` True, so enabling the account revives it.
    db = open_store(tmp_path / "s")
    pending = _judged_invite(db)
    assert pending.account_id is not None
    store.disable_account(db, pending.account_id)
    assert invites.finish(db, pending, prepared()[1], now=NOW) is None
    store.enable_account(db, pending.account_id)
    with pytest.raises(store.StoreError, match="match"):
        invites.finish(db, pending, prepared()[1], now=NOW)
    assert db.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0


@pytest.mark.parametrize("first_right", [True, False])
def test_a_second_judge_of_a_sign_in_raises_after_a_match_and_after_a_miss(
    tmp_path: Path, first_right: bool
) -> None:
    # Mistake caught: a wrong guess after a right one (or the reverse) overwrites the verdict.
    db = open_store(tmp_path / "s")
    make_active(db, "Ann Example", EMAIL)
    pending = credentials.begin_sign_in(db, EMAIL, now=NOW)
    assert pending is not None
    typed = prepared()[0] if first_right else "wrong-passcode"
    assert credentials.judge_sign_in(pending, typed) is first_right
    with pytest.raises(store.StoreError, match="judged"):
        credentials.judge_sign_in(pending, prepared()[0])
    assert pending.matched is first_right  # the first verdict stands


@pytest.mark.parametrize("first_right", [True, False])
def test_a_second_judge_of_an_invite_raises_after_a_match_and_after_a_miss(
    tmp_path: Path, first_right: bool
) -> None:
    # Mistake caught: a wrong guess after a right one (or the reverse) overwrites the verdict.
    db = open_store(tmp_path / "s")
    _, invite = invite_ben(db)
    pending = invites.begin(db, "ben@example.org", now=NOW)
    assert pending is not None
    assert invites.judge(pending, invite.code if first_right else "0000-0000-0000") is first_right
    with pytest.raises(store.StoreError, match="judged"):
        invites.judge(pending, invite.code)
    assert pending.matched is first_right


def test_a_sign_in_judge_whose_hashing_raises_leaves_the_pending_unable_to_finish(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Mistake caught: `matched` is left at its old value when the hash fails, so a retry passes.
    db = open_store(tmp_path / "s")
    make_active(db, "Ann Example", EMAIL)
    pending = credentials.begin_sign_in(db, EMAIL, now=NOW)
    assert pending is not None

    def refuse(passcode: str, salt: bytes) -> bytes:
        raise RuntimeError("hashing failed")

    with monkeypatch.context() as patched:
        patched.setattr(credentials, "hash_passcode", refuse)
        with pytest.raises(RuntimeError, match="hashing failed"):
            credentials.judge_sign_in(pending, prepared()[0])
    with pytest.raises(store.StoreError, match="match"):
        credentials.finish_sign_in(db, pending, now=NOW)
    with pytest.raises(store.StoreError, match="judged"):
        credentials.judge_sign_in(pending, prepared()[0])


def test_an_invite_judge_whose_hashing_raises_leaves_the_pending_unable_to_finish(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Mistake caught: `matched` is left at its old value when the hash fails, so a retry passes.
    db = open_store(tmp_path / "s")
    _, invite = invite_ben(db)
    pending = invites.begin(db, "ben@example.org", now=NOW)
    assert pending is not None

    def refuse(code: str, salt: bytes) -> bytes:
        raise RuntimeError("hashing failed")

    with monkeypatch.context() as patched:
        patched.setattr(credentials, "hash_passcode", refuse)
        with pytest.raises(RuntimeError, match="hashing failed"):
            invites.judge(pending, invite.code)
    with pytest.raises(store.StoreError, match="match"):
        invites.finish(db, pending, prepared()[1], now=NOW)
    with pytest.raises(store.StoreError, match="judged"):
        invites.judge(pending, invite.code)


@pytest.mark.parametrize("disabled", [False, True])
def test_a_finished_sign_in_can_be_neither_judged_nor_finished_again(
    tmp_path: Path, disabled: bool
) -> None:
    # Mistake caught: a finished pending is reset to "not judged" (None), so it can be judged anew.
    db = open_store(tmp_path / "s")
    ann = make_active(db, "Ann Example", EMAIL)
    pending = _judged_sign_in(db)
    if disabled:
        store.disable_account(db, ann.id)
    assert (credentials.finish_sign_in(db, pending, now=NOW) is None) is disabled
    with pytest.raises(store.StoreError, match="judged"):
        credentials.judge_sign_in(pending, prepared()[0])
    with pytest.raises(store.StoreError, match="match"):
        credentials.finish_sign_in(db, pending, now=NOW)


@pytest.mark.parametrize("disabled", [False, True])
def test_a_finished_invite_can_be_neither_judged_nor_finished_again(
    tmp_path: Path, disabled: bool
) -> None:
    # Mistake caught: a finished pending is reset to "not judged" (None), so it can be judged anew.
    db = open_store(tmp_path / "s")
    _, invite = invite_ben(db)
    pending = invites.begin(db, "ben@example.org", now=NOW)
    assert pending is not None and invites.judge(pending, invite.code)
    assert pending.account_id is not None
    if disabled:
        store.disable_account(db, pending.account_id)
    assert (invites.finish(db, pending, prepared()[1], now=NOW) is None) is disabled
    with pytest.raises(store.StoreError, match="judged"):
        invites.judge(pending, invite.code)
    with pytest.raises(store.StoreError, match="match"):
        invites.finish(db, pending, prepared()[1], now=NOW)


def test_a_typed_text_that_is_not_a_code_is_a_miss_and_cannot_finish(tmp_path: Path) -> None:
    # Mistake caught: text that `normalise_code` rejects is hashed as itself or counted a match.
    db = open_store(tmp_path / "s")
    invite_ben(db)
    pending = invites.begin(db, "ben@example.org", now=NOW)
    assert pending is not None
    assert invites.judge(pending, "not a code") is False
    assert pending.matched is False
    with pytest.raises(store.StoreError, match="match"):
        invites.finish(db, pending, prepared()[1], now=NOW)


@pytest.mark.parametrize(
    "typed",
    ["abc", "x" * (credentials.MAX_LENGTH + 1), "\ud800" + "a" * 11],
    ids=["too short", "too long", "lone surrogate"],
)
def test_a_passcode_outside_the_rule_is_a_miss_even_when_it_is_what_is_stored(
    tmp_path: Path, typed: str
) -> None:
    # Mistake caught: out-of-rule text is hashed as typed, so a stored hash of it would match, or
    # a lone surrogate raises instead of missing.
    db = open_store(tmp_path / "s")
    ann = make_active(db, "Ann Example", EMAIL)
    if credentials.is_text(typed):  # a lone surrogate cannot be hashed, so nothing can match it
        salt = b"s" * credentials.SALT_BYTES
        with store.write_transaction(db):
            db.execute(
                "UPDATE accounts SET passcode_hash=?, passcode_salt=? WHERE id=?",
                (credentials.hash_passcode(typed, salt), salt, ann.id),
            )
    pending = credentials.begin_sign_in(db, EMAIL, now=NOW)
    assert pending is not None and pending.account_id == ann.id
    assert credentials.judge_sign_in(pending, typed) is False
    with pytest.raises(store.StoreError, match="match"):
        credentials.finish_sign_in(db, pending, now=NOW)


def _judged_ben(db: sqlite3.Connection) -> tuple[store.Account, invites.PendingInvite]:
    ben, invite = invite_ben(db)
    pending = invites.begin(db, "ben@example.org", now=NOW)
    assert pending is not None and invites.judge(pending, invite.code)
    return ben, pending


def test_redeeming_an_invite_ends_the_session_the_browser_held(tmp_path: Path) -> None:
    # Mistake caught: `finish` ignores `old_session`, so the browser keeps its earlier session.
    db = open_store(tmp_path / "s")
    ben, pending = _judged_ben(db)
    held = sessions.mint_session(db, ben.id, now=NOW)
    assert invites.finish(db, pending, prepared()[1], now=NOW, old_session=held) is not None
    assert sessions.session_account(db, held, now=NOW) is None
    assert rows_of(db, "sessions", ben.id) == 1  # only the new one


def test_redeeming_an_invite_with_a_known_device_reuses_it(tmp_path: Path) -> None:
    # Mistake caught: `finish` ignores `device`, so a known browser is given a second device.
    db = open_store(tmp_path / "s")
    ben, pending = _judged_ben(db)
    with store.write_transaction(db):
        known = attempts.mint_device_in(db, ben.id, now=NOW)
    signed = invites.finish(db, pending, prepared()[1], now=NOW, device=known)
    assert signed is not None and signed.device is None
    assert rows_of(db, "devices", ben.id) == 1


@pytest.mark.parametrize("late", [timedelta(0), timedelta(days=1)])
def test_an_invite_that_expired_between_the_judge_and_the_finish_is_refused(
    tmp_path: Path, late: timedelta
) -> None:
    # Mistake caught: expiry is checked only at `begin`, or the boundary instant still redeems.
    db = open_store(tmp_path / "s")
    ben, pending = _judged_ben(db)
    assert invites.finish(db, pending, prepared()[1], now=NOW + WEEK + late) is None
    assert rows_of(db, "invites", ben.id) == 1 and rows_of(db, "sessions", ben.id) == 0


def test_the_last_second_before_expiry_still_redeems(tmp_path: Path) -> None:
    # Mistake caught: the boundary is off by one on the early side, refusing a valid invite.
    db = open_store(tmp_path / "s")
    _, pending = _judged_ben(db)
    now = NOW + WEEK - timedelta(seconds=1)
    assert invites.finish(db, pending, prepared()[1], now=now) is not None


def test_an_invite_taken_by_another_pending_makes_finish_answer_none_not_raise(
    tmp_path: Path,
) -> None:
    # Mistake caught: a vanished invite row raises (or redeems) instead of the refusal None.
    db = open_store(tmp_path / "s")
    ben, invite = invite_ben(db)
    pendings = [invites.begin(db, "ben@example.org", now=NOW) for _ in range(2)]
    first, second = pendings
    assert first is not None and second is not None
    assert invites.judge(first, invite.code) and invites.judge(second, invite.code)
    assert invites.finish(db, first, prepared()[1], now=NOW) is not None
    assert invites.finish(db, second, prepared()[1], now=NOW) is None
    assert rows_of(db, "sessions", ben.id) == 1


def test_pending_repr_hides_account_id(tmp_path: Path) -> None:
    db = open_store(tmp_path / "s")
    ann = make_active(db, "Ann Example", EMAIL)
    ben, _ = invite_ben(db)
    known_sign_in = credentials.begin_sign_in(db, EMAIL, now=NOW)
    unknown_sign_in = credentials.begin_sign_in(db, "nobody@example.org", now=NOW)
    assert known_sign_in is not None and unknown_sign_in is not None
    assert repr(known_sign_in) == repr(unknown_sign_in)
    assert "account_id" not in repr(known_sign_in)
    assert str(ann.id) not in repr(known_sign_in)

    known_invite = invites.begin(db, "ben@example.org", now=NOW)
    unknown_invite = invites.begin(db, "nobody@example.org", now=NOW)
    assert known_invite is not None and unknown_invite is not None
    assert repr(known_invite) == repr(unknown_invite)
    assert "account_id" not in repr(known_invite)
    assert str(ben.id) not in repr(known_invite)


def _assert_concurrent_finish_runs_once(
    folder: Path,
    monkeypatch: pytest.MonkeyPatch,
    finish_call: Callable[[sqlite3.Connection], credentials.SignedIn | None],
) -> None:
    db = store.open_db(folder)
    try:
        entered = threading.Event()
        proceed = threading.Event()
        real_take_back = attempts.take_back_in
        take_back_calls: list[int] = []

        def paused_take_back(conn: sqlite3.Connection, receipt: attempts.Receipt) -> None:
            take_back_calls.append(1)
            if len(take_back_calls) == 1:
                entered.set()
                assert proceed.wait(10)
            real_take_back(conn, receipt)

        monkeypatch.setattr(attempts, "take_back_in", paused_take_back)
        first_result: list[credentials.SignedIn | None] = []

        def run_first() -> None:
            other = store.open_db(folder)
            try:
                first_result.append(finish_call(other))
            finally:
                other.close()

        worker = threading.Thread(target=run_first)
        worker.start()
        try:
            assert entered.wait(10)
            with pytest.raises(store.StoreError, match="match"):
                finish_call(db)
        finally:
            proceed.set()
            worker.join(10)
        assert len(first_result) == 1 and isinstance(first_result[0], credentials.SignedIn)
        assert take_back_calls == [1]
    finally:
        db.close()


def test_concurrent_finish_sign_in_on_shared_pending_mints_one_session(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "s"
    db = store.open_db(folder)
    try:
        ann = make_active(db, "Ann Example", EMAIL)
        pending = _judged_sign_in(db)
    finally:
        db.close()
    _assert_concurrent_finish_runs_once(
        folder, monkeypatch, lambda conn: credentials.finish_sign_in(conn, pending, now=NOW)
    )
    check = store.open_db(folder)
    try:
        assert rows_of(check, "sessions", ann.id) == 1
    finally:
        check.close()


def test_concurrent_finish_invite_on_shared_pending_mints_one_session(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "s"
    db = store.open_db(folder)
    try:
        ben, pending = _judged_ben(db)
    finally:
        db.close()
    _assert_concurrent_finish_runs_once(
        folder, monkeypatch, lambda conn: invites.finish(conn, pending, prepared()[1], now=NOW)
    )
    check = store.open_db(folder)
    try:
        assert rows_of(check, "sessions", ben.id) == 1
    finally:
        check.close()


def _assert_concurrent_judge_runs_once(
    monkeypatch: pytest.MonkeyPatch,
    judge_fn: Callable[[Any, str], bool],
    pending: Any,
    secret: str,
) -> None:
    real_hash = credentials.hash_passcode
    entered = threading.Event()
    proceed = threading.Event()
    hash_calls: list[int] = []

    def paused_hash(text: str, salt: bytes) -> bytes:
        hash_calls.append(1)
        if len(hash_calls) == 1:
            entered.set()
            assert proceed.wait(10)
        return real_hash(text, salt)

    with monkeypatch.context() as patched:
        patched.setattr(credentials, "hash_passcode", paused_hash)
        outcomes: list[object] = []

        def run_judge() -> None:
            try:
                outcomes.append(judge_fn(pending, secret))
            except store.StoreError as error:
                outcomes.append(error)

        first = threading.Thread(target=run_judge)
        second = threading.Thread(target=run_judge)
        first.start()
        try:
            assert entered.wait(10)
            second.start()
        finally:
            proceed.set()
            first.join(10)
            second.join(10)
    assert hash_calls == [1]
    assert sum(outcome is True for outcome in outcomes) == 1
    assert sum(isinstance(outcome, store.StoreError) for outcome in outcomes) == 1


def test_concurrent_judge_on_shared_pending_hashes_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = open_store(tmp_path / "s")
    make_active(db, "Ann Example", EMAIL)
    _, invite = invite_ben(db)
    sign_in_pending = credentials.begin_sign_in(db, EMAIL, now=NOW)
    invite_pending = invites.begin(db, "ben@example.org", now=NOW)
    assert sign_in_pending is not None and invite_pending is not None

    _assert_concurrent_judge_runs_once(
        monkeypatch, credentials.judge_sign_in, sign_in_pending, prepared()[0]
    )
    _assert_concurrent_judge_runs_once(monkeypatch, invites.judge, invite_pending, invite.code)


def test_finish_restores_matched_on_pre_commit_failure_so_retry_succeeds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = open_store(tmp_path / "s")
    ann = make_active(db, "Ann Example", EMAIL)
    sign_in_pending = _judged_sign_in(db)
    ben, invite_pending = _judged_ben(db)

    def fail_take_back(_conn: sqlite3.Connection, _receipt: attempts.Receipt) -> None:
        raise sqlite3.OperationalError("transient write failure")

    with monkeypatch.context() as patched:
        patched.setattr(attempts, "take_back_in", fail_take_back)
        with pytest.raises(sqlite3.OperationalError):
            credentials.finish_sign_in(db, sign_in_pending, now=NOW)
        with pytest.raises(sqlite3.OperationalError):
            invites.finish(db, invite_pending, prepared()[1], now=NOW)

    assert credentials.finish_sign_in(db, sign_in_pending, now=NOW) is not None
    assert invites.finish(db, invite_pending, prepared()[1], now=NOW) is not None
    assert rows_of(db, "sessions", ann.id) == 1
    assert rows_of(db, "sessions", ben.id) == 1
