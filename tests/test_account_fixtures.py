"""The account helper refuses a bad email and a repeat; its get-or-make form returns the account."""

import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import account_fixtures
import pytest
from account_fixtures import PASSCODE, get_or_make_account, make_account

from deploy_workflow.accounts import credentials, store

NOW = datetime(2026, 12, 1, tzinfo=UTC)


def test_make_account_refuses_a_bad_email_and_a_repeat(tmp_path: Path) -> None:
    (tmp_path / "accounts").mkdir(mode=0o700)
    db = store.open_db(tmp_path / "accounts")
    try:
        first = make_account(db, "Ann One", "ann@example.org", now=NOW)
        with pytest.raises(ValueError, match="grammar"):
            make_account(db, "Bad One", "not-an-email", now=NOW)
        with pytest.raises(ValueError, match="already holds"):
            make_account(db, "Ann Two", "ANN@example.org", now=NOW)
        assert get_or_make_account(db, "Ann Two", "ann@example.org", now=NOW).id == first.id
        assert len(store.list_accounts(db)) == 1
    finally:
        db.close()


def test_unknown_field_refused_even_when_account_exists(tmp_path: Path) -> None:
    (tmp_path / "accounts").mkdir(mode=0o700)
    db = store.open_db(tmp_path / "accounts")
    try:
        make_account(db, "Ann One", "ann@example.org", now=NOW)
        with pytest.raises(TypeError, match="unknown account field"):
            get_or_make_account(db, "Ann One", "ann@example.org", now=NOW, created_at=NOW)
        with pytest.raises(TypeError, match="unknown account field"):
            make_account(db, "Bo Two", "bo@example.org", now=NOW, disabled=True)
    finally:
        db.close()


def test_email_is_stored_trimmed(tmp_path: Path) -> None:
    (tmp_path / "accounts").mkdir(mode=0o700)
    db = store.open_db(tmp_path / "accounts")
    try:
        made = make_account(db, "Cy Three", "  Cy@Example.org ", now=NOW)
        assert made.email == "Cy@Example.org"
    finally:
        db.close()


def _open(tmp_path: Path) -> sqlite3.Connection:
    (tmp_path / "accounts").mkdir(mode=0o700)
    return store.open_db(tmp_path / "accounts")


def test_a_default_account_signs_in_with_the_exported_passcode_and_holds_no_invite(
    tmp_path: Path,
) -> None:
    db = _open(tmp_path)
    try:
        made = make_account(db, "Ann One", "ann@example.org", now=NOW)
        assert made.passcode_set_at is not None and made.email_key == "ann@example.org"
        pending = credentials.begin_sign_in(db, "ann@example.org", now=NOW)
        assert pending is not None and credentials.judge_sign_in(pending, PASSCODE)
        assert credentials.finish_sign_in(db, pending, now=NOW) is not None
        assert db.execute("SELECT COUNT(*) FROM invites").fetchone()[0] == 0
    finally:
        db.close()


def test_an_invited_account_has_an_invite_and_no_passcode(tmp_path: Path) -> None:
    db = _open(tmp_path)
    try:
        made = make_account(db, "Ann One", "ann@example.org", now=NOW, invited=True)
        assert made.passcode_set_at is None
        assert db.execute("SELECT COUNT(*) FROM invites").fetchone()[0] == 1
    finally:
        db.close()


def test_names_and_the_identity_are_written_exactly_as_passed(tmp_path: Path) -> None:
    db = _open(tmp_path)
    try:
        plain = make_account(db, "Ann Marie One", "ann@example.org", now=NOW)
        assert (plain.given_name, plain.family_name) == (None, None)
        given = make_account(
            db, "Bo Two", "bo@example.org", now=NOW,
            given_name="Bo", family_name="Two", tenant_id="t-1", object_id="o-1",
        )  # fmt: skip
        assert (given.given_name, given.family_name) == ("Bo", "Two")
        assert store.account_by_id(db, given.id) == given
        assert given.identity_key == '["t-1","o-1"]'
        with pytest.raises(ValueError, match="identity"):
            make_account(
                db, "Cy Three", "cy@example.org", now=NOW, tenant_id="t-1", object_id="o-1"
            )
        assert len(store.list_accounts(db)) == 2  # the refused one left nothing behind
    finally:
        db.close()


def test_a_test_that_breaks_hashing_cannot_poison_the_shared_passcode_hash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Mistake caught: the shared hash is made on first use, so hashing patched at that moment
    # decides what every later account holds.
    held = account_fixtures.PASSCODE_HASH  # made at import, before any test could patch hashing
    assert credentials.check_passcode(PASSCODE, held.digest, held.salt)

    def refuse(passcode: str, salt: bytes) -> bytes:
        raise RuntimeError("hashing failed")

    db = _open(tmp_path)
    try:
        with monkeypatch.context() as patched:
            patched.setattr(credentials, "hash_passcode", refuse)
            with pytest.raises(RuntimeError, match="hashing failed"):
                make_account(db, "Ann One", "ann@example.org", now=NOW)
        made = make_account(db, "Ann One", "ann@example.org", now=NOW)
        assert made.passcode_set_at is not None
        pending = credentials.begin_sign_in(db, "ann@example.org", now=NOW)
        assert pending is not None and credentials.judge_sign_in(pending, PASSCODE)
        assert credentials.finish_sign_in(db, pending, now=NOW) is not None
    finally:
        db.close()
