"""Frozen AE-70A-02 and AE-70A-04 through AE-70A-07."""

import hashlib
import os
import sqlite3
import subprocess
import sys
from contextlib import ExitStack, closing
from dataclasses import replace
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Literal, cast
from unittest.mock import Mock

import pytest
from test_ae8_storage_isolation_backup_answer_key import _make_nine, _rows, local_appdata

from deploy_workflow.inbox.layout import Layout
from deploy_workflow.storage_core import ops_health
from deploy_workflow.storage_core.external_authority import Authority
from deploy_workflow.storage_core.ops_health import EvaluateOptions, HealthFinding, HealthReport
from react_frontend import _open_iq, market

__all__ = ["local_appdata"]

Paths = dict[str, Path]
NOW = datetime(2026, 1, 7, tzinfo=UTC)
AUTH = Authority("AR-2", 2, NOW, frozenset(), reconciliation_complete=True)
evaluate = ops_health.evaluate_ops_health
health = partial(evaluate, authority=AUTH, expected_public_runs={}, expected_signal_items={})
HOST, CATALOG = "host_private.db", "shared_catalog.db"
IQ, MARKET = "iq.db", "_engine/market.sqlite"
RUN_DIGEST = "a" * 64
CHECKPOINT = "1" * 32
ORPHAN = "PRAGMA foreign_keys=OFF; INSERT INTO issuer_aliases VALUES ('a','i','','')"
DROP_MARKERS = "DROP TABLE monitoring_publish_ops"
VERS = {"accounts.db": 3, IQ: 1, "library.db": 2, "signal.db": 14}
HASH_STORES = ("accounts.db", IQ, "signal.db")
USER_VERSIONS = ((HOST, 4), (HOST, 7), (MARKET, 1), (CATALOG, 2))
TRANSFER = f"'{'0' * 32}','{CHECKPOINT}',1,'p','r',1,NULL,NULL,'checkpoint_only',NULL,'',''"
GENERATED_MARKET = """DROP TABLE reads;
    CREATE TABLE reads (id INTEGER PRIMARY KEY, read_at TEXT NOT NULL, path TEXT NOT NULL,
        row_count INTEGER, error TEXT GENERATED ALWAYS AS (NULL), seq INTEGER NOT NULL DEFAULT 0)"""
HOT = """import os, sqlite3, sys
db = sqlite3.connect(sys.argv[1])
db.executescript("PRAGMA cache_size=2; BEGIN EXCLUSIVE; UPDATE ideas SET title=hex(zeroblob(8192))")
os._exit(0)"""


def _sql(path: Path, script: str) -> None:
    with closing(sqlite3.connect(path)) as db:
        db.executescript(script)


def _outcome(report: HealthReport) -> tuple[str, frozenset[str], list[str]]:
    return report.status, report.reads_closed_stores, [f.code for f in report.findings]


def _child(code: str, *paths: Path, check: bool = True) -> subprocess.CompletedProcess[bytes]:
    cmd = [sys.executable, "-c", code, *map(str, paths)]
    return subprocess.run(cmd, capture_output=True, timeout=10, check=check)


def _fingerprints(folder: Path, copy_to: Path | None = None) -> bytes:
    code = """import hashlib, pathlib, shutil, sys
if len(sys.argv) == 3:
    shutil.copytree(sys.argv[1], sys.argv[2], ignore=shutil.ignore_patterns('*-shm'))
for path in sorted(pathlib.Path(sys.argv[1]).rglob('*')):
    digest = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None
    print(path, path.stat().st_mtime_ns, digest)"""
    return _child(code, folder, *((copy_to,) if copy_to is not None else ())).stdout


@pytest.fixture
def stores(tmp_path: Path) -> Paths:
    zones = _make_nine(tmp_path)
    paths = zones.files()
    with closing(market.Desk(zones.root)._connect()) as db:
        assert market._shape_current(db) and db.execute("PRAGMA user_version").fetchone()[0] == 2
    host_seed = f"""INSERT INTO host_restore_state VALUES (1, 2, 'AR-2');
            INSERT INTO app_definitions VALUES ('a',1,1,1,'','','issuer','as_of_date','private',
                '{{}}','{{}}','{RUN_DIGEST}','{RUN_DIGEST}',1,'');"""
    _sql(paths[HOST], host_seed)
    assert _open_iq(zones.accounts_dir, Layout(zones.root), None)[1] is not None
    for backup in zones.accounts_dir.glob("iq.db.before-*"):
        backup.unlink()
    iq_seed = f"""PRAGMA journal_mode=DELETE;
        INSERT INTO ideas VALUES (1,1,'title','[]','draft',1,'','');
        INSERT INTO research_notes VALUES (1,'note','public',1,'draft',NULL,1,NULL,NULL,NULL,'','');
        INSERT INTO scenario_checkpoints VALUES ('{CHECKPOINT}',1,'p','i',NULL,'run',1,'digest',
            'title',1,'separate','{{}}','[]','{{}}','');"""
    _sql(paths[IQ], iq_seed)
    return paths


def test_pinned_schemas_are_read_only(stores: Paths, tmp_path: Path) -> None:
    before = _fingerprints(tmp_path)
    with closing(sqlite3.connect(stores[IQ])) as writer:
        writer.execute("BEGIN IMMEDIATE")
        assert health(stores) == HealthReport("healthy", frozenset(), ())
        if os.name == "posix":
            child = """import sqlite3, sys
sqlite3.connect(sys.argv[1], timeout=0).execute('BEGIN IMMEDIATE')"""
            result = _child(child, stores[IQ], check=False)
            assert result.returncode == 1 and b"database is locked" in result.stderr
        writer.rollback()
        writer.execute("BEGIN EXCLUSIVE")
        assert _outcome(health(stores)) == ("unhealthy", {IQ}, ["store_busy"])
    assert _fingerprints(tmp_path) == before


@pytest.mark.skipif(os.name != "posix", reason="POSIX VFS probe")
def test_journal_probe_io_error_closes_delete_store_reads(
    stores: Paths, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = stores[IQ].resolve()
    assert _rows(path, "PRAGMA journal_mode") == [("delete",)]
    error = sqlite3.OperationalError("disk I/O error")
    error.sqlite_errorcode = sqlite3.SQLITE_IOERR
    probe = Mock(spec=sqlite3.Connection)
    probe.execute.side_effect = error
    real_connect = sqlite3.connect

    def open_probe(database: str, *, uri: bool = False, timeout: float = 5.0) -> sqlite3.Connection:
        if database == path.as_uri() + "?mode=ro&nolock=1":
            return probe
        return real_connect(database, uri=uri, timeout=timeout)

    monkeypatch.setattr(ops_health.sqlite3, "connect", open_probe)
    with pytest.raises(sqlite3.OperationalError) as raised:
        ops_health._journal_header_mode(path, isolated=False)
    assert raised.value is error
    assert _outcome(health(stores)) == ("unhealthy", {IQ}, ["integrity_check_failed"])
    probe.execute.assert_called_with("PRAGMA journal_mode")
    assert probe.close.call_count == 2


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
        _child(HOT, path)
        with pytest.raises(sqlite3.OperationalError) as error:
            _rows(path, "SELECT title FROM ideas")
        assert error.value.sqlite_errorcode == sqlite3.SQLITE_READONLY_ROLLBACK
    elif sql is None:
        location = "SELECT rootpage,page_size FROM sqlite_schema,pragma_page_size WHERE name='runs'"
        [(page, size)] = _rows(path, location, "ro&immutable=1")
        with path.open("r+b") as stream:
            stream.seek((page - 1) * size)
            stream.write(b"\x00")  # Invalid b-tree page type, leaving the schema page intact.
    else:
        _sql(path, sql)
    before = _fingerprints(path.parent)
    status, closed, codes = _outcome(health(stores))
    assert _fingerprints(path.parent) == before
    assert (status, closed) == ("unhealthy", {store})
    required = {None: "integrity_check_failed", ORPHAN: "foreign_key_violation"}
    required.update({GENERATED_MARKET: "schema_mismatch", HOT: "hot_journal_present"})
    assert (code := required.get(sql)) is None or codes == [code]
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
    finding = HealthFinding(store, f"pending_{table}", "degraded", count=1)
    assert health(stores) == HealthReport("degraded", frozenset(), (finding,))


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
    options: EvaluateOptions = {"editions_dir": tmp_path, "expected_editions": manifest}
    assert health(stores, **options).status == "healthy"
    target = tmp_path / list(manifest)[1]
    if mutation in {"missing", "symlink"}:
        target.unlink()
    if mutation == "hardlink":
        os.link(target, tmp_path / "companion.html")
    elif mutation == "symlink":
        try:
            target.symlink_to(tmp_path / next(iter(manifest)))
        except OSError as error:
            if os.name != "nt" or getattr(error, "winerror", None) != 1314:
                raise
            pytest.skip("Windows symlink privilege is unavailable")
    elif mutation in {"digest", "size"}:
        target.write_bytes(b"X" if mutation == "digest" else b"XX")
    report = health(stores, **options)
    (finding,) = report.findings
    assert report.status == "unhealthy"
    assert (finding.code, finding.revision_id) == ("edition_integrity_failed", "rev-1")
    assert ("regular file" if mutation.endswith("link") else mutation) in finding.detail


def test_fts_current_stale_missing_and_rebuilt(stores: Paths, tmp_path: Path) -> None:
    for folder, kind, latest in (("pub", "public", 1), ("priv", "private", 0)):
        sql = f"""INSERT INTO runs VALUES ('{folder}','{folder}',NULL,'i',NULL,'issuer',NULL,NULL,
                NULL,NULL,'{kind}',NULL,NULL,NULL,1,{latest},0,'diff','','','{RUN_DIGEST}',
                '','{{}}','{{}}','[]','[]','');"""
        _sql(stores["library.db"], sql)
    catalog = stores[CATALOG]
    public = f"INSERT INTO fts_public_passages VALUES ('p','i','pub','{RUN_DIGEST}','','','');"
    signal_row = "INSERT INTO fts_signal VALUES ('s','i','source',3,4,'story','title','excerpt');"
    rebuild = "DELETE FROM fts_public_passages; DELETE FROM fts_signal;" + public + signal_row
    args: EvaluateOptions = {"expected_passage_ids": frozenset({"p"})}
    args["expected_signal_items"] = {"s": ("source", 3, 4)}
    wal = catalog.with_suffix(".db-wal")
    isolated = tmp_path / "isolated" / CATALOG
    with closing(sqlite3.connect(catalog)) as writer:
        writer.executescript("PRAGMA wal_autocheckpoint=0;" + rebuild)
        assert wal.stat().st_size > 0 and catalog.with_suffix(".db-shm").exists()
        before = _fingerprints(catalog.parent, isolated.parent)
        assert _outcome(health(stores)) == ("unhealthy", {CATALOG}, ["snapshot_inconsistent"])
        assert _fingerprints(catalog.parent) == before
    captured_health = partial(evaluate, stores | {CATALOG: isolated}, AUTH, isolated_snapshot=True)
    before = _fingerprints(isolated.parent)
    unchecked = [f"fts_{index}_unchecked" for index in ("public", "signal")]
    assert _outcome(captured_health(check_fts=False, **args)) == ("degraded", set(), unchecked)
    unavailable = ["fts_public_authority_unavailable"]
    assert _outcome(captured_health(**args)) == ("degraded", set(), unavailable)
    args["library_is_public_authority"] = True
    assert captured_health(**args).status == "healthy"
    assert _fingerprints(isolated.parent) == before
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
        code = "fts_public_lag" if "fts_public_passages" in sql else "fts_signal_lag"
        assert _outcome(evaluate(stores, AUTH, **args)) == ("unhealthy", {CATALOG}, [code])
        _sql(catalog, rebuild)
        assert evaluate(stores, AUTH, **args).status == "healthy"
    report = evaluate(stores, AUTH, expected_public_runs={"pub": RUN_DIGEST})
    assert _outcome(report) == ("degraded", set(), ["fts_signal_authority_unavailable"])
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

    incomplete = [replace(AUTH, reconciliation_complete=value) for value in (False, None)]
    invalid = (None, *incomplete, replace(AUTH, generation=1), replace(AUTH, revision="AR-1"))
    with closing(sqlite3.connect(stores[HOST])) as db:
        assert denied(AUTH) and not denied(AUTH, "public")
        db.executescript("INSERT INTO deal_entitlements VALUES ('ACME',1,'private_read',NULL,'')")
        assert not denied(AUTH)
        for actor, issuer in ((True, "id:Acme"), (1, " id:Acme "), (0, "id:Acme"), (1, "")):
            assert denied(AUTH, "public", actor, issuer) and denied(AUTH, "private", actor, issuer)
        assert denied(replace(AUTH, revoked_grants=frozenset({(1, "acme")})))
        assert denied(replace(AUTH, disabled_accounts=frozenset({1})))
        assert all(denied(auth) for auth in invalid)
        db.execute("DELETE FROM host_restore_state")
        assert denied(AUTH)
    outcome = ("unhealthy", {HOST}, ["authority_unreconciled"])
    assert all(_outcome(health(stores, authority=auth)) == outcome for auth in invalid)


@pytest.mark.parametrize(
    ("issuer", "access_closed"),
    [
        ("vendor:Acme", True),
        ("id:vendor:Acme", True),
        ("ID:vendor:Acme", True),
        ("Id:vendor:Acme", True),
        ("vendor:acme", False),
    ],
)
def test_edition_grant_checks_exact_issuer_revocation(
    stores: Paths, issuer: str, access_closed: bool
) -> None:
    _sql(
        stores[HOST],
        """INSERT INTO deal_entitlements VALUES
           ('ID:vendor:Acme',1,'private_read',NULL,''),
           ('Id:vendor:Acme',1,'private_read',NULL,'');""",
    )
    authority = replace(AUTH, revoked_grants=frozenset({(1, "vendor:Acme")}))
    with closing(sqlite3.connect(stores[HOST])) as db:
        denied = ops_health.check_edition_grant(
            db, authority, actor_id=1, issuer_id=issuer, revision_id="rev-1", mnpi_label="private"
        )
        assert denied.access_closed
        _sql(
            stores[HOST],
            "INSERT INTO deal_entitlements VALUES ('vendor:acme',1,'private_read',NULL,'')",
        )
        result = ops_health.check_edition_grant(
            db, authority, actor_id=1, issuer_id=issuer, revision_id="rev-1", mnpi_label="private"
        )
    assert result.access_closed is access_closed


@pytest.mark.parametrize("issuer", ["id:", "ID:", None, 17])
def test_invalid_edition_issuer_closes_both_labels(stores: Paths, issuer: object) -> None:
    labels: tuple[Literal["public", "private"], ...] = ("public", "private")
    with closing(sqlite3.connect(stores[HOST])) as db:
        db.execute("INSERT INTO deal_entitlements VALUES ('id:',1,'private_read',NULL,'')")
        for label in labels:
            result = ops_health.check_edition_grant(
                db, AUTH, actor_id=1, issuer_id=cast(str, issuer), revision_id="r", mnpi_label=label
            )
            assert result.access_closed


def test_edition_grant_strips_only_one_id_prefix(stores: Paths) -> None:
    labels: tuple[Literal["public", "private"], ...] = ("public", "private")
    with closing(sqlite3.connect(stores[HOST])) as db:
        db.execute("INSERT INTO deal_entitlements VALUES ('acme',1,'private_read',NULL,'')")
        for label in labels:
            result = ops_health.check_edition_grant(
                db, AUTH, actor_id=1, issuer_id="id:id:acme", revision_id="r", mnpi_label=label
            )
            assert result.access_closed == (label == "private")


def test_expected_editions_require_a_directory(stores: Paths) -> None:
    assert health(stores, expected_editions={}).status == "healthy"
    expected = {"edition.html": (RUN_DIGEST, 1)}
    assert _outcome(health(stores, expected_editions=expected)) == (
        "unhealthy",
        set(),
        ["edition_integrity_failed"],
    )


@pytest.mark.parametrize(("generation", "revision"), [(1.5, "AR-2"), (2, " "), (2, b"AR-2")])
def test_malformed_restore_pin_is_distinct_from_missing_authority(
    stores: Paths, generation: object, revision: object
) -> None:
    with closing(sqlite3.connect(stores[HOST])) as db, db:
        db.execute(
            "UPDATE host_restore_state SET generation=?, authority_revision=?",
            (generation, revision),
        )
    assert _outcome(health(stores, authority=None)) == (
        "unhealthy",
        {HOST},
        ["authority_pin_invalid"],
    )


@pytest.mark.parametrize(
    "ddl",
    [
        """DROP TABLE options; CREATE TABLE options (
               id INTEGER PRIMARY KEY CHECK (id = 2), value TEXT NOT NULL)""",
        """DROP TABLE aliases; CREATE TABLE aliases (
               position INTEGER PRIMARY KEY, name TEXT NOT NULL, borrower_name TEXT NOT NULL,
               name_key TEXT NOT NULL, borrower_key TEXT NOT NULL, UNIQUE (name, borrower_key))""",
    ],
)
def test_market_constraint_drift_is_a_schema_mismatch(stores: Paths, ddl: str) -> None:
    _sql(stores[MARKET], ddl)
    assert _outcome(health(stores)) == ("unhealthy", {MARKET}, ["schema_mismatch"])


def test_market_additive_migration_preserves_pinned_schema(stores: Paths) -> None:
    path = stores[MARKET]
    _sql(path, "ALTER TABLE tabs DROP COLUMN tab_kind")
    with closing(sqlite3.connect(path, isolation_level=None)) as db:
        market._migrate(db)
    assert health(stores).status == "healthy"


@pytest.mark.parametrize(
    ("sql", "code"),
    [
        ("INSERT INTO fts_public_passages SELECT * FROM fts_public_passages", "fts_public_lag"),
        (
            (
                "INSERT INTO fts_public_passages "
                "SELECT passage_id,issuer_id,run_folder,run_digest,source_name,page_ref,"
                "'different' FROM fts_public_passages WHERE passage_id='p1'"
            ),
            "fts_public_lag",
        ),
        (
            (
                "UPDATE fts_public_passages SET run_folder=CASE run_folder"
                " WHEN 'a' THEN 'b' ELSE 'a' END,"
                " run_digest=CASE run_digest WHEN 'd1' THEN 'd2' ELSE 'd1' END,"
                " issuer_id=CASE issuer_id WHEN 'i1' THEN 'i2' ELSE 'i1' END"
            ),
            "fts_public_lag",
        ),
        (
            "UPDATE fts_public_passages SET issuer_id='other' WHERE passage_id='p1'",
            "fts_public_lag",
        ),
        ("INSERT INTO fts_signal SELECT * FROM fts_signal", "fts_signal_lag"),
        (
            "INSERT INTO fts_signal VALUES ('s','other','src',1,1,'news','different','excerpt')",
            "fts_signal_lag",
        ),
    ],
)
def test_fts_checks_passage_associations_and_unique_identities(
    stores: Paths, sql: str, code: str
) -> None:
    _sql(
        stores[CATALOG],
        """INSERT INTO fts_public_passages VALUES
               ('p1','i1','a','d1','','',''), ('p2','i2','b','d2','','',''),
               ('p3','i2','b','d2','','','');
           INSERT INTO fts_signal VALUES ('s','i1','src',1,1,'news','title','excerpt');""",
    )
    options: EvaluateOptions = {
        "expected_public_runs": {"a": "d1", "b": "d2"},
        "expected_public_passages": {
            "p1": ("a", "d1", "i1"),
            "p2": ("b", "d2", "i2"),
            "p3": ("b", "d2", "i2"),
        },
        "expected_signal_items": {"s": ("src", 1, 1)},
    }
    assert health(stores, **options).status == "healthy"
    _sql(stores[CATALOG], sql)
    assert _outcome(health(stores, **options)) == ("unhealthy", {CATALOG}, [code])


def test_live_public_fts_reports_missing_passage_mapping_for_multiple_runs(stores: Paths) -> None:
    _sql(
        stores["library.db"],
        """INSERT INTO runs VALUES
            ('a','a',NULL,'i1',NULL,'Issuer One',NULL,NULL,NULL,NULL,'public',NULL,NULL,NULL,
             1,1,0,'diff','','','d1','','{}','{}','[]','[]',''),
            ('b','b',NULL,'i2',NULL,'Issuer Two',NULL,NULL,NULL,NULL,'public',NULL,NULL,NULL,
             1,1,0,'diff','','','d2','','{}','{}','[]','[]','');""",
    )
    catalog = stores[CATALOG]
    _sql(
        catalog,
        """INSERT INTO fts_public_passages VALUES
            ('p1','i1','a','d1','','',''), ('p2','i2','b','d2','','','');""",
    )
    check = partial(evaluate, stores, AUTH, library_is_public_authority=True)
    expected = {"p1": ("a", "d1", "i1"), "p2": ("b", "d2", "i2")}
    assert check(expected_public_passages=expected, expected_signal_items={}).status == "healthy"
    _sql(
        catalog,
        "UPDATE fts_public_passages SET passage_id=CASE passage_id"
        " WHEN 'p1' THEN 'p2' ELSE 'p1' END",
    )
    findings = (
        HealthFinding(
            CATALOG,
            "fts_public_authority_unavailable",
            "degraded",
            "Authoritative passage-to-run mapping unavailable.",
        ),
        HealthFinding(
            CATALOG, "fts_signal_authority_unavailable", "degraded", "Authority unavailable."
        ),
    )
    assert check() == HealthReport("degraded", frozenset(), findings)
    lag = ("unhealthy", {CATALOG}, ["fts_public_lag"])
    assert _outcome(check(expected_public_passages=expected, expected_signal_items={})) == lag
    _sql(catalog, "DELETE FROM fts_public_passages WHERE run_folder='b'")
    assert _outcome(check(expected_signal_items={})) == lag


def test_explicit_public_fts_reports_missing_passage_mapping_for_multiple_runs(
    stores: Paths,
) -> None:
    catalog = stores[CATALOG]
    _sql(
        catalog,
        """INSERT INTO fts_public_passages VALUES
            ('p2','i1','a','d1','','',''), ('p1','i2','b','d2','','','');""",
    )
    check = partial(health, stores, library_is_public_authority=False)
    expected_runs = {"a": "d1", "b": "d2"}
    finding = HealthFinding(
        CATALOG,
        "fts_public_authority_unavailable",
        "degraded",
        "Authoritative passage-to-run mapping unavailable.",
    )
    assert check(expected_public_runs=expected_runs) == HealthReport(
        "degraded", frozenset(), (finding,)
    )
    _sql(catalog, "DELETE FROM fts_public_passages WHERE run_folder='b'")
    assert _outcome(check(expected_public_runs=expected_runs)) == (
        "unhealthy",
        {CATALOG},
        ["fts_public_lag"],
    )
    assert check(expected_public_runs={"a": "d1"}).status == "healthy"
    _sql(catalog, "DELETE FROM fts_public_passages")
    assert check(expected_public_runs={}).status == "healthy"


@pytest.mark.parametrize("isolated", [False, True])
@pytest.mark.parametrize("length", [0, 1, 31, 32, None])
def test_wal_header_boundary(tmp_path: Path, isolated: bool, length: int | None) -> None:
    path = (tmp_path / "wal.db").resolve()
    wal = path.with_suffix(".db-wal")
    shm = path.with_suffix(".db-shm")
    _sql(path, "PRAGMA journal_mode=WAL; CREATE TABLE records (value INTEGER)")
    main = path.read_bytes()
    with closing(sqlite3.connect(path)) as writer:
        writer.executescript("PRAGMA wal_autocheckpoint=0; INSERT INTO records VALUES (1)")
        frames = wal.read_bytes()[:length]
    path.write_bytes(main)
    wal.write_bytes(frames)
    with ExitStack() as stack:
        opened = ops_health._open_ro("test", path, stack, isolated=isolated)
        if length in {1, 31} or (not isolated and length != 0):
            assert isinstance(opened, HealthFinding) and opened.code == "snapshot_inconsistent"
        else:
            assert isinstance(opened, tuple)
            db, mode = opened
            assert mode == "wal"
            assert db.execute("SELECT value FROM records").fetchall() == (
                [(1,)] if length is None else []
            )
    assert path.read_bytes() == main and wal.read_bytes() == frames and not shm.exists()


def test_live_wal_commit_during_immutable_open_closes_reads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = (tmp_path / "wal.db").resolve()
    _sql(path, "PRAGMA journal_mode=WAL; CREATE TABLE records (value INTEGER)")
    before = {}
    snapshot_uri = ops_health._snapshot_uri

    def commit_then_open(source: Path, mode: str, active_wal: bool, stack: ExitStack) -> str:
        writer.executescript("PRAGMA wal_autocheckpoint=0; INSERT INTO records VALUES (1)")
        before.update({p: p.read_bytes() for p in tmp_path.iterdir()})
        return snapshot_uri(source, mode, active_wal, stack)

    with closing(sqlite3.connect(path)) as writer, ExitStack() as stack:
        monkeypatch.setattr(ops_health, "_snapshot_uri", commit_then_open)
        result = ops_health._open_ro("test", path, stack, isolated=False)
        assert isinstance(result, HealthFinding) and result.code == "snapshot_inconsistent"
        assert before and {p: p.read_bytes() for p in tmp_path.iterdir()} == before
