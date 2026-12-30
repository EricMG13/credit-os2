"""Discard stale projections after an authority transition or isolated restore."""

import json
import os
import sqlite3
from collections.abc import Iterable, Iterator, Mapping
from contextlib import ExitStack, closing, contextmanager
from datetime import datetime
from pathlib import Path

from . import (
    _check_database_paths,
    _checked_local_folder,
    _inspect_schema,
    host_private,
    shared_catalog,
)
from .external_authority import (
    Authority,
    AuthorityUnavailableError,
    _timestamp,
    is_reconciliation_complete,
    issuer_grant_key,
)
from .fact_publisher import (
    _authority_db,
    _check_projection_folders,
    _is_model,
    _LiveRuns,
    _note_is_current,
    _signal_is_current,
)
from .host_private import purge_iq_retention
from .protocols import StoreError, TrustZone, TrustZoneViolation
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
_MISSING_SIGNAL_FTS = "Missing stories_fts for Signal excerpt link pruning."
_HOST, _SHARED = host_private.HOST_PRIVATE_FILE, shared_catalog.SHARED_CATALOG_FILE
_MAX_SQLITE_INT = (1 << 63) - 1
type _Withdrawal = tuple[int, int, str]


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
        paths = _source_paths(files, authority) if authority is not None else {}
        writers = _take_write_locks(stack, paths | _projection_paths(files))
        shared, host = writers.pop(_SHARED), writers.pop(_HOST)
        _prepare_catalogs(shared, host)
        library = _read_snapshot(stack, files, "library.db")
        signal = writers.get("signal.db") or _read_snapshot(stack, files, "signal.db")
        iq = writers.get("iq.db") or _read_snapshot(stack, files, "iq.db")
        if authority is not None:
            _reconcile_restore(host, authority, restoring=restoring, sources=writers)
        runs = _LiveRuns(files, library, signal)
        _purge_search(shared, signal, "shared_catalog", authority)
        _purge_run_rows(shared, runs, "shared_catalog")
        _purge_search(host, iq, "host_private")
        _purge_run_rows(host, runs, "host_private")
        # Publish the host's generation only after the source and shared writes commit.
        _commit_writers((*writers.values(), shared, host))


def _read_snapshot(stack: ExitStack, files: Mapping[str, Path], name: str) -> sqlite3.Connection:
    db = stack.enter_context(closing(_authority_db(files, name)))
    db.execute("BEGIN")
    return db


def _projection_paths(files: Mapping[str, Path]) -> dict[str, Path]:
    paths = {}
    for name in (_SHARED, _HOST):
        if (path := files.get(name)) is None or path.name != name or not path.is_file():
            raise StoreError("The projection store is unavailable.")
        paths[name] = path
    _check_projection_folders(files)
    path = paths[_HOST]
    if os.name == "nt":
        if not path.is_absolute():
            raise TrustZoneViolation("The host storage folder must be an absolute Windows path.")
        host_private._check_windows_folder(_checked_local_folder(path.parent))
    if os.name == "posix":
        folder = _checked_local_folder(path.parent)
        host_private._check_owner_only(folder.lstat(), "The host storage folder must be private.")
        host_private._check_no_acl(folder)
        host_private._check_private_file(folder / path.name)
    return paths


def _prepare_catalogs(shared: sqlite3.Connection, host: sqlite3.Connection) -> None:
    # Schema changes participate in reconciliation's transactions, including V2 receipt markers.
    shared.row_factory = host.row_factory = None
    try:
        _prepare_schema(
            shared,
            shared_catalog.SHARED_CATALOG_SCHEMA_VERSION,
            shared_catalog._DDL,
            shared_catalog._TABLES,
        )
        version = host_private.HOST_PRIVATE_SCHEMA_VERSION
        _migrate_host_schema(host, version)
        tables = (
            host_private._V2_TABLES
            | {"note_lineage_order"}
            | host_private._V4_TABLES
            | host_private._V5_TABLES
            | host_private._V6_TABLES
        )
        triggers = (
            host_private._TRIGGERS
            | host_private._V3_TRIGGERS
            | host_private._V4_TRIGGERS
            | host_private._V5_TRIGGERS
            | host_private._V6_TRIGGERS
        )
        _prepare_schema(host, version, host_private._DDL + host_private._V2, tables, triggers)
    finally:
        shared.row_factory = host.row_factory = sqlite3.Row


def _migrate_host_schema(host: sqlite3.Connection, version: int) -> None:
    current = host.execute("PRAGMA user_version").fetchone()[0]
    if not 0 < current < version:
        return
    for target in range(current + 1, version + 1):
        tables, triggers, steps = host_private._MIGRATIONS[target - 2]
        _inspect_schema(host, target - 1, tables, triggers)
        for step in steps:
            host.execute(step)
        host.execute(
            "UPDATE schema_meta SET value = ? WHERE key = 'schema_version'", (str(target),)
        )
        host.execute(f"PRAGMA user_version = {target:d}")


def _prepare_schema(
    db: sqlite3.Connection,
    version: int,
    ddl: tuple[str, ...],
    tables: frozenset[str],
    triggers: frozenset[str] = frozenset(),
) -> None:
    if _inspect_schema(db, version, tables, triggers):
        return
    db.execute("CREATE TABLE schema_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL) WITHOUT ROWID")
    db.execute("INSERT INTO schema_meta VALUES ('schema_version', ?)", (str(version),))
    for statement in ddl:
        db.execute(statement)
    db.execute(f"PRAGMA user_version = {version:d}")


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
            if None in keys:
                raise ValueError
            older = _timestamp(updated_at) < cutoff
        except (TypeError, ValueError, OverflowError) as error:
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
        rows = db.execute("SELECT rowid, created_at FROM sessions")
        db.executemany("DELETE FROM sessions WHERE rowid = ?", list(_older_rows(rows, cutoff)))


def _table_exists(db: sqlite3.Connection, name: str) -> bool:
    sql = "SELECT 1 FROM sqlite_schema WHERE type = 'table' AND name = ?"
    return db.execute(sql, (name,)).fetchone() is not None


def _withdraw_notes(
    db: sqlite3.Connection, host: sqlite3.Connection, auth: Authority
) -> list[_Withdrawal]:
    audited = _table_exists(db, "pub_withdrawals")
    notes = db.execute("SELECT idea_id, status, updated_at FROM research_notes")
    withdrawals = []
    for note, status, updated_at in notes.fetchall():
        if str(note) not in auth.withdrawn_notes:
            continue
        receipt = host.execute("SELECT 1 FROM note_publications WHERE note_id = ?", (note,))
        receipted = receipt.fetchone() is not None
        if status == "withdrawn" and not receipted:
            continue
        stamp = updated_at if status == "withdrawn" else auth.now.isoformat()
        if status != "withdrawn":
            _set_withdrawn(db, note, stamp)
        if audited:
            stamp = _audit_withdrawal(db, note, stamp)
        if receipted:
            root = _withdrawal_root(db, note)
            withdrawals.append((root, note, stamp))
    return withdrawals


def _set_withdrawn(db: sqlite3.Connection, note: int, stamp: str) -> None:
    db.execute(
        "UPDATE research_notes SET status = 'withdrawn', updated_at = ? WHERE idea_id = ?",
        (stamp, note),
    )
    db.execute(
        "UPDATE ideas SET state = ?, rev = rev + 1, updated_at = ? WHERE id = ?",
        (derived_idea_state("withdrawn"), stamp, note),
    )


def _audit_withdrawal(db: sqlite3.Connection, note: int, stamp: str) -> str:
    row = db.execute("SELECT withdrawn_at FROM pub_withdrawals WHERE note_id = ?", (note,))
    if (existing := row.fetchone()) is not None:
        at: str = existing[0]
        return at
    # 0 = external authority; human account IDs are >= 1
    db.execute(
        """INSERT INTO pub_withdrawals (note_id, actor_id, reason, successor_note_id, withdrawn_at)
           VALUES (?, ?, 'Withdrawn by external authority.', NULL, ?)""",
        (note, 0, stamp),
    )
    return stamp


def _withdrawal_root(db: sqlite3.Connection, note: int) -> int:
    sql = """WITH RECURSIVE path(id, parent, depth) AS (
               SELECT idea_id, supersedes_id, 0 FROM research_notes WHERE idea_id = ?1
               UNION ALL
               SELECT n.idea_id, n.supersedes_id, p.depth + 1
                 FROM path p JOIN research_notes n ON n.idea_id = p.parent WHERE p.depth < 1000
             ) SELECT id FROM path WHERE parent IS NULL"""
    row = db.execute(sql, (note,)).fetchone()
    if row is None:
        raise StoreError("Invalid or excessively deep note lineage.")
    root: int = row[0]
    return root


def _order_withdrawals(host: sqlite3.Connection, withdrawals: Iterable[_Withdrawal]) -> None:
    legacy = """SELECT 1 FROM note_publications p JOIN schema_meta m
                ON m.key = 'v2_receipt:' || p.note_id AND m.value = p.published_at
                WHERE p.note_id = ?"""
    lineage = "SELECT kind, lineage_root_id FROM note_lineage_order WHERE note_id = ?"
    for root, note, stamp in withdrawals:
        if host.execute(legacy, (note,)).fetchone() is not None:
            # The V2 backfill sequences all receipts and withdrawals together.
            continue
        orders = dict(host.execute(lineage, (note,)))
        if orders.get("receipt") != root or orders.get("withdrawal", root) != root:
            raise StoreError("Unproven note withdrawal lineage.")
        if "withdrawal" in orders:
            continue
        host.execute(
            """INSERT INTO note_lineage_order
               (lineage_root_id, note_id, kind, operation_id, recorded_at)
               VALUES (?, ?, 'withdrawal', ?, ?)""",
            (root, note, f"withdraw:{note}:{stamp}", stamp),
        )


def _purge_screen_previews(db: sqlite3.Connection, auth: Authority) -> None:
    cutoff = auth.invalidated_previews_before
    if cutoff is None or not _table_exists(db, "screen_app_refs"):
        return
    rows = db.execute("SELECT rowid, updated_at FROM screen_app_refs")
    db.executemany("DELETE FROM screen_app_refs WHERE rowid = ?", list(_older_rows(rows, cutoff)))


def _fts_phrase(text: str) -> str:
    """`text` as one quoted FTS5 phrase, so query syntax in it is plain text."""
    return '"' + text.replace("\x00", " ").replace('"', '""') + '"'


def _title_matches_fts(db: sqlite3.Connection, story_id: int, query: str) -> bool:
    sql = "SELECT 1 FROM stories_fts WHERE stories_fts MATCH ? AND rowid = ?"
    return db.execute(sql, (f"{{title}} : ({query})", story_id)).fetchone() is not None


def _string_list(raw: str) -> list[str]:
    value = json.loads(raw)
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        raise ValueError("Invalid Signal link metadata.")
    return value


def _topic_matches_title(db: sqlite3.Connection, story_id: int, raw: str) -> bool:
    return any(_title_matches_fts(db, story_id, _fts_phrase(kw)) for kw in _string_list(raw))


def _prune_topic_links(db: sqlite3.Connection, source_id: int) -> None:
    sql = (
        "SELECT ts.topic_id, ts.story_id, t.keywords FROM topic_stories ts"
        " JOIN stories s ON s.id = ts.story_id JOIN topics t ON t.id = ts.topic_id"
        " WHERE s.source_id = ?"
    )
    for topic, story, raw in db.execute(sql, (source_id,)).fetchall():
        if not _topic_matches_title(db, int(story), raw):
            db.execute(
                "DELETE FROM topic_stories WHERE topic_id = ? AND story_id = ?",
                (topic, story),
            )


def _prune_thread_topic_links(db: sqlite3.Connection, tables: set[str], source_id: int) -> None:
    sql = (
        "SELECT th.id, th.topic_id, th.story_id, t.keywords FROM threads th"
        " JOIN stories s ON s.id = th.story_id JOIN topics t ON t.id = th.topic_id"
        " WHERE s.source_id = ? AND th.topic_id IS NOT NULL"
    )
    links = db.execute(sql, (source_id,)).fetchall()
    if links and "stories_fts" not in tables:
        raise StoreError(_MISSING_SIGNAL_FTS)
    for thread, _, story, raw in links:
        if not _topic_matches_title(db, int(story), raw):
            db.execute("UPDATE threads SET topic_id = NULL WHERE id = ?", (thread,))


def _prune_issuer_links(db: sqlite3.Connection, source_id: int) -> None:
    sql = (
        "SELECT l.issuer_id, l.story_id, i.name, i.aliases FROM issuer_stories l"
        " JOIN stories s ON s.id = l.story_id JOIN issuers i ON i.id = l.issuer_id"
        " WHERE s.source_id = ?"
    )
    for issuer, story, name, raw in db.execute(sql, (source_id,)).fetchall():
        query = " OR ".join(_fts_phrase(phrase) for phrase in [name, *_string_list(raw)])
        if not _title_matches_fts(db, story, query):
            db.execute(
                "DELETE FROM issuer_stories WHERE issuer_id = ? AND story_id = ?", (issuer, story)
            )


def _prune_signal_excerpt_links(
    db: sqlite3.Connection, tables: set[str], source_id: int, kind: str
) -> None:
    # Keep title matching in sync with deploy_workflow/signal/store.py:_prune_excerpt_links.
    has_topic_links = {"topic_stories", "topics"} <= tables
    has_issuer_links = kind != "filing" and {"issuer_stories", "issuers"} <= tables
    if "stories_fts" not in tables and (has_topic_links or has_issuer_links):
        raise StoreError(_MISSING_SIGNAL_FTS)
    if has_topic_links:
        _prune_topic_links(db, source_id)
    if {"threads", "topics"} <= tables:
        _prune_thread_topic_links(db, tables, source_id)
    if has_issuer_links:
        _prune_issuer_links(db, source_id)


def _clear_signal_stories(
    db: sqlite3.Connection, tables: set[str], source_id: int, kind: str
) -> None:
    if "stories" not in tables:
        return
    db.execute(
        "UPDATE stories SET summary = '' WHERE source_id = ? AND summary IS NOT ''",
        (source_id,),
    )
    _prune_signal_excerpt_links(db, tables, source_id, kind)
    for table, sql in _SIGNAL_AI_DELETES.items():
        if table in tables:
            db.execute(sql, (source_id,))


def _signal_counter(value: object, *, increment: bool) -> int:
    if isinstance(value, str) and value.isascii() and value.isdecimal():
        value = int(value)
    if type(value) is not int or not 0 <= value <= _MAX_SQLITE_INT - increment:
        raise ValueError("Invalid or exhausted Signal counter.")
    return value + increment


def _revoke_signal_source(db: sqlite3.Connection, tables: set[str], row: sqlite3.Row) -> None:
    source_id = row["id"]
    excerpt = row["shared_excerpt_permitted"] == 1
    ai = row["ai_permitted"] == 1
    epochs = (
        _signal_counter(row["excerpt_epoch"], increment=excerpt),
        _signal_counter(row["ai_epoch"], increment=ai),
    )
    _clear_signal_stories(db, tables, source_id, row["kind"])
    if row["state"] == "approved" or excerpt or ai:
        db.execute(
            "UPDATE sources SET state = 'paused', shared_excerpt_permitted = 0, ai_permitted = 0,"
            " excerpt_epoch = ?, ai_epoch = ? WHERE id = ?",
            (*epochs, source_id),
        )


def _bump_signal_metadata(db: sqlite3.Connection) -> None:
    for key in ("signal_generation", "policy_epoch"):
        row = db.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        value = str(_signal_counter(0 if row is None else row[0], increment=True))
        db.execute(
            "INSERT INTO meta(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE"
            " SET value = excluded.value",
            (key, value),
        )


def _reconcile_signal(db: sqlite3.Connection, auth: Authority) -> None:
    rows = db.execute(
        "SELECT id, kind, state, shared_excerpt_permitted, ai_permitted, excerpt_epoch, ai_epoch"
        " FROM sources"
    ).fetchall()
    tables = {name for (name,) in db.execute("SELECT name FROM sqlite_schema WHERE type = 'table'")}
    before = db.total_changes
    for row in rows:
        if str(row["id"]) in auth.revoked_signal_sources:
            _revoke_signal_source(db, tables, row)
    if db.total_changes != before and "meta" in tables:
        _bump_signal_metadata(db)


_SOURCE_MUTATIONS = {
    "accounts.db": _reconcile_accounts,
    "screens.db": _purge_screen_previews,
    "signal.db": _reconcile_signal,
}


@contextmanager
def _source_errors() -> Iterator[None]:
    try:
        yield
    except AuthorityUnavailableError:
        raise
    except (
        OSError,
        sqlite3.Error,
        StoreError,
        TypeError,
        ValueError,
        OverflowError,
        RecursionError,
    ) as error:
        raise AuthorityUnavailableError(_UNAVAILABLE) from error


def _source_paths(files: Mapping[str, Path], auth: Authority) -> dict[str, Path]:
    required = []
    if auth.disabled_accounts or auth.invalidated_sessions_before is not None:
        required.append("accounts.db")
    if auth.withdrawn_notes:
        required.append("iq.db")
    if auth.invalidated_previews_before is not None:
        required.append("screens.db")
    if auth.revoked_signal_sources:
        required.append("signal.db")
    paths = {}
    with _source_errors():
        for name in required:
            if (path := files.get(name)) is None or not path.is_file():
                raise AuthorityUnavailableError(_UNAVAILABLE)
            paths[name] = path
    return paths


def _take_write_locks(
    stack: ExitStack, paths: Mapping[str, Path], *, host: sqlite3.Connection | None = None
) -> dict[str, sqlite3.Connection]:
    locked = {}
    with _source_errors():
        # Publishers and backup take locks in the same path order.
        for name, path in sorted(paths.items(), key=lambda item: os.fspath(item[1].resolve())):
            db = host if name == _HOST and host is not None else _open_writer(stack, path)
            db.execute("BEGIN EXCLUSIVE")
            locked[name] = db
    return {name: locked[name] for name in paths}


def _apply_source_revocations(
    sources: Mapping[str, sqlite3.Connection], host: sqlite3.Connection, auth: Authority
) -> list[_Withdrawal]:
    withdrawals: list[_Withdrawal] = []
    with _source_errors():
        for name, db in sources.items():
            if name == "iq.db":
                withdrawals = _withdraw_notes(db, host, auth)
            else:
                _SOURCE_MUTATIONS[name](db, auth)
    return withdrawals


def _commit_writers(writers: Iterable[sqlite3.Connection]) -> None:
    with _source_errors():
        for db in writers:
            db.commit()


def _reconcile_source_stores(
    host: sqlite3.Connection, files: Mapping[str, Path], auth: Authority, *, restoring: bool
) -> None:
    with ExitStack() as stack:
        paths = _source_paths(files, auth)
        start_host = not host.in_transaction
        if start_host:
            main = host.execute("PRAGMA database_list").fetchone()[2]
            paths[_HOST] = Path(main)
        try:
            sources = _take_write_locks(stack, paths, host=host)
            sources.pop(_HOST, None)
            _apply_restore(host, auth, sources, restoring=restoring)
        except BaseException:
            if start_host:
                _rollback_if_active(host)
            raise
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
    if sources is None:
        _reconcile_source_stores(db, files or {}, auth, restoring=restoring)
        return
    _apply_restore(db, auth, sources, restoring=restoring)


def _apply_restore(
    db: sqlite3.Connection,
    auth: Authority,
    sources: Mapping[str, sqlite3.Connection],
    *,
    restoring: bool,
) -> None:
    previous = db.execute("SELECT generation FROM host_restore_state").fetchone()
    generation = -1 if previous is None else previous[0]
    if type(generation) is not int:
        raise StoreError("Invalid host restore generation.")
    same_generation = generation == auth.generation
    if auth.generation < generation or (restoring and same_generation):
        raise AuthorityUnavailableError(_UNAVAILABLE)
    withdrawals = _apply_source_revocations(sources, db, auth)
    _reconcile_host(db, auth, withdrawals, same_generation=same_generation)


def _purge_issuer_grants(db: sqlite3.Connection, auth: Authority) -> None:
    if not auth.revoked_grants:
        return
    revoked_keys = {(actor, issuer_grant_key(issuer)) for actor, issuer in auth.revoked_grants}
    rows = db.execute("SELECT user_id, issuer_id FROM deal_entitlements")
    stale_grants = [
        (actor, issuer)
        for actor, issuer in rows
        if isinstance(issuer, str) and (actor, issuer_grant_key(issuer)) in revoked_keys
    ]
    db.executemany(
        "DELETE FROM deal_entitlements WHERE user_id = ? AND issuer_id = ?", stale_grants
    )


def _reconcile_host(
    db: sqlite3.Connection,
    auth: Authority,
    withdrawals: Iterable[_Withdrawal],
    *,
    same_generation: bool,
) -> None:
    _order_withdrawals(db, withdrawals)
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
