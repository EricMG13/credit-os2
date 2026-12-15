"""B2a answer key, part 1: code format, new accounts, names and emails, secrets kept out of files,
logs and reprs, `prepare_passcode`, `write_passcode_in` and the buckets an invite clears.

Rows K2.1, K2.2, K2.8 and the invite half of K2.10. The helpers here are imported by
`test_invite_redemption.py`, `test_admin_store.py` and `test_sign_in_flow.py`.
"""

from __future__ import annotations

import functools
import hashlib
import logging
import re
import secrets
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, NamedTuple

import pytest
from hypothesis import given
from hypothesis import strategies as st

from deploy_workflow.accounts import attempts, credentials, invites, store

NOW = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)
WEEK = timedelta(days=7)
ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
PRINTED = re.compile(r"[0-9A-HJKMNP-TV-Z]{4}-[0-9A-HJKMNP-TV-Z]{4}-[0-9A-HJKMNP-TV-Z]{4}")
BEN = "ben@example.org"
ROWS = {
    "sessions": "SELECT COUNT(*) FROM sessions WHERE account_id=?",
    "devices": "SELECT COUNT(*) FROM devices WHERE account_id=?",
    "invites": "SELECT COUNT(*) FROM invites WHERE account_id=?",
}
TRIGGERS = {
    "sessions": "CREATE TRIGGER injected BEFORE INSERT ON sessions"
    " BEGIN SELECT RAISE(ABORT, 'injected'); END",
    "invites": "CREATE TRIGGER injected BEFORE INSERT ON invites"
    " BEGIN SELECT RAISE(ABORT, 'injected'); END",
}
SNAPSHOT = (
    "SELECT * FROM accounts ORDER BY id",
    "SELECT * FROM sessions ORDER BY token_hash",
    "SELECT * FROM devices ORDER BY token_hash",
    "SELECT * FROM invites ORDER BY account_id",
    "SELECT * FROM sign_in_attempts ORDER BY bucket",
)


class Browser(NamedTuple):
    """What a browser sends with a request: the session it holds and its device cookie."""

    session: str | None = None
    device: str | None = None


NEW_BROWSER = Browser()  # no session and no device cookie


@functools.cache
def prepared() -> tuple[str, credentials.PasscodeHash]:
    """One real passcode and its hash, made once per process (a hash takes about 0.16 s)."""
    typed = secrets.token_urlsafe(12)
    return typed, credentials.prepare_passcode(typed)


def open_store(tmp_path: Path) -> sqlite3.Connection:
    return store.open_db(tmp_path / "store")


def write(db: sqlite3.Connection, sql: str, *params: object) -> None:
    """One direct write, committed; the answer key's way to set up a state the API cannot reach."""
    with store.write_transaction(db):
        db.execute(sql, params)


def make_active(
    db: sqlite3.Connection, name: str, email: str, profile: str = "reader", *, now: datetime = NOW
) -> store.Account:
    """An account that can sign in with `prepared()`'s passcode and holds no invite."""
    account, _ = invites.create_account(db, name=name, email=email, profile_type=profile, now=now)
    with store.write_transaction(db):
        credentials.write_passcode_in(db, account.id, prepared()[1], now=now)
        db.execute("DELETE FROM invites WHERE account_id=?", (account.id,))
    signed_up = store.account_by_id(db, account.id)
    assert signed_up is not None
    return signed_up


def invite_ben(
    db: sqlite3.Connection, profile: str = "reader"
) -> tuple[store.Account, invites.Invite]:
    return invites.create_account(db, name="Ben Example", email=BEN, profile_type=profile, now=NOW)


def key_of(email: str) -> str:
    key = credentials.normalise_email(email)
    assert key is not None
    return key


def redeem(
    db: sqlite3.Connection,
    email: str,
    code: str,
    *,
    now: datetime = NOW,
    browser: Browser = NEW_BROWSER,
) -> credentials.SignedIn | None:
    """The three steps of a redemption; None when any step refuses."""
    pending = invites.begin(db, key_of(email), now=now)
    if pending is None or not invites.judge(pending, code):
        return None
    return invites.finish(
        db, pending, prepared()[1], now=now, old_session=browser.session, device=browser.device
    )


def count_of(db: sqlite3.Connection, bucket: str) -> int | None:
    row = db.execute(
        "SELECT failed_count FROM sign_in_attempts WHERE bucket=?", (bucket,)
    ).fetchone()
    return None if row is None else int(row[0])


def rows_of(db: sqlite3.Connection, table: str, account_id: int) -> int:
    return int(db.execute(ROWS[table], (account_id,)).fetchone()[0])


def snapshot_rows(db: sqlite3.Connection) -> list[tuple[object, ...]]:
    return [tuple(r) for sql in SNAPSHOT for r in db.execute(sql)]


def watch_scrypt(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Count the real `hashlib.scrypt` calls from now on; the real function still runs."""
    calls: list[int] = []
    real = hashlib.scrypt

    def watch(password: bytes, **kwargs: Any) -> bytes:
        calls.append(1)
        return real(password, **kwargs)

    monkeypatch.setattr(hashlib, "scrypt", watch)
    return calls


def store_bytes(folder: Path) -> bytes:
    names = ("accounts.db", "accounts.db-wal", "accounts.db-shm")
    return b"".join((folder / n).read_bytes() for n in names if (folder / n).exists())


def test_codes_normalise_and_print_by_hand() -> None:
    assert invites.print_code("7K3M9QWX2HPD") == "7K3M-9QWX-2HPD"
    assert invites.normalise_code("7K3M-9QWX-2HPD") == "7K3M9QWX2HPD"
    assert invites.normalise_code("7k3m 9qwx-2hpd") == "7K3M9QWX2HPD"
    assert invites.normalise_code("o1l0-1iAB-CDEF") == "011011ABCDEF"  # O is 0; I and L are 1
    for bad in (
        "7K3M-9QWX-2HPU",
        "7K3M9QWX2HP",
        "7K3M9QWX2HPDD",
        "",
        "7K3M\t9QWX2HPD",
        "\ud800" * 12,
    ):
        assert invites.normalise_code(bad) is None


@given(st.text(alphabet=ALPHABET, min_size=12, max_size=12))
def test_printing_then_normalising_gives_the_code_back(code: str) -> None:
    printed = invites.print_code(code)
    assert PRINTED.fullmatch(printed)
    assert invites.normalise_code(printed) == code
    assert invites.normalise_code(printed.lower().replace("-", " ")) == code


def test_names_and_emails_at_their_limits(tmp_path: Path) -> None:
    db = open_store(tmp_path)

    def invite(name: str, email: str) -> store.Account:
        return invites.create_account(db, name=name, email=email, profile_type="reader", now=NOW)[0]

    ben = invite("Ben Example", "  Ben@Example.org ")
    assert (ben.given_name, ben.family_name) == ("Ben", "Example")
    assert (ben.email, ben.email_key, ben.disabled, ben.passcode_set_at) == (
        "Ben@Example.org", BEN, False, None,
    )  # fmt: skip
    assert re.fullmatch(r"[0-9a-f]{32}", ben.identity_key) and ben.created_at == NOW
    keys = {invite(f"Person {n}", f"p{n}@example.org").identity_key for n in range(2)}
    assert len(keys | {ben.identity_key}) == 3
    for again in ("BEN@example.org", "  Ben@Example.org "):
        with pytest.raises(invites.EmailInUse):
            invite("Someone Else", again)
    store.disable_account(db, ben.id)
    with pytest.raises(invites.EmailInUse):  # a disabled account still holds its email
        invite("Someone Else", BEN)
    twin = invite("Ben Example", "ben.two@example.org")
    assert twin.display_name == "Ben Example (ben.two)"
    mary = invite("Mary Jane Watson", "mary@example.org")
    assert (mary.given_name, mary.family_name) == ("Mary", "Watson")
    assert invite("Bén Example", "ben.accent@example.org").given_name == "Bén"
    assert invite("N" * 60, "sixty@example.org").display_name == "N" * 60
    long_ok = "a" * (254 - len("@example.org")) + "@example.org"
    assert invite("Long Email", long_ok).email_key == long_ok
    before = store.list_accounts(db)
    too_long = "a" * (255 - len("@example.org")) + "@example.org"
    for bad in (too_long, "bén@example.org", "ben@host", "\tben.tab@example.org"):
        with pytest.raises(invites.InvalidEmail):
            invite("Fine Name", bad)
    for name in ("   ", "\t\n", "N" * 61):
        with pytest.raises(invites.InvalidName):
            invite(name, "fine@example.org")
    with pytest.raises(store.StoreError):
        invites.create_account(
            db, name="Fine Name", email="f@example.org", profile_type="owner", now=NOW
        )
    assert store.list_accounts(db) == before  # a refusal leaves no row behind


def test_the_store_files_never_hold_the_code_or_the_passcode(tmp_path: Path) -> None:
    db = open_store(tmp_path)
    _, invite = invite_ben(db)
    plain = (invite.code, invite.code.replace("-", ""), invite.code.lower())
    seen = [s.encode() for s in plain]

    def clean(blob: bytes) -> bool:
        return BEN.encode() in blob and not [s for s in seen if s in blob]  # BEN is the control

    assert clean(store_bytes(tmp_path / "store"))  # the live invite row, still in the log
    db.close()
    assert clean(store_bytes(tmp_path / "store"))  # and after the log is folded into the file
    db = open_store(tmp_path)
    assert redeem(db, BEN, invite.code.lower(), now=NOW + timedelta(days=1)) is not None
    seen.append(prepared()[0].encode())
    assert clean(store_bytes(tmp_path / "store"))
    db.close()
    assert clean(store_bytes(tmp_path / "store"))


def test_no_log_message_or_repr_shows_a_secret(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    db = open_store(tmp_path)
    typed = secrets.token_urlsafe(12)
    short = secrets.token_urlsafe(5)
    with caplog.at_level(logging.DEBUG):
        _, invite = invite_ben(db)
        fresh = credentials.prepare_passcode(typed)
        with pytest.raises(store.StoreError) as refused:
            credentials.prepare_passcode(short)
        wrong = invites.begin(db, BEN, now=NOW)
        assert wrong is not None and not invites.judge(wrong, "0000-0000-0000")
        pending = invites.begin(db, BEN, now=NOW)
        assert pending is not None and invites.judge(pending, invite.code)
        held = db.execute("SELECT code_hash, code_salt FROM invites").fetchone()
        signed = invites.finish(db, pending, fresh, now=NOW)
    assert signed is not None and signed.device is not None
    kept = db.execute("SELECT passcode_hash, passcode_salt FROM accounts").fetchone()
    hidden = [invite.code, invite.code.replace("-", ""), signed.session, signed.device, typed]
    for blob in (*held, *kept):
        hidden += [repr(blob)[2:-1], blob.hex()]
    assert "SignedIn" in repr(signed)  # the control: the repr is not empty
    for text in [
        repr(invite),
        repr(pending),
        repr(fresh),
        repr(signed),
        caplog.text,
        str(refused.value),
    ]:
        assert not [s for s in hidden + [short] if s in text]


def test_prepare_passcode_checks_the_rule_and_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = open_store(tmp_path)
    account = make_active(db, "Ben Example", BEN)
    other = make_active(db, "Cy Example", "cy@example.org")
    for bad in ("x" * 11, "x" * 1025, "\ud800" * 12):
        with pytest.raises(store.StoreError):
            credentials.prepare_passcode(bad)
    seen: list[bool] = []
    real = hashlib.scrypt

    def watch(password: bytes, **kwargs: Any) -> bytes:
        seen.append(db.in_transaction)
        return real(password, **kwargs)

    monkeypatch.setattr(hashlib, "scrypt", watch)
    again = credentials.prepare_passcode(prepared()[0])
    assert seen == [False] and not db.in_transaction
    with store.write_transaction(db):
        credentials.write_passcode_in(db, other.id, again, now=NOW)
    assert seen == [False]  # writing it hashes nothing more
    ids = (account.id, other.id)
    rows = db.execute("SELECT passcode_salt FROM accounts WHERE id IN (?, ?)", ids).fetchall()
    assert len({r[0] for r in rows}) == 2
    with store.write_transaction(db), pytest.raises(store.Missing):
        credentials.write_passcode_in(db, 999, again, now=NOW)


def test_inviting_an_email_clears_its_buckets_and_only_its_buckets(tmp_path: Path) -> None:
    db = open_store(tmp_path)
    admin = make_active(db, "Ada Admin", "ada@example.org", "admin")
    cy = (
        "cy@example.org",
        [attempts.invite_bucket("cy@example.org"), attempts.new_bucket("cy@example.org")],
    )
    for bucket in cy[1]:
        attempts.count(db, bucket, now=NOW)
    for _ in range(5):  # five wrong codes, typed for the email in its padded, mixed-case form
        pending = invites.begin(db, key_of("  Ben@Example.org "), now=NOW)
        assert pending is not None and not invites.judge(pending, "0000-0000-0000")
        attempts.count(db, attempts.new_bucket(BEN), now=NOW)
    assert invites.begin(db, BEN, now=NOW) is None  # locked
    _, invite = invites.create_account_as_admin(
        db, admin.id, name="Ben Example", email="  Ben@Example.org ", profile_type="reader", now=NOW
    )
    assert [count_of(db, b) for b in (attempts.invite_bucket(BEN), attempts.new_bucket(BEN))] == [
        None,
        None,
    ]
    assert [count_of(db, b) for b in cy[1]] == [1, 1]  # someone else's attempts stay
    assert redeem(db, BEN, invite.code) is not None  # the new code redeems at once
