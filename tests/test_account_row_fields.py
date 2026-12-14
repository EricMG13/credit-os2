"""`store.Account` carries `email_key` and `passcode_set_at` as the row holds them (they are the
two fields no answer-key row reads back through an `Account`), and never a hash or a salt."""

from __future__ import annotations

import dataclasses
import secrets
from datetime import UTC, datetime
from pathlib import Path

from test_passcode_store import V2Account, build_v2

from deploy_workflow.accounts import store

SET_AT = datetime(2026, 12, 13, 7, 30, tzinfo=UTC)


def test_account_reads_email_key_and_passcode_set_at(tmp_path: Path) -> None:
    folder = tmp_path / "store"
    build_v2(
        folder, [V2Account(3, "t-1", "o-3", "Cy@Example.org"), V2Account(4, "t-1", "o-4", "x")]
    )
    db = store.open_db(folder)
    try:
        keyed = store.account_by_id(db, 3)
        unkeyed = store.account_by_id(db, 4)
        assert keyed is not None
        assert unkeyed is not None
        assert keyed.email_key == "cy@example.org"
        assert keyed.passcode_set_at is None
        assert unkeyed.email_key is None
        with db:
            db.execute(
                "UPDATE accounts SET passcode_hash=?, passcode_salt=?, passcode_set_at=?"
                " WHERE id=3",
                (secrets.token_bytes(64), secrets.token_bytes(16), SET_AT.isoformat()),
            )
        again = store.account_by_identity(db, "t-1", "o-3")
        assert again is not None
        assert again.passcode_set_at == SET_AT
        assert again.email_key == "cy@example.org"
        assert store.list_accounts(db)[1].passcode_set_at is None
    finally:
        db.close()


def test_account_has_no_field_that_could_show_a_hash_or_a_salt() -> None:
    names = {field.name for field in dataclasses.fields(store.Account)}
    assert not {"passcode_hash", "passcode_salt"} & names
