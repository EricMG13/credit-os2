"""No passcode, hash or salt reaches a log, an output or an exception message (item 16)."""

from __future__ import annotations

import logging
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest
from account_fixtures import make_account

from deploy_workflow.accounts import cli, credentials, store

AN = "Kestrel-Quarry-Mollusk"
AD = "Heron-Basalt-Juniper-7"
WRONG = "Zebra-Quokka-Fjord-000"
MIN_SPAN = 5


def _spans(secret: str) -> set[str]:
    return {
        secret[i : i + n]
        for n in range(MIN_SPAN, len(secret) + 1)
        for i in range(len(secret) - n + 1)
    }


def test_no_secret_reaches_any_output(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    caplog.set_level(logging.DEBUG)
    now = datetime(2026, 11, 26, 9, 0, tzinfo=UTC)
    store_dir = tmp_path / "store"
    analyst_email, admin_email = "analyst@example.org", "admin@example.org"
    with closing(store.open_db(store_dir)) as db:
        analyst = make_account(db, "Fixture Analyst", analyst_email, "analyst", now=now)
        admin = make_account(db, "Fixture Admin", admin_email, "admin", now=now)
        credentials.set_passcode(db, analyst.id, AN, now=now)
        credentials.set_passcode(db, admin.id, AD, now=now)
        with pytest.raises(store.StoreError) as short:
            credentials.set_passcode(db, analyst.id, AN[:11], now=now)
        with pytest.raises(store.StoreError) as long:
            credentials.set_passcode(db, analyst.id, AN * 100, now=now)
        for _ in range(5):
            pending = credentials.begin_sign_in(db, analyst_email, now=now)
            assert pending is not None and not credentials.judge_sign_in(pending, WRONG)
        assert credentials.begin_sign_in(db, analyst_email, now=now) is None
        pending = credentials.begin_sign_in(db, admin_email, now=now)
        assert pending is not None and credentials.judge_sign_in(pending, AD)
        signed = credentials.finish_sign_in(db, pending, now=now)
        assert signed is not None and signed.account.id == admin.id
        rows = db.execute("SELECT passcode_hash, passcode_salt FROM accounts").fetchall()
        stored = [bytes(value).hex() for row in rows for value in row]
    assert len(stored) == 4

    args = ["--accounts-dir", str(store_dir)]
    assert cli.main([*args, "accounts", "list"], environ={}) == 0
    assert cli.main([*args, "passcode", "set", "analyst", AN], environ={}) == 2
    captured = capsys.readouterr()
    haystack = "\n".join(
        [
            *(r.getMessage() + (r.exc_text or "") for r in caplog.records),
            caplog.text,
            captured.out,
            captured.err,
            str(short.value),
            str(long.value),
        ]
    )
    assert haystack.strip()
    for secret in (AN, AD, WRONG):
        for piece in _spans(secret):
            assert piece not in haystack, piece
    for hidden in stored:
        assert hidden not in haystack
