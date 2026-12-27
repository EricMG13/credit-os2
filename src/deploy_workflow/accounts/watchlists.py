"""Store personal and shared Coverage watchlists in the private accounts folder."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import secrets
import sqlite3
import uuid
from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import AbstractContextManager, closing, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal, NamedTuple, cast

from deploy_workflow.accounts import store
from deploy_workflow.accounts.store import Account
from deploy_workflow.storage_core.external_authority import (
    AUTHORITY_ENV,
    AuthorityUnavailableError,
    read_authority,
)
from deploy_workflow.storage_core.host_private import (
    HOST_PRIVATE_FILE,
    open_host_private,
    parse_iq_expiry,
)
from deploy_workflow.storage_core.protocols import StoreError as StorageError

_LOG = logging.getLogger(__name__)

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


_CHANGED = "This changed elsewhere."
_DESK = {"peer_3y_dm", "peer_basis", "dm_vs_peer", "rv_signal"}
_DESK_SEP = re.compile(r"[\s_-]+")
_JOURNAL_FIELDS = (
    "origin_state",
    "origin_cause",
    "revision_id",
    "restore_generation",
    "pending_marker",
    "create_result",
)
_TABLE_INFO_SQL: dict[str, str] = {
    "screens": "PRAGMA table_info(screens)",
    "watchlists": "PRAGMA table_info(watchlists)",
}
_ADD_COLUMN_SQL: dict[tuple[str, str], str] = {
    ("screens", "origin_state"): (
        "ALTER TABLE screens ADD COLUMN origin_state TEXT"
        " CHECK(origin_state IN ('neutral', 'derived'))"
    ),
    ("screens", "origin_cause"): "ALTER TABLE screens ADD COLUMN origin_cause TEXT",
    ("screens", "revision_id"): "ALTER TABLE screens ADD COLUMN revision_id TEXT",
    ("screens", "restore_generation"): (
        "ALTER TABLE screens ADD COLUMN restore_generation INTEGER"
    ),
    ("screens", "pending_marker"): "ALTER TABLE screens ADD COLUMN pending_marker TEXT",
    ("screens", "create_result"): "ALTER TABLE screens ADD COLUMN create_result TEXT",
    ("watchlists", "origin_state"): (
        "ALTER TABLE watchlists ADD COLUMN origin_state TEXT"
        " CHECK(origin_state IN ('neutral', 'derived'))"
    ),
    ("watchlists", "origin_cause"): "ALTER TABLE watchlists ADD COLUMN origin_cause TEXT",
    ("watchlists", "revision_id"): "ALTER TABLE watchlists ADD COLUMN revision_id TEXT",
    ("watchlists", "restore_generation"): (
        "ALTER TABLE watchlists ADD COLUMN restore_generation INTEGER"
    ),
    ("watchlists", "pending_marker"): "ALTER TABLE watchlists ADD COLUMN pending_marker TEXT",
    ("watchlists", "create_result"): "ALTER TABLE watchlists ADD COLUMN create_result TEXT",
}
_KEEP_CREATE_SQL: dict[str, str] = {
    "screens": "UPDATE screens SET create_result=? WHERE id=?",
    "watchlists": "UPDATE watchlists SET create_result=? WHERE id=?",
}
_STAMP_SQL: dict[str, str] = {
    "screens": (
        "UPDATE screens SET origin_state=?1, origin_cause=?2, revision_id=?3,"
        " restore_generation=?4, pending_marker=CASE WHEN ?5 IS NOT NULL THEN json_object("
        " 'objectId', id, 'objectRevision', ?3, 'originState', ?1, 'operationId', ?5) END"
        " WHERE id=?6 RETURNING *"
    ),
    "watchlists": (
        "UPDATE watchlists SET origin_state=?1, origin_cause=?2, revision_id=?3,"
        " restore_generation=?4, pending_marker=CASE WHEN ?5 IS NOT NULL THEN json_object("
        " 'objectId', id, 'objectRevision', ?3, 'originState', ?1, 'operationId', ?5) END"
        " WHERE id=?6 RETURNING *"
    ),
}
_PENDING_SELECT_SQL: dict[str, str] = {
    "screens": "SELECT * FROM screens WHERE id=? AND pending_marker IS NOT NULL",
    "watchlists": "SELECT * FROM watchlists WHERE id=? AND pending_marker IS NOT NULL",
}
_CLEAR_PENDING_SQL: dict[str, str] = {
    "screens": "UPDATE screens SET pending_marker=NULL WHERE id=?",
    "watchlists": "UPDATE watchlists SET pending_marker=NULL WHERE id=?",
}
_SAVE_FIELDS = {
    "createOperationId",
    "copiedFromId",
    "copiedFromRevisionToken",
    "displayedView",
    "expectedSourceRevision",
    "revision",
}


def _desk_field(value: str) -> bool:
    normalized = value.strip().casefold()
    return normalized.startswith("rv.") or _DESK_SEP.sub("_", normalized) in _DESK


def desk_fields(value: object, *, columns: bool = False) -> bool:
    """Check field positions and skip filter operands."""
    if isinstance(value, str):
        return columns and _desk_field(value)
    if isinstance(value, list):
        return any(desk_fields(item, columns=columns) for item in value)
    if isinstance(value, dict):
        return any(
            _desk_field(key) or desk_fields(item, columns=key in {"field", "columns"})
            for key, item in value.items()
            if key not in {"value", "values"}
        )
    return False


def revision_token(row: sqlite3.Row, generation: int) -> str:
    identity = (row["id"], row["revision_id"], row["revision"], generation)
    return hashlib.sha256(json.dumps(identity).encode()).hexdigest()


def row_generation(row: sqlite3.Row, generation: int | None) -> int | None:
    if generation is not None:
        return generation
    if AUTHORITY_ENV not in os.environ:
        try:
            if row["restore_generation"] == -1:
                return -1
        except (IndexError, KeyError):
            return None
    return None


@dataclass(frozen=True)
class SaveInput:
    operation: str
    digest: str
    source: str | None
    source_token: str | None
    displayed_desk: bool
    expected_token: object

    @classmethod
    def split(cls, body: dict[str, Any], *, create: bool) -> tuple[dict[str, Any], SaveInput]:
        operation = body.get("createOperationId") if create else secrets.token_urlsafe(32)
        source, token = body.get("copiedFromId"), body.get("copiedFromRevisionToken")
        expected = None if create else body.get("expectedSourceRevision")
        if not create and not isinstance(expected, str):
            raise RevisionConflict(_CHANGED)
        if not isinstance(operation, str) or len(operation) != 43:
            raise RevisionConflict(_CHANGED)
        if (source, token) != (None, None) and (
            not isinstance(source, str) or not isinstance(token, str)
        ):
            raise RevisionConflict(_CHANGED)
        payload = {key: value for key, value in body.items() if key not in _SAVE_FIELDS}
        try:
            digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
            desk = desk_fields(body.get("displayedView"))
        except RecursionError:
            raise RevisionConflict(_CHANGED) from None
        return payload, cls(operation, digest, source, token, desk, expected)


class SaveEpoch(NamedTuple):
    generation: int
    now: datetime


@dataclass(frozen=True)
class ConfirmTarget:
    folder: Path | None
    root: Path | None
    outside: tuple[Path, ...] = ()


class SaveJournal:
    """The owning store's save authority. All journal changes use its write transaction."""

    def __init__(
        self,
        folder: Path,
        table: Literal["screens", "watchlists"],
        outside: tuple[Path, ...] = (),
    ) -> None:
        self.folder, self.table, self.outside = folder, table, outside

    def authority(self) -> SaveEpoch:
        if AUTHORITY_ENV not in os.environ:
            # Standalone Coverage can save views, but this epoch confers no IQ authority.
            return SaveEpoch(-1, datetime.now(UTC))
        authority = read_authority(outside=(self.folder, *self.outside))
        return SaveEpoch(authority.generation, authority.now)

    def generation(self) -> int | None:
        if AUTHORITY_ENV not in os.environ:
            return None
        try:
            return self.authority().generation
        except AuthorityUnavailableError:
            return None  # Keep legacy Coverage reads available without save authority.

    def migrate(self, db: sqlite3.Connection) -> None:
        required = set(_JOURNAL_FIELDS)
        receipt_columns = "PRAGMA table_info(save_operations)"
        if required <= self._columns(db) and any(
            row[1] == "binding_digest" for row in db.execute(receipt_columns)
        ):
            return
        db.execute("BEGIN IMMEDIATE")
        with db:
            for field in required - self._columns(db):
                db.execute(_ADD_COLUMN_SQL[(self.table, field)])
            db.execute(
                "CREATE TABLE IF NOT EXISTS save_operations (operation_id TEXT PRIMARY KEY,"
                " actor_account_id INTEGER, action TEXT, target TEXT, generation INTEGER,"
                " expires_at TEXT, body_digest TEXT, result_ref TEXT, committed_at TEXT)"
            )

            if not any(row[1] == "binding_digest" for row in db.execute(receipt_columns)):
                db.execute("ALTER TABLE save_operations ADD COLUMN binding_digest TEXT")

    def _columns(self, db: sqlite3.Connection) -> set[str]:
        return {row[1] for row in db.execute(_TABLE_INFO_SQL[self.table])}

    def keep_create_result(self, db: sqlite3.Connection, created: dict[str, Any]) -> None:
        db.execute(_KEEP_CREATE_SQL[self.table], (json.dumps(created), created["id"]))

    def issue(self, db: sqlite3.Connection, actor: int) -> dict[str, str]:
        auth = self.authority()
        operation = secrets.token_urlsafe(32)
        expiry = (auth.now + timedelta(hours=1)).isoformat()
        db.execute(
            "DELETE FROM save_operations WHERE expires_at <= ? AND committed_at IS NULL",
            (auth.now.isoformat(),),
        )
        db.execute(
            "INSERT INTO save_operations VALUES (?, ?, 'create', ?, ?, ?, NULL, NULL, NULL, NULL)",
            (operation, actor, self.table, auth.generation, expiry),
        )
        return {"createOperationId": operation, "expiresAt": expiry}

    def replay(
        self, db: sqlite3.Connection, actor: int, save: SaveInput, auth: SaveEpoch
    ) -> str | None:
        row = db.execute(
            "SELECT body_digest, result_ref, expires_at, generation FROM save_operations"
            " WHERE actor_account_id=? AND action='create' AND target=?"
            " AND operation_id=?",
            (actor, self.table, save.operation),
        ).fetchone()
        if row is not None and row[1] is not None:
            if row[0] != save.digest:
                raise RevisionConflict(_CHANGED)
            return str(row[1])
        expiry = None if row is None or row[3] != auth.generation else parse_iq_expiry(row[2])
        if expiry is None or auth.now >= expiry:
            raise RevisionConflict(_CHANGED)
        return None

    @staticmethod
    def copy_source(
        save: SaveInput, auth: SaveEpoch, visible: Callable[[str], sqlite3.Row]
    ) -> sqlite3.Row | None:
        if save.source is None:
            return None
        source = visible(save.source)
        if revision_token(source, auth.generation) != save.source_token:
            raise RevisionConflict(_CHANGED)
        return source

    def stamp(
        self,
        db: sqlite3.Connection,
        object_id: str,
        cause: str,
        context: tuple[int, SaveInput | None, SaveEpoch | None],
    ) -> sqlite3.Row:
        actor, save, auth = context
        state = "neutral" if cause == "independent" else "derived"
        revision_id = uuid.uuid4().hex
        generation = auth.generation if auth else None
        operation = save.operation if save else None
        row = db.execute(
            _STAMP_SQL[self.table],
            (state, cause, revision_id, generation, operation, object_id),
        ).fetchone()
        if save and auth:
            action, target = (
                ("create", self.table) if save.expected_token is None else ("update", object_id)
            )
            db.execute(
                "INSERT OR REPLACE INTO save_operations VALUES (?, ?, ?, ?, ?, NULL, ?, ?, ?, ?)",
                (
                    operation,
                    actor,
                    action,
                    target,
                    generation,
                    save.digest,
                    object_id,
                    auth.now.isoformat(),
                    _binding_digest(row),
                ),
            )
        if not isinstance(row, sqlite3.Row):
            raise Missing(f"Missing {self.table} row.")
        return row

    def confirm(
        self,
        write: Callable[[], AbstractContextManager[sqlite3.Connection]],
        target: ConfirmTarget,
        object_id: str,
        operation: str | None,
    ) -> None:
        folder = target.folder
        if (
            folder is None
            or not (folder / HOST_PRIVATE_FILE).is_file()
            or AUTHORITY_ENV not in os.environ
        ):
            return
        try:
            with write() as db:
                row = db.execute(_PENDING_SELECT_SQL[self.table], (object_id,)).fetchone()
                if row is not None:
                    self._confirm_row(db, row, (folder, target.root, target.outside), operation)
        except (sqlite3.Error, OSError, StorageError, ValueError, KeyError, TypeError) as error:
            # The committed marker and receipt survive a failed second transaction.
            _LOG.warning("IQ save binding remains pending (%s).", type(error).__name__)

    def _confirm_row(
        self,
        db: sqlite3.Connection,
        row: sqlite3.Row,
        location: tuple[Path, Path | None, tuple[Path, ...]],
        operation: str | None,
    ) -> None:
        folder, root, extra_outside = location
        marker = json.loads(row["pending_marker"])
        op = marker["operationId"]
        expected = (row["id"], row["revision_id"], row["origin_state"])
        receipt = db.execute(
            "SELECT binding_digest FROM save_operations WHERE operation_id=? AND result_ref=? "
            "AND committed_at IS NOT NULL",
            (op, row["id"]),
        ).fetchone()
        if operation is not None and op != operation:
            return  # An old replay must not confirm a newer revision.
        if tuple(marker[key] for key in ("objectId", "objectRevision", "originState")) != expected:
            return
        if receipt is None or receipt[0] != _binding_digest(row):
            return
        outside = tuple(
            p for p in (self.folder, *self.outside, folder, root, *extra_outside) if p is not None
        )
        auth = read_authority(outside=outside)
        generation = row["restore_generation"]
        if generation is None or generation < 0 or generation > auth.generation:
            return
        key = f"iq_save_binding:{self.table}:{row['id']}"
        with closing(open_host_private(folder, shared_root=root)) as host, host:
            host.execute("BEGIN IMMEDIATE")
            if (
                host.execute(
                    "SELECT 1 FROM host_restore_state WHERE generation <> ?", (auth.generation,)
                ).fetchone()
                is not None
            ):
                return
            host.execute(
                "INSERT OR REPLACE INTO schema_meta VALUES (?, ?)",
                (key, json.dumps(dict(marker, bindingState="confirmed", digest=receipt[0]))),
            )
        db.execute(_CLEAR_PENDING_SQL[self.table], (row["id"],))


def _binding_digest(row: sqlite3.Row) -> str:
    data = {
        key: value
        for key, value in dict(row).items()
        if key not in ("pending_marker", "create_result")
    }
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def save_origin(
    previous: sqlite3.Row | None,
    save: SaveInput | None,
    *,
    desk: bool,
    copied: sqlite3.Row | None = None,
) -> str:
    cause = origin_cause(previous, desk=desk or (save is not None and save.displayed_desk))
    if cause != "independent":
        return cause
    # Browser display data can establish desk influence. An absent desk field proves nothing.
    if copied is not None and origin_cause(copied, desk=False) != "independent":
        return origin_cause(copied, desk=False)
    return "unproven"


def origin_cause(previous: sqlite3.Row | None, *, desk: bool) -> str:
    if previous is not None and (
        previous["origin_state"],
        previous["origin_cause"],
        previous["pending_marker"],
    ) != (
        "neutral",
        "independent",
        None,
    ):
        cause = previous["origin_cause"]
        return cause if isinstance(cause, str) and cause and cause != "independent" else "unproven"
    return "displayed_desk_field" if desk else "independent"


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


def _public(row: sqlite3.Row, generation: int | None = None) -> dict[str, Any]:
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
        **({"revisionToken": revision_token(row, generation)} if generation is not None else {}),
    }


def _wire_bytes(row: sqlite3.Row | dict[str, Any], generation: int | None = None) -> int:
    item = row if isinstance(row, dict) else _public(row, row_generation(row, generation))
    return len(json.dumps(item, ensure_ascii=False).encode("utf-8")) + len(b", ")


def _check_budget(
    db: sqlite3.Connection,
    written: dict[str, Any],
    previous: sqlite3.Row | None,
    generation: int | None = None,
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
    total = sum(_wire_bytes(row, generation) for row in rows)
    grown = (
        previous is None
        or bool(previous["shared"]) != bool(written["shared"])
        or _wire_bytes(written) > _wire_bytes(previous, generation)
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
        self._saves = SaveJournal(folder, "watchlists")
        with self._db(create=True) as db:
            store._enable_wal(db)
            db.executescript(_SCHEMA)
            self._saves.migrate(db)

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
        generation = self._saves.generation()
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
                item = _public(row, row_generation(row, generation))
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
            row = _visible(db, account, watchlist_id)
            return _public(row, row_generation(row, self._saves.generation()))

    def save_capability(self, account: Account) -> dict[str, str]:
        _check_active(account)
        with self._write() as db:
            return self._saves.issue(db, account.id)

    def _generations(
        self, row: sqlite3.Row, auth: SaveEpoch | None
    ) -> tuple[int | None, int | None]:
        base = auth.generation if auth and AUTHORITY_ENV in os.environ else self._saves.generation()
        return (auth.generation if auth else row_generation(row, base)), base

    def create(
        self,
        account: Account,
        payload: Mapping[str, Any],
        *,
        now: datetime,
        save: SaveInput | None = None,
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
            auth = self._saves.authority() if save is not None else None
            source = None
            if save is not None and auth is not None:
                if ref := self._saves.replay(db, account.id, save, auth):
                    replay = _visible(db, account, ref)
                    return cast(dict[str, Any], json.loads(replay["create_result"]))
                source = self._saves.copy_source(save, auth, lambda key: _visible(db, account, key))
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
            cause = save_origin(source, save, desk=False)
            row = self._saves.stamp(db, watchlist_id, cause, (account.id, save, auth))
            generation, base_generation = self._generations(row, auth)
            created = _public(row, generation)
            _check_budget(db, created, None, base_generation)
            if save is not None:
                self._saves.keep_create_result(db, created)
            return created

    def update(
        self,
        account: Account,
        watchlist_id: str,
        payload: Mapping[str, Any],
        *,
        expected_revision: int | SaveInput,
        now: datetime,
    ) -> dict[str, Any]:
        _check_active(account)
        with self._write() as db:
            row = _visible(db, account, watchlist_id)
            if row["owner"] != account.id and account.profile_type != "admin":
                raise Forbidden("Only the owner or an Admin can change a shared watchlist.")
            save = expected_revision if isinstance(expected_revision, SaveInput) else None
            auth = self._saves.authority() if save is not None else None
            if save and auth and revision_token(row, auth.generation) != save.expected_token:
                raise RevisionConflict(_CHANGED)
            if save:
                expected_revision = int(row["revision"])
            if not isinstance(expected_revision, int) or isinstance(expected_revision, bool):
                raise WatchlistError("Expected revision must be an integer.")
            if not 1 <= expected_revision < 2**63 or row["revision"] != expected_revision:
                raise RevisionConflict("Watchlist revision has changed.")
            source = (
                self._saves.copy_source(save, auth, lambda key: _visible(db, account, key))
                if save and auth
                else None
            )
            values = _update_values(account, payload, row)
            result = db.execute(
                "UPDATE watchlists SET name = ?, kind = ?, items = ?, shared = ?, desk_default = ?,"
                " preset = ?, revision = revision + 1, updated_at = ?"
                " WHERE id = ? AND revision = ?",
                (*values, store.utc_text(now), watchlist_id, expected_revision),
            )
            if result.rowcount == 0:
                raise RevisionConflict("Watchlist revision has changed.")
            cause = save_origin(row, save, desk=False, copied=source)
            stamped = self._saves.stamp(db, watchlist_id, cause, (account.id, save, auth))
            generation, base_generation = self._generations(stamped, auth)
            updated = _public(stamped, generation)
            _check_budget(db, updated, row, base_generation)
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
