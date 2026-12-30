"""Saved Coverage screens and their notifications, per account (spec 6.6, ruling D-16).

One sqlite file, ``screens.db``, in the account store's folder (the folder the account store has
already checked is private). A screen belongs to the account that made it: personal by default,
shared read-only when its owner says so, a desk default when an Admin marks a shared one. Only the
owner edits or deletes it (an Admin may only set or clear ``deskDefault`` on a shared screen).
Notifications are stored for the screen's owner and for no one else; nothing is sent outside the
application. Decimal figures are text and are compared as ``Decimal``, never as floats.
"""

from __future__ import annotations

import json
import logging
import os
import re
import sqlite3
import unicodedata
import uuid
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import AbstractContextManager, ExitStack, closing, contextmanager
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal, Protocol, TypedDict, Unpack, cast

from deploy_workflow.accounts.watchlists import (
    RevisionConflict as SaveConflict,
)
from deploy_workflow.accounts.watchlists import (
    SaveEpoch,
    SaveInput,
    SaveJournal,
    desk_fields,
    revision_token,
    row_generation,
    save_origin,
)

_LOG = logging.getLogger(__name__)
FILE = "screens.db"
MAX_NAME = 80
MAX_SCREENS = 50
MAX_COLUMNS = 80
MAX_ID = 200
MAX_VALUES = 50
MAX_LEVELS = 20
MAX_RANGES = 30
MAX_NOTIFICATIONS = 500  # per account; the oldest read go first, then the oldest unread
VIEWS = ("grid", "scatter", "trend")
BASES = ("composite", "moodys", "sp", "fitch")
TENORS = ("under 3 years", "3 to 5 years", "over 5 years")
SPANS = ("YoY", "QoQ")
WORDS = ("better", "worse", "no change")
OPS = ("above", "below")
_DECIMAL = re.compile(r"-?[0-9]{1,30}(?:\.[0-9]{1,30})?", re.ASCII)
_BUSY_SECONDS = 30
_UNREAD: Any = object()  # no `to_evaluate` read of the screen to check against
SHARE_POLICY_MESSAGE = "Switch scope and recommendation reference to shared/public before sharing."
_ALL = {"kind": "all"}
_NONE = {"kind": "none"}


class ScreenError(ValueError):
    """A record that is not valid (400)."""


class Missing(LookupError):
    """No such screen for this account (404)."""


class Forbidden(PermissionError):
    """The account may see the screen but not do this to it (403)."""


class AccessUnavailable(RuntimeError):
    """The access check could not be completed (503)."""


class RevisionConflict(ValueError):
    """The supplied revision does not match the stored screen (409). `current` is the screen's
    stored revision, for the v2 reply to carry."""

    def __init__(self, message: str, *, current: int | None = None) -> None:
        super().__init__(message)
        self.current = current


class V2SchemaRequired(ValueError):
    """The legacy contract cannot express the stored screen (409)."""


ViewState = Literal["shareable", "denied", "unknown"]
ShareVerdict = Literal["shareable", "policy", "account", "unknown"]


class ScreenAccess(Protocol):
    """Who may see a screen's scope and recommendation reference (spec 4.2), judged for the
    screen's owner: `view_state` is "denied" when either is private or no longer the owner's and
    "unknown" when the check itself failed (a lookup error: fail closed, yet not a verdict);
    `alert_allowed` is False when the owner can no longer read either. `may_share` is the full
    check on the acting owner, run when a screen is marked shared: "shareable"; "policy" when a
    selector is private, a scope or reference is malformed, or a watchlist or run is missing or
    unreadable; "account" when the owner is missing,
    disabled or has an invalid role; "unknown" when the check itself failed."""

    def view_state(
        self, owner: int, scope: Mapping[str, Any], reference: Mapping[str, Any]
    ) -> ViewState: ...

    def may_share(
        self, owner: int, scope: Mapping[str, Any], reference: Mapping[str, Any]
    ) -> ShareVerdict: ...

    def alert_allowed(
        self, owner: int, scope: Mapping[str, Any], reference: Mapping[str, Any]
    ) -> bool: ...

    def authorize_query(
        self, viewer: int, scope: Mapping[str, Any], reference: Mapping[str, Any]
    ) -> None: ...

    def alert_pass(self) -> AlertCheck:
        """`alert_allowed` for one evaluator pass, reading each owner's account once."""
        ...


AlertCheck = Callable[[int, Mapping[str, Any], Mapping[str, Any]], bool]
V1Projection = Callable[[Mapping[str, Any]], dict[str, Any]]


def _selectors(record: Mapping[str, Any]) -> tuple[Mapping[str, Any], Mapping[str, Any]]:
    """A stored screen's scope and recommendation reference; a v1 screen has neither, which
    reads as all coverage and no reference (its v2 migration)."""
    return record.get("scope", _ALL), record.get("recommendationReference", _NONE)


class _CreateOptions(TypedDict, total=False):
    schema: int
    save: SaveInput | None


class _UpdateOptions(_CreateOptions, total=False):
    expected_revision: int | None
    project_v1: V1Projection | None


@dataclass(frozen=True)
class _UpdateContext:
    admin: bool
    record: object
    schema: int
    expected: int | None
    save: SaveInput | None


# ---------------------------------------------------------------- validation


def _kind(value: object, kind: type, what: str) -> Any:
    if type(value) is not kind:
        raise ScreenError(f"{what} must be a {kind.__name__}")
    return value


def _keys(
    value: object, allowed: Sequence[str], what: str, *, required: Sequence[str] = ()
) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ScreenError(f"{what} must be an object")
    unknown = sorted(set(value) - set(allowed))
    if unknown:
        raise ScreenError(f"{what} has an unknown key: {unknown[0]!r}")
    missing = [key for key in required if key not in value]
    if missing:
        raise ScreenError(f"{what} needs {missing[0]!r}")
    return value


def _text(value: object, what: str, limit: int) -> str:
    text: str = _kind(value, str, what)
    if not text or len(text) > limit or any(unicodedata.category(c)[0] == "C" for c in text):
        raise ScreenError(f"{what} must be 1 to {limit} printable characters")
    return text


def _texts(value: object, what: str, limit: int, size: int = MAX_VALUES) -> list[str]:
    items = _kind(value, list, what)
    if len(items) > size:
        raise ScreenError(f"{what} holds at most {size} entries")
    return [_text(item, what, limit) for item in items]


def decimal_text(value: object, what: str) -> str:
    """A decimal as text (optional minus, digits, optional fraction); ScreenError otherwise."""
    text: str = _kind(value, str, what)
    if _DECIMAL.fullmatch(text) is None:
        raise ScreenError(f"{what} must be a decimal such as 4.0")
    return text


def _choice(value: object, allowed: Sequence[str], what: str) -> str:
    if value not in allowed:
        raise ScreenError(f"{what} must be one of {', '.join(allowed)}")
    return str(value)


def _optional(value: object, make: Any) -> Any:
    return None if value is None else make(value)


MARKET_MEASURES = ("dm", "spread", "yield")


def _range(value: object, what: str, field: str = "") -> dict[str, str | None]:
    """`{min, max}` with an optional `unit` (R17-27): only a figure stated in exactly that unit is
    compared; without one, any unit is. A market measure has a fixed unit (bps, %), so a `unit`
    on `dm`, `spread` or `yield` is refused (R17-31)."""
    both = _keys(value, ("min", "max", "unit"), what, required=("min", "max"))
    low = _optional(both["min"], lambda v: decimal_text(v, what))
    high = _optional(both["max"], lambda v: decimal_text(v, what))
    if low is not None and high is not None and Decimal(low) > Decimal(high):
        raise ScreenError(f"{what}: min is above max")
    if "unit" in both and field in MARKET_MEASURES:
        raise ScreenError(f"{what}: {field} has a fixed unit, so a range takes no unit")
    unit = {"unit": _text(both["unit"], f"{what} unit", 40)} if "unit" in both else {}
    return {"min": low, "max": high, **unit}


def _rating(value: object) -> dict[str, Any] | None:
    if value is None:
        return None
    one = _keys(value, ("basis", "values"), "rating", required=("basis", "values"))
    return {
        "basis": _choice(one["basis"], BASES, "rating basis"),
        "values": _texts(one["values"], "a rating", 20),
    }


def _trend(value: object) -> dict[str, str] | None:
    if value is None:
        return None
    one = _keys(value, ("field", "span", "word"), "trend", required=("field", "span", "word"))
    return {
        "field": _text(one["field"], "a trend field", MAX_ID),
        "span": _choice(one["span"], SPANS, "trend span"),
        "word": _choice(one["word"], WORDS, "trend word"),
    }


def _filters(value: object) -> dict[str, Any]:
    names = (
        "rating", "sector", "tenor", "ranges", "trend", "pathway", "state", "news7d",
        "sectorL1", "sectorL2",
    )  # fmt: skip
    one = _keys(value if value is not None else {}, names, "filters")
    ranges = _kind(one.get("ranges", {}), dict, "ranges")
    if len(ranges) > MAX_RANGES:
        raise ScreenError(f"ranges holds at most {MAX_RANGES} entries")
    return {
        "rating": _rating(one.get("rating")),
        "sector": _texts(one.get("sector", []), "a sector", MAX_NAME),
        "sectorL1": _texts(one.get("sectorL1", []), "a sector level 1", MAX_NAME),
        "sectorL2": _texts(one.get("sectorL2", []), "a sector level 2", MAX_NAME),
        "tenor": [
            _choice(t, TENORS, "a tenor") for t in _kind(one.get("tenor", []), list, "tenor")
        ],
        "ranges": {
            _text(k, "a range field", MAX_ID): _range(v, "a range", str(k))
            for k, v in ranges.items()
        },
        "trend": _trend(one.get("trend")),
        "pathway": _texts(one.get("pathway", []), "a pathway", MAX_NAME),
        "state": _texts(one.get("state", []), "a state", MAX_NAME),
        "news7d": _kind(one.get("news7d", False), bool, "news7d"),
    }


def _level(value: object, field_limit: int = MAX_ID) -> dict[str, str]:
    one = _keys(value, ("field", "op", "level"), "a level", required=("field", "op", "level"))
    return {
        "field": _text(one["field"], "a level field", field_limit),
        "op": _choice(one["op"], OPS, "a level op"),
        "level": decimal_text(one["level"], "a level"),
    }


def _notify(value: object, field_limit: int = MAX_ID) -> dict[str, Any]:
    one = _keys(value if value is not None else {}, ("membership", "levels", "news"), "notify")
    levels = _kind(one.get("levels", []), list, "levels")
    if len(levels) > MAX_LEVELS:
        raise ScreenError(f"levels holds at most {MAX_LEVELS} entries")
    return {
        "membership": _kind(one.get("membership", False), bool, "membership"),
        "levels": [_level(item, field_limit) for item in levels],
        "news": _kind(one.get("news", False), bool, "news"),
    }


def _sort(value: object) -> dict[str, str] | None:
    if value is None:
        return None
    one = _keys(value, ("field", "dir"), "sort", required=("field", "dir"))
    return {
        "field": _text(one["field"], "a sort field", MAX_ID),
        "dir": _choice(one["dir"], ("asc", "desc"), "sort direction"),
    }


_WRITABLE = (
    "id",
    "revision",
    "revisionToken",
    "name",
    "owner",
    "shared",
    "deskDefault",
    "view",
    "periodGroup",
    "columns",
    "sort",
    "filters",
    "notify",
)


def validate(record: object) -> dict[str, Any]:
    """The screen's own fields, checked and in full form. ``id``, ``owner`` and ``deskDefault``
    may be present (a page sends back what it read) but are the server's: ``owner`` and ``id`` are
    dropped, ``deskDefault`` is returned as sent for the caller to judge. Unknown keys raise
    ScreenError, as does anything malformed."""
    one = _keys(record, _WRITABLE, "a screen", required=("name", "view", "columns"))
    return {
        "name": _text(_kind(one["name"], str, "a name").strip(), "a name", MAX_NAME),
        "shared": _kind(one.get("shared", False), bool, "shared"),
        "deskDefault": _kind(one.get("deskDefault", False), bool, "deskDefault"),
        "view": _choice(one["view"], VIEWS, "view"),
        "periodGroup": _optional(one.get("periodGroup"), lambda v: _text(v, "periodGroup", 40)),
        "columns": _texts(one["columns"], "a column", MAX_ID, MAX_COLUMNS),
        "sort": _sort(one.get("sort")),
        "filters": _filters(one.get("filters")),
        "notify": _notify(one.get("notify")),
    }


# ---------------------------------------------------------------- store

_SCHEMA = """
CREATE TABLE IF NOT EXISTS screens(
    id TEXT PRIMARY KEY,
    owner INTEGER NOT NULL,
    record TEXT NOT NULL,
    shared INTEGER NOT NULL CHECK (shared IN (0, 1)),
    desk_default INTEGER NOT NULL CHECK (desk_default IN (0, 1)),
    revision INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    CHECK (desk_default = 0 OR shared = 1)
);
CREATE INDEX IF NOT EXISTS idx_screens_owner ON screens(owner);
CREATE TABLE IF NOT EXISTS screen_app_refs(
    screen_id TEXT PRIMARY KEY REFERENCES screens(id) ON DELETE CASCADE,
    owner INTEGER NOT NULL CHECK (typeof(owner) = 'integer' AND owner > 0),
    ref_token TEXT NOT NULL UNIQUE,
    app_version INTEGER NOT NULL CHECK (typeof(app_version) = 'integer' AND app_version >= 1),
    projection_seq INTEGER NOT NULL CHECK (
        typeof(projection_seq) = 'integer' AND projection_seq > 0
    ),
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS baselines(
    screen_id TEXT PRIMARY KEY REFERENCES screens(id) ON DELETE CASCADE,
    revision INTEGER NOT NULL,
    state TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS notifications(
    id INTEGER PRIMARY KEY,
    account INTEGER NOT NULL,
    screen_id TEXT NOT NULL,
    screen_name TEXT NOT NULL,
    kind TEXT NOT NULL,
    issuer TEXT NOT NULL,
    issuer_name TEXT NOT NULL,
    message TEXT NOT NULL,
    at TEXT NOT NULL,
    read INTEGER NOT NULL DEFAULT 0 CHECK (read IN (0, 1))
);
CREATE INDEX IF NOT EXISTS idx_notifications_account ON notifications(account, id);
CREATE TABLE IF NOT EXISTS market_cut_over(
    id INTEGER PRIMARY KEY CHECK (id = 1),
    at TEXT NOT NULL,
    pending TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS market_matched(
    issuer TEXT PRIMARY KEY
);
"""


@dataclass(frozen=True)
class MarketMarks:
    """The store-wide market records (C-S4-P7e). `pending`: the publication's issuer keys at
    the RV book cut-over, or None while no pass with a market read has been recorded. `matched`:
    every issuer key a recorded market read has matched."""

    pending: frozenset[str] | None
    matched: frozenset[str]


class _EvaluationOptions(TypedDict, total=False):
    marks: MarketMarks | None
    expected_baseline: str | None
    commit_guard: Callable[[], AbstractContextManager[bool]] | None


def _with_levels(record: Mapping[str, Any]) -> dict[str, Any]:
    """The record with a missing `sectorL1`/`sectorL2` read as `[]`: a screen stored before sector
    levels existed has neither key. That default is the only thing normalised."""
    filters = record.get("filters")
    if not isinstance(filters, Mapping):
        return dict(record)
    return {**record, "filters": {"sectorL1": [], "sectorL2": [], **filters}}


def _public(
    row: sqlite3.Row,
    viewer: int | None = None,
    *,
    schema: int | None = None,
    project_v1: V1Projection | None = None,
) -> dict[str, Any]:
    """Read a screen, disclosing alerts only to the owner or evaluator."""
    from deploy_workflow.accounts import screens_v2

    record = json.loads(row["record"])
    result = {
        "id": row["id"],
        "owner": row["owner"],
        **record,
        "shared": bool(row["shared"]),
        "deskDefault": bool(row["desk_default"]),
    }
    if viewer is not None and viewer != row["owner"]:
        result.pop("notify", None)
    if schema == 2:
        result = screens_v2.project_v2({**result, "revision": row["revision"]})
    elif schema == 1:
        try:
            result = (project_v1 or screens_v2.project_v1)(result)
        except ScreenError as error:
            raise V2SchemaRequired("v2_screen_requires_schema_2") from error
    return result


def _save_projection(
    row: sqlite3.Row, result: dict[str, Any], generation: int | None
) -> dict[str, Any]:
    effective = row_generation(row, generation)
    if effective is not None:
        result["revisionToken"] = revision_token(row, effective)
    return result


def _validate(record: object, schema: int, *, stored_period: object = None) -> dict[str, Any]:
    from deploy_workflow.accounts.screens_v2 import validate_v2

    return validate(record) if schema == 1 else validate_v2(record, stored_period=stored_period)


def _check_schema(schema: int) -> None:
    if type(schema) is not int or schema not in (1, 2):
        raise ScreenError("schema must be 1 or 2")


class Store:
    """The screens file in `folder`. Every call opens its own short connection."""

    def __init__(self, folder: Path, access: ScreenAccess | None = None) -> None:
        self._path = folder / FILE
        self.save_journal = SaveJournal(folder, "screens")
        # Spec 4.2's share and background-alert rule, judged for the screen's owner. Without one
        # (a store opened by a tool or a test) no scope or reference is judged.
        self._access = access
        # The baseline text each screen had at this Store's last `to_evaluate` (None: no current
        # baseline). One evaluator thread per Store; `record_evaluation` checks against it.
        self._read: dict[str, str | None] = {}

    @contextmanager
    def _db(self) -> Iterator[sqlite3.Connection]:
        if not self._path.exists():
            os.close(os.open(self._path, os.O_CREAT | os.O_WRONLY, 0o600))
        db = sqlite3.connect(self._path, timeout=_BUSY_SECONDS, isolation_level=None)
        try:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            db.executescript(_SCHEMA)
            self.save_journal.migrate(db)
            yield db
        finally:
            db.close()

    @contextmanager
    def _write(self) -> Iterator[sqlite3.Connection]:
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                yield db
                if db.in_transaction:
                    db.execute("COMMIT")
            except BaseException:
                if db.in_transaction:
                    db.execute("ROLLBACK")
                raise

    # -- screens

    def authorize_query(
        self, viewer: int, scope: Mapping[str, Any], reference: Mapping[str, Any]
    ) -> None:
        """Authorize a requested screen's selectors through the configured access policy."""
        if (authorize := getattr(self._access, "authorize_query", None)) is not None:
            authorize(viewer, scope, reference)

    def listing(self, account: int) -> list[dict[str, Any]]:
        """The account's own screens, then every other account's shared screens (desk defaults
        among them, each marked by ``deskDefault``); never another account's personal screen."""
        return self.listing_v1_with_omitted(account)[0]

    def listing_v1_with_omitted(
        self, account: int, *, project_v1: V1Projection | None = None
    ) -> tuple[list[dict[str, Any]], int]:
        return self._listing(account, 1, project_v1)

    def listing_v2(self, account: int) -> list[dict[str, Any]]:
        return self._listing(account, 2)[0]

    def _listing(
        self, account: int, schema: int, project_v1: V1Projection | None = None
    ) -> tuple[list[dict[str, Any]], int]:
        """Omit projections the requested schema cannot express."""
        with self._db() as db:
            rows = db.execute(
                "SELECT * FROM screens WHERE owner = ? OR shared = 1"
                " ORDER BY (owner = ?) DESC, desk_default DESC, created_at, id",
                (account, account),
            ).fetchall()
        rows = [row for row in rows if self._may_see(row, account)]
        screens = []
        omitted = 0
        generation = self.save_journal.generation()
        for row in rows:
            try:
                item = _public(row, account, schema=schema, project_v1=project_v1)
                screens.append(_save_projection(row, item, generation))
            except V2SchemaRequired:
                omitted += 1
            except ScreenError as error:
                _LOG.warning(
                    "screen %s is stored invalid and left out of the listing: %s", row["id"], error
                )
        return screens, omitted

    def _may_see(self, row: sqlite3.Row, account: int) -> bool:
        """The owner sees their screen; another account sees a shared one only while its scope
        and reference are still shareable (a watchlist unshared since, say)."""
        return self._seen_state(row, account) == "shareable"

    def _seen_state(self, row: sqlite3.Row, account: int) -> ViewState:
        """One judgement of whether `account` may see the row: always "shareable" for the owner
        or with no policy."""
        if row["owner"] == account or self._access is None:
            return "shareable"
        return self._access.view_state(row["owner"], *_selectors(json.loads(row["record"])))

    @staticmethod
    def _paused(allowed: AlertCheck | None, owner: int, record: Mapping[str, Any]) -> bool:
        """A background alert whose owner can no longer read its scope or reference (4.2)."""
        return allowed is not None and not allowed(owner, *_selectors(record))

    def _check_share(self, owner: int, clean: Mapping[str, Any]) -> None:
        if self._access is None or not clean["shared"]:
            return
        verdict = self._access.may_share(owner, *_selectors(clean))
        if verdict == "shareable":
            return
        if verdict == "policy":
            raise ScreenError(SHARE_POLICY_MESSAGE)
        if verdict == "account":
            raise Forbidden("This account cannot share screens.")
        if verdict != "unknown":
            _LOG.error("screen access policy returned an unknown share verdict: %r", verdict)
        raise AccessUnavailable("The access check could not be completed (503).")

    def get(
        self,
        account: int,
        screen_id: str,
        *,
        schema: int = 1,
        project_v1: V1Projection | None = None,
    ) -> dict[str, Any]:
        _check_schema(schema)
        with self._db() as db:
            row = self._visible(db, account, screen_id)
        if not self._may_see(row, account):
            raise Missing("no such screen")
        item = _public(row, account, schema=schema, project_v1=project_v1)
        return _save_projection(row, item, self.save_journal.generation())

    def get_app_ref(self, screen_id: str) -> dict[str, object] | None:
        if not self._path.exists():
            return None
        uri = f"{self._path.absolute().as_uri()}?mode=ro"
        sql = """SELECT screen_id AS screenId, owner, ref_token AS refToken,
            app_version AS appVersion, projection_seq AS projectionSeq, updated_at AS updatedAt
            FROM screen_app_refs WHERE screen_id = ?"""
        with closing(sqlite3.connect(uri, uri=True, timeout=_BUSY_SECONDS)) as db:
            db.row_factory = sqlite3.Row
            row = db.execute(sql, (screen_id,)).fetchone()
        return dict(row) if row is not None else None

    @staticmethod
    def _visible(db: sqlite3.Connection, account: int, screen_id: str) -> sqlite3.Row:
        row = db.execute(
            "SELECT * FROM screens WHERE id = ? AND (owner = ? OR shared = 1)",
            (screen_id, account),
        ).fetchone()
        if row is None:
            raise Missing("no such screen")
        return cast(sqlite3.Row, row)

    def create(
        self,
        account: int,
        *,
        admin: bool,
        record: object,
        now: datetime,
        **options: Unpack[_CreateOptions],
    ) -> dict[str, Any]:
        schema, save = options.get("schema", 1), options.get("save")
        _check_schema(schema)
        clean = _validate(record, schema)
        if schema == 2 and not clean["shared"]:
            self.authorize_query(account, *_selectors(clean))
        _desk(clean, admin=admin, stored=False)
        self._check_share(account, clean)
        with self._write() as db:
            auth = self.save_journal.authority() if save is not None else None
            source = None
            if save is not None and auth is not None:
                if ref := self.save_journal.replay(db, account, save, auth):
                    result = self._visible(db, account, ref)
                    if not self._may_see(result, account):
                        raise Missing("no such screen")
                    return cast(dict[str, Any], json.loads(result["create_result"]))
                source = self._copy_source(db, account, save, auth)
            count = db.execute("SELECT COUNT(*) FROM screens WHERE owner = ?", (account,))
            if count.fetchone()[0] >= MAX_SCREENS:
                raise ScreenError(f"an account keeps at most {MAX_SCREENS} screens")
            screen_id = uuid.uuid4().hex
            self._insert(db, screen_id, account, clean, now)
            cause = save_origin(source, save, desk=desk_fields(clean))
            row = self.save_journal.stamp(db, screen_id, cause, (account, save, auth))
            created = _save_projection(
                row,
                _public(row, account, schema=schema),
                auth.generation if auth else self.save_journal.generation(),
            )
            if save is not None:
                self.save_journal.keep_create_result(db, created)
            return created

    def save_capability(self, account: int) -> dict[str, str]:
        with self._write() as db:
            return self.save_journal.issue(db, account)

    def _copy_source(
        self, db: sqlite3.Connection, account: int, save: SaveInput, auth: SaveEpoch
    ) -> sqlite3.Row | None:
        source = self.save_journal.copy_source(
            save, auth, lambda key: self._visible(db, account, key)
        )
        if source is not None and not self._may_see(source, account):
            raise Missing("no such screen")
        return source

    @staticmethod
    def _insert(
        db: sqlite3.Connection, screen_id: str, owner: int, clean: dict[str, Any], now: datetime
    ) -> None:
        shared = clean["shared"]
        desk = clean["deskDefault"] and shared
        body = {k: v for k, v in clean.items() if k not in ("shared", "deskDefault")}
        stamp = now.isoformat()
        db.execute(
            "INSERT INTO screens(id, owner, record, shared, desk_default, created_at, updated_at)"
            " VALUES(?, ?, ?, ?, ?, ?, ?)",
            (screen_id, owner, json.dumps(body), int(shared), int(desk), stamp, stamp),
        )

    def update(
        self,
        account: int,
        *,
        admin: bool,
        screen_id: str,
        record: object,
        now: datetime,
        **options: Unpack[_UpdateOptions],
    ) -> dict[str, Any]:
        """Read the stored screen, judge access and the change outside the write transaction (the
        policy reads other stores), then write under the lock only if the screen is the revision
        and owner that was judged; `RevisionConflict` otherwise."""
        if unknown := options.keys() - {"schema", "expected_revision", "project_v1", "save"}:
            raise TypeError(f"unexpected update options: {sorted(unknown)}")
        schema, expected = options.get("schema", 1), options.get("expected_revision")
        _check_schema(schema)
        context = _UpdateContext(admin, record, schema, expected, options.get("save"))
        row = self._update_row(account, screen_id, context)
        if isinstance(row, dict):
            return row
        owns_screen = row["owner"] == account
        if not owns_screen and not admin and schema == 1:
            raise Forbidden("only the owner may change a shared screen")
        if not owns_screen and schema == 2 and isinstance(record, dict) and "notify" in record:
            raise Forbidden("only the owner may change a shared screen")
        self._check_expected(row, context)
        stored = _public(row, schema=schema, project_v1=options.get("project_v1"))
        clean = _validate(record, schema, stored_period=stored.get("period"))
        if owns_screen:
            self._check_share(account, clean)
            if clean["shared"]:
                _desk(clean, admin=admin, stored=bool(row["desk_default"]))
            else:
                clean["deskDefault"] = False  # the owner may always unshare; it is no default
        else:
            stored = _with_levels(stored)
            self._desk_only(stored, clean, admin=admin)
        desk = int(clean["deskDefault"] and clean["shared"])
        with self._write() as db:
            self._unchanged(db, account, row)
            auth = self._check_expected(row, context)
            save = context.save
            source = self._copy_source(db, account, save, auth) if save and auth else None
            if not owns_screen or _content(clean) == _content(stored):
                if desk != row["desk_default"]:
                    self._set_desk(db, screen_id, desk)
            else:
                self._replace(db, screen_id, clean, desk, now)
            cause = save_origin(row, save, desk=desk_fields(clean), copied=source)
            row = self.save_journal.stamp(db, screen_id, cause, (account, save, auth))
            return _save_projection(
                row,
                _public(row, account, schema=schema),
                auth.generation if auth else self.save_journal.generation(),
            )

    def _check_expected(self, row: sqlite3.Row, context: _UpdateContext) -> SaveEpoch | None:
        if context.save is not None:
            auth = self.save_journal.authority()
            if revision_token(row, auth.generation) != context.save.expected_token:
                raise SaveConflict("This changed elsewhere.")
            return auth
        if context.schema == 2 and (
            type(context.expected) is not int or context.expected != row["revision"]
        ):
            raise RevisionConflict("screen revision changed", current=row["revision"])
        return None

    def _update_row(
        self, account: int, screen_id: str, context: _UpdateContext
    ) -> sqlite3.Row | dict[str, Any]:
        """Return the visible row or the result of an Admin desk-default cleanup."""
        with self._db() as db:
            row = self._visible(db, account, screen_id)
        state = self._seen_state(row, account)
        if state == "shareable":
            return row
        if context.admin and row["desk_default"] and state == "denied":
            return self._clear_hidden_desk(account, row, context)
        raise Missing("no such screen")

    @staticmethod
    def _unchanged(db: sqlite3.Connection, account: int, judged: sqlite3.Row) -> None:
        """The screen is still the revision and owner whose access was judged."""
        current = Store._visible(db, account, judged["id"])
        columns = ("revision", "revision_id", "owner")
        if any(current[key] != judged[key] for key in columns):
            raise RevisionConflict(
                "screen changed while it was being checked", current=current["revision"]
            )

    def _clear_hidden_desk(
        self, account: int, row: sqlite3.Row, context: _UpdateContext
    ) -> dict[str, Any]:
        """An Admin may un-default a desk default that is no longer shareable (its watchlist was
        unshared, say), though the screen is hidden from them. Only a body that is exactly
        ``{"deskDefault": false}`` is taken (no other key) and only the id, the flag and the
        revision come back: nothing of the screen's selectors or content. Anything else is
        answered as an absent screen (404), so the reply does not tell this Admin the id exists.
        A schema-1 request is refused (409) when v1 cannot express the screen, as on the visible
        path; that check comes after the body check, so it too is shown only for the one request
        this path serves."""
        record = context.record
        if not isinstance(record, dict) or list(record) != ["deskDefault"]:
            raise Missing("no such screen")
        if record["deskDefault"] is not False:
            raise Missing("no such screen")
        save = context.save
        with self._write() as db:
            self._unchanged(db, account, row)
            auth = self._check_expected(row, context)
            if save is not None and auth is None:
                raise SaveConflict("This changed elsewhere.")
            _public(row, schema=context.schema)
            source = self._copy_source(db, account, save, auth) if save and auth else None
            self._set_desk(db, row["id"], 0)
            cause = save_origin(row, save, desk=False, copied=source)
            self.save_journal.stamp(db, row["id"], cause, (account, save, auth))
        return {"id": row["id"], "deskDefault": False, "revision": row["revision"] + 1}

    @staticmethod
    def _set_desk(db: sqlite3.Connection, screen_id: str, desk: int) -> None:
        """A desk-default change is a new revision, so a v2 write from an earlier read is refused
        (409) instead of overwriting it. The content is unchanged, so the baseline moves with it."""
        db.execute(
            "UPDATE screens SET desk_default=?, revision=revision+1 WHERE id=?", (desk, screen_id)
        )
        db.execute("UPDATE baselines SET revision=revision+1 WHERE screen_id=?", (screen_id,))

    @staticmethod
    def _replace(
        db: sqlite3.Connection, screen_id: str, clean: dict[str, Any], desk: int, now: datetime
    ) -> None:
        body = {k: v for k, v in clean.items() if k not in ("shared", "deskDefault")}
        db.execute(
            "UPDATE screens SET record=?, shared=?, desk_default=?, revision=revision+1,"
            " updated_at=? WHERE id=?",
            (json.dumps(body), int(clean["shared"]), desk, now.isoformat(), screen_id),
        )
        db.execute("DELETE FROM baselines WHERE screen_id = ?", (screen_id,))

    @staticmethod
    def _desk_only(stored: dict[str, Any], clean: dict[str, Any], *, admin: bool) -> None:
        """Another account's shared screen: an Admin may change only its ``deskDefault``."""
        if not admin or _content(clean, "notify") != _content(stored, "notify"):
            raise Forbidden("only the owner may change a shared screen")

    def delete(self, account: int, screen_id: str) -> None:
        """The owner deletes. Another account is told 403 only when the screen is visible to it;
        otherwise 404, so the id's existence stays hidden. The policy is consulted outside the
        write transaction."""
        with self._db() as db:
            row = self._visible(db, account, screen_id)
        if row["owner"] != account:
            if self._seen_state(row, account) != "shareable":
                raise Missing("no such screen")
            raise Forbidden("only the owner may delete a screen")
        with self._write() as db:
            deleted = db.execute(
                "DELETE FROM screens WHERE id = ? AND owner = ?", (screen_id, account)
            )
            if deleted.rowcount == 0:
                raise Missing("no such screen")

    # -- evaluation

    def to_evaluate(self) -> list[dict[str, Any]]:
        """Every screen with a notification switched on: the record, its revision and baseline."""
        return self.evaluation_inputs()[0]

    def evaluation_inputs(
        self, *, native_v2: bool = False
    ) -> tuple[list[dict[str, Any]], MarketMarks]:
        """`to_evaluate`'s list and the market marks, read in one read transaction."""
        from deploy_workflow.accounts import screens_v2

        with self._db() as db:
            db.execute("BEGIN")
            rows = db.execute(
                "SELECT s.*, b.state AS baseline, b.revision AS baseline_revision"
                " FROM screens s LEFT JOIN baselines b ON b.screen_id = s.id"
            ).fetchall()
            cut = db.execute("SELECT pending FROM market_cut_over WHERE id = 1").fetchone()
            matched = db.execute("SELECT issuer FROM market_matched").fetchall()
            db.execute("COMMIT")
        marks = MarketMarks(
            frozenset(json.loads(cut["pending"])) if cut is not None else None,
            frozenset(row["issuer"] for row in matched),
        )
        found = []
        self._read = {}
        allowed = self._access.alert_pass() if self._access is not None else None
        for row in rows:
            record = _public(row)
            notify = record["notify"]
            if not (notify["membership"] or notify["levels"] or notify["news"]):
                continue
            if self._paused(allowed, row["owner"], record):
                continue
            if not native_v2 and screens_v2.is_v1_representable(record):
                record = screens_v2.project_v1(record)
            current = row["baseline"] is not None and row["baseline_revision"] == row["revision"]
            self._read[record["id"]] = row["baseline"] if current else None
            found.append(
                {
                    "screen": record,
                    "revision": row["revision"],
                    "baseline": json.loads(row["baseline"]) if current else None,
                }
            )
            if native_v2:
                found[-1].update(owner=row["owner"], raw_baseline=self._read[record["id"]])
        return found, marks

    def record_evaluation(
        self,
        screen_id: str,
        revision: int,
        baseline: Mapping[str, Any],
        notes: Sequence[Mapping[str, str]],
        now: datetime,
        *market_marks: MarketMarks | None,
        **options: Unpack[_EvaluationOptions],
    ) -> bool:
        """Store the new baseline and the notifications in one transaction, for the screen's
        owner. False (nothing stored) when the screen was edited or deleted since it was read, or
        when the baseline this Store read for it (``to_evaluate``) is no longer the stored one:
        another evaluator on the same file has recorded the change already."""
        if type(revision) is not int:
            return False
        commit_guard = options.pop("commit_guard", None)
        if unknown := options.keys() - {"marks", "expected_baseline"}:
            raise TypeError(f"unexpected evaluation options: {sorted(unknown)}")
        if len(market_marks) > 1 or (market_marks and "marks" in options):
            raise TypeError("expected at most one marks argument")
        marks = market_marks[0] if market_marks else options.get("marks")
        read = options.get("expected_baseline", self._read.get(screen_id, _UNREAD))
        with self._write() as db, ExitStack() as stack:
            row = db.execute(
                "SELECT owner, revision, record FROM screens WHERE id = ?", (screen_id,)
            ).fetchone()
            if row is None or row["revision"] != revision:
                return False
            if read is not _UNREAD:
                stored = db.execute(
                    "SELECT state FROM baselines WHERE screen_id = ? AND revision = ?",
                    (screen_id, revision),
                ).fetchone()
                if (stored["state"] if stored else None) != read:
                    return False
            name = json.loads(row["record"])["name"]
            if commit_guard is not None and not stack.enter_context(commit_guard()):
                return False
            if marks is not None:
                self._add_marks(db, marks, now)
            db.execute(
                "INSERT OR REPLACE INTO baselines(screen_id, revision, state) VALUES(?, ?, ?)",
                (screen_id, revision, json.dumps(baseline)),
            )
            db.executemany(
                "INSERT INTO notifications(account, screen_id, screen_name, kind, issuer,"
                " issuer_name, message, at) VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        row["owner"],
                        screen_id,
                        name,
                        note["kind"],
                        note["issuer"],
                        note["issuerName"],
                        note["message"],
                        now.isoformat(),
                    )
                    for note in notes
                ],
            )
            self._trim(db, row["owner"])
            db.execute("COMMIT")
        self._read.pop(screen_id, None)
        return True

    @staticmethod
    def _add_marks(db: sqlite3.Connection, marks: MarketMarks, now: datetime) -> None:
        if marks.pending is not None:
            db.execute(
                "INSERT OR IGNORE INTO market_cut_over(id, at, pending) VALUES(1, ?, ?)",
                (now.isoformat(), json.dumps(sorted(marks.pending))),
            )
        db.executemany(
            "INSERT OR IGNORE INTO market_matched(issuer) VALUES(?)",
            [(key,) for key in sorted(marks.matched)],
        )

    @staticmethod
    def _trim(db: sqlite3.Connection, account: int) -> None:
        """Keep the newest MAX_NOTIFICATIONS: the oldest read ones go first, an unread one only
        when no read one remains."""
        extra = db.execute(
            "SELECT COUNT(*) - ? FROM notifications WHERE account = ?", (MAX_NOTIFICATIONS, account)
        ).fetchone()[0]
        if extra <= 0:
            return
        db.execute(
            "DELETE FROM notifications WHERE id IN (SELECT id FROM notifications"
            " WHERE account = ? ORDER BY read DESC, id LIMIT ?)",
            (account, extra),
        )

    # -- notifications

    def notifications(self, account: int) -> list[dict[str, Any]]:
        """The account's own notifications, newest first."""
        with self._db() as db:
            rows = db.execute(
                "SELECT * FROM notifications WHERE account = ? ORDER BY id DESC", (account,)
            ).fetchall()
        return [
            {
                "id": row["id"],
                "screenId": row["screen_id"],
                "screenName": row["screen_name"],
                "kind": row["kind"],
                "issuer": row["issuer"],
                "issuerName": row["issuer_name"],
                "message": row["message"],
                "at": row["at"],
                "read": bool(row["read"]),
            }
            for row in rows
        ]

    def mark_read(self, account: int, ids: Sequence[int] | None) -> int:
        """Mark the account's own notifications read (all of them when `ids` is None); the count
        changed. An id that is another account's changes nothing."""
        with self._write() as db:
            if ids is None:
                cur = db.execute(
                    "UPDATE notifications SET read = 1 WHERE account = ? AND read = 0", (account,)
                )
            else:
                marks = ", ".join("?" * len(ids))
                cur = db.execute(
                    f"UPDATE notifications SET read = 1 WHERE account = ? AND read = 0"
                    f" AND id IN ({marks})",
                    (account, *ids),
                )
            return cur.rowcount


def _content(record: dict[str, Any], *omit: str) -> str:
    excluded = ("id", "owner", "revision", "deskDefault", *omit)
    body = {key: value for key, value in record.items() if key not in excluded}
    return json.dumps(body, sort_keys=True)


def _desk(clean: dict[str, Any], *, admin: bool, stored: bool) -> None:
    """Only an Admin sets a desk default, and only on a shared screen."""
    if clean["deskDefault"] != stored and not admin:
        raise Forbidden("only an Admin may set a desk default")
    if clean["deskDefault"] and not clean["shared"]:
        raise ScreenError("a desk default must be a shared screen")


__all__ = [
    "SHARE_POLICY_MESSAGE",
    "AccessUnavailable",
    "Forbidden",
    "MarketMarks",
    "Missing",
    "RevisionConflict",
    "ScreenAccess",
    "ScreenError",
    "ShareVerdict",
    "Store",
    "V2SchemaRequired",
    "ViewState",
    "decimal_text",
    "validate",
]
