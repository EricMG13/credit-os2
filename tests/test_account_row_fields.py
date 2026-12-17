"""`Account` reads `email_key` and `passcode_set_at` as the row holds them; the upgrade drops a
session whose account is gone and refuses an id holding NUL."""

from __future__ import annotations

import secrets
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest
from test_passcode_store import NON_ASCII, V2Account, V2Session, build_v2
from test_passcode_store import v3_migrations as v3_migrations

from deploy_workflow.accounts import store

SET_AT = datetime(2026, 12, 13, 7, 30, tzinfo=UTC)
VERSION = "SELECT value FROM meta WHERE key='schema_version'"


def test_account_reads_email_key_and_passcode_set_at(tmp_path: Path) -> None:
    build_v2(tmp_path / "s", [V2Account(3, "t-1", "o-3", "Cy@Example.org")])
    with closing(store.open_db(tmp_path / "s")) as db:
        before = store.account_by_id(db, 3)
        assert before is not None
        assert (before.email_key, before.passcode_set_at) == ("cy@example.org", None)
        with db:
            db.execute(
                "UPDATE accounts SET passcode_hash=?, passcode_salt=?, passcode_set_at=?",
                (secrets.token_bytes(64), secrets.token_bytes(16), SET_AT.isoformat()),
            )
        after = store.account_by_id(db, 3)
        assert after is not None
        assert (after.email_key, after.passcode_set_at) == ("cy@example.org", SET_AT)


@pytest.mark.usefixtures("v3_migrations")
def test_a_session_whose_account_is_gone_is_dropped_by_the_upgrade(tmp_path: Path) -> None:
    accounts = [V2Account(n, "t-1", f"o-{n}", f"{n}@example.org") for n in (1, 2)]
    sessions = (V2Session(secrets.token_urlsafe(32), 1, "live"),
                V2Session(secrets.token_urlsafe(32), 2, "live"))  # fmt: skip
    path = build_v2(tmp_path / "s", accounts, sessions)
    with closing(sqlite3.connect(path)) as raw:  # foreign keys are off here, as in the shell
        raw.execute("DELETE FROM accounts WHERE id=2")
        raw.commit()
    with closing(store.open_db(tmp_path / "s")) as db:
        assert db.execute(VERSION).fetchone()[0] == "3"
        assert [r[0] for r in db.execute("SELECT account_id FROM sessions")] == [1]


@pytest.mark.parametrize(("tenant", "object_id"), [("t\x001", "o-1"), ("t-1", "o\x00é")])
def test_an_id_holding_nul_stops_the_upgrade(tmp_path: Path, tenant: str, object_id: str) -> None:
    path = build_v2(tmp_path / "s", [V2Account(1, tenant, object_id, "a@example.org")])
    with pytest.raises(store.StoreError) as caught:
        store.open_db(tmp_path / "s")
    assert str(caught.value) == NON_ASCII.format(path=path)
    with closing(sqlite3.connect(path)) as raw:
        assert raw.execute(VERSION).fetchone()[0] == "2"
