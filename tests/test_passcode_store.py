"""Answer key rows K1.1, K1.2, K1.7 and K1.8: the version 3 account store.

Version 2 stores are built here with raw SQL, as today's `open_db` writes them, so these tests do
not depend on functions slice B1 changes. Expected Signal keys are computed from the literal id
pairs. This file never imports `credentials`.
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from deploy_workflow.accounts import sessions, store
from deploy_workflow.signal.briefings import account_key

NOW = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)
FROZEN_LOCAL_KEY = "account:7ab6e4d3207dbdcff00b40667f4bc2ccb23884ce20a3596a731d77478ac0401f"
NON_ASCII = (
    "the account store {path} holds an account id that is not plain ASCII and cannot be"
    " upgraded: open it with the previous build"
)
_TAIL = "@example.org"
LONGEST = "a" * (254 - len(_TAIL)) + _TAIL
TOO_LONG = "a" * (255 - len(_TAIL)) + _TAIL
KEPT_ACCOUNT_COLUMNS = (
    "id, display_name, email, given_name, family_name, profile_type, created_at, disabled,"
    " analyst_name_override"
)


def signal_key(tenant: str, object_id: str) -> str:
    text = json.dumps([tenant, object_id], separators=(",", ":"))
    return "account:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def v2_scripts_hash() -> str:
    digest = hashlib.sha256()
    for script in store.MIGRATIONS[:2]:
        digest.update(hashlib.sha256(script.encode("utf-8")).digest())
    return digest.hexdigest()


@dataclass(frozen=True)
class V2Account:
    number: int
    tenant: str
    object_id: str
    email: str
    profile: str = "reader"
    given: str | None = None
    family: str | None = None
    disabled: int = 0
    override: str | None = None


@dataclass(frozen=True)
class V2Session:
    token: str
    account: int
    kind: str  # "live", "expired" or "revoked"


def build_v2(
    folder: Path, accounts: list[V2Account], live_sessions: tuple[V2Session, ...] = ()
) -> Path:
    """A version 2 store as `open_db` leaves one: WAL, foreign keys, a `passcodes` row and a
    `registration_attempts` row, the given accounts (own ids) and sessions."""
    folder.mkdir(mode=0o700)
    folder.chmod(0o700)
    path = folder / "accounts.db"
    os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    raw = sqlite3.connect(path)
    try:
        raw.execute("PRAGMA journal_mode=WAL")
        raw.execute("PRAGMA foreign_keys=ON")
        for script in store.MIGRATIONS[:2]:
            raw.executescript(script)
        raw.execute("CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        raw.execute("INSERT INTO meta VALUES ('schema_version', '2')")
        raw.execute("INSERT INTO meta VALUES ('schema_hash', ?)", (v2_scripts_hash(),))
        for a in accounts:
            raw.execute(
                "INSERT INTO accounts(id, tenant_id, object_id, display_name, email, given_name,"
                " family_name, profile_type, created_at, disabled, analyst_name_override)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    a.number, a.tenant, a.object_id, f"User {a.number}", a.email, a.given,
                    a.family, a.profile, f"2026-11-{a.number % 28 + 1:02d}T08:30:00+00:00",
                    a.disabled, a.override,
                ),
            )  # fmt: skip
        for s in live_sessions:
            made = NOW - timedelta(hours=1)
            ends = {"live": NOW + timedelta(hours=11), "expired": NOW - timedelta(minutes=1)}
            expires = ends.get(s.kind, made)  # revoked: expires_at = created_at
            raw.execute(
                "INSERT INTO sessions VALUES (?, ?, ?, ?, ?)",
                (
                    hashlib.sha256(s.token.encode()).hexdigest(), s.account, made.isoformat(),
                    (NOW - timedelta(minutes=5)).isoformat(), expires.isoformat(),
                ),
            )  # fmt: skip
        raw.execute(
            "INSERT INTO passcodes VALUES ('analyst', ?, ?, '2026-11-02T00:00:00+00:00')",
            (secrets.token_bytes(64), secrets.token_bytes(16)),
        )
        raw.execute(
            "INSERT INTO registration_attempts VALUES ('o-1', 3, '2026-12-14T08:00:00+00:00', NULL)"
        )
        raw.commit()
    finally:
        raw.close()
    return path


def kept(db: sqlite3.Connection) -> dict[str, list[tuple[object, ...]]]:
    """Every row of the columns migration 3 keeps, as plain tuples."""
    queries = {
        "accounts": f"SELECT {KEPT_ACCOUNT_COLUMNS} FROM accounts ORDER BY id",
        "sessions": "SELECT * FROM sessions ORDER BY token_hash",
        "passcodes": "SELECT * FROM passcodes ORDER BY profile_type",
        "attempts": "SELECT * FROM registration_attempts ORDER BY object_id",
    }
    return {name: [tuple(r) for r in db.execute(sql)] for name, sql in queries.items()}


def whole_store(db: sqlite3.Connection) -> list[tuple[object, ...]]:
    """Every table's rows and every schema text, for 'a second open changes nothing'."""
    names = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")]
    found: list[tuple[object, ...]] = [
        tuple(r) for r in db.execute("SELECT type, name, sql FROM sqlite_master ORDER BY name")
    ]
    for name in sorted(names):
        rows = db.execute("SELECT * FROM pragma_table_info(?)", (name,)).fetchall()
        found.append((name, *[tuple(r) for r in rows]))
    for table in ("accounts", "sessions", "invites", "devices", "sign_in_attempts", "meta"):
        found.extend((table, *tuple(r)) for r in db.execute(SELECT_ALL[table]))
    return found


SELECT_ALL = {
    "accounts": "SELECT * FROM accounts ORDER BY id",
    "sessions": "SELECT * FROM sessions ORDER BY token_hash",
    "invites": "SELECT * FROM invites ORDER BY account_id",
    "devices": "SELECT * FROM devices ORDER BY token_hash",
    "sign_in_attempts": "SELECT * FROM sign_in_attempts ORDER BY bucket",
    "meta": "SELECT * FROM meta ORDER BY key",
}
V3_COLUMNS = {
    "accounts": [
        "id",
        "identity_key",
        "display_name",
        "email",
        "email_key",
        "given_name",
        "family_name",
        "profile_type",
        "created_at",
        "disabled",
        "analyst_name_override",
        "passcode_hash",
        "passcode_salt",
        "passcode_set_at",
    ],
    "sessions": ["token_hash", "account_id", "created_at", "last_used_at", "expires_at"],
    "invites": ["account_id", "code_hash", "code_salt", "created_at", "expires_at"],
    "devices": ["token_hash", "account_id", "created_at"],
    "sign_in_attempts": ["bucket", "failed_count", "first_failure_at", "locked_until"],
    "passcodes": ["profile_type", "hash", "salt", "set_at"],
    "registration_attempts": ["object_id", "failed_count", "first_failure_at", "locked_until"],
    "meta": ["key", "value"],
}
ACCOUNT_DEFAULTS: dict[str, object] = {
    "identity_key": "k0", "display_name": "N0", "email": "e0@example.org", "email_key": None,
    "profile_type": "reader", "created_at": "2026-12-01T00:00:00+00:00", "disabled": 0,
    "passcode_hash": None, "passcode_salt": None, "passcode_set_at": None,
}  # fmt: skip
ACCOUNT_INSERT = (
    "INSERT INTO accounts(identity_key, display_name, email, email_key, profile_type, created_at,"
    " disabled, passcode_hash, passcode_salt, passcode_set_at) VALUES (:identity_key,"
    " :display_name, :email, :email_key, :profile_type, :created_at, :disabled, :passcode_hash,"
    " :passcode_salt, :passcode_set_at)"
)


def refusals(db: sqlite3.Connection) -> dict[str, tuple[str, str]]:
    """Insert one base account, then try each row that differs from it only in the one thing it
    tests; label -> (what SQLite said or "accepted", what it must say)."""
    found: dict[str, tuple[str, str]] = {}
    db.execute(ACCOUNT_INSERT, {**ACCOUNT_DEFAULTS, "email_key": "e@x.org"})
    db.commit()
    other = {**ACCOUNT_DEFAULTS, "identity_key": "k1", "display_name": "N1"}
    check = "CHECK constraint failed: "
    rows = [  # (what it breaks, statement, parameters, the text SQLite must report)
        ("identity_key", ACCOUNT_INSERT, {**other, "identity_key": "k0"},
         "UNIQUE constraint failed: accounts.identity_key"),
        ("display_name", ACCOUNT_INSERT, {**other, "display_name": "N0"},
         "UNIQUE constraint failed: accounts.display_name"),
        ("email_key", ACCOUNT_INSERT, {**other, "email_key": "e@x.org"},
         "UNIQUE constraint failed: accounts.email_key"),
        ("identity_key null", ACCOUNT_INSERT, {**other, "identity_key": None},
         "NOT NULL constraint failed: accounts.identity_key"),
        ("profile_type", ACCOUNT_INSERT, {**other, "profile_type": "owner"},
         check + "profile_type IN"),
        ("disabled", ACCOUNT_INSERT, {**other, "disabled": 2}, check + "disabled IN (0, 1)"),
        ("salt without hash", ACCOUNT_INSERT, {**other, "passcode_salt": b"s"},
         check + "(passcode_hash IS NULL) = (passcode_salt IS NULL)"),
        ("set_at alone", ACCOUNT_INSERT, {**other, "passcode_set_at": "t"},
         check + "(passcode_hash IS NULL) = (passcode_set_at IS NULL)"),
        ("hash and salt without set_at", ACCOUNT_INSERT,
         {**other, "passcode_hash": b"h", "passcode_salt": b"s"},
         check + "(passcode_hash IS NULL) = (passcode_set_at IS NULL)"),
        ("failed_count", "INSERT INTO sign_in_attempts VALUES ('b', 0, 't', NULL)", {},
         check + "failed_count >= 1"),
        ("sessions fk", "INSERT INTO sessions VALUES ('t', 4040, 'a', 'b', 'c')", {},
         "FOREIGN KEY constraint failed"),
        ("invites fk", "INSERT INTO invites VALUES (4040, x'00', x'00', 'a', 'b')", {},
         "FOREIGN KEY constraint failed"),
        ("devices fk", "INSERT INTO devices VALUES ('t', 4040, 'a')", {},
         "FOREIGN KEY constraint failed"),
    ]  # fmt: skip
    for label, sql, params, expected in rows:
        message = "accepted"
        try:
            db.execute(sql, params)
        except sqlite3.IntegrityError as exc:
            message = str(exc)
        db.rollback()
        found[label] = (message, expected)
    return found


def assert_v3_shape(db: sqlite3.Connection) -> None:
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert tables == set(V3_COLUMNS)
    for table, columns in V3_COLUMNS.items():
        got = [r[1] for r in db.execute("SELECT * FROM pragma_table_info(?)", (table,))]
        assert got == columns, table
    for table in ("sessions", "invites", "devices"):
        links = [(r["table"], r["from"], r["to"]) for r in db.execute(
            "SELECT * FROM pragma_foreign_key_list(?)", (table,)
        )]  # fmt: skip
        assert links == [("accounts", "account_id", "id")], table
    assert db.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0] == "3"
    for label, (message, expected) in refusals(db).items():
        assert expected in message, label


@pytest.fixture
def v3_migrations(monkeypatch: pytest.MonkeyPatch) -> None:
    """Isolate migration 3 so its session and legacy-table preservation can be checked."""
    monkeypatch.setattr(store, "MIGRATIONS", store.MIGRATIONS[:3])


@pytest.mark.usefixtures("v3_migrations")
def test_k1_1_migration_keeps_rows_keys_and_sessions(tmp_path: Path) -> None:
    pairs = {
        2: ("t-1", "o-1"),
        5: (secrets.token_hex(16), secrets.token_hex(16)),
        9: ('ten"ant', "ob\\ject"),
        12: ("a/b", "c/d~"),
        14: ("local", "local-user"),
        20: ('say "hi"', "\\"),
    }
    rows = [
        V2Account(2, *pairs[2], "a@example.org"),
        V2Account(5, *pairs[5], "b@example.org", "analyst", "Bea", "Ng", 0, "B. Ng"),
        V2Account(9, *pairs[9], "c@example.org", "admin", "Cy", "Oz", 1),
        V2Account(12, *pairs[12], "d@example.org", "reader", "Di"),
        V2Account(14, *pairs[14], "local@localhost", "admin", "Local", "Admin"),
        V2Account(20, *pairs[20], "e@example.org", "analyst", None, None, 0, "E. Ito"),
    ]
    live, expired, revoked = (secrets.token_urlsafe(32) for _ in range(3))
    folder = tmp_path / "store"
    path = build_v2(
        folder,
        rows,
        (V2Session(live, 5, "live"), V2Session(expired, 12, "expired"),
         V2Session(revoked, 2, "revoked")),
    )  # fmt: skip
    raw = sqlite3.connect(path)
    before = kept(raw)
    raw.close()
    assert len(before["sessions"]) == 3
    db = store.open_db(folder)
    try:
        assert kept(db) == before
        for number, (tenant, object_id) in pairs.items():
            account = store.account_by_id(db, number)
            assert account is not None
            assert account.identity_key == json.dumps([tenant, object_id], separators=(",", ":"))
            assert account_key(account) == signal_key(tenant, object_id)
            assert account.passcode_set_at is None
        local = store.account_by_id(db, 14)
        assert local is not None
        assert account_key(local) == FROZEN_LOCAL_KEY
        nulls = db.execute(
            "SELECT COUNT(*) FROM accounts WHERE passcode_hash IS NULL AND passcode_salt IS NULL"
        ).fetchone()
        assert nulls[0] == 6
        for token, expected in ((live, 5), (expired, None), (revoked, None)):
            found = sessions.session_account(db, token, now=NOW)
            assert (found.id if found else None) == expected
        assert list(db.execute("PRAGMA foreign_key_check")) == []
        assert_v3_shape(db)
        first = whole_store(db)
    finally:
        db.close()
    again = store.open_db(folder)
    try:
        assert whole_store(again) == first
    finally:
        again.close()


@pytest.mark.usefixtures("v3_migrations")
def test_k1_1_a_fresh_store_has_the_same_shape(tmp_path: Path) -> None:
    db = store.open_db(tmp_path / "fresh")
    try:
        assert_v3_shape(db)
    finally:
        db.close()


# (email as stored, email_key expected after migration 3), written out by hand.
CASES: list[tuple[str, int, str | None]] = [
    ("Ada@Example.org", 0, None),
    ("ada@example.org", 0, None),
    ("Bo@Example.org", 0, "bo@example.org"),
    ("\tcy@example.org", 0, None),
    ("bén@example.org", 0, None),
    ("ben@host", 0, None),
    ("@x.org", 0, None),
    ("a@b@x.org", 0, None),
    ("a@x..org", 0, None),
    ("a@.x.org", 0, None),
    ("a@x.org.", 0, None),
    ("a@x_y.org", 0, None),
    (TOO_LONG, 0, None),
    (LONGEST, 0, LONGEST),
    (" " + "b" * 242 + _TAIL + " ", 0, "b" * 242 + _TAIL),
    ("  Di@Example.ORG ", 0, "di@example.org"),
    ("O'Neil+tag@Sub.Example.org", 0, "o'neil+tag@sub.example.org"),
    (" Eve@Example.org ", 0, None),
    ("eve@example.org", 0, None),
    ("off@example.org", 1, "off@example.org"),
    ("dup@example.org", 0, None),
    ("Dup@example.org", 1, None),
    ("share@Example.org", 0, "share@example.org"),
]


def _migrate_emails(folder: Path, emails: list[tuple[str, int]], local: str) -> list[V2Account]:
    rows = [V2Account(n, "t-1", f"o-{n}", e, disabled=d) for n, (e, d) in enumerate(emails, 1)]
    rows.append(V2Account(99, "local", "local-user", local, "admin"))
    build_v2(folder, rows)
    return rows


def test_k1_2_email_key_after_migration(tmp_path: Path) -> None:
    assert len(LONGEST) == 254
    assert len(TOO_LONG) == 255
    emails = [(email, off) for email, off, _ in CASES]
    folder = tmp_path / "store"
    _migrate_emails(folder, emails, "Share@example.org")  # the local row shares an email
    db = store.open_db(folder)
    try:
        got = [
            (r["email"], r["email_key"]) for r in db.execute("SELECT * FROM accounts ORDER BY id")
        ]
    finally:
        db.close()
    assert got == [*((e, key) for e, _, key in CASES), ("Share@example.org", None)]


def test_k1_2_the_local_row_never_gets_a_key(tmp_path: Path) -> None:
    folder = tmp_path / "store"
    _migrate_emails(folder, [("x@example.org", 0)], "local@example.org")
    db = store.open_db(folder)
    try:
        keys = [r[0] for r in db.execute("SELECT email_key FROM accounts ORDER BY id")]
    finally:
        db.close()
    assert keys == ["x@example.org", None]


def test_k1_7_register_reader_and_local_admin_keep_their_identity(tmp_path: Path) -> None:
    db = store.open_db(tmp_path / "store")
    try:
        one = _reader(db, "t-1", "o-1", "Reader One", "one@example.org")
        assert one.id == _reader(db, "t-1", "o-1", "Reader One", "one@example.org").id
        assert one.identity_key == json.dumps(["t-1", "o-1"], separators=(",", ":"))
        assert one.email_key is None
        assert one.passcode_set_at is None
        # Entra-made accounts may share an email; their email_key stays null.
        shared = [_reader(db, "t-s", f"o-{n}", f"Shared {n}", "Shared@Example.org") for n in (1, 2)]
        assert shared[0].id != shared[1].id
        assert [a.email_key for a in shared] == [None, None]
        assert (
            db.execute("SELECT email_key FROM accounts WHERE id=?", (one.id,)).fetchone()[0] is None
        )
        assert store.account_by_identity(db, "t-1", "o-1") == one
        assert store.account_by_identity(db, "t-1", "o-2") is None
        quoted = _reader(db, 'q"t', "b\\o", "Quoted", "q@example.org")
        assert store.account_by_identity(db, 'q"t', "b\\o") == quoted
        assert account_key(quoted) == signal_key('q"t', "b\\o")
        local = store.ensure_local_admin(db, "Local Admin", now=NOW)
        assert local.id == store.ensure_local_admin(db, "Local Admin", now=NOW).id
        assert local.identity_key == '["local","local-user"]'
        assert account_key(local) == FROZEN_LOCAL_KEY == signal_key("local", "local-user")
        raw = db.execute("SELECT email_key FROM accounts WHERE id=?", (local.id,)).fetchone()
        assert raw[0] is None
    finally:
        db.close()


def test_k1_7_ensure_local_admin_finds_a_migrated_local_row(tmp_path: Path) -> None:
    folder = tmp_path / "store"
    build_v2(folder, [V2Account(7, "local", "local-user", "local@localhost", "admin", "Lo", "Ad")])
    db = store.open_db(folder)
    try:
        local = store.ensure_local_admin(db, "Lo Ad", now=NOW)
        assert local.id == 7
        assert db.execute("SELECT COUNT(*) FROM accounts").fetchone()[0] == 1
        assert db.execute("SELECT email_key FROM accounts").fetchone()[0] is None
        assert account_key(local) == FROZEN_LOCAL_KEY
    finally:
        db.close()


def _reader(db: sqlite3.Connection, tenant: str, obj: str, name: str, email: str) -> store.Account:
    return store.register_reader(
        db, tenant_id=tenant, object_id=obj, name=name, email=email,
        given_name=None, family_name=None, now=NOW,
    )  # fmt: skip


@pytest.mark.parametrize(
    ("tenant", "object_id"),
    [
        ("té", "o-1"),
        ("t\x01", "o-1"),
        ("t-1", "o\x01-1"),
        ("t-1", "o\x7f"),
        ("t-1", "café"),
    ],
)
def test_k1_8_a_non_ascii_id_stops_the_upgrade_at_version_2(
    tmp_path: Path, tenant: str, object_id: str
) -> None:
    folder = tmp_path / "store"
    token = secrets.token_urlsafe(32)
    path = build_v2(
        folder,
        [V2Account(1, "t-ok", "o~ok", "ok@example.org", "analyst", "Ok", "Ay"),
         V2Account(2, tenant, object_id, "odd@example.org")],
        (V2Session(token, 1, "live"),),
    )  # fmt: skip
    raw = sqlite3.connect(path)
    before = kept(raw)
    raw.close()
    with pytest.raises(store.StoreError) as caught:
        store.open_db(folder)
    assert str(caught.value) == NON_ASCII.format(path=path)
    raw = sqlite3.connect(path)
    try:
        assert kept(raw) == before
        assert raw.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0] == "2"
        held = raw.execute("SELECT value FROM meta WHERE key='schema_hash'").fetchone()
        assert held[0] == v2_scripts_hash()
        columns = [r[1] for r in raw.execute("PRAGMA table_info(accounts)")]
        assert "tenant_id" in columns
        assert "object_id" in columns
        assert "identity_key" not in columns
        tables = {r[0] for r in raw.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert tables == {"accounts", "sessions", "passcodes", "registration_attempts", "meta"}
        assert raw.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    finally:
        raw.close()
