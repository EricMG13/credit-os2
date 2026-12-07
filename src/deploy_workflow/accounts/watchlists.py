"""Store personal and shared Coverage watchlists in the private accounts folder."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from collections.abc import Iterable, Iterator, Mapping
from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, NamedTuple

from deploy_workflow.accounts import store
from deploy_workflow.accounts.store import Account

FILE = "watchlists.db"
MAX_NAME = 80
MAX_ITEMS = 2000
MAX_ITEM_LEN = 120
MAX_WATCHLISTS = 100
# Write-time budgets keep the list response under its 4 MiB limit whoever writes. Bytes are
# measured as the list response encodes each row (JSON, UTF-8) plus its ", " separator.
SHARED_BUDGET_BYTES = 2 * 1024 * 1024
OWNER_BUDGET_BYTES = 1792 * 1024
RESPONSE_LIMIT_MESSAGE = "Watchlist collection exceeds the 4 MiB response limit."
_SNAPSHOT_OVERHEAD = len(b'{"watchlists": [], "revision": ""}') + hashlib.sha256().digest_size * 2
KINDS = ("issuers", "instruments")
_KEYS = {"name", "kind", "items", "shared", "deskDefault", "preset"}
_SCHEMA = """
CREATE TABLE IF NOT EXISTS watchlists (
    id TEXT PRIMARY KEY,
    owner INTEGER NOT NULL,
    name TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('issuers', 'instruments')),
    items TEXT NOT NULL,
    shared INTEGER NOT NULL CHECK (shared IN (0, 1)),
    desk_default INTEGER NOT NULL CHECK (desk_default IN (0, 1)),
    preset INTEGER NOT NULL CHECK (preset IN (0, 1)),
    revision INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    CHECK (shared = 1 OR (desk_default = 0 AND preset = 0))
);
CREATE INDEX IF NOT EXISTS idx_watchlists_owner ON watchlists(owner);
"""


class WatchlistError(ValueError):
    """A watchlist field or owner limit is invalid."""


class Missing(LookupError):
    """No watchlist with this ID is visible to the caller."""


class Forbidden(PermissionError):
    """The caller lacks permission for the requested change."""


class RevisionConflict(ValueError):
    """The watchlist changed since the caller read it."""


class ResponseTooLarge(ValueError):
    """The visible watchlist collection exceeds the requested response budget."""


class BudgetExceeded(ValueError):
    """A write would push shared or one owner's private watchlists over their byte budget."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class _Values(NamedTuple):
    name: str
    kind: str
    items_json: str
    shared: bool
    desk_default: bool
    preset: bool


def _printable(value: object, limit: int, label: str) -> str:
    if not isinstance(value, str) or not 1 <= len(value) <= limit or not value.isprintable():
        raise WatchlistError(f"{label} must be 1 to {limit} printable characters.")
    if value != value.strip():
        raise WatchlistError(f"{label} must not start or end with whitespace.")
    return value


def _items(value: object) -> str:
    if not isinstance(value, list) or len(value) > MAX_ITEMS:
        raise WatchlistError(f"Items must be a list with at most {MAX_ITEMS} entries.")
    items = dict.fromkeys(_printable(item, MAX_ITEM_LEN, "Item") for item in value)
    return json.dumps(list(items), ensure_ascii=False)


def _flag(payload: Mapping[str, Any], key: str, default: bool = False) -> bool:
    value = payload.get(key, default)
    if not isinstance(value, bool):
        raise WatchlistError(f"{key} must be a boolean.")
    return value


def _validate(payload: Mapping[str, Any], defaults: tuple[bool, bool] = (False, False)) -> _Values:
    if not isinstance(payload, dict) or payload.keys() - _KEYS:
        raise WatchlistError("Watchlist must be an object with supported fields only.")
    name = _printable(payload.get("name"), MAX_NAME, "Name")
    kind = payload.get("kind")
    if not isinstance(kind, str) or kind not in KINDS:
        raise WatchlistError("Kind must be issuers or instruments.")
    shared = _flag(payload, "shared")
    desk_default = _flag(payload, "deskDefault", defaults[0])
    preset = _flag(payload, "preset", defaults[1])
    return _Values(name, kind, _items(payload.get("items")), shared, desk_default, preset)


def _public(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "ownerId": row["owner"],
        "name": row["name"],
        "kind": row["kind"],
        "items": json.loads(row["items"]),
        "shared": bool(row["shared"]),
        "deskDefault": bool(row["desk_default"]),
        "preset": bool(row["preset"]),
        "revision": row["revision"],
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
    }


def _wire_bytes(row: sqlite3.Row | dict[str, Any]) -> int:
    item = row if isinstance(row, dict) else _public(row)
    return len(json.dumps(item, ensure_ascii=False).encode("utf-8")) + len(b", ")


def _check_budget(
    db: sqlite3.Connection, written: dict[str, Any], previous: sqlite3.Row | None
) -> None:
    """Refuse a write that grows the bucket it lands in past its budget (call inside the write)."""
    if written["shared"]:
        code, limit, label = "shared_budget_exceeded", SHARED_BUDGET_BYTES, "Shared watchlists"
        rows = db.execute("SELECT * FROM watchlists WHERE shared = 1")
    else:
        code, limit, label = "owner_budget_exceeded", OWNER_BUDGET_BYTES, "Your private watchlists"
        rows = db.execute(
            "SELECT * FROM watchlists WHERE shared = 0 AND owner = ?", (written["ownerId"],)
        )
    total = sum(_wire_bytes(row) for row in rows)  # includes the written row
    grown = (
        previous is None
        or bool(previous["shared"]) != bool(written["shared"])
        or _wire_bytes(written) > _wire_bytes(previous)
    )
    if total > limit and grown:
        raise BudgetExceeded(code, f"{label} would exceed their {limit // 1024} KiB budget.")


def _visible(db: sqlite3.Connection, account: Account, watchlist_id: str) -> sqlite3.Row:
    row: sqlite3.Row | None = db.execute(
        "SELECT * FROM watchlists WHERE id = ? AND (owner = ? OR shared = 1)",
        (watchlist_id, account.id),
    ).fetchone()
    if row is None:
        raise Missing("Watchlist not found.")
    return row


def _update_values(account: Account, payload: Mapping[str, Any], row: sqlite3.Row) -> _Values:
    admin = account.profile_type == "admin"
    previous = bool(row["desk_default"]), bool(row["preset"])
    values = _validate(payload, previous)
    content = values.name, values.kind, values.items_json, values.shared
    if row["owner"] != account.id and content != (
        row["name"],
        row["kind"],
        json.dumps(json.loads(row["items"]), ensure_ascii=False),
        True,
    ):
        raise Forbidden(
            "Admin can only change desk default or preset on another user's shared watchlist."
        )
    if not values.shared:
        return values._replace(desk_default=False, preset=False)
    if not admin and (values.desk_default, values.preset) != previous:
        raise Forbidden("Only an Admin can set or clear desk default or preset.")
    return values


def _check_active(account: Account) -> None:
    if account.disabled:
        raise Forbidden("Account is disabled.")


def _check_folder(folder: Path) -> None:
    if not folder.is_absolute():
        raise store.StoreError(store.RELATIVE_FOLDER)
    if folder.is_symlink():
        raise store.StoreError("The account store's folder must not be a symlink.")
    if store._IS_WINDOWS:
        store._check_windows_folder(folder)
    else:
        store._check_private(folder, "the account store's folder")
        store._check_no_acl(folder, "the account store's folder")


def _revision(rows: Iterable[sqlite3.Row | dict[str, Any]]) -> str:
    revisions = [(row["id"], row["revision"], bool(row["shared"])) for row in rows]
    return hashlib.sha256(json.dumps(revisions, separators=(",", ":")).encode()).hexdigest()


class WatchlistStore:
    """Open a separate SQLite connection for each account-scoped operation."""

    def __init__(self, folder: Path) -> None:
        self._path = folder / FILE
        with self._db(create=True) as db:
            store._enable_wal(db)
            db.executescript(_SCHEMA)

    @contextmanager
    def _db(self, *, create: bool = False) -> Iterator[sqlite3.Connection]:
        _check_folder(self._path.parent)
        if self._path.is_symlink():
            raise store.StoreError("The watchlist store must not be a symlink.")
        if not store._IS_WINDOWS:
            if create:
                store._create_file(self._path)
            store._check_private(self._path, "the watchlist store")
            store._check_no_acl(self._path, "the watchlist store")
        with closing(sqlite3.connect(self._path, timeout=30)) as db:
            db.row_factory = sqlite3.Row
            yield db

    @contextmanager
    def _write(self) -> Iterator[sqlite3.Connection]:
        with self._db() as db, db:
            db.execute("BEGIN IMMEDIATE")
            yield db

    def list_for(self, account: Account) -> list[dict[str, Any]]:
        return self.snapshot_for(account)[1]

    def snapshot_for(
        self, account: Account, *, max_bytes: int | None = None
    ) -> tuple[str, list[dict[str, Any]]]:
        _check_active(account)
        with self._db() as db, db:
            if max_bytes is not None:
                # Use one SQLite snapshot. Legacy item escapes can triple the wire size.
                db.execute("BEGIN")
                estimated_bytes = db.execute(
                    "SELECT COALESCE(SUM(LENGTH(CAST(items AS BLOB)) / 3"
                    " + LENGTH(CAST(name AS BLOB)) + 120), 0)"
                    " FROM watchlists WHERE owner = ? OR shared = 1",
                    (account.id,),
                ).fetchone()[0]
                if estimated_bytes + _SNAPSHOT_OVERHEAD > max_bytes:
                    raise ResponseTooLarge(RESPONSE_LIMIT_MESSAGE)
            rows = db.execute(
                "SELECT * FROM watchlists WHERE owner = ? OR shared = 1 ORDER BY id", (account.id,)
            )
            items: list[dict[str, Any]] = []
            encoded_bytes = _SNAPSHOT_OVERHEAD
            for row in rows:
                item = _public(row)
                # Count the wire bytes before retaining each decoded row.
                if max_bytes is not None:
                    encoded_bytes += len(json.dumps(item, ensure_ascii=False).encode("utf-8"))
                    if items:
                        encoded_bytes += len(b", ")
                    if encoded_bytes > max_bytes:
                        raise ResponseTooLarge(RESPONSE_LIMIT_MESSAGE)
                items.append(item)
            ordered = sorted(
                items,
                key=lambda row: (
                    not row["deskDefault"],
                    not row["preset"],
                    row["name"].casefold(),
                    row["id"],
                ),
            )
            return _revision(items), ordered

    def get(self, account: Account, watchlist_id: str) -> dict[str, Any]:
        _check_active(account)
        with self._db() as db:
            return _public(_visible(db, account, watchlist_id))

    def create(
        self, account: Account, payload: Mapping[str, Any], *, now: datetime
    ) -> dict[str, Any]:
        _check_active(account)
        values = _validate(payload)
        if values.desk_default or values.preset:
            if account.profile_type != "admin":
                raise Forbidden("Only an Admin can set desk default or preset.")
            if not values.shared:
                raise WatchlistError("Desk defaults and presets must be shared.")
        watchlist_id = uuid.uuid4().hex
        stamp = store.utc_text(now)
        with self._write() as db:
            count = db.execute(
                "SELECT COUNT(*) FROM watchlists WHERE owner = ?", (account.id,)
            ).fetchone()[0]
            if count >= MAX_WATCHLISTS:
                raise WatchlistError(f"An account can keep at most {MAX_WATCHLISTS} watchlists.")
            db.execute(
                "INSERT INTO watchlists (id, owner, name, kind, items, shared, desk_default,"
                " preset, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (watchlist_id, account.id, *values, stamp, stamp),
            )
            created = _public(_visible(db, account, watchlist_id))
            _check_budget(db, created, None)
            return created

    def update(
        self,
        account: Account,
        watchlist_id: str,
        payload: Mapping[str, Any],
        *,
        expected_revision: int,
        now: datetime,
    ) -> dict[str, Any]:
        _check_active(account)
        with self._write() as db:
            row = _visible(db, account, watchlist_id)
            if row["owner"] != account.id and account.profile_type != "admin":
                raise Forbidden("Only the owner or an Admin can change a shared watchlist.")
            if type(expected_revision) is not int:
                raise WatchlistError("Expected revision must be an integer.")
            if not 1 <= expected_revision < 2**63 or row["revision"] != expected_revision:
                raise RevisionConflict("Watchlist revision has changed.")
            values = _update_values(account, payload, row)
            result = db.execute(
                "UPDATE watchlists SET name = ?, kind = ?, items = ?, shared = ?, desk_default = ?,"
                " preset = ?, revision = revision + 1, updated_at = ?"
                " WHERE id = ? AND revision = ?",
                (*values, store.utc_text(now), watchlist_id, expected_revision),
            )
            if result.rowcount == 0:
                raise RevisionConflict("Watchlist revision has changed.")
            updated = _public(_visible(db, account, watchlist_id))
            _check_budget(db, updated, row)
            return updated

    def delete(self, account: Account, watchlist_id: str) -> None:
        _check_active(account)
        with self._write() as db:
            if _visible(db, account, watchlist_id)["owner"] != account.id:
                raise Forbidden("Only the owner can delete this watchlist.")
            db.execute("DELETE FROM watchlists WHERE id = ?", (watchlist_id,))

    def revision_for(self, account: Account) -> str:
        _check_active(account)
        with self._db() as db:
            rows = db.execute(
                "SELECT id, revision, shared FROM watchlists WHERE owner = ? OR shared = 1"
                " ORDER BY id",
                (account.id,),
            )
            return _revision(rows)

    def revision(self) -> str:
        """Change token for background screens across all owners."""
        with self._db() as db:
            return _revision(db.execute("SELECT id, revision, shared FROM watchlists ORDER BY id"))
