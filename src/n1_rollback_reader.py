"""Read the bundled release's revocation surfaces in a quiesced store copy."""

import json
import re
import sqlite3
from collections.abc import Iterator, Mapping
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

type _Entry = int | str | tuple[int, str] | datetime
type _Query = tuple[str, str]
type _OptionalQuery = tuple[str, str, tuple[str, ...]]

_HOST = "host_private.db"
_OFFSET_SUFFIX = re.compile(
    r"(?:[Zz]|[+-](?:[01][0-9]|2[0-3])(?:(?::[0-5][0-9]){1,2}|(?:[0-5][0-9]){1,2})?)\Z"
)
_SUB_MICROSECOND = re.compile(r"[.,][0-9]{6}[0-9]*[1-9]")
_SIGNAL_AI_QUERIES = {
    "issuer_story_ai": (
        "SELECT 1 FROM issuer_story_ai WHERE story_id IN"
        " (SELECT id FROM stories WHERE source_id = ?)"
    ),
    "story_ai": (
        "SELECT 1 FROM story_ai WHERE story_id IN (SELECT id FROM stories WHERE source_id = ?)"
    ),
    "story_ai_tries": (
        "SELECT 1 FROM story_ai_tries WHERE story_id IN"
        " (SELECT id FROM stories WHERE source_id = ?)"
    ),
}
_TOPIC_LINKS = """SELECT l.story_id, t.keywords FROM topic_stories l
    JOIN stories s ON s.id = l.story_id JOIN topics t ON t.id = l.topic_id
    WHERE s.source_id = ?"""
_THREAD_TOPIC_LINKS = """SELECT th.story_id, t.keywords FROM threads th
    JOIN stories s ON s.id = th.story_id JOIN topics t ON t.id = th.topic_id
    WHERE CAST(s.source_id AS TEXT) = ? AND th.topic_id IS NOT NULL"""
_ISSUER_LINKS = """SELECT l.story_id, i.aliases, i.name FROM issuer_stories l
    JOIN stories s ON s.id = l.story_id JOIN issuers i ON i.id = l.issuer_id
    WHERE s.source_id = ?"""
_DISABLED_CHECKS = (
    ("accounts.db", "SELECT 1 FROM accounts WHERE id = ? AND disabled = 0"),
    ("accounts.db", "SELECT 1 FROM sessions WHERE account_id = ?"),
    ("accounts.db", "SELECT 1 FROM invites WHERE account_id = ?", ("invites",)),
    (
        "accounts.db",
        (
            "SELECT 1 FROM sign_in_attempts WHERE bucket IN"
            " (SELECT 'p:dev:' || token_hash FROM devices WHERE account_id = ?)"
        ),
        ("devices", "sign_in_attempts"),
    ),
    ("accounts.db", "SELECT 1 FROM devices WHERE account_id = ?", ("devices",)),
    (_HOST, "SELECT 1 FROM deal_entitlements WHERE user_id = ?"),
    (_HOST, "SELECT 1 FROM user_feature_grants WHERE user_id = ? AND enabled = 1"),
    (_HOST, "SELECT 1 FROM desk_roster WHERE account_id = ? AND status = 'active'"),
)
_MATCHES: dict[str, tuple[_Query | _OptionalQuery, ...]] = {
    "revoked_grants": (),
    "revoked_feature_grants": (
        (
            _HOST,
            "SELECT 1 FROM user_feature_grants WHERE user_id = ? AND feature = ? AND enabled = 1",
        ),
    ),
    "revoked_desk_memberships": (
        (
            _HOST,
            "SELECT 1 FROM desk_roster WHERE account_id = ? AND desk_id = ? AND status = 'active'",
        ),
        (
            _HOST,
            (
                "SELECT 1 FROM app_shares WHERE (owner_id = ?1 OR recipient_id = ?1)"
                " AND desk_id = ?2 AND status = 'active'"
            ),
        ),
    ),
    "suspended_connectors": (
        (
            _HOST,
            (
                "SELECT 1 FROM connector_state WHERE connector_id = ?"
                " AND status NOT IN ('suspended', 'retired')"
            ),
        ),
    ),
    "withdrawn_notes": (
        (
            "iq.db",
            (
                "SELECT 1 FROM research_notes WHERE CAST(idea_id AS TEXT) = ?"
                " AND status != 'withdrawn'"
            ),
        ),
        (_HOST, "SELECT 1 FROM fts_notes WHERE CAST(note_id AS TEXT) = ?"),
    ),
    "revoked_signal_sources": (
        ("shared_catalog.db", "SELECT 1 FROM fts_signal WHERE CAST(source_id AS TEXT) = ?"),
    ),
    "disabled_accounts": (
        *_DISABLED_CHECKS,
        (
            _HOST,
            (
                "SELECT 1 FROM app_shares WHERE (owner_id = ?1 OR recipient_id = ?1)"
                " AND status = 'active'"
            ),
        ),
    ),
}
_CUTOFFS: dict[str, tuple[_Query, ...]] = {
    "invalidated_sessions_before": (("accounts.db", "SELECT created_at FROM sessions"),),
    "invalidated_previews_before": (
        (_HOST, "SELECT updated_at FROM app_screen_refs WHERE projection_state != 'invalidated'"),
        ("screens.db", "SELECT updated_at FROM screen_app_refs"),
    ),
}
_PAIR_KEYS = {
    "revoked_grants": "issuer_id",
    "revoked_feature_grants": "feature",
    "revoked_desk_memberships": "desk_id",
}


def _canonical_issuer_key(issuer: str) -> str:
    rest = _strip_id_prefix(issuer)
    if rest[:5].casefold() == "name:":
        return "name:" + rest[5:].casefold()
    return rest if ":" in rest else rest.casefold()


def _strip_id_prefix(issuer: str) -> str:
    issuer = issuer.strip()
    return issuer[3:].strip() if issuer[:3].casefold() == "id:" else issuer


def _issuer_keys(issuer: str) -> set[str]:
    # The verifier expects the same keys emitted by external_authority._issuer_grants.
    rest = _strip_id_prefix(issuer)
    if not rest or rest[:3].casefold() == "id:":
        raise ValueError("Invalid revoked issuer identifier.")
    return {rest, _canonical_issuer_key(issuer)}


def _entries(field: str, raw: object) -> Iterator[_Entry]:
    if not isinstance(raw, list):
        raise TypeError("Expected a list of revocations")
    for entry in raw:
        if key := _PAIR_KEYS.get(field):
            actor, value = entry["actor_id"], entry[key]
            if field == "revoked_grants":
                yield from ((actor, issuer) for issuer in _issuer_keys(value))
            else:
                yield actor, value.casefold() if field == "revoked_feature_grants" else value
        else:
            yield str(entry) if field == "withdrawn_notes" else entry


def _open(stores: Path, name: str) -> sqlite3.Connection:
    return sqlite3.connect((stores / name).as_uri() + "?mode=ro", uri=True)


def _accessible(
    stores: Path, query: _Query | _OptionalQuery, params: tuple[int | str, ...]
) -> bool:
    name, sql = query[0], query[1]
    with closing(_open(stores, name)) as db:
        if len(query) == 3:
            tables = {name for (name,) in db.execute("SELECT name FROM sqlite_schema")}
            if not tables.issuperset(query[2]):
                return False
        return db.execute(sql, params).fetchone() is not None


def _title_link(db: sqlite3.Connection, link: tuple[int, str] | tuple[int, str, str]) -> bool:
    story = link[0]
    labels: object = json.loads(link[1])
    if not isinstance(labels, list) or any(not isinstance(label, str) for label in labels):
        raise ValueError("Invalid Signal link metadata.")
    if len(link) == 3:
        labels = [link[2], *labels]
    phrases = ['"' + label.replace("\x00", " ").replace('"', '""') + '"' for label in labels]
    if not phrases:
        return False
    query = "{title} : (" + " OR ".join(phrases) + ")"
    sql = "SELECT 1 FROM stories_fts WHERE stories_fts MATCH ? AND rowid = ?"
    return db.execute(sql, (query, story)).fetchone() is not None


def _signal_links_retained(
    db: sqlite3.Connection, tables: set[str], source_id: int, kind: str
) -> bool:
    links = []
    if {"topic_stories", "topics"} <= tables:
        links.append(_TOPIC_LINKS)
    if {"threads", "topics"} <= tables:
        links.append(_THREAD_TOPIC_LINKS)
    if kind != "filing" and {"issuer_stories", "issuers"} <= tables:
        links.append(_ISSUER_LINKS)
    return any(
        "stories_fts" not in tables or not _title_link(db, link)
        for sql in links
        for link in db.execute(sql, (str(source_id),))
    )


def _signal_accessible(stores: Path, source: int | str) -> bool:
    sources = """SELECT id, kind, state = 'approved' OR ai_permitted = 1
                 OR shared_excerpt_permitted = 1 FROM sources WHERE CAST(id AS TEXT) = ?"""
    with closing(_open(stores, "signal.db")) as db:
        row = db.execute(sources, (str(source),)).fetchone()
        if row is None:
            return False
        source_id, kind, allowed = row
        if allowed:
            return True
        tables = {name for (name,) in db.execute("SELECT name FROM sqlite_schema")}
        if "stories" not in tables:
            return False
        excerpts = "SELECT 1 FROM stories WHERE source_id = ? AND summary IS NOT ''"
        if db.execute(excerpts, (source_id,)).fetchone() is not None:
            return True
        for table, sql in _SIGNAL_AI_QUERIES.items():
            if table in tables and db.execute(sql, (source_id,)).fetchone() is not None:
                return True
        return _signal_links_retained(db, tables, source_id, kind)


def _has_issuer_grant(stores: Path, actor: int, issuer: str) -> bool:
    canonical = _canonical_issuer_key(issuer)
    with closing(_open(stores, _HOST)) as db:
        rows = db.execute("SELECT issuer_id FROM deal_entitlements WHERE user_id = ?", (actor,))
        return any(
            isinstance(stored, str) and _canonical_issuer_key(stored) == canonical
            for (stored,) in rows
        )


def _timestamp(value: str) -> datetime:
    if _OFFSET_SUFFIX.search(value) is None or _SUB_MICROSECOND.search(value) is not None:
        raise ValueError("Expected an exact, timezone-aware timestamp.")
    stamp = datetime.fromisoformat(value[:-1] + "Z" if value.endswith("z") else value)
    if stamp.utcoffset() is None:
        raise ValueError("Expected a timezone-aware timestamp.")
    return stamp.astimezone(UTC)


def _contains_older(stores: Path, query: _Query, cutoff: datetime) -> bool:
    name, sql = query
    with closing(_open(stores, name)) as db:
        return any(_timestamp(stamp) < cutoff for (stamp,) in db.execute(sql))


def _params(entry: _Entry) -> tuple[int | str, ...]:
    if isinstance(entry, tuple):
        return entry
    if isinstance(entry, (int, str)):
        return (entry,)
    raise TypeError("A row revocation requires an identifier")


def _row_accessible(
    stores: Path, field: str, entry: _Entry, queries: tuple[_Query | _OptionalQuery, ...]
) -> bool:
    if field == "revoked_grants" and isinstance(entry, tuple):
        return _has_issuer_grant(stores, *entry)
    if (
        field == "revoked_signal_sources"
        and isinstance(entry, (int, str))
        and _signal_accessible(stores, entry)
    ):
        return True
    return any(_accessible(stores, query, _params(entry)) for query in queries)


def _outcomes(stores: Path, authority: Mapping[str, object]) -> Iterator[tuple[str, _Entry, bool]]:
    for field, queries in _MATCHES.items():
        for entry in _entries(field, authority.get(field, [])):
            yield field, entry, _row_accessible(stores, field, entry, queries)
    for field, queries in _CUTOFFS.items():
        stamp = authority.get(field)
        if isinstance(stamp, str):
            cutoff = _timestamp(stamp)
            yield field, cutoff, any(_contains_older(stores, query, cutoff) for query in queries)


def probe_revocations(stores_dir: Path, authority: Mapping[str, object]) -> dict[str, str]:
    """Report whether each validated authority entry still has a readable row."""
    outcomes: dict[str, str] = {}
    for field, entry, allowed in _outcomes(stores_dir, authority):
        payload = entry.isoformat() if isinstance(entry, datetime) else entry
        key = f"{field}:{json.dumps(payload, separators=(',', ':'))}"
        outcomes[key] = "allowed" if allowed else "denied"
    return outcomes
