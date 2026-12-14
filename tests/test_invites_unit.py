"""Mutation kills for `invites.py` and the passcode helpers: facts the key does not pin."""

from __future__ import annotations

import hashlib
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from test_invites import NOW, make_active, open_store, prepared

from datetime import datetime

from deploy_workflow.accounts import credentials, invites, store


def test_the_shown_email_is_trimmed_of_spaces_and_nothing_else(tmp_path: Path) -> None:
    db = open_store(tmp_path)
    account, _ = invites.create_account(
        db, name="Xi Example", email=" Xi@Example.orgX ", profile_type="reader", now=NOW
    )
    assert account.email == "Xi@Example.orgX"


def test_a_one_word_name_has_no_given_or_family_name(tmp_path: Path) -> None:
    db = open_store(tmp_path)
    account, _ = invites.create_account(
        db, name="Madonna", email="m@example.org", profile_type="reader", now=NOW
    )
    assert (account.given_name, account.family_name) == (None, None)


def test_salts_are_sixteen_bytes(tmp_path: Path) -> None:
    db = open_store(tmp_path)
    account, _ = invites.create_account(
        db, name="Ben Example", email="ben@example.org", profile_type="reader", now=NOW
    )
    held = db.execute("SELECT code_salt FROM invites WHERE account_id=?", (account.id,)).fetchone()
    assert len(held[0]) == 16
    assert len(credentials.prepare_passcode("p" * 12).salt) == 16


def test_the_longest_passcode_is_accepted() -> None:
    assert credentials.prepare_passcode("p" * 1024).digest


@pytest.mark.parametrize(
    ("actor", "refusal"),
    [("reader", store.NotAdmin), ("disabled admin", store.ActorDisabled)],
)
def test_the_actor_is_rechecked_inside_the_transaction(
    tmp_path: Path, actor: str, refusal: type[store.StoreError]
) -> None:
    db = open_store(tmp_path)
    admin = make_active(db, "Ada Admin", "ada@example.org", "admin")
    if actor == "disabled admin":
        store.disable_account(db, admin.id)
    else:
        store.set_profile_type(db, admin.id, "reader")
    before = store.list_accounts(db)
    with pytest.raises(refusal):
        invites.create_account_as_admin(
            db,
            admin.id,
            name="Ben Example",
            email="ben@example.org",
            profile_type="reader",
            now=NOW,
        )
    assert store.list_accounts(db) == before


@pytest.mark.parametrize("typed", ["ß" * 6, "ı" * 12])
def test_text_that_is_not_ascii_is_never_a_code(typed: str) -> None:
    assert invites.normalise_code(typed) is None


def test_finish_refuses_a_clock_without_a_zone_and_writes_nothing(tmp_path: Path) -> None:
    db = open_store(tmp_path)
    _, invite = invites.create_account(
        db, name="Ben Example", email="ben@example.org", profile_type="reader", now=NOW
    )
    pending = invites.begin(db, "ben@example.org", now=NOW)
    assert pending is not None and invites.judge(pending, invite.code)
    with pytest.raises(store.StoreError):
        invites.finish(db, pending, prepared()[1], now=datetime(2026, 12, 14, 9, 0))
    assert db.execute("SELECT COUNT(*) FROM invites").fetchone()[0] == 1
    assert db.execute("SELECT passcode_hash FROM accounts").fetchone()[0] is None


def test_an_account_is_hashed_while_no_transaction_is_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = open_store(tmp_path)
    seen: list[bool] = []
    real = hashlib.scrypt

    def watch(password: bytes, **kwargs: Any) -> bytes:
        seen.append(db.in_transaction)
        return real(password, **kwargs)

    monkeypatch.setattr(hashlib, "scrypt", watch)
    invites.create_account(
        db, name="Ben Example", email="ben@example.org", profile_type="reader", now=NOW
    )
    assert seen == [False]


def test_judging_and_creating_hash_through_the_shared_helper(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = open_store(tmp_path)
    calls: list[int] = []
    real = credentials.hash_passcode

    def watch(passcode: str, salt: bytes) -> bytes:
        calls.append(1)
        return real(passcode, salt)

    monkeypatch.setattr(credentials, "hash_passcode", watch)
    invites.create_account(
        db, name="Ben Example", email="ben@example.org", profile_type="reader", now=NOW
    )
    assert len(calls) == 1
    pending = invites.begin(db, "ben@example.org", now=NOW)
    assert pending is not None
    invites.judge(pending, "0000-0000-0000")
    assert len(calls) == 2


def test_two_connections_creating_one_email_make_one_account(tmp_path: Path) -> None:
    open_store(tmp_path).close()
    barrier = threading.Barrier(2, timeout=30)

    def create(n: int) -> str:
        conn = store.open_db(tmp_path / "store")
        try:
            barrier.wait()
            invites.create_account(
                conn, name=f"Ben {n}", email="ben@example.org", profile_type="reader", now=NOW
            )
            return "made"
        except invites.EmailInUse:
            return "in use"
        finally:
            conn.close()

    with ThreadPoolExecutor(2) as pool:
        outcomes = sorted(f.result(timeout=60) for f in [pool.submit(create, n) for n in (1, 2)])
    assert outcomes == ["in use", "made"]
    db = open_store(tmp_path)
    assert db.execute("SELECT COUNT(*) FROM accounts").fetchone()[0] == 1
    assert db.execute("SELECT COUNT(*) FROM invites").fetchone()[0] == 1
