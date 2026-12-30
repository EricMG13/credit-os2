"""Discard stale projections after an authority transition or isolated restore."""

import json
import sqlite3
from collections.abc import Iterable, Iterator, Mapping
from contextlib import ExitStack, closing, contextmanager
from datetime import datetime
from pathlib import Path

from . import _check_database_paths, _checked_local_folder
from .external_authority import (
    Authority,
    AuthorityUnavailableError,
    is_reconciliation_complete,
    issuer_grant_key,
)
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
_SIGNAL_AI_DELETES = {
    "issuer_story_ai": (
        "DELETE FROM issuer_story_ai WHERE story_id IN (SELECT id FROM stories WHERE source_id = ?)"
    ),
    "story_ai": (
        "DELETE FROM story_ai WHERE story_id IN (SELECT id FROM stories WHERE source_id = ?)"
    ),
    "story_ai_tries": (
        "DELETE FROM story_ai_tries WHERE story_id IN (SELECT id FROM stories WHERE source_id = ?)"
    ),
}
_UNAVAILABLE = "The library cannot be read right now."


def _purge_search(
    db: sqlite3.Connection,
    live: sqlite3.Connection,
    zone: TrustZone,
    auth: Authority | None = None,
) -> None:
    revoked_sources: frozenset[str] = frozenset()
    if zone == "host_private":
        current = _note_is_current
        select, delete = "SELECT rowid, * FROM fts_notes", "DELETE FROM fts_notes WHERE rowid = ?"
    else:
        current = _signal_is_current
        select = "SELECT rowid, source_id, ai_epoch, excerpt_epoch, kind, excerpt FROM fts_signal"
        delete = "DELETE FROM fts_signal WHERE rowid = ?"
        revoked_sources = auth.revoked_signal_sources if auth is not None else frozenset()
    stale = [
        (row[0],)
        for row in db.execute(select)
        if (revoked_sources and str(row["source_id"]) in revoked_sources) or not current(live, row)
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
    with ExitStack() as stack:
        sources = _open_source_stores(stack, files, authority) if authority is not None else {}
        _begin_source_transactions(sources)
        library = stack.enter_context(closing(_authority_db(files, "library.db")))
        signal = sources.get("signal.db")
        if signal is None:
            signal = stack.enter_context(closing(_authority_db(files, "signal.db")))
            signal.execute("BEGIN")
        iq = sources.get("iq.db")
        if iq is None:
            iq = stack.enter_context(closing(_authority_db(files, "iq.db")))
            iq.execute("BEGIN")
        library.execute("BEGIN")

        for name in ("host_private.db", "shared_catalog.db"):
            if (path := files.get(name)) is None or path.name != name or not path.is_file():
                raise StoreError("The projection store is unavailable.")
        # Writable catalog opens can commit schema upgrades before reconciliation starts.
        shared = stack.enter_context(closing(_catalog_db(files, "shared_catalog", read_only=False)))
        stack.callback(_rollback_if_active, shared)
        shared.execute("BEGIN IMMEDIATE")
        host = stack.enter_context(closing(_catalog_db(files, "host_private", read_only=False)))
        stack.callback(_rollback_if_active, host)
        host.execute("BEGIN IMMEDIATE")
        if authority is not None:
            _reconcile_restore(host, authority, restoring=restoring, sources=sources)
        runs = _LiveRuns(files, library)
        _purge_search(shared, signal, "shared_catalog", authority)
        _purge_run_rows(shared, runs, "shared_catalog")
        _purge_search(host, iq, "host_private")
        _purge_run_rows(host, runs, "host_private")
        # Publish the host's generation only after the source and shared writes commit.
        _commit_writers((*sources.values(), shared, host))


def _rollback_if_active(db: sqlite3.Connection) -> None:
    if db.in_transaction:
        db.rollback()


def _open_writer(stack: ExitStack, path: Path) -> sqlite3.Connection:
    path = _checked_local_folder(path.parent) / path.name
    _check_database_paths(path)
    db = stack.enter_context(closing(sqlite3.connect(f"{path.as_uri()}?mode=rw", uri=True)))
    stack.callback(_rollback_if_active, db)
    db.execute("PRAGMA foreign_keys = ON")
    db.row_factory = sqlite3.Row
    return db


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


def _fts_phrase(text: str) -> str:
    """`text` as one quoted FTS5 phrase, so query syntax in it is plain text."""
    return '"' + text.replace("\x00", " ").replace('"', '""') + '"'


def _title_matches_fts(db: sqlite3.Connection, story_id: int, query: str) -> bool:
    sql = "SELECT 1 FROM stories_fts WHERE stories_fts MATCH ? AND rowid = ?"
    return db.execute(sql, (f"{{title}} : ({query})", story_id)).fetchone() is not None


def _prune_signal_excerpt_links(
    db: sqlite3.Connection, tables: set[str], source_id: int, kind: str
) -> None:
    # Keep title matching in sync with deploy_workflow/signal/store.py:_prune_excerpt_links.
    has_topic_links = {"topic_stories", "topics"} <= tables
    has_issuer_links = kind != "filing" and {"issuer_stories", "issuers"} <= tables
    if "stories_fts" not in tables and (has_topic_links or has_issuer_links):
        raise StoreError("Missing stories_fts for Signal excerpt link pruning.")
    if has_topic_links:
        sql_topics = (
            "SELECT ts.topic_id, ts.story_id, t.keywords FROM topic_stories ts"
            " JOIN stories s ON s.id = ts.story_id JOIN topics t ON t.id = ts.topic_id"
            " WHERE s.source_id = ?"
        )
        for topic_id, story_id, keywords_json in db.execute(sql_topics, (source_id,)).fetchall():
            keywords = json.loads(keywords_json)
            if not any(
                _title_matches_fts(db, int(story_id), _fts_phrase(str(kw))) for kw in keywords
            ):
                db.execute(
                    "DELETE FROM topic_stories WHERE topic_id = ? AND story_id = ?",
                    (topic_id, story_id),
                )
    if has_issuer_links:
        sql_issuers = (
            "SELECT l.issuer_id, l.story_id, i.name, i.aliases FROM issuer_stories l"
            " JOIN stories s ON s.id = l.story_id JOIN issuers i ON i.id = l.issuer_id"
            " WHERE s.source_id = ?"
        )
        issuer_links = db.execute(sql_issuers, (source_id,)).fetchall()
        for issuer_id, story_id, name, aliases_json in issuer_links:
            phrases = [str(name), *(str(alias) for alias in json.loads(aliases_json))]
            query = " OR ".join(_fts_phrase(phrase) for phrase in phrases)
            if not _title_matches_fts(db, int(story_id), query):
                db.execute(
                    "DELETE FROM issuer_stories WHERE issuer_id = ? AND story_id = ?",
                    (issuer_id, story_id),
                )


def _clear_signal_stories(
    db: sqlite3.Connection, tables: set[str], source_id: int, kind: str, *, clear_excerpt: bool
) -> None:
    if "stories" not in tables:
        return
    if clear_excerpt:
        db.execute("UPDATE stories SET summary = '' WHERE source_id = ?", (source_id,))
        _prune_signal_excerpt_links(db, tables, source_id, kind)
    for table, sql in _SIGNAL_AI_DELETES.items():
        if table in tables:
            db.execute(sql, (source_id,))


def _reconcile_signal(db: sqlite3.Connection, auth: Authority) -> None:
    rows = db.execute(
        "SELECT id, kind, state, shared_excerpt_permitted, ai_permitted, excerpt_epoch, ai_epoch"
        " FROM sources"
    ).fetchall()
    tables = {name for (name,) in db.execute("SELECT name FROM sqlite_schema WHERE type = 'table'")}
    changed = False
    for row in rows:
        source_id = row["id"]
        if str(source_id) not in auth.revoked_signal_sources:
            continue
        excerpt = int(row["shared_excerpt_permitted"]) == 1
        ai = int(row["ai_permitted"]) == 1
        if row["state"] != "approved" and not excerpt and not ai:
            continue
        _clear_signal_stories(db, tables, source_id, str(row["kind"]), clear_excerpt=excerpt)
        db.execute(
            "UPDATE sources SET state = 'paused', shared_excerpt_permitted = 0, ai_permitted = 0,"
            " excerpt_epoch = ?, ai_epoch = ? WHERE id = ?",
            (int(row["excerpt_epoch"]) + excerpt, int(row["ai_epoch"]) + ai, source_id),
        )
        changed = True
    if changed and "meta" in tables:
        bump = (
            "INSERT INTO meta(key, value) VALUES(?, '1') ON CONFLICT(key) DO UPDATE"
            " SET value = CAST(CAST(value AS INTEGER) + 1 AS TEXT)"
        )
        db.executemany(bump, (("signal_generation",), ("policy_epoch",)))


_SOURCE_MUTATIONS = {
    "accounts.db": _reconcile_accounts,
    "iq.db": _withdraw_notes,
    "screens.db": _purge_screen_previews,
    "signal.db": _reconcile_signal,
}


@contextmanager
def _source_errors() -> Iterator[None]:
    try:
        yield
    except AuthorityUnavailableError:
        raise
    except (OSError, sqlite3.Error, StoreError, TypeError, ValueError) as error:
        raise AuthorityUnavailableError(_UNAVAILABLE) from error


def _open_source_stores(
    stack: ExitStack, files: Mapping[str, Path], auth: Authority
) -> dict[str, sqlite3.Connection]:
    required = []
    if auth.disabled_accounts or auth.invalidated_sessions_before is not None:
        required.append("accounts.db")
    if auth.withdrawn_notes:
        required.append("iq.db")
    if auth.invalidated_previews_before is not None:
        required.append("screens.db")
    if auth.revoked_signal_sources:
        required.append("signal.db")
    if any(files.get(name) is None for name in required):
        raise AuthorityUnavailableError(_UNAVAILABLE)
    with _source_errors():
        return {name: _open_writer(stack, files[name]) for name in required}


def _begin_source_transactions(sources: Mapping[str, sqlite3.Connection]) -> None:
    with _source_errors():
        for db in sources.values():
            db.execute("BEGIN IMMEDIATE")


def _apply_source_revocations(sources: Mapping[str, sqlite3.Connection], auth: Authority) -> None:
    with _source_errors():
        for name, db in sources.items():
            _SOURCE_MUTATIONS[name](db, auth)


def _commit_writers(writers: Iterable[sqlite3.Connection]) -> None:
    with _source_errors():
        for db in writers:
            db.commit()


def _reconcile_source_stores(
    host: sqlite3.Connection, files: Mapping[str, Path], auth: Authority, *, same_generation: bool
) -> None:
    with ExitStack() as stack:
        sources = _open_source_stores(stack, files, auth)
        _begin_source_transactions(sources)
        _apply_source_revocations(sources, auth)
        _reconcile_host(host, auth, same_generation=same_generation)
        try:
            _commit_writers(sources.values())
        except AuthorityUnavailableError:
            # The direct caller still owns the host transaction on success.
            _rollback_if_active(host)
            raise


def _reconcile_restore(
    db: sqlite3.Connection,
    auth: Authority,
    *,
    files: Mapping[str, Path] | None = None,
    restoring: bool = False,
    sources: Mapping[str, sqlite3.Connection] | None = None,
) -> None:
    previous = db.execute("SELECT generation FROM host_restore_state").fetchone()
    generation = -1 if previous is None else previous[0]
    same_generation = generation == auth.generation
    if auth.generation < generation or (restoring and same_generation):
        raise AuthorityUnavailableError(_UNAVAILABLE)
    if sources is None:
        _reconcile_source_stores(db, files or {}, auth, same_generation=same_generation)
        return
    _apply_source_revocations(sources, auth)
    _reconcile_host(db, auth, same_generation=same_generation)


def _strip_id_prefix(issuer: str) -> str:
    return issuer[3:] if issuer[:3].casefold() == "id:" else issuer


def _purge_issuer_grants(db: sqlite3.Connection, auth: Authority) -> None:
    if not auth.revoked_grants:
        return
    revoked_keys = {(actor, issuer_grant_key(issuer)) for actor, issuer in auth.revoked_grants}
    revoked_raw = {(actor, _strip_id_prefix(issuer)) for actor, issuer in auth.revoked_grants}
    rows = db.execute("SELECT user_id, issuer_id FROM deal_entitlements")
    stale_grants = [
        (actor, issuer)
        for actor, issuer in rows
        if isinstance(issuer, str)
        and (
            (actor, issuer_grant_key(issuer)) in revoked_keys
            or (actor, issuer) in auth.revoked_grants
            or (actor, _strip_id_prefix(issuer)) in revoked_raw
        )
    ]
    db.executemany(
        "DELETE FROM deal_entitlements WHERE user_id = ? AND issuer_id = ?", stale_grants
    )


def _reconcile_host(db: sqlite3.Connection, auth: Authority, *, same_generation: bool) -> None:
    _purge_issuer_grants(db, auth)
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
