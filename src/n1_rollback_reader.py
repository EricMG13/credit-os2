"""Read the bundled release's revocation surfaces in a quiesced store copy."""

import json
import sqlite3
from collections.abc import Iterator, Mapping
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

type _Entry = int | str | tuple[int, str] | datetime
type _Query = tuple[str, str]
type _OptionalQuery = tuple[str, str, tuple[str, ...]]

_HOST = "host_private.db"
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
        (
            "signal.db",
            (
                "SELECT 1 FROM sources WHERE CAST(id AS TEXT) = ?"
                " AND (state = 'approved' OR ai_permitted = 1 OR shared_excerpt_permitted = 1)"
            ),
        ),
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
    if issuer[:3].casefold() == "id:":
        return issuer[3:].casefold()
    if issuer[:5].casefold() == "name:":
        return "name:" + issuer[5:].casefold()
    return issuer if ":" in issuer else issuer.casefold()


def _strip_id_prefix(issuer: str) -> str:
    return issuer[3:] if issuer[:3].casefold() == "id:" else issuer


def _issuer_keys(issuer: str) -> set[str]:
    # The verifier expects the same keys emitted by external_authority._issuer_grants.
    return {_strip_id_prefix(issuer), _canonical_issuer_key(issuer)}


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


def _has_issuer_grant(stores: Path, actor: int, issuer: str) -> bool:
    canonical = _canonical_issuer_key(issuer)
    raw_revoked = _strip_id_prefix(issuer)
    with closing(_open(stores, _HOST)) as db:
        rows = db.execute("SELECT issuer_id FROM deal_entitlements WHERE user_id = ?", (actor,))
        return any(
            isinstance(stored, str)
            and (
                _canonical_issuer_key(stored) == canonical
                or stored == issuer
                or _strip_id_prefix(stored) == raw_revoked
            )
            for (stored,) in rows
        )


def _contains_older(stores: Path, query: _Query, cutoff: datetime) -> bool:
    name, sql = query
    with closing(_open(stores, name)) as db:
        return any(datetime.fromisoformat(stamp) < cutoff for (stamp,) in db.execute(sql))


def _params(entry: _Entry) -> tuple[int | str, ...]:
    if isinstance(entry, tuple):
        return entry
    if isinstance(entry, (int, str)):
        return (entry,)
    raise TypeError("A row revocation requires an identifier")


def _outcomes(stores: Path, authority: Mapping[str, object]) -> Iterator[tuple[str, _Entry, bool]]:
    for field, queries in _MATCHES.items():
        for entry in _entries(field, authority.get(field, [])):
            if field == "revoked_grants" and isinstance(entry, tuple):
                yield field, entry, _has_issuer_grant(stores, *entry)
            else:
                params = _params(entry)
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
