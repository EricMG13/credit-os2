"""The account helper refuses a bad email and a repeat; its get-or-make form returns the account."""

from datetime import UTC, datetime
from pathlib import Path

import pytest
from account_fixtures import get_or_make_account, make_account

from deploy_workflow.accounts import store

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
