"""Admin-only vendor email ingest, policy checks, and domain-scoped item storage."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from typing import TYPE_CHECKING, NamedTuple

from deploy_workflow.intel import email_parsers, sanitize
from deploy_workflow.signal import store, topics
from deploy_workflow.signal.feeds import Entry
from deploy_workflow.signal.store import VENDOR_EMAIL, Check, EmailAudit, Missing, StoreError

__all__ = [
    "EMAIL_MAX_BYTES",
    "DropDirWatcher",
    "EmailImportOutcome",
    "EmailPayload",
    "WatcherOutcome",
    "audit_fail",
    "import_email_bytes",
    "watch_drop_dir_once",
]

if TYPE_CHECKING:
    from deploy_workflow.signal.email_watch import (
        DropDirWatcher,
        WatcherOutcome,
        watch_drop_dir_once,
    )

EMAIL_MAX_BYTES = sanitize.IMPORT_MAX_BODY
_TRANSPORTS = frozenset({"cli", "http", "drop_dir"})


class EmailPayload(NamedTuple):
    """Raw import_envelope/1 bytes and optional filename."""

    raw: bytes
    filename: str | None = None


class EmailImportOutcome(NamedTuple):
    """Result of importing an import_envelope/1 payload."""

    check: Check
    new: int
    folded: int
    total: int


class SourceNotApproved(StoreError):
    """A vendor binding exists but currently refuses imports."""


def _require_source(db: sqlite3.Connection, sid: int) -> tuple[sqlite3.Row, str]:
    row = db.execute("SELECT * FROM sources WHERE id=?", (sid,)).fetchone()
    if row is None:
        raise Missing(f"no source with id {sid}")
    if row["kind"] != VENDOR_EMAIL:
        raise StoreError("source must be an approved vendor_email source")
    if row["state"] != "approved":
        raise SourceNotApproved("source must be an approved vendor_email source")
    url = str(row["url"])
    dom = url.removeprefix("vendor-email://").strip().lower()
    if not url.startswith("vendor-email://") or dom not in email_parsers.VENDOR_FAMILY_BY_DOMAIN:
        raise StoreError("vendor_email source has invalid canonical url")
    return row, dom


def audit_fail(
    db: sqlite3.Connection, sid: int | None, code: str, now: datetime, tr: str = "drop_dir"
) -> bool:
    """Record a non-secret failure audit row (and failing check when source_id is known)."""
    with store._write_transaction(db):
        if (
            sid is not None
            and db.execute(
                "SELECT 1 FROM sources WHERE id=? AND kind=?", (sid, VENDOR_EMAIL)
            ).fetchone()
            is None
        ):
            sid = None
        store.record_email_ingest_audit(db, EmailAudit(sid, tr, code, 1, now))
        if sid is not None:
            store.record_check(db, sid, Check(now, False, code, None, None, 0))
    return False


def _store_stories(
    db: sqlite3.Connection,
    sid: int,
    parsed: tuple[email_parsers.ParsedVendorStory, ...],
    dom: str,
    now: datetime,
) -> tuple[int, int]:
    live, live_dom = _require_source(db, sid)
    if live_dom != dom or any(it.sender_domain != live_dom for it in parsed):
        raise sanitize.QuarantineError("QUARANTINE_DOMAIN_MISMATCH")
    ex_ok, new, folded = bool(live["shared_excerpt_permitted"]), 0, 0
    for it in parsed:
        pub = (
            datetime.fromisoformat(it.published_at_utc).astimezone(UTC)
            if it.published_at_utc
            else None
        )
        scoped_key = f"vendor-email://{live_dom}/{it.item_key}"
        ent = Entry(
            it.title,
            "",
            pub,
            it.summary if ex_ok else "",
            it.event_category,
            scoped_key,
            it.display_only_url,
            False,
        )

        def hook(
            held: sqlite3.Connection,
            key: str = scoped_key,
            cur: email_parsers.ParsedVendorStory = it,
        ) -> None:
            q = "SELECT id FROM stories WHERE source_id=? AND link_key=?"
            if (r := held.execute(q, (sid, key)).fetchone()) is None:
                raise StoreError("inserted vendor_email story could not be located")
            st_id = int(r["id"])
            held.executemany(
                "INSERT OR IGNORE INTO story_markets VALUES(?, ?)",
                [(st_id, m) for m in cur.markets],
            )
            q_c = "INSERT INTO story_calendar_dates(story_id, event_date, label) VALUES(?,?,?)"
            held.executemany(q_c, [(st_id, d, lbl) for d, lbl in cur.calendar_dates])
            topics.match_story(held, st_id)

        out = store.add_story(db, sid, ent, now, on_new=hook)
        new, folded = new + (out == "new"), folded + (out == "duplicate")
    return new, folded


def import_email_bytes(
    db: sqlite3.Connection,
    source_id: int,
    payload: bytes | EmailPayload,
    now: datetime,
    *,
    transport: str = "http",
) -> EmailImportOutcome:
    """Validate, sanitize, and atomically import an import_envelope/1 payload."""
    norm = "http" if transport == "api" else transport
    if norm not in _TRANSPORTS:
        raise StoreError(f"invalid email ingest transport {transport!r}")
    raw = payload.raw if isinstance(payload, EmailPayload) else payload
    fname = payload.filename if isinstance(payload, EmailPayload) else None
    source, domain = _require_source(db, source_id)
    try:
        if len(raw) > EMAIL_MAX_BYTES:
            raise sanitize.QuarantineError("REJECT_OVERSIZE_ENVELOPE")
        if not raw:
            msg = bool(fname and fname.lower().endswith(".msg"))
            raise sanitize.QuarantineError(
                "REJECT_BINARY_MSG" if msg else "REJECT_MALFORMED_ENVELOPE"
            )
        try:
            ex = bool(source["shared_excerpt_permitted"])
            parsed = email_parsers.parse_vendor_envelope(
                raw, expected_domain=domain, filename=fname, shared_excerpt_permitted=ex
            )
        except sanitize.QuarantineError:
            raise
        except ValueError as exc:
            raise sanitize.QuarantineError("REJECT_MALFORMED_ENVELOPE") from exc
        with store._write_transaction(db):
            new, folded = _store_stories(db, source_id, parsed, domain, now)
            check = Check(now, True, f"{new} new (imported)", None, None, new)
            store.record_check(db, source_id, check)
            aud = EmailAudit(source_id, norm, "IMPORTED", max(len(parsed), 1), now)
            store.record_email_ingest_audit(db, aud)
            return EmailImportOutcome(check, new, folded, len(parsed))
    except sanitize.QuarantineError as err:
        audit_fail(db, source_id, err.reason_code, now, norm)
        raise


_WATCH_EXPORTS = frozenset({"DropDirWatcher", "WatcherOutcome", "watch_drop_dir_once"})


def __getattr__(name: str) -> object:
    if name in _WATCH_EXPORTS:
        from deploy_workflow.signal import email_watch

        val = getattr(email_watch, name)
        globals()[name] = val
        return val
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
