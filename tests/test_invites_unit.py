"""Mutation kills for `invites.py` and the passcode helpers: facts the key does not pin."""

from __future__ import annotations

from pathlib import Path

import pytest
from test_invites import NOW, make_active, open_store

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
    assert (
        len(held[0]) == credentials.SALT_BYTES == len(credentials.prepare_passcode("p" * 12).salt)
    )


def test_the_longest_passcode_is_accepted() -> None:
    assert credentials.prepare_passcode("p" * credentials.MAX_LENGTH).digest


@pytest.mark.parametrize("actor", ["reader", "disabled admin"])
def test_the_actor_is_rechecked_inside_the_transaction(tmp_path: Path, actor: str) -> None:
    db = open_store(tmp_path)
    admin = make_active(db, "Ada Admin", "ada@example.org", "admin")
    if actor == "disabled admin":
        store.disable_account(db, admin.id)
    else:
        store.set_profile_type(db, admin.id, "reader")
    before = store.list_accounts(db)
    with pytest.raises((store.NotAdmin, store.ActorDisabled)):
        invites.create_account_as_admin(
            db,
            admin.id,
            name="Ben Example",
            email="ben@example.org",
            profile_type="reader",
            now=NOW,
        )
    assert store.list_accounts(db) == before
