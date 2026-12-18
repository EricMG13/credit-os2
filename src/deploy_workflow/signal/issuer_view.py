"""The issuer parts of the snapshot's format 2 (``GET /api/snapshot?format=2``): the issuer
channels, Settings' issuer list and filing line, and each story's issuers.

    channels.issuers   [{id, name, count, followed}]      by name, A to Z
    settings.issuers   [{id, name, aliases, cik, libraryKey, source: {id, state, note} | null}]
    settings.filings   {contactSet, note}

`count` is the issuer's story count as text (null for a viewer with no account, and null beside a
view the size bound left empty, as a topic's). `source` is the issuer's filing source while it has a
CIK: its state word and one sentence on what Signal does with it. The owner's contact string is
never delivered: `contactSet` says only whether one is set. Every read runs in the caller's read
transaction.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

from deploy_workflow.signal import filings, ingest, issuers
from deploy_workflow.signal.identity import User
from deploy_workflow.signal.store import FILING, VENDOR_EMAIL
from deploy_workflow.signal.texts import ago

Json = dict[str, Any]

_STATE = {"approved": "Approved", "paused": "Paused", "proposed": "Proposed"}
PROPOSED = "Proposed. Nothing is fetched until the owner approves it on the command line."
PAUSED = "Paused. Nothing is fetched until the owner approves it again on the command line."
NO_CONTACT = "Approved, but not fetched: the owner has not set the contact the SEC asks for."


def _rows(
    db: sqlite3.Connection, user_name: str, condition: str | None = None
) -> list[sqlite3.Row]:
    """The issuers with their story counts; `condition` (over a story row `s`, the reading's, as
    for a topic's count) leaves out stories not delivered, e.g. a paused vendor email's."""
    kept = "" if condition is None else f" AND {condition}"
    rows = db.execute(
        "SELECT i.id, i.name,"
        " EXISTS(SELECT 1 FROM issuer_follows f WHERE f.issuer_id = i.id AND f.user_name = ?)"
        "  AS following,"
        " (SELECT COUNT(*) FROM issuer_stories l JOIN stories s ON s.id = l.story_id"
        f"  WHERE l.issuer_id = i.id{kept}) AS stories"
        " FROM issuers i",
        (user_name,),
    ).fetchall()
    return sorted(rows, key=lambda row: (str(row["name"]).casefold(), int(row["id"])))


def channels(db: sqlite3.Connection, user: User | None, condition: str | None = None) -> list[Json]:
    """``channels.issuers`` for `user` (None: no authenticated account); `condition` as ``_rows``."""
    named = user is not None
    return [
        {
            "id": str(row["id"]),
            "name": row["name"],
            "count": str(row["stories"]) if named else None,
            "followed": named and bool(row["following"]),
        }
        for row in _rows(db, user.name if user is not None else "", condition)
    ]


def _note(row: sqlite3.Row, health: ingest.Health, contact: bool, now: datetime) -> str:
    if row["state"] == "proposed":
        return PROPOSED
    if row["state"] == "paused":
        return PAUSED
    if not contact:
        return NO_CONTACT
    if health.state == "failing":
        return f"Approved. The last check failed: {health.reason}"
    if health.last_check is None:
        return "Approved. Not checked yet."
    return f"Approved. Checked {ago(health.last_check, now)}."


def settings(
    db: sqlite3.Connection,
    checked: Mapping[int, tuple[sqlite3.Row, ingest.Health]],
    now: datetime,
) -> list[Json]:
    """``settings.issuers``: every issuer by name; `checked` holds each source with its health."""
    contact = filings.contact(db) is not None
    listed = []
    for one in issuers.every(db):
        source = None
        if one.source_id is not None and one.source_id in checked:
            row, health = checked[one.source_id]
            source = {
                "id": str(one.source_id),
                "state": _STATE[row["state"]],
                "note": _note(row, health, contact, now),
            }
        listed.append(
            {
                "id": str(one.id),
                "name": one.name,
                "aliases": list(one.aliases),
                "cik": one.cik,
                "libraryKey": one.library_key,
                "source": source,
            }
        )
    return listed


def filings_line(db: sqlite3.Connection) -> Json:
    """``settings.filings``: whether the owner's contact is set, and what that means."""
    held = filings.contact(db) is not None
    return {"contactSet": held, "note": filings.WITH_CONTACT if held else filings.NO_CONTACT}


NEWS_DAYS = 7
NEWS_LATEST = 3
RATING_ACTION = "rating action"  # the AI pass's story kind (story_ai.kind)
SCENE = "main"


def _story_rows(db: sqlite3.Connection, issuer_id: int, until: str) -> list[sqlite3.Row]:
    """The issuer's stories published up to `until`, newest first. `kind` is the AI pass's kind
    where it wrote one and AI is permitted on the source, else "rating action" for a ratings
    source, else the source's own kind; `filing` says the source is a filing source. Only approved
    non-vendor sources are exposed."""
    return db.execute(
        "SELECT s.id, s.title, s.published_at,"
        " COALESCE(CASE WHEN a.outcome = 'written' AND src.ai_permitted = 1 THEN a.kind END,"
        " CASE WHEN src.kind = 'ratings' THEN ? END, src.kind) AS kind,"
        " (src.kind = ?) AS filing"
        " FROM issuer_stories l JOIN stories s ON s.id = l.story_id"
        " JOIN sources src ON src.id = s.source_id"
        " LEFT JOIN story_ai a ON a.story_id = s.id"
        " WHERE l.issuer_id = ? AND s.published_at <= ?"
        " AND src.state = 'approved' AND src.kind != ?"
        " ORDER BY s.published_at DESC, s.id DESC",
        (RATING_ACTION, FILING, issuer_id, until, VENDOR_EMAIL),
    ).fetchall()


def _drawn(chosen: Sequence[sqlite3.Row]) -> list[Json]:
    return [
        {
            "headline": str(row["title"]),
            "date": str(row["published_at"]),
            "kind": str(row["kind"]),
            "id": int(row["id"]),
        }
        for row in chosen
    ]


def news_by_library_key(
    db: sqlite3.Connection,
    now: datetime,
    library: Sequence[issuers.LibraryIssuer] = (),
) -> dict[str, Json]:
    """Coverage's News per Library issuer: ``{library_key: {count7d, flag, latest, stories,
    channel}}``. An issuer reaches a Library key by ``issuers.link_key`` (an explicit key, else the
    automatic link through `library`); one with no linked Signal issuer is absent, never
    ``count7d: 0``; a linked one with no stories reads ``count7d: 0``. ``count7d`` is the stories
    published in the seven days up to `now`; ``flag`` is "rating action" when one of them is of
    that kind (the AI pass's), else "filing" when one came from the issuer's filing source, else
    None; ``latest`` and the three ``stories`` ({headline, date, kind, id}) are the newest up to
    `now`, whatever their age; ``recent`` is every story of the seven days (the same four fields,
    newest first), which a screen's notification compares by id; ``channel`` is the issuer's page
    in the hash router (``#/signal/main/issuer/<id>``). Several Signal issuers
    linked to one key are merged by story id (the channel is the first by name)."""
    now = now.astimezone(UTC)
    until = now.isoformat()
    since = (now - timedelta(days=NEWS_DAYS)).isoformat()
    held: dict[str, dict[int, sqlite3.Row]] = {}
    channel: dict[str, str] = {}
    for one in issuers.every(db):
        key = issuers.link_key(one, library)
        if key is None:
            continue
        stories = held.setdefault(key, {})
        channel.setdefault(key, f"#/signal/{SCENE}/issuer/{one.id}")
        for row in _story_rows(db, one.id, until):
            stories.setdefault(int(row["id"]), row)
    found: dict[str, Json] = {}
    for key, stories in held.items():
        rows = sorted(
            stories.values(), key=lambda r: (str(r["published_at"]), int(r["id"])), reverse=True
        )
        recent = [row for row in rows if str(row["published_at"]) >= since]
        flag = (
            RATING_ACTION
            if any(row["kind"] == RATING_ACTION for row in recent)
            else "filing"
            if any(row["filing"] for row in recent)
            else None
        )
        listed = _drawn(rows[:NEWS_LATEST])
        found[key] = {
            "count7d": len(recent),
            "flag": flag,
            "latest": {"headline": listed[0]["headline"], "date": listed[0]["date"]}
            if listed
            else None,
            "stories": listed,
            "recent": _drawn(recent),
            "channel": channel[key],
        }
    return found
