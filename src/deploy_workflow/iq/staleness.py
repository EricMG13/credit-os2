"""Flag published Research Notes when a licensed Signal story reports a spread move."""

import json
import logging
import re
import sqlite3
from collections import defaultdict
from collections.abc import Iterator
from contextlib import closing
from datetime import datetime
from decimal import Context, Decimal, InvalidOperation, localcontext
from math import isfinite
from pathlib import Path
from typing import Final

from deploy_workflow.accounts.store import utc_text
from deploy_workflow.signal import ai_ledger, store

THRESHOLD_KEY: Final = "signal.staleness_threshold_bps"
_DEFAULT_THRESHOLD = Decimal("25.0")
_LOGGER = logging.getLogger(__name__)
_LEVEL = r"[+\u2212-]?[0-9]{1,12}(?:\.[0-9]{1,8})?"
_MOVE = re.compile(
    rf"(?<![\w.,+\u2212-])({_LEVEL})\s*(?:bps\s*)?(?:->|\u2192)\s*({_LEVEL})\s*bps\b",
    re.IGNORECASE,
)
_PUBLISHED_ISSUERS = """
    SELECT DISTINCT note.idea_id, issuer.value, v.created_at
    FROM research_notes note
    JOIN thesis_versions v ON v.id = (
        SELECT id FROM thesis_versions WHERE idea_id = note.idea_id ORDER BY n DESC LIMIT 1
    )
    JOIN json_each(v.issuers) issuer
    WHERE note.status = 'published' AND json_type(v.issuers) = 'array' AND issuer.type = 'text'
"""
# Mirror Signal's host projection. A title-only vendor story cannot supply a move.
_LICENSED_STORIES = """
    SELECT s.id, i.library_key, s.summary, s.published_at
    FROM stories s JOIN sources src ON src.id = s.source_id
    JOIN issuer_stories link ON link.story_id = s.id
    JOIN issuers i ON i.id = link.issuer_id
    WHERE src.state = 'approved' AND src.kind != 'market'
      AND (src.kind != 'vendor_email'
           OR (src.shared_excerpt_permitted = 1 AND src.ai_permitted = 1))
      AND i.library_key IN (SELECT value FROM json_each(?))
    ORDER BY s.id, i.library_key
"""
# The same event may already exist under either issuer alias.
_INSERT_EVENT = """
    INSERT INTO stale_note_events
        (note_id, issuer_id, trigger_kind, source_ref, delta_bps, detected_at)
    SELECT :note_id, :issuer, 'signal', :source, :delta, :at
    WHERE NOT EXISTS (
        SELECT 1 FROM stale_note_events
        WHERE note_id = :note_id AND issuer_id IN (:bare, 'id:' || :bare)
          AND trigger_kind = 'signal' AND source_ref = :source
    )
"""


def _threshold(host_db: sqlite3.Connection) -> Decimal:
    row = host_db.execute(
        "SELECT value_json FROM adm_settings WHERE key = ?", (THRESHOLD_KEY,)
    ).fetchone()
    if row is None:
        return _DEFAULT_THRESHOLD
    try:
        value = Decimal(row[0])
    except (TypeError, InvalidOperation):
        raise ValueError("Invalid Signal staleness threshold") from None
    if not value.is_finite() or value <= 0:
        raise ValueError("Invalid Signal staleness threshold")
    return value


def _spread_delta(summary: str) -> Decimal | None:
    moves = _MOVE.finditer(summary)
    found = next(moves, None)
    if found is None or next(moves, None) is not None:
        return None
    before, after = (Decimal(level.replace("\u2212", "-")) for level in found.groups())
    with localcontext(Context(prec=38)):
        return after - before


def _aware_timestamp(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        instant = datetime.fromisoformat(value)
    except ValueError:
        return None
    return instant if instant.tzinfo is not None else None


def _events(
    signal_db: sqlite3.Connection,
    notes: dict[str, dict[tuple[int, datetime], str]],
    threshold: Decimal,
    at: str,
) -> Iterator[dict[str, str | float]]:
    store_id = ai_ledger.store_id(signal_db)
    keys = [key for canonical in notes for key in (canonical, f"id:{canonical}")]
    stories = signal_db.execute(_LICENSED_STORIES, (json.dumps(keys),))
    for story_id, issuer, summary, published_at in stories:
        canonical = issuer.removeprefix("id:")
        story_at = _aware_timestamp(published_at)
        if story_at is None:
            continue
        delta = _spread_delta(summary)
        if delta is None or delta.copy_abs() <= threshold:
            continue
        for (note_id, note_created_at), note_issuer in notes.get(canonical, {}).items():
            if story_at < note_created_at:
                continue
            yield {
                "note_id": str(note_id),
                "issuer": note_issuer,
                "bare": canonical,
                "source": f"signal:{store_id}:{story_id}",
                "delta": float(delta),
                "at": at,
            }


def scan(
    signal_root: Path, iq_db: sqlite3.Connection, host_db: sqlite3.Connection, *, now: datetime
) -> None:
    """Record each licensed spread move at or after the published Note version's creation."""
    if iq_db.in_transaction or host_db.in_transaction:
        raise ValueError("Signal staleness scan requires idle IQ and host connections")
    at = utc_text(now)
    notes: dict[str, dict[tuple[int, datetime], str]] = defaultdict(dict)
    for note_id, issuer, created_at in iq_db.execute(_PUBLISHED_ISSUERS):
        note_created_at = _aware_timestamp(created_at)
        if note_created_at is not None:
            canonical = issuer.removeprefix("id:")
            if not canonical:
                continue
            issuer_by_note = notes[canonical]
            note_key = (note_id, note_created_at)
            if note_key not in issuer_by_note or issuer == canonical:
                issuer_by_note[note_key] = issuer
    if not notes:
        return

    with closing(store.open_db(signal_root, read_only=True)) as signal_db:
        # Serialize the existence check and insertion across scans without a schema change.
        host_db.execute("BEGIN IMMEDIATE")
        with host_db:
            try:
                threshold = _threshold(host_db)
            except ValueError as error:
                _LOGGER.warning("%s", error)
                return
            host_db.executemany(_INSERT_EVENT, _events(signal_db, notes, threshold, at))


def review_badge(host_db: sqlite3.Connection, note_id: int | str) -> str | None:
    """Return the most recent unacknowledged spread move for an authorized Note caller."""
    row = host_db.execute(
        """SELECT delta_bps FROM stale_note_events
           WHERE note_id = ? AND acknowledged_at IS NULL AND delta_bps IS NOT NULL
           ORDER BY detected_at DESC, id DESC LIMIT 1""",
        (str(note_id),),
    ).fetchone()
    if row is None or not isinstance(row[0], (float, int)) or not isfinite(row[0]):
        return None
    delta = f"{row[0]:+}".removesuffix(".0")
    return f"Review suggested ({delta} bps)"
