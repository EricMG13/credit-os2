"""`credentials`: the hashing places come back when a hash raises, a hash is never made inside the
write lock, and `set_passcode` touches the passcode columns and the invite they replace."""

from __future__ import annotations

import dataclasses
import secrets
import sqlite3
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from deploy_workflow.accounts import credentials, passcodes, sessions, store

NOW = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)


def _reader(db: sqlite3.Connection, number: int) -> store.Account:
    return store.register_reader(
        db, tenant_id="t-1", object_id=f"o-{number}", name=f"Reader {number}",
        email=f"reader{number}@example.org", given_name=None, family_name=None, now=NOW,
    )  # fmt: skip


def test_a_hash_that_raises_gives_its_place_back(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(_password: bytes, **_kwargs: object) -> bytes:
        raise MemoryError("simulated")

    monkeypatch.setattr(credentials.hashlib, "scrypt", boom)
    for _ in range(credentials.HASH_PLACES * 2):  # twice as many failures as places
        with pytest.raises(MemoryError):
            credentials.check_passcode(secrets.token_urlsafe(9), bytes(64), bytes(16))
    monkeypatch.setattr(credentials.hashlib, "scrypt", lambda _p, **_k: bytes(64))
    answers: list[bool] = []
    worker = threading.Thread(
        target=lambda: answers.append(
            credentials.check_passcode(secrets.token_urlsafe(9), bytes(64), bytes(16))
        ),
        daemon=True,
    )
    worker.start()
    worker.join(timeout=10)
    assert answers == [True]  # a leaked place would leave the worker waiting for ever


def test_text_that_cannot_be_hashed_is_refused_before_a_place_is_taken(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    called: list[int] = []
    monkeypatch.setattr(credentials.hashlib, "scrypt", lambda *_a, **_k: called.append(1))
    outcome: list[str] = []

    def typed() -> None:
        try:
            credentials.check_passcode("\ud800" * 12, bytes(64), bytes(16))
        except store.StoreError as error:
            outcome.append(str(error))

    taken = [credentials._places.acquire() for _ in range(credentials.HASH_PLACES)]
    try:  # every place is held, so a check inside the place would wait here
        worker = threading.Thread(target=typed, daemon=True)
        worker.start()
        worker.join(timeout=5)
    finally:
        for _ in taken:
            credentials._places.release()
    assert outcome == ["a passcode must be valid text"]
    assert called == []


def test_the_comparison_goes_through_compare_digest(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[tuple[bytes, bytes]] = []

    def spy(a: bytes, b: bytes) -> bool:
        seen.append((a, b))
        return a == b

    monkeypatch.setattr(credentials.hmac, "compare_digest", spy)
    monkeypatch.setattr(credentials.hashlib, "scrypt", lambda _p, **_k: b"\x07" * 64)
    assert credentials.check_passcode(secrets.token_urlsafe(9), b"\x07" * 64, bytes(16))
    assert seen == [(b"\x07" * 64, b"\x07" * 64)]


def test_the_old_passcodes_share_the_four_places() -> None:
    assert passcodes._hash is credentials.hash_passcode


def test_set_passcode_hashes_outside_the_write_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = store.open_db(tmp_path / "store")
    try:
        account = _reader(db, 1)
        held: list[bool] = []
        real = credentials.hashlib.scrypt

        def watch(password: bytes, *, salt: bytes, **kwargs: int) -> bytes:
            held.append(db.in_transaction)
            return real(password, salt=salt, **kwargs)

        monkeypatch.setattr(credentials.hashlib, "scrypt", watch)
        credentials.set_passcode(db, account.id, secrets.token_urlsafe(9), now=NOW)
        assert held == [False]
    finally:
        db.close()


def test_set_passcode_changes_the_passcode_columns_and_ends_only_that_accounts_invite(
    tmp_path: Path,
) -> None:
    db = store.open_db(tmp_path / "store")
    try:
        account = _reader(db, 1)
        other = _reader(db, 2)
        token = secrets.token_urlsafe(32)
        sessions.mint_session(db, account.id, now=NOW)
        with db:
            db.execute("INSERT INTO invites VALUES (?, x'01', x'02', 'a', 'b')", (account.id,))
            db.execute("INSERT INTO devices VALUES (?, ?, 'a')", (token, account.id))
            db.execute("INSERT INTO invites VALUES (?, x'03', x'04', 'a', 'b')", (other.id,))
        before = _others(db)
        before[1] = [row for row in before[1] if row[0] == other.id]  # the old code ends here
        credentials.set_passcode(db, account.id, secrets.token_urlsafe(9), now=NOW)
        assert _others(db) == before
        later = NOW + timedelta(days=1)
        first = db.execute("SELECT passcode_hash FROM accounts").fetchone()[0]
        credentials.set_passcode(db, account.id, secrets.token_urlsafe(9), now=later)
        assert db.execute("SELECT passcode_hash FROM accounts").fetchone()[0] != first
        assert _others(db) == before
        saved = store.account_by_id(db, account.id)
        assert saved is not None
        assert saved.passcode_set_at == later
    finally:
        db.close()


def _others(db: sqlite3.Connection) -> list[list[tuple[object, ...]]]:
    sql = (
        "SELECT * FROM sessions",
        "SELECT * FROM invites",
        "SELECT * FROM devices",
        (
            "SELECT id, identity_key, display_name, email, email_key, profile_type, disabled"
            " FROM accounts"
        ),
    )
    return [[tuple(r) for r in db.execute(q)] for q in sql]


def test_no_message_or_repr_carries_the_passcode(tmp_path: Path) -> None:
    db = store.open_db(tmp_path / "store")
    try:
        account = _reader(db, 1)
        typed = secrets.token_urlsafe(9)
        credentials.set_passcode(db, account.id, typed, now=NOW)
        saved = store.account_by_id(db, account.id)
        assert typed not in repr(saved)
        with pytest.raises(store.StoreError) as short:
            credentials.set_passcode(db, account.id, typed[:11], now=NOW)
        with pytest.raises(store.Missing) as missing:
            credentials.set_passcode(db, 4040, typed, now=NOW)
        for error in (short.value, missing.value):
            assert typed[:11] not in str(error)
            assert typed[:11] not in repr(error)
    finally:
        db.close()


def test_account_exposes_no_passcode_hash_or_salt(tmp_path: Path) -> None:
    names = [f.name for f in dataclasses.fields(store.Account)]
    assert not [n for n in names if "hash" in n or "salt" in n]
    db = store.open_db(tmp_path / "store")
    try:
        account = _reader(db, 1)
        credentials.set_passcode(db, account.id, secrets.token_urlsafe(9), now=NOW)
        digest, salt = db.execute("SELECT passcode_hash, passcode_salt FROM accounts").fetchone()
        assert digest and salt
        text = repr(store.account_by_id(db, account.id))
        for stored in (digest, salt):
            assert repr(stored) not in text
            assert stored.hex() not in text
    finally:
        db.close()


def test_the_refusals_say_what_is_wrong(tmp_path: Path) -> None:
    db = store.open_db(tmp_path / "store")
    try:
        account = _reader(db, 1)
        rules = (
            ("a" * 11, "^a passcode needs at least 12 characters$"),
            ("a" * 1025, "^a passcode may have at most 1024 characters$"),
            ("\ud800" * 12, "^a passcode must be valid text$"),
        )
        for typed, message in rules:
            with pytest.raises(store.StoreError, match=message):
                credentials.set_passcode(db, account.id, typed, now=NOW)
        with pytest.raises(store.Missing, match="^no account 4040$"):
            credentials.set_passcode(db, 4040, secrets.token_urlsafe(9), now=NOW)
    finally:
        db.close()


def test_only_spaces_are_trimmed_from_an_email() -> None:
    assert credentials.normalise_email("X@Example.orgX") == "x@example.orgx"
    assert credentials.normalise_email(" X@Example.orgX  ") == "x@example.orgx"
