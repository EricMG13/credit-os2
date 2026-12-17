"""B2a answer key, part 3: reset, disable and enable, states and the Admin fields.

Rows K2.4, K2.6, K2.7 and K2.13, the reset and creation errors, and today's accounts unchanged.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from account_fixtures import legacy_account
from test_invites import (
    BEN,
    NOW,
    TRIGGERS,
    WEEK,
    count_of,
    invite_ben,
    make_active,
    open_store,
    prepared,
    redeem,
    rows_of,
    snapshot_rows,
    write,
)

from deploy_workflow.accounts import attempts, credentials, invites, sessions, store

LATER = NOW + timedelta(minutes=10)
PUBLIC_KEYS = {"id", "display_name", "profile_type", "disabled", "signed_in_at"}
ADMIN_KEYS = PUBLIC_KEYS | {"email", "state", "invite_expires_at"}


def legacy_reader(db: sqlite3.Connection, number: int = 1) -> store.Account:
    """An account of today's kind: no sign-in email, no passcode."""
    return legacy_account(
        db, tenant_id="t-1", object_id=f"o-{number}", name=f"Reader {number}",
        email=f"reader{number}@example.org", given_name=None, family_name=None, now=NOW,
    )  # fmt: skip


def busy(db: sqlite3.Connection, name: str, email: str) -> tuple[store.Account, list[str], str]:
    """An active account with two sessions, a device and a lock in each of the three buckets."""
    account = make_active(db, name, email)
    held = [sessions.mint_session(db, account.id, now=NOW) for _ in range(2)]
    with store.write_transaction(db):
        device = attempts.mint_device_in(db, account.id, now=NOW)
    for bucket in (
        attempts.new_bucket(email),
        attempts.device_bucket(device),
        attempts.invite_bucket(email),
    ):
        for _ in range(5):
            attempts.count(db, bucket, now=NOW)
    return account, held, device


def do_reset(
    form: str, db: sqlite3.Connection, admin_id: int, target: int, now: datetime
) -> tuple[store.Account, invites.Invite]:
    if form == "core":
        return invites.reset(db, target, now=now)
    return invites.reset_as_admin(db, admin_id, target, now=now)


@pytest.mark.parametrize("form", ["core", "admin"])
def test_a_reset_ends_everything_the_old_passcode_held_in_one_step(
    tmp_path: Path, form: str
) -> None:
    db = open_store(tmp_path)
    admin = make_active(db, "Ada Admin", "ada@example.org", "admin")
    ann, held, ann_device = busy(db, "Ann Example", "ann@example.org")
    bo, bo_held, bo_device = busy(db, "Bo Example", "bo@example.org")
    account, invite = do_reset(form, db, admin.id, ann.id, LATER)
    assert account.id == ann.id and account.passcode_set_at is None
    assert invite.expires_at == LATER + WEEK
    columns = db.execute("SELECT passcode_hash, passcode_salt FROM accounts WHERE id=?", (ann.id,))
    assert tuple(columns.fetchone()) == (None, None)  # the old passcode no longer checks
    assert [sessions.session_account(db, t, now=LATER) for t in held] == [None, None]
    assert rows_of(db, "sessions", ann.id) == 2  # revoked, so their sign-in times are kept
    assert rows_of(db, "devices", ann.id) == 0 and rows_of(db, "invites", ann.id) == 1
    ann_buckets = (
        attempts.new_bucket("ann@example.org"),
        attempts.invite_bucket("ann@example.org"),
        attempts.device_bucket(ann_device),
    )
    assert [count_of(db, b) for b in ann_buckets] == [None, None, None]
    assert rows_of(db, "devices", bo.id) == 1  # Bo, who was not reset, keeps all of it
    assert [sessions.session_account(db, t, now=LATER) for t in bo_held] == [bo, bo]
    bo_buckets = (
        attempts.new_bucket("bo@example.org"),
        attempts.invite_bucket("bo@example.org"),
        attempts.device_bucket(bo_device),
    )
    assert [count_of(db, b) for b in bo_buckets] == [5, 5, 5]
    assert redeem(db, "ann@example.org", invite.code, now=LATER) is not None  # the new code works


@pytest.mark.parametrize("form", ["core", "admin"])
def test_a_reset_that_fails_before_commit_changes_nothing_and_a_retry_works(
    tmp_path: Path, form: str
) -> None:
    db = open_store(tmp_path)
    admin = make_active(db, "Ada Admin", "ada@example.org", "admin")
    ann, held, _ = busy(db, "Ann Example", "ann@example.org")
    before = snapshot_rows(db)
    db.execute(TRIGGERS["invites"])  # the new invite is the last write of the reset
    with pytest.raises((sqlite3.Error, store.StoreError)):
        do_reset(form, db, admin.id, ann.id, LATER)
    assert snapshot_rows(db) == before  # passcode, sessions, devices, locks and invites alike
    assert [sessions.session_account(db, t, now=LATER) for t in held] == [ann, ann]
    db.execute("DROP TRIGGER injected")
    assert do_reset(form, db, admin.id, ann.id, LATER)[0].id == ann.id


def test_a_newer_invite_replaces_the_older_and_one_reset_between_the_steps_refuses(
    tmp_path: Path,
) -> None:
    db = open_store(tmp_path)
    ben, first = invite_ben(db)
    cy, _ = invites.create_account(
        db, name="Cy Example", email="cy@example.org", profile_type="reader", now=NOW
    )
    pending = invites.begin(db, BEN, now=NOW)  # judged right against the first invite
    assert pending is not None and invites.judge(pending, first.code)
    _, second = invites.reset(db, ben.id, now=NOW + timedelta(hours=1))
    assert first.code != second.code and rows_of(db, "invites", ben.id) == 1
    assert rows_of(db, "invites", cy.id) == 1  # another account's invite is not touched
    refused = invites.finish(db, pending, prepared()[1], now=NOW + timedelta(hours=1))
    assert refused is None and rows_of(db, "invites", ben.id) == 1  # the new invite stays
    assert count_of(db, attempts.invite_bucket(BEN)) is None  # the reset cleared it; no new row
    assert rows_of(db, "sessions", ben.id) == 0
    assert (
        db.execute("SELECT passcode_hash FROM accounts WHERE id=?", (ben.id,)).fetchone()[0] is None
    )
    later = NOW + timedelta(hours=2)
    assert redeem(db, BEN, first.code, now=later) is None
    assert redeem(db, BEN, second.code, now=later) is not None  # and it still works


def test_reset_errors_come_in_the_stated_order_and_change_nothing(tmp_path: Path) -> None:
    db = open_store(tmp_path)
    admin = make_active(db, "Ada Admin", "ada@example.org", "admin")
    local = store.ensure_local_admin(db, "Local Admin", now=NOW)  # an Admin with no sign-in email
    unusable, disabled_unusable = legacy_reader(db, 1), legacy_reader(db, 2)
    store.disable_account(db, disabled_unusable.id)
    disabled = make_active(db, "Dee Disabled", "dee@example.org")
    store.disable_account(db, disabled.id)
    before = snapshot_rows(db)
    for actor in (local, admin):  # yourself first, even when the account is also unusable
        with pytest.raises(invites.ResetYourself):
            invites.reset_as_admin(db, actor.id, actor.id, now=LATER)
    for target in (
        disabled.id,
        disabled_unusable.id,
    ):  # the second is also unusable: disabled first
        with pytest.raises(invites.AccountDisabled):
            invites.reset_as_admin(db, admin.id, target, now=LATER)
        with pytest.raises(invites.AccountDisabled):
            invites.reset(db, target, now=LATER)
    for call in (
        lambda: invites.reset_as_admin(db, admin.id, unusable.id, now=LATER),
        lambda: invites.reset(db, unusable.id, now=LATER),
        lambda: invites.reset(db, local.id, now=LATER),
    ):
        with pytest.raises(invites.EmailUnusable):
            call()
    for call in (
        lambda: invites.reset_as_admin(db, admin.id, 9999, now=LATER),
        lambda: invites.reset(db, 9999, now=LATER),
    ):
        with pytest.raises(store.Missing):
            call()
    assert snapshot_rows(db) == before


def test_the_actor_is_checked_before_anything_else_on_creation_and_reset(tmp_path: Path) -> None:
    db = open_store(tmp_path)
    admin = make_active(db, "Ada Admin", "ada@example.org", "admin")
    reader = make_active(db, "Rae Reader", "rae@example.org")
    gone = make_active(db, "Gus Gone", "gus@example.org", "admin")
    store.disable_account(db, gone.id)
    ann, _, _ = busy(db, "Ann Example", "ann@example.org")
    before = snapshot_rows(db)
    actors = (
        (reader.id, store.NotAdmin),
        (gone.id, store.ActorDisabled),
        (999, store.ActorDisabled),
    )
    for actor, refusal in actors:
        with pytest.raises(refusal):
            invites.create_account_as_admin(
                db, actor, name="Ben Example", email=BEN, profile_type="reader", now=NOW
            )
        for target in (ann.id, actor):  # resetting yourself is refused for the actor's reason
            with pytest.raises(refusal):
                invites.reset_as_admin(db, actor, target, now=LATER)
    assert snapshot_rows(db) == before
    made, invite = invites.create_account_as_admin(
        db, admin.id, name="Ben Example", email=BEN, profile_type="reader", now=NOW
    )
    assert made.email_key == BEN and invite.expires_at == NOW + WEEK


def loaded(db: sqlite3.Connection, name: str, email: str) -> tuple[store.Account, str, str]:
    """An active account that also holds an invite row, a device with a count, and a session."""
    account = make_active(db, name, email)
    write(
        db, "INSERT INTO invites VALUES (?, x'01', x'02', ?, ?)",
        account.id, store.utc_text(NOW), store.utc_text(NOW + WEEK),
    )  # fmt: skip
    with store.write_transaction(db):
        device = attempts.mint_device_in(db, account.id, now=NOW)
    attempts.count(db, attempts.device_bucket(device), now=NOW)
    return account, device, sessions.mint_session(db, account.id, now=NOW)


def test_disable_removes_the_invite_and_devices_and_enable_restores_the_passcode(
    tmp_path: Path,
) -> None:
    db = open_store(tmp_path)
    admin = make_active(db, "Ada Admin", "ada@example.org", "admin")
    control, kept_device, kept_session = loaded(db, "Con Trol", "con@example.org")
    ann, ann_device, ann_session = loaded(db, "Ann Example", "ann@example.org")
    dan, dan_device, dan_session = loaded(db, "Dan Example", "dan@example.org")
    store.disable_account(db, ann.id)
    store.disable_account_as_admin(db, admin.id, dan.id)
    for account, device, session in (
        (ann, ann_device, ann_session),
        (dan, dan_device, dan_session),
    ):
        assert sessions.session_account(db, session, now=LATER) is None
        assert [rows_of(db, t, account.id) for t in ("invites", "devices")] == [0, 0]
        assert count_of(db, attempts.device_bucket(device)) is None
    assert [rows_of(db, t, control.id) for t in ("invites", "devices")] == [1, 1]  # not touched
    assert count_of(db, attempts.device_bucket(kept_device)) == 1
    assert sessions.session_account(db, kept_session, now=LATER) == control
    store.enable_account(db, ann.id)
    kept = db.execute("SELECT passcode_hash, passcode_salt FROM accounts WHERE id=?", (ann.id,))
    row = kept.fetchone()  # read after the enable: it did not touch the passcode
    assert credentials.check_passcode(prepared()[0], row[0], row[1])  # the old passcode verifies
    assert sessions.session_account(db, ann_session, now=LATER) is None  # a fresh sign-in is needed
    assert rows_of(db, "invites", ann.id) == 0  # and the invite is not brought back


def test_the_directory_has_todays_keys_unless_a_time_is_handed_in(tmp_path: Path) -> None:
    db = open_store(tmp_path)
    ann = make_active(db, "Ann Example", "ann@example.org")
    ben, _ = invite_ben(db)
    legacy_reader(db)
    store.ensure_local_admin(db, "Local Admin", now=NOW)
    plain = store.account_directory(db)
    assert len(plain) == 4 and all(set(row) == PUBLIC_KEYS for row in plain)
    for account in (ann, ben):
        summary = store.account_summary(db, account.id)
        assert summary is not None and set(summary) == PUBLIC_KEYS
    assert (
        store.account_summary(db, 999) is None
        and store.account_summary(db, 999, states_at=NOW) is None
    )


def test_states_and_the_admin_fields_are_computed_against_the_time_handed_in(
    tmp_path: Path,
) -> None:
    db = open_store(tmp_path)
    ann = make_active(db, "Ann Example", "  Ann@Example.org ")
    ben, _ = invite_ben(db)
    dee = make_active(db, "Dee Disabled", "dee@example.org")
    store.disable_account(db, dee.id)
    old = legacy_reader(db)
    local = store.ensure_local_admin(db, "Local Admin", now=NOW)
    expires = store.utc_text(NOW + WEEK)

    def at(moment: datetime) -> dict[int, dict[str, object]]:
        listed = store.account_directory(db, states_at=moment)
        assert all(set(row) == ADMIN_KEYS for row in listed)
        for row in listed:  # the summary of one account says what the directory says of it
            assert store.account_summary(db, int(str(row["id"])), states_at=moment) == row
        return {int(str(row["id"])): row for row in listed}

    last = at(NOW + WEEK - timedelta(seconds=1))
    assert last[ben.id]["state"] == "invited" and last[ben.id]["invite_expires_at"] == expires
    assert last[ann.id]["state"] == "active" and last[ann.id]["email"] == "Ann@Example.org"
    assert last[dee.id]["state"] == "disabled"
    assert {last[x.id]["state"] for x in (old, local)} == {"needs_invite"}
    assert [last[x.id]["invite_expires_at"] for x in (ann, dee, old, local)] == [None] * 4
    assert at(NOW + WEEK)[ben.id]["state"] == "needs_invite"
    assert at(NOW)[ben.id]["email"] == BEN
    assert store.account_directory(db) == [
        {k: v for k, v in r.items() if k in PUBLIC_KEYS} for r in at(NOW).values()
    ]


def test_the_admin_actions_return_the_admin_fields_only_when_given_a_time(tmp_path: Path) -> None:
    db = open_store(tmp_path)
    admin = make_active(db, "Ada Admin", "ada@example.org", "admin")
    ann = make_active(db, "Ann Example", "ann@example.org")
    assert set(store.disable_account_as_admin(db, admin.id, ann.id)) == PUBLIC_KEYS
    assert store.enable_account_as_admin(db, admin.id, ann.id, states_at=NOW)["state"] == "active"
    shown = store.set_profile_type_as_admin(db, admin.id, ann.id, "analyst", states_at=NOW)
    assert shown["profile_type"] == "analyst" and set(shown) == ADMIN_KEYS
    assert (
        store.disable_account_as_admin(db, admin.id, ann.id, states_at=NOW)["state"] == "disabled"
    )
    assert set(store.enable_account_as_admin(db, admin.id, ann.id)) == PUBLIC_KEYS
    assert set(store.set_profile_type_as_admin(db, admin.id, ann.id, "reader")) == PUBLIC_KEYS


def test_todays_accounts_keep_signing_in_and_their_directory_answer(tmp_path: Path) -> None:
    db = open_store(tmp_path)
    old = legacy_reader(db)
    assert (old.email_key, old.passcode_set_at) == (None, None)
    token = sessions.mint_session(db, old.id, now=NOW)
    assert sessions.session_account(db, token, now=LATER) == old
    assert store.account_directory(db)[0]["display_name"] == old.display_name
