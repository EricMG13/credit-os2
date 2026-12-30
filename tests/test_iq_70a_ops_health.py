"""Frozen AE-70A-02 and AE-70A-04 through AE-70A-07."""

import hashlib
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime
from functools import partial
from pathlib import Path

import pytest

from deploy_workflow.accounts import screens, watchlists
from deploy_workflow.accounts import store as accounts
from deploy_workflow.credit_os import library_store
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.signal import store as signal
from deploy_workflow.storage_core import host_private, ops_health, shared_catalog
from deploy_workflow.storage_core.external_authority import Authority
from deploy_workflow.storage_core.ops_health import HealthFinding, HealthReport
from react_frontend import _open_iq, market

Paths = dict[str, Path]
NOW = datetime(2026, 1, 7, tzinfo=UTC)
AUTH = Authority("AR-2", 2, NOW, frozenset(), reconciliation_complete=True)
evaluate = ops_health.evaluate_ops_health
health = partial(evaluate, authority=AUTH, expected_public_runs={}, expected_signal_items={})
HOST, CATALOG = "host_private.db", "shared_catalog.db"
IQ = "iq.db"
MARKET = "_engine/market.sqlite"
RUN_DIGEST = "a" * 64
CHECKPOINT = "1" * 32
ORPHAN = "PRAGMA foreign_keys=OFF; INSERT INTO issuer_aliases VALUES ('a','i','','')"
DROP_MARKERS = "DROP TABLE monitoring_publish_ops"
HOT = "hot_journal_present"
VERS = {"accounts.db": 3, IQ: 1, "library.db": 2, "signal.db": 14}
HASH_STORES = ("accounts.db", IQ, "signal.db")
USER_VERSIONS = ((HOST, 4), (HOST, 7), (MARKET, 1), (CATALOG, 2))
TRANSFER = f"'{'0' * 32}','{CHECKPOINT}',1,'p','r',1,NULL,NULL,'checkpoint_only',NULL,'',''"
GENERATED_MARKET = """DROP TABLE reads;
    CREATE TABLE reads (id INTEGER PRIMARY KEY, read_at TEXT NOT NULL, path TEXT NOT NULL,
        row_count INTEGER, error TEXT GENERATED ALWAYS AS (NULL), seq INTEGER NOT NULL DEFAULT 0)"""


def _sql(path: Path, script: str) -> None:
    with closing(sqlite3.connect(path)) as db:
        db.executescript(script)


def _outcome(report: HealthReport) -> tuple[str, frozenset[str], list[str]]:
    return report.status, report.reads_closed_stores, [f.code for f in report.findings]


@pytest.fixture
def stores(tmp_path: Path) -> Paths:
    acct = tmp_path / "accounts"
    with (
        closing(accounts.open_db(acct)),
        closing(signal.open_db(tmp_path)),
        closing(host_private.open_host_private(tmp_path / "host")) as private,
        closing(shared_catalog.open_shared_catalog(tmp_path / "catalog")),
        closing(library_store.open_db(tmp_path / "lib", create=True)),
        closing(market.Desk(tmp_path)._connect()),
        screens.Store(acct)._db(),
    ):
        private.executescript(f"""INSERT INTO host_restore_state VALUES (1, 2, 'AR-2');
            INSERT INTO app_definitions VALUES ('a',1,1,1,'','','issuer','as_of_date','private',
                '{{}}','{{}}','{RUN_DIGEST}','{RUN_DIGEST}',1,'');""")
    watchlists.WatchlistStore(acct)
    assert _open_iq(acct, Layout(tmp_path), None)[1] is not None
    for backup in acct.glob("iq.db.before-*"):
        backup.unlink()
    iq_seed = f"""PRAGMA journal_mode=DELETE;
        INSERT INTO ideas VALUES (1,1,'title','[]','draft',1,'','');
        INSERT INTO research_notes VALUES (1,'note','public',1,'draft',NULL,1,NULL,NULL,NULL,'','');
        INSERT INTO scenario_checkpoints VALUES ('{CHECKPOINT}',1,'p','i',NULL,'run',1,'digest',
            'title',1,'separate','{{}}','[]','{{}}','');"""
    _sql(acct / IQ, iq_seed)
    return {path.name: path for path in tmp_path.rglob("*.db")} | {MARKET: tmp_path / MARKET}


@pytest.mark.parametrize("version", [None, 0, 2])
def test_pinned_schemas_are_read_only(stores: Paths, tmp_path: Path, version: int | None) -> None:
    if version is not None:
        _sql(stores[MARKET], f"ALTER TABLE reads DROP COLUMN seq; PRAGMA user_version={version}")
    with closing(market.Desk(tmp_path)._connect()) as db:
        assert market._shape_current(db) and db.execute("PRAGMA user_version").fetchone()[0] == 2

    def snapshot():
        paths = [path for db in stores.values() for path in (db.parent, *db.parent.iterdir())]
        return {p: (p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None) for p in paths}

    before = snapshot()
    assert set(before) == set(stores.values()) | {p.parent for p in stores.values()}
    assert stores.keys() == ops_health._SCHEMA_DIGESTS.keys()
    with closing(sqlite3.connect(stores[IQ])) as writer:
        writer.execute("BEGIN IMMEDIATE")
        assert health(stores) == HealthReport("healthy", frozenset(), ())
        if os.name == "posix":
            child = """import sqlite3, sys
sqlite3.connect(sys.argv[1], timeout=0).execute('BEGIN IMMEDIATE')"""
            cmd = [sys.executable, "-c", child, str(stores[IQ])]
            result = subprocess.run(cmd, capture_output=True, timeout=10, check=False)
            assert result.returncode == 1 and b"database is locked" in result.stderr
    assert snapshot() == before


@pytest.mark.parametrize(
    ("store", "sql"),
    [
        *((s, f"UPDATE meta SET value='{v}' WHERE key='schema_version'") for s, v in VERS.items()),
        *((s, "UPDATE meta SET value='wrong' WHERE key='schema_hash'") for s in HASH_STORES),
        *((s, f"PRAGMA user_version={v}") for s, v in USER_VERSIONS),
        ("accounts.db", "DROP TABLE accounts"),
        ("watchlists.db", "ALTER TABLE watchlists DROP COLUMN origin_state"),
        ("watchlists.db", "DROP INDEX idx_watchlists_owner"),
        ("screens.db", "ALTER TABLE save_operations DROP COLUMN binding_digest"),
        ("screens.db", "DROP TABLE screen_app_refs"),
        ("iq.db", "UPDATE meta SET value='wrong' WHERE key='chat_schema_sha256'"),
        (IQ, DROP_MARKERS),
        ("iq.db", "ALTER TABLE inputs DROP COLUMN label"),
        ("iq.db", "PRAGMA journal_mode=WAL"),
        (IQ, HOT),
        (HOST, "DROP TRIGGER adm_audit_log_no_delete"),
        ("library.db", "ALTER TABLE runs DROP COLUMN manifest_sha256"),
        (MARKET, "ALTER TABLE state ADD COLUMN stray TEXT"),
        (MARKET, GENERATED_MARKET),
        ("library.db", None),
        (CATALOG, ORPHAN),
    ],
)
def test_damaged_store_closes_reads(stores: Paths, store: str, sql: str | None) -> None:
    path = stores[store]
    if sql == HOT:
        path.with_name("iq.db-journal").touch()
    elif sql is None:
        location = "SELECT rootpage,page_size FROM sqlite_schema,pragma_page_size WHERE name='runs'"
        with closing(sqlite3.connect(path)) as db:
            page, size = db.execute(location).fetchone()
        with path.open("r+b") as stream:
            stream.seek((page - 1) * size)
            stream.write(b"\x00")  # Invalid b-tree page type, leaving the schema page intact.
    else:
        _sql(path, sql)
    status, closed, codes = _outcome(health(stores))
    assert (status, closed) == ("unhealthy", {store})
    required = {None: "integrity_check_failed", ORPHAN: "foreign_key_violation", HOT: HOT}
    if sql == GENERATED_MARKET or sql in required:
        assert set(codes) == {required.get(sql, "schema_mismatch")}
    assert sql != DROP_MARKERS or "pending_marker_table_missing" in codes


@pytest.mark.parametrize(
    ("store", "table", "row"),
    [
        ("watchlists.db", "watchlists", "'w',1,'w','issuers','[]',0,0,0,'','','p@private.test'"),
        ("screens.db", "screens", "'s',1,'{}',0,0,'','','p@private.test'"),
        (IQ, "pub_operations", "'p',1,1,1,'[]',0,'','','','[]','{}','[]','committed_iq','','',''"),
        (IQ, "monitoring_publish_ops", "1,'p','[]','[]',0,'',''"),
        (IQ, "scenario_transfers", TRANSFER),
        (HOST, "app_screen_refs", "'a','s',1,'t',1,1,'pending',''"),
        (HOST, "app_screen_refs", "'a','s',1,'t',1,1,'invalidated',''"),
    ],
)
def test_pending_marker_counts_only(stores: Paths, store: str, table: str, row: str) -> None:
    columns = {
        "watchlists": "(id,owner,name,kind,items,shared,desk_default,preset,"
        "created_at,updated_at,pending_marker)",
        "screens": "(id,owner,record,shared,desk_default,created_at,updated_at,pending_marker)",
    }
    _sql(stores[store], f"INSERT INTO {table} {columns.get(table, '')} VALUES ({row})")
    report = health(stores)
    assert report.status == "degraded"
    assert report.findings == (HealthFinding(store, f"pending_{table}", "degraded", count=1),)


@pytest.mark.parametrize("mutation", ["missing", "digest", "size", "symlink", "hardlink"])
def test_edition_finding_revision(stores: Paths, tmp_path: Path, mutation: str) -> None:
    manifest = {}
    for number, content in enumerate((b"A", b"B", b"C")):
        digest = hashlib.sha256(content).hexdigest()
        name = f"{digest}.html"
        (tmp_path / name).write_bytes(content)
        manifest[name] = (digest, 1)
        sql = f"""INSERT INTO deliv_revisions VALUES ('rev-{number}','i','run','digest',1,
            'public','','published',0,{number + 1},NULL,'{{}}','{digest}','')"""
        _sql(stores[HOST], sql)
    options = {"editions_dir": tmp_path, "expected_editions": manifest}
    assert health(stores, **options).status == "healthy"
    target = tmp_path / list(manifest)[1]
    if mutation != "hardlink":
        target.unlink()
    if mutation == "hardlink":
        os.link(target, tmp_path / "companion.html")
    elif mutation == "symlink":
        target.symlink_to(tmp_path / next(iter(manifest)))
    elif mutation in {"digest", "size"}:
        target.write_bytes(b"X" if mutation == "digest" else b"XX")
    report = health(stores, **options)
    (finding,) = report.findings
    assert report.status == "unhealthy"
    assert (finding.code, finding.revision_id) == ("edition_integrity_failed", "rev-1")
    assert ("regular file" if mutation.endswith("link") else mutation) in finding.detail


def test_fts_current_stale_missing_and_rebuilt(stores: Paths) -> None:
    for folder, kind, latest in (("pub", "public", 1), ("priv", "private", 0)):
        sql = f"""INSERT INTO runs VALUES ('{folder}','{folder}',NULL,'i',NULL,'issuer',NULL,NULL,
                NULL,NULL,'{kind}',NULL,NULL,NULL,1,{latest},0,'diff','','','{RUN_DIGEST}',
                '','{{}}','{{}}','[]','[]','');"""
        _sql(stores["library.db"], sql)
    catalog = stores[CATALOG]
    public = f"INSERT INTO fts_public_passages VALUES ('p','i','pub','{RUN_DIGEST}','','','');"
    signal_row = "INSERT INTO fts_signal VALUES ('s','i','source',3,4,'story','title','excerpt');"
    rebuild = "DELETE FROM fts_public_passages; DELETE FROM fts_signal;" + public + signal_row
    args: ops_health.EvaluateOptions = {"expected_passage_ids": frozenset({"p"})}
    args["expected_signal_items"] = {"s": ("source", 3, 4)}
    files = [catalog.with_name(catalog.name + suffix) for suffix in ("", "-wal", "-shm")]
    with closing(sqlite3.connect(catalog)) as writer:
        writer.executescript("PRAGMA wal_autocheckpoint=0;" + rebuild)
        before = [hashlib.sha256(path.read_bytes()).digest() for path in files]
        skipped = evaluate(stores, AUTH, check_fts=False, **args)
        assert (skipped.status, skipped.reads_closed_stores) == ("degraded", set())
        assert {(f.code, f.severity, f.reads_closed) for f in skipped.findings} == {
            (f"fts_{index}_unchecked", "degraded", False) for index in ("public", "signal")
        }
        unavailable = ["fts_public_authority_unavailable"]
        assert _outcome(evaluate(stores, AUTH, **args)) == ("degraded", set(), unavailable)
        args["library_is_public_authority"] = True
        assert evaluate(stores, AUTH, **args).status == "healthy"
        assert [hashlib.sha256(path.read_bytes()).digest() for path in files] == before
    signal_changes = ("ai_epoch=2", "excerpt_epoch=2", "source_id='other'")
    for sql in (
        "UPDATE fts_public_passages SET run_digest='old'",
        public.replace("'pub'", "'priv'"),
        *(public.replace("'p'", value) for value in ("'unknown'", "NULL")),
        "DELETE FROM fts_public_passages",
        *(f"UPDATE fts_signal SET {change}" for change in signal_changes),
        signal_row.replace("'s'", "'revoked'"),
        "DELETE FROM fts_signal",
    ):
        _sql(catalog, sql)
        status, closed, codes = _outcome(evaluate(stores, AUTH, **args))
        code = "fts_public_lag" if "fts_public_passages" in sql else "fts_signal_lag"
        assert (status, closed, set(codes)) == ("unhealthy", {CATALOG}, {code})
        _sql(catalog, rebuild)
        assert evaluate(stores, AUTH, **args).status == "healthy"
    report = evaluate(stores, AUTH, expected_public_runs={"pub": RUN_DIGEST})
    assert report.status == "degraded"
    assert [f.code for f in report.findings] == ["fts_signal_authority_unavailable"]
    stores.pop("library.db")
    report = evaluate(stores, AUTH, **args)
    assert [(f.code, f.severity) for f in report.findings if f.store == CATALOG] == [
        ("fts_public_authority_unavailable", "degraded")
    ]


def test_edition_grant_and_health_require_live_authority(stores: Paths) -> None:
    def denied(auth: Authority | None, label="private", actor=1, issuer="id:Acme") -> bool:
        result = ops_health.check_edition_grant(
            db, auth, actor_id=actor, issuer_id=issuer, revision_id="rev-1", mnpi_label=label
        )
        assert result.detail == ("Unavailable" if result.access_closed else "")
        return result.access_closed

    with closing(sqlite3.connect(stores[HOST])) as db:
        assert denied(AUTH) and not denied(AUTH, "public")
        db.executescript("INSERT INTO deal_entitlements VALUES ('ACME',1,'private_read',NULL,'')")
        assert not denied(AUTH)
        for actor, issuer in ((True, "id:Acme"), (1, " id:Acme "), (0, "id:Acme"), (1, "")):
            assert denied(AUTH, "public", actor, issuer) and denied(AUTH, "private", actor, issuer)
        assert denied(replace(AUTH, revoked_grants=frozenset({(1, "acme")})))
        assert denied(replace(AUTH, disabled_accounts=frozenset({1})))
        incomplete = [replace(AUTH, reconciliation_complete=value) for value in (False, None)]
        stale = [replace(AUTH, generation=1), replace(AUTH, revision="AR-1")]
        for auth in (None, *incomplete, *stale):
            assert denied(auth)
            outcome = _outcome(health(stores, authority=auth))
            assert outcome == ("unhealthy", {HOST}, ["authority_unreconciled"])
        db.execute("DELETE FROM host_restore_state")
        assert denied(AUTH)
