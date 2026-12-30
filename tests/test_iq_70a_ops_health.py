"""Frozen AE-70A-02 and AE-70A-04 through AE-70A-07."""

import hashlib
import shutil
import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

import pytest

from deploy_workflow.accounts import screens, watchlists
from deploy_workflow.accounts import store as accounts
from deploy_workflow.credit_os import library_store
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import store as iq_store
from deploy_workflow.signal import store as signal
from deploy_workflow.storage_core import host_private, ops_health, shared_catalog
from deploy_workflow.storage_core.external_authority import Authority
from react_frontend import _open_iq, market

Paths = dict[str, Path]
AUTH = Authority(
    "AR-2", 2, datetime(2026, 1, 7, tzinfo=UTC), frozenset(), reconciliation_complete=True
)
HOST, CATALOG = "host_private.db", "shared_catalog.db"
WATCHLISTS, IQ = "watchlists.db", "iq.db"
PUBLIC_DIGEST = "a" * 64


def _sql(path: Path, script: str) -> None:
    with closing(sqlite3.connect(path)) as db:
        db.executescript(script)


@pytest.fixture(scope="module")
def initialized(tmp_path_factory: pytest.TempPathFactory) -> Paths:
    root = tmp_path_factory.mktemp("ops")
    acct, host = root / "accounts", root / "host"
    with (
        closing(accounts.open_db(acct)),
        closing(signal.open_db(root)),
        closing(host_private.open_host_private(host)) as private,
        closing(shared_catalog.open_shared_catalog(root)),
        closing(library_store.open_db(root / "lib", create=True)),
        closing(market.Desk(root)._connect()),
        screens.Store(acct)._db(),
    ):
        private.execute("INSERT INTO host_restore_state VALUES (1, 2, 'AR-2')")
        private.commit()
    watchlists.WatchlistStore(acct)
    assert _open_iq(acct, Layout(root), None)[1] is not None
    _sql(acct / "iq.db", "PRAGMA journal_mode=DELETE")
    return {
        **{name: acct / name for name in ("accounts.db", "watchlists.db", "screens.db", "iq.db")},
        HOST: host / HOST,
        CATALOG: root / CATALOG,
        "library.db": root / "lib/library.db",
        "_engine/market.sqlite": root / "_engine/market.sqlite",
        "signal.db": root / "signal/signal.db",
    }


@pytest.fixture
def stores(initialized: Paths, tmp_path: Path) -> Paths:
    return {name: shutil.copyfile(path, tmp_path / path.name) for name, path in initialized.items()}


def test_pinned_outer_store_schema_matches_startup(initialized: Paths) -> None:
    assert ops_health._ACCOUNTS_META == (str(len(accounts.MIGRATIONS)), accounts.scripts_hash(4))
    assert ops_health._SIGNAL_META == (str(len(signal.MIGRATIONS)), signal.scripts_hash(15))
    assert ops_health._IQ_META == (str(iq_store.SCHEMA_VERSION), iq_store._SCHEMA_HASH)
    with closing(sqlite3.connect(initialized["iq.db"])) as db:
        meta = library_store.read_meta(db)
    suffix = "_schema_sha256"
    names = {key.removesuffix(suffix) for key in meta if key.endswith(suffix)}
    assert ops_health.IQ_FAMILIES == {
        name: (int(meta[name + "_schema_version"]), meta[name + suffix]) for name in names
    }
    assert ops_health._MARKET_VERSION == market._STORE_VERSION
    with closing(sqlite3.connect(initialized["_engine/market.sqlite"])) as db:
        assert market._shape_current(db) and ops_health._market_schema(db)


@pytest.mark.parametrize(
    ("store", "sql"),
    [
        ("accounts.db", "UPDATE meta SET value='3' WHERE key='schema_version'"),
        ("accounts.db", "UPDATE meta SET value='wrong' WHERE key='schema_hash'"),
        ("watchlists.db", "ALTER TABLE watchlists DROP COLUMN origin_state"),
        ("screens.db", "ALTER TABLE save_operations DROP COLUMN binding_digest"),
        ("screens.db", "DROP TABLE screen_app_refs"),
        ("iq.db", "UPDATE meta SET value='1' WHERE key='schema_version'"),
        ("iq.db", "UPDATE meta SET value='wrong' WHERE key='schema_hash'"),
        ("iq.db", "UPDATE meta SET value='wrong' WHERE key='chat_schema_sha256'"),
        ("iq.db", "DROP TABLE monitoring_publish_ops"),
        ("iq.db", "PRAGMA journal_mode=WAL"),
        (HOST, "PRAGMA user_version=4"),
        (HOST, "PRAGMA user_version=7"),
        (HOST, "DROP TRIGGER adm_audit_log_no_delete"),
        ("library.db", "UPDATE meta SET value='2' WHERE key='schema_version'"),
        ("_engine/market.sqlite", "PRAGMA user_version=1"),
        ("_engine/market.sqlite", "ALTER TABLE state ADD COLUMN stray TEXT"),
        ("signal.db", "UPDATE meta SET value='14' WHERE key='schema_version'"),
        ("signal.db", "UPDATE meta SET value='wrong' WHERE key='schema_hash'"),
        (CATALOG, "PRAGMA user_version=2"),
    ],
)
def test_schema_mismatch_closes_affected_store(stores: Paths, store: str, sql: str) -> None:
    _sql(stores[store], sql)
    report = ops_health.evaluate_ops_health(stores, AUTH, check_fts=False)
    assert report.status == "unhealthy" and report.reads_closed_stores == {store}
    if sql == "DROP TABLE monitoring_publish_ops":
        assert any(f.code == "pending_marker_table_missing" for f in report.findings)


@pytest.mark.parametrize(
    ("store", "table", "row"),
    [
        (WATCHLISTS, "watchlists", "'w',1,'w','issuers','[]',0,0,0,'','','private@example.org'"),
        ("screens.db", "screens", "'s',1,'{}',0,0,'','','private@example.org'"),
        (IQ, "pub_operations", "'p',1,1,1,'[]',0,'','','','[]','{}','[]','committed_iq','','',''"),
        ("iq.db", "monitoring_publish_ops", "1,'p','[]','[]',0,'',''"),
        (
            "iq.db",
            "scenario_transfers",
            f"'{32 * '0'}','c',1,'p','r',1,NULL,NULL,'checkpoint_only',NULL,'',''",
        ),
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
    report = ops_health.evaluate_ops_health(stores, AUTH, check_fts=False)
    (finding,) = report.findings
    assert report.status == "degraded"
    assert (finding.store, finding.code, finding.count) == (store, f"pending_{table}", 1)
    assert finding.detail == "" and finding.revision_id is None


@pytest.mark.parametrize("mutation", ["missing", "digest", "size", "regular file"])
def test_edition_finding_revision(stores: Paths, tmp_path: Path, mutation: str) -> None:
    manifest = {}
    for number, content in enumerate((b"A", b"B", b"C")):
        digest = hashlib.sha256(content).hexdigest()
        name = f"{digest}.html"
        (tmp_path / name).write_bytes(content)
        manifest[name] = (digest, 1)
        _sql(
            stores[HOST],
            "INSERT INTO deliv_revisions VALUES "
            f"('rev-{number}','i','run','digest',1,'public','',"
            f"'published',0,{number + 1},NULL,'{{}}','{digest}','')",
        )
    options = {"editions_dir": tmp_path, "expected_editions": manifest}
    report = ops_health.evaluate_ops_health(stores, AUTH, check_fts=False, **options)
    assert report.status == "healthy"
    target = tmp_path / list(manifest)[1]
    target.unlink()
    if mutation == "regular file":
        target.symlink_to(tmp_path / next(iter(manifest)))
    elif mutation != "missing":
        target.write_bytes(b"X" if mutation == "digest" else b"XX")
    report = ops_health.evaluate_ops_health(stores, AUTH, check_fts=False, **options)
    (finding,) = report.findings
    assert report.status == "unhealthy"
    assert (finding.code, finding.revision_id) == ("edition_integrity_failed", "rev-1")
    assert mutation in finding.detail


def test_fts_current_stale_missing_and_rebuilt(stores: Paths) -> None:
    _sql(
        stores["library.db"],
        "INSERT INTO runs (folder,run_key,issuer_key,issuer_name,case_kind,"
        "publication_verified,latest,delivery_sha256,workflow_sha256,completion_sha256,"
        "manifest_sha256,run_fingerprint_sha256,catalogue_json,run_summary_json,"
        "not_assessable_json,delivered_with_gaps_json,updated_at) "
        f"VALUES ('run','r','i','issuer','public',1,1,'diff','','','{PUBLIC_DIGEST}',"
        "'','{}','{}','[]','[]','')",
    )
    catalog = stores[CATALOG]
    public = f"INSERT INTO fts_public_passages VALUES ('p','i','run','{PUBLIC_DIGEST}','','','');"
    signal_row = "INSERT INTO fts_signal VALUES ('s','i','source',3,4,'story','title','excerpt');"
    rebuild = "DELETE FROM fts_public_passages; DELETE FROM fts_signal;" + public + signal_row
    passages = frozenset({"p"})
    args = {"expected_signal_items": {"s": ("source", 3, 4)}, "expected_passage_ids": passages}
    _sql(catalog, rebuild)
    before = {name: path.read_bytes() for name, path in stores.items()}
    result = ops_health.evaluate_ops_health(stores, AUTH, **args)
    assert result == ops_health.HealthReport("healthy", frozenset(), ())
    assert {name: path.read_bytes() for name, path in stores.items()} == before
    for sql, code in (
        ("UPDATE fts_public_passages SET run_digest='old'", "fts_public_lag"),
        ("UPDATE fts_public_passages SET passage_id='other'", "fts_public_lag"),
        ("DELETE FROM fts_public_passages", "fts_public_lag"),
        ("UPDATE fts_signal SET ai_epoch=2", "fts_signal_lag"),
        ("UPDATE fts_signal SET excerpt_epoch=2", "fts_signal_lag"),
        ("UPDATE fts_signal SET source_id='other'", "fts_signal_lag"),
        ("DELETE FROM fts_signal", "fts_signal_lag"),
    ):
        _sql(catalog, sql)
        result = ops_health.evaluate_ops_health(stores, AUTH, **args)
        assert result.status == "unhealthy" and {f.code for f in result.findings} == {code}
        _sql(catalog, rebuild)
        assert ops_health.evaluate_ops_health(stores, AUTH, **args).status == "healthy"


def test_fts_authorities_degrade_independently(stores: Paths) -> None:
    report = ops_health.evaluate_ops_health(stores, AUTH, expected_public_runs={})
    assert report.status == "degraded"
    assert [f.code for f in report.findings] == ["fts_signal_authority_unavailable"]
    stores.pop("library.db")
    report = ops_health.evaluate_ops_health(stores, AUTH, expected_signal_items={})
    assert [(f.code, f.severity) for f in report.findings if f.store == CATALOG] == [
        ("fts_public_authority_unavailable", "degraded")
    ]


def test_edition_grant_and_health_require_live_authority(stores: Paths) -> None:
    with closing(sqlite3.connect(stores[HOST])) as db:

        def denied(auth: Authority | None, label: Literal["private", "public"] = "private") -> bool:
            result = ops_health.check_edition_grant(
                db, auth, actor_id=1, issuer_id="id:Acme", revision_id="rev-1", mnpi_label=label
            )
            assert result.detail == ("Unavailable" if result.access_closed else "")
            return result.access_closed

        assert denied(AUTH) and not denied(AUTH, "public")
        db.execute("INSERT INTO deal_entitlements VALUES ('ACME',1,'private_read',NULL,'')")
        db.commit()
        assert not denied(AUTH)
        assert denied(replace(AUTH, revoked_grants=frozenset({(1, "acme")})))
        assert denied(replace(AUTH, disabled_accounts=frozenset({1})))
        for authority in (
            None,
            replace(AUTH, reconciliation_complete=False),
            replace(AUTH, reconciliation_complete=None),
            replace(AUTH, generation=1),
            replace(AUTH, revision="AR-1"),
        ):
            assert denied(authority)
            health = ops_health.evaluate_ops_health(stores, authority, check_fts=False)
            assert (health.status, health.reads_closed_stores) == ("unhealthy", {HOST})
            assert [f.code for f in health.findings] == ["authority_unreconciled"]
        db.execute("DELETE FROM host_restore_state")
        assert denied(AUTH)
