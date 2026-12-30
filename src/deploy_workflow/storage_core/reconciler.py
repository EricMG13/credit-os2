"""Discard stale projections after an authority transition or isolated restore."""

import sqlite3
from collections.abc import Callable, Iterator, Mapping
from contextlib import closing
from datetime import datetime
from pathlib import Path

from . import _check_database_paths, _checked_local_folder
from .external_authority import Authority, AuthorityUnavailableError, is_reconciliation_complete
from .fact_publisher import (
    _authority_db,
    _catalog_db,
    _is_model,
    _LiveRuns,
    _note_is_current,
    _signal_is_current,
)
from .host_private import purge_iq_retention
from .protocols import StoreError, TrustZone
from .publications import derived_idea_state

_RUN_SQL = {
    "host_private": (
        "SELECT rowid, issuer_id, run_folder, run_digest, module, lifecycle FROM private_lib_facts",
        "DELETE FROM private_lib_facts WHERE rowid = ?",
        "SELECT rowid, issuer_id, run_folder, run_digest FROM fts_private_passages",
        "DELETE FROM fts_private_passages WHERE rowid = ?",
    ),
    "shared_catalog": (
        "SELECT rowid, issuer_id, run_folder, run_digest, module, lifecycle FROM public_lib_facts",
        "DELETE FROM public_lib_facts WHERE rowid = ?",
        "SELECT rowid, issuer_id, run_folder, run_digest FROM fts_public_passages",
        "DELETE FROM fts_public_passages WHERE rowid = ?",
    ),
}
_ROSTER_REVISION_PROBES = {
    "desk_roster": "SELECT 1 FROM desk_roster LIMIT 1",
    "desk_roster_audit": "SELECT 1 FROM desk_roster_audit LIMIT 1",
    "app_shares": "SELECT 1 FROM app_shares LIMIT 1",
    "app_desk_defaults": "SELECT 1 FROM app_desk_defaults LIMIT 1",
}
_UNAVAILABLE = "The library cannot be read right now."


def _purge_search(
    db: sqlite3.Connection,
    files: Mapping[str, Path],
    zone: TrustZone,
    auth: Authority | None = None,
) -> None:
    revoked_sources: frozenset[str] = frozenset()
    if zone == "host_private":
        authority, current = "iq.db", _note_is_current
        select, delete = "SELECT rowid, * FROM fts_notes", "DELETE FROM fts_notes WHERE rowid = ?"
    else:
        authority, current = "signal.db", _signal_is_current
        select = "SELECT rowid, source_id, ai_epoch, excerpt_epoch, kind, excerpt FROM fts_signal"
        delete = "DELETE FROM fts_signal WHERE rowid = ?"
        revoked_sources = auth.revoked_signal_sources if auth is not None else frozenset()
    with closing(_authority_db(files, authority)) as live:
        live.execute("BEGIN")
        stale = [
            (row[0],)
            for row in db.execute(select)
            if (revoked_sources and str(row["source_id"]) in revoked_sources)
            or not current(live, row)
        ]
    db.executemany(delete, stale)


def _purge_run_rows(db: sqlite3.Connection, runs: _LiveRuns, zone: TrustZone) -> None:
    facts, delete_fact, passages, delete_passage = _RUN_SQL[zone]
    stale_facts = [
        (row[0],)
        for row in db.execute(facts)
        if row["lifecycle"] not in ("published", "staged")
        or not runs.allows(row, forecast_sensitive=_is_model(row["module"]))
    ]
    db.executemany(delete_fact, stale_facts)
    stale = [
        (row[0],) for row in db.execute(passages) if not runs.allows(row, forecast_sensitive=True)
    ]
    db.executemany(delete_passage, stale)


def reconcile(
    files: Mapping[str, Path], authority: Authority | None = None, *, restoring: bool = False
) -> None:
    """Recheck current authorities and, on restore, rebind the host to the new generation."""
    if restoring and authority is not None and not is_reconciliation_complete(authority):
        raise AuthorityUnavailableError(_UNAVAILABLE)
    zones: tuple[TrustZone, ...] = ("shared_catalog", "host_private")
    for zone in zones:
        with (
            closing(_catalog_db(files, zone, read_only=False)) as db,
            db,
            closing(_authority_db(files, "library.db")) as library,
        ):
            db.execute("BEGIN IMMEDIATE")
            library.execute("BEGIN")
            if zone == "host_private" and authority is not None:
                _reconcile_restore(db, authority, files=files, restoring=restoring)
            _purge_search(db, files, zone, authority)
            _purge_run_rows(db, _LiveRuns(files, library), zone)


def _older_rows(rows: sqlite3.Cursor, cutoff: datetime) -> Iterator[tuple[object, ...]]:
    for *keys, updated_at in rows:
        try:
            older = datetime.fromisoformat(updated_at) < cutoff
        except (TypeError, ValueError) as error:
            raise AuthorityUnavailableError(_UNAVAILABLE) from error
        if older:
            yield tuple(keys)


def _reconcile_accounts(db: sqlite3.Connection, auth: Authority) -> None:
    db.execute("DELETE FROM sessions WHERE 0")
    disabled = [(actor,) for actor in auth.disabled_accounts]
    db.executemany("UPDATE accounts SET disabled = 1 WHERE id = ?", disabled)
    db.executemany("DELETE FROM sessions WHERE account_id = ?", disabled)
    if disabled:
        query = "SELECT name FROM sqlite_schema WHERE type='table'"
        tables = {name for (name,) in db.execute(query)}
        if "invites" in tables:
            db.executemany("DELETE FROM invites WHERE account_id = ?", disabled)
        if "devices" in tables:
            if "sign_in_attempts" in tables:
                sql = (
                    "DELETE FROM sign_in_attempts WHERE bucket IN"
                    " (SELECT 'p:dev:' || token_hash FROM devices WHERE account_id = ?)"
                )
                db.executemany(sql, disabled)
            db.executemany("DELETE FROM devices WHERE account_id = ?", disabled)
    if (cutoff := auth.invalidated_sessions_before) is not None:
        rows = db.execute("SELECT token_hash, created_at FROM sessions")
        db.executemany("DELETE FROM sessions WHERE token_hash = ?", list(_older_rows(rows, cutoff)))


def _withdraw_notes(db: sqlite3.Connection, auth: Authority) -> None:
    db.execute("UPDATE research_notes SET status = status WHERE 0")
    rows = db.execute("SELECT idea_id FROM research_notes WHERE status != 'withdrawn'")
    stamp = auth.now.isoformat()
    state = derived_idea_state("withdrawn")
    for idea_id in [key for (key,) in rows if str(key) in auth.withdrawn_notes]:
        db.execute(
            "UPDATE research_notes SET status = ?, updated_at = ? WHERE idea_id = ?",
            ("withdrawn", stamp, idea_id),
        )
        db.execute(
            "UPDATE ideas SET state = ?, rev = rev + 1, updated_at = ? WHERE id = ?",
            (state, stamp, idea_id),
        )


def _purge_screen_previews(db: sqlite3.Connection, auth: Authority) -> None:
    if (cutoff := auth.invalidated_previews_before) is not None:
        db.execute("DELETE FROM screen_app_refs WHERE 0")
        rows = db.execute("SELECT screen_id, updated_at FROM screen_app_refs")
        db.executemany(
            "DELETE FROM screen_app_refs WHERE screen_id = ?", list(_older_rows(rows, cutoff))
        )


def _reconcile_store(
    path: Path,
    apply: Callable[[sqlite3.Connection, Authority], None],
    auth: Authority,
) -> None:
    try:
        path = _checked_local_folder(path.parent) / path.name
        _check_database_paths(path)
        with closing(sqlite3.connect(f"{path.as_uri()}?mode=rw", uri=True)) as db, db:
            db.execute("PRAGMA foreign_keys = ON")
            db.execute("BEGIN IMMEDIATE")
            apply(db, auth)
    except (OSError, sqlite3.Error, StoreError, TypeError, ValueError) as error:
        raise AuthorityUnavailableError(_UNAVAILABLE) from error


def _reconcile_source_stores(files: Mapping[str, Path], auth: Authority) -> None:
    required = []
    if auth.disabled_accounts or auth.invalidated_sessions_before is not None:
        required.append(("accounts.db", _reconcile_accounts))
    if auth.withdrawn_notes:
        required.append(("iq.db", _withdraw_notes))
    if auth.invalidated_previews_before is not None:
        required.append(("screens.db", _purge_screen_previews))
    if any(files.get(name) is None for name, _ in required):
        raise AuthorityUnavailableError(_UNAVAILABLE)
    for name, apply in required:
        _reconcile_store(files[name], apply, auth)


def _reconcile_restore(
    db: sqlite3.Connection,
    auth: Authority,
    *,
    files: Mapping[str, Path] | None = None,
    restoring: bool = False,
) -> None:
    previous = db.execute("SELECT generation FROM host_restore_state").fetchone()
    generation = -1 if previous is None else previous[0]
    same_generation = generation == auth.generation
    if auth.generation < generation or (restoring and same_generation):
        raise AuthorityUnavailableError(_UNAVAILABLE)
    _reconcile_source_stores(files or {}, auth)
    db.executemany(
        "DELETE FROM deal_entitlements WHERE user_id = ?"
        " AND (issuer_id = ? OR issuer_id = 'id:' || ?)",
        ((actor, issuer, issuer) for actor, issuer in auth.revoked_grants),
    )
    if not same_generation:
        db.execute("DELETE FROM iq_starter_handles")
        db.execute("DELETE FROM iq_operation_capabilities")
    _reconcile_connector_state(db, auth, same_generation=same_generation)
    _invalidate_host_previews(db, auth)
    _reconcile_app_state(db, auth, same_generation=same_generation)
    _purge_host_revocations(db, auth, same_generation=same_generation)
    purge_iq_retention(db, auth.now)
    sql = "INSERT OR REPLACE INTO host_restore_state VALUES (1, ?, ?)"
    db.execute(sql, (auth.generation, auth.revision))


def _purge_host_revocations(db: sqlite3.Connection, auth: Authority, same_generation: bool) -> None:
    tables = {name for (name,) in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
    disabled = [(actor,) for actor in auth.disabled_accounts]
    db.executemany("DELETE FROM deal_entitlements WHERE user_id = ?", disabled)
    db.executemany("DELETE FROM user_feature_grants WHERE user_id = ?", disabled)
    db.executemany(
        "DELETE FROM user_feature_grants WHERE user_id = ? AND feature = ?",
        auth.revoked_feature_grants,
    )
    _purge_roster_and_shares(db, auth, tables, same_generation)


def _purge_roster_and_shares(
    db: sqlite3.Connection, auth: Authority, tables: set[str], same_generation: bool
) -> None:
    if "desk_roster" in tables:
        revoked = db.executemany(
            "DELETE FROM desk_roster WHERE account_id = ? AND desk_id = ?",
            auth.revoked_desk_memberships,
        ).rowcount
        removed = db.executemany(
            "DELETE FROM desk_roster WHERE account_id = ?",
            ((actor,) for actor in auth.disabled_accounts),
        ).rowcount
        # A generation change already advances the revision in _reconcile_app_state.
        if same_generation and (revoked > 0 or removed > 0) and "schema_meta" in tables:
            _bump_desk_roster_rev(db, tables)
    if "app_shares" in tables:
        updated_at = auth.now.isoformat()
        db.executemany(
            "UPDATE app_shares SET status = 'revoked', revoked_reason = 'account_disabled',"
            " updated_at = ? WHERE (owner_id = ? OR recipient_id = ?) AND status = 'active'",
            ((updated_at, actor, actor) for actor in auth.disabled_accounts),
        )
        sql = """UPDATE app_shares SET status = 'revoked', revoked_reason = 'roster_member_removed',
                 updated_at = ? WHERE desk_id = ? AND status = 'active'
                 AND (owner_id = ? OR recipient_id = ?)"""
        db.executemany(
            sql, ((updated_at, desk, actor, actor) for actor, desk in auth.revoked_desk_memberships)
        )


def _invalidate_host_previews(db: sqlite3.Connection, auth: Authority) -> None:
    if (cutoff := auth.invalidated_previews_before) is None:
        return
    rows = db.execute(
        "SELECT app_id, screen_id, updated_at FROM app_screen_refs"
        " WHERE projection_state != 'invalidated'"
    )
    db.executemany(
        "UPDATE app_screen_refs SET projection_state = 'invalidated', updated_at = ?"
        " WHERE app_id = ? AND screen_id = ?",
        [(auth.now.isoformat(), *keys) for keys in _older_rows(rows, cutoff)],
    )


def _reconcile_connector_state(
    db: sqlite3.Connection, auth: Authority, *, same_generation: bool
) -> None:
    if not db.execute(
        "SELECT 1 FROM sqlite_schema WHERE type = 'table' AND name = 'connector_state'"
    ).fetchone():
        return
    sql = """UPDATE connector_state
             SET status = 'suspended', rev = rev + 1, policy_epoch = policy_epoch + 1,
                 invalidation_seq = invalidation_seq + 1, updated_at = ?
             WHERE connector_id = ? AND status != 'retired'"""
    updated_at = auth.now.isoformat()
    db.executemany(sql, ((updated_at, connector) for connector in auth.suspended_connectors))
    if not same_generation:
        db.execute("UPDATE connector_state SET invalidation_seq = invalidation_seq + 1")


def _reconcile_app_state(db: sqlite3.Connection, auth: Authority, *, same_generation: bool) -> None:
    """Invalidate app access within the caller's restore transaction."""
    if same_generation:
        return
    tables = {
        name
        for (name,) in db.execute(
            "SELECT name FROM sqlite_schema WHERE type = 'table'"
            " AND name IN ('app_state', 'app_screen_refs', 'app_shares', 'app_desk_defaults',"
            " 'desk_roster', 'desk_roster_audit', 'schema_meta')"
        )
    }
    if "schema_meta" in tables and tables & _ROSTER_REVISION_PROBES.keys():
        _bump_desk_roster_rev(db, tables)
    updated_at = (auth.now.isoformat(),)
    if "app_state" in tables:
        db.execute("UPDATE app_state SET invalidation_seq = invalidation_seq + 1")
    if "app_screen_refs" in tables:
        db.execute(
            "UPDATE app_screen_refs SET projection_state = 'invalidated', updated_at = ?",
            updated_at,
        )
    if "app_shares" in tables:
        db.execute(
            "UPDATE app_shares SET status = 'revoked', revoked_reason = 'restore_generation_bump',"
            " updated_at = ? WHERE status = 'active'",
            updated_at,
        )
    if "app_desk_defaults" in tables:
        db.execute(
            "UPDATE app_desk_defaults SET status = 'withdrawn', updated_at = ?"
            " WHERE status = 'active'",
            updated_at,
        )
    if "desk_roster" in tables:
        db.execute(
            "UPDATE desk_roster SET status = 'removed', updated_at = ? WHERE status = 'active'",
            updated_at,
        )


def _bump_desk_roster_rev(db: sqlite3.Connection, tables: set[str]) -> None:
    row = db.execute("SELECT value FROM schema_meta WHERE key = 'desk_roster_rev'").fetchone()
    if row is None and any(
        db.execute(query).fetchone() is not None
        for table, query in _ROSTER_REVISION_PROBES.items()
        if table in tables
    ):
        raise StoreError("Invalid desk roster revision.")
    value = "0" if row is None else row[0]
    if not isinstance(value, str) or not value.isascii() or not value.isdecimal():
        raise StoreError("Invalid desk roster revision.")
    try:
        revision = str(int(value) + 1)
    except ValueError as error:
        raise StoreError("Invalid desk roster revision.") from error
    db.execute(
        "INSERT OR REPLACE INTO schema_meta (key, value) VALUES ('desk_roster_rev', ?)",
        (revision,),
    )
