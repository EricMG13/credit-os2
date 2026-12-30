"""Read the bundled release's revocation surfaces in a quiesced store copy."""

import json
import sqlite3
from collections.abc import Iterator, Mapping
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

type _Entry = int | str | tuple[int, str] | datetime
type _Query = tuple[str, str]

_HOST = "host_private.db"
_DISABLED_CHECKS = (
    ("accounts.db", "SELECT 1 FROM accounts WHERE id = ? AND disabled = 0"),
    ("accounts.db", "SELECT 1 FROM sessions WHERE account_id = ?"),
    (_HOST, "SELECT 1 FROM deal_entitlements WHERE user_id = ?"),
    (_HOST, "SELECT 1 FROM user_feature_grants WHERE user_id = ? AND enabled = 1"),
    (_HOST, "SELECT 1 FROM desk_roster WHERE account_id = ? AND status = 'active'"),
)
_MATCHES: dict[str, tuple[_Query, ...]] = {
    "revoked_grants": (
        (_HOST, "SELECT 1 FROM deal_entitlements WHERE issuer_id IN (?, ?) AND user_id = ?"),
    ),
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


def _issuer_keys(issuer: str) -> set[str]:
    prefix = issuer[:3].casefold()
    original = issuer[3:] if prefix == "id:" else issuer
    if prefix == "id:" or ":" not in issuer or issuer[:5].casefold() == "name:":
        return {original, original.casefold()}
    return {original}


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


def _accessible(stores: Path, query: _Query, params: tuple[int | str, ...]) -> bool:
    name, sql = query
    with closing(_open(stores, name)) as db:
        return db.execute(sql, params).fetchone() is not None


def _contains_older(stores: Path, query: _Query, cutoff: datetime) -> bool:
    name, sql = query
    with closing(_open(stores, name)) as db:
        return any(datetime.fromisoformat(stamp) < cutoff for (stamp,) in db.execute(sql))


def _params(field: str, entry: _Entry) -> tuple[int | str, ...]:
    if isinstance(entry, tuple):
        actor, key = entry
        return (key, f"id:{key}", actor) if field == "revoked_grants" else entry
    if isinstance(entry, (int, str)):
        return (entry,)
    raise ValueError("A row revocation requires an identifier")


def _outcomes(stores: Path, authority: Mapping[str, object]) -> Iterator[tuple[str, _Entry, bool]]:
    for field, queries in _MATCHES.items():
        for entry in _entries(field, authority.get(field, [])):
            params = _params(field, entry)
            yield field, entry, any(_accessible(stores, query, params) for query in queries)
    for field, queries in _CUTOFFS.items():
        stamp = authority.get(field)
        if isinstance(stamp, str):
            text = stamp[:-1] + "Z" if stamp.endswith("z") else stamp
            cutoff = datetime.fromisoformat(text).astimezone(UTC)
            yield field, cutoff, any(_contains_older(stores, query, cutoff) for query in queries)


def probe_revocations(stores_dir: Path, authority: Mapping[str, object]) -> dict[str, str]:
    """Report whether each validated authority entry still has a readable row."""
    outcomes: dict[str, str] = {}
    for field, entry, allowed in _outcomes(stores_dir, authority):
        payload = entry.isoformat() if isinstance(entry, datetime) else entry
        key = f"{field}:{json.dumps(payload, separators=(',', ':'))}"
        outcomes[key] = "allowed" if allowed else "denied"
    return outcomes
