"""FX-19 restore observations from the frozen Wave 2 examples."""

import hashlib
import json
import shutil
from contextlib import ExitStack, closing
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path
from sqlite3 import Connection, IntegrityError, OperationalError, Row, connect

import pytest
import test_ae8_storage_isolation_backup_answer_key as ae8
from p7_storage_fixtures import make_current_stores
from test_iq_40a_publication_authority import ProofKey
from test_iq_70a_ops_health import AUTH, CATALOG, HOST, IQ, MARKET, Paths, _sql, stores

from deploy_workflow.accounts import attempts, entitlements, sessions
from deploy_workflow.accounts.screens import Store as ScreenStore
from deploy_workflow.credit_os import library_store
from deploy_workflow.handoff_contract import AdmittedSignalItem, AdmittedSignalSet
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import edition_rights, notes, thesis
from deploy_workflow.iq import publication_authority as publication
from deploy_workflow.iq.evidence_resolver import EvidenceConfig
from deploy_workflow.iq.publication_service import Edition
from deploy_workflow.signal import ai_ledger
from deploy_workflow.signal import store as signal_store
from deploy_workflow.storage_core import external_authority as auth
from deploy_workflow.storage_core import fact_publisher, ops_health, reconciler
from deploy_workflow.storage_core.protocols import StoreError
from tools.backup_stores import backup, restore

__all__ = ["stores"]

local_appdata = ae8.local_appdata
_EDITION, _HTML = "credit-snapshot.html", b"<!doctype html><title>Monday credit snapshot</title>"
_health = partial(ops_health.evaluate_ops_health, check_fts=False)
_ACCOUNT_ROWS = """INSERT INTO accounts
    (id, identity_key, display_name, email, profile_type, created_at)
    VALUES (21,'test:a','Enabled','a@example.test','analyst','2026-01-01T00:00:00Z'),
           (22,'test:b','Disabled','b@example.test','analyst','2026-01-01T00:00:00Z');"""
_DISABLED_SIGN_IN_ROWS = """INSERT INTO sessions VALUES ('session',22,'','','');
INSERT INTO invites VALUES (22,X'01',X'02','','');
INSERT INTO devices VALUES ('device',22,'');
INSERT INTO sign_in_attempts VALUES ('p:dev:device',1,'',NULL);"""
_HOST_ROWS = """UPDATE schema_meta SET value='1' WHERE key='desk_roster_rev';
INSERT INTO desk_roster VALUES ('credit',1,'active',1,1,'Monday'),
    ('credit',21,'active',1,1,'Monday'),('credit',22,'active',1,1,'Monday'),
    ('other',21,'active',1,1,'Monday');
INSERT INTO app_shares VALUES ('share','a',1,21,'credit',1,1,'active',NULL,'Monday','Monday');
INSERT INTO deal_entitlements VALUES ('id:issuer',21,'private_read',1,'Monday'),
    ('other',22,'private_read',1,'Monday'),('other',23,'private_read',1,'Monday');
INSERT INTO fts_notes VALUES (41,'id:issuer','public',1,'Withdrawn note','Monday body'),
    ('42','id:issuer','private',1,'Retained note','Monday body');"""
_IQ_ROWS = """INSERT INTO ideas VALUES (41,1,'Withdrawn note','[]','published',1,'Monday','Monday'),
        (42,1,'Retained note','[]','published',1,'Monday','Monday');
    INSERT INTO research_notes (idea_id,note_kind,mnpi_label,owner_id,status,created_at,updated_at)
        VALUES (41, 'note', 'public', 1, 'published', 'Monday', 'Monday'),
               (42, 'note', 'private', 1, 'published', 'Monday', 'Monday');
    INSERT INTO thesis_versions VALUES (41, 41, 1, 'Public edition', '["id:issuer"]', 'Monday'),
        (42, 42, 1, 'Edition text', '["id:issuer"]', 'Monday');
    INSERT INTO pub_operations VALUES ('edition',42,1,1,'[21]',0,'','','','[]','{}','[]',
        'receipt_recorded','Monday','Monday','Monday');"""


def _authority(path: Path, *, complete: bool = True, revoked_source: int | None = None) -> Path:
    record = {
        "authority_revision": "AR-1" if complete else "AR-1P",
        "restore_generation": 2,
        "dated_at": "2026-01-06T12:00:00+00:00",
        "reconciliation_complete": complete,
        "revoked_grants": [{"actor_id": 21, "issuer_id": "ID:ISSUER"}],
        "disabled_accounts": [22],
        "revoked_desk_memberships": [{"actor_id": 21, "desk_id": "credit"}],
        "withdrawn_notes": [41],
        "revoked_signal_sources": [str(revoked_source)] if revoked_source is not None else [],
    }
    path.write_text(json.dumps(record), encoding="utf-8")
    return path


def _seed_signal(root: Path, path: Path) -> tuple[int, int]:
    source_ids: list[int] = []
    with closing(signal_store.open_db(root)) as signal, closing(connect(path)) as catalog, catalog:
        sql = "INSERT INTO fts_signal VALUES (?, 'id:issuer', ?, ?, ?, 'news', ?, '')"
        for name in ("revoked", "retained"):
            url = f"https://{name}.example.test/feed"
            source = signal_store.propose_source(signal, name, "news", url, "owner")
            signal_store.set_source_state(signal, source, "approved")
            policy = signal_store.set_source_policy(signal, source, ai_permitted=True)
            catalog.execute(sql, (name, source, policy["ai_epoch"], policy["excerpt_epoch"], name))
            source_ids.append(source)
    return source_ids[0], source_ids[1]


def _signal_entitlements(path: Path, ids: tuple[int, int]) -> list[bool]:
    with closing(connect(path)) as db:
        db.row_factory = Row
        identity = signal_store.get_meta(db, "store_id")
        assert identity
        admitted = [
            ai_ledger.AdmittedSource(
                source, "news", f"https://{name}.example.test/feed", True, 1, 1
            )
            for source, name in zip(ids, ("revoked", "retained"), strict=True)
        ]
        return [ai_ledger.source_entitled(db, identity, identity, src) for src in admitted]


def _seed_signal_stories(path: Path, ids: tuple[int, int]) -> None:
    with closing(connect(path)) as db, db:
        db.executemany(
            """INSERT INTO stories (id,source_id,title,link,link_key,title_key,
                                     published_at,fetched_at,summary)
               VALUES (?,?,'Story','https://example.test/story','story','story','','','Excerpt')""",
            enumerate(ids, 1),
        )
        db.executescript(
            """INSERT INTO issuers (id,name,aliases,created_by,created_at)
                   VALUES (1,'Issuer','[]','owner','');
               INSERT INTO issuer_story_ai VALUES (1,1,1,'config',''), (1,2,1,'config','');
               INSERT INTO story_ai (story_id,outcome,config_id,written_at,month)
                   VALUES (1,'invalid','config','',''), (2,'invalid','config','','');
               INSERT INTO story_ai_tries VALUES (1,1,1,NULL), (2,1,1,NULL);"""
        )


def _project_sealed_run(stores: Paths, run_dir: Path, admitted: AdmittedSignalSet) -> None:
    seal = ae8._SEAL | {"signal_authority": admitted.to_dict()}
    digest = ae8._delivery(run_dir, seal)
    folder = run_dir.name
    row = library_store.RunRow(
        folder=folder,
        run_key=folder,
        issuer_key="issuer",
        issuer_name="Issuer",
        publication_verified=1,
        latest=int(folder == "retained"),
        delivery_sha256=digest,
        workflow_sha256=digest,
        completion_sha256=digest,
        manifest_sha256=digest,
        run_fingerprint_sha256=digest,
        catalogue_json="{}",
        run_summary_json="{}",
        not_assessable_json="[]",
        delivered_with_gaps_json="[]",
        updated_at="now",
    )
    with closing(library_store.open_db(stores["library.db"].parent)) as db:
        write = library_store.RunWrite(row, {"run": {"folder": folder}})
        library_store.upsert_runs_atomic(db, upserts=[write], remove_folders=[], meta_updates={})
    fact_publisher.publish_run_facts(stores, run_dir, digest, ae8._facts(fact_publisher))
    for name, zone in ((CATALOG, "public"), (HOST, "private")):
        with closing(connect(stores[name])) as db, db:
            sql = f"""INSERT INTO fts_{zone}_passages
                (passage_id, issuer_id, run_folder, run_digest, body)
                VALUES (?, 'issuer', ?, ?, 'Debt')"""
            db.execute(sql, (folder, folder, digest))


@pytest.mark.parametrize("kind", ["filing", "news"])
def test_reconcile_purges_sealed_runs_against_uncommitted_signal_revocation(
    stores: Paths, tmp_path: Path, kind: str
) -> None:
    zones = ae8._zones(tmp_path)
    admitted_sources = {}
    with closing(signal_store.open_db(zones.root)) as db:
        identity = signal_store.get_meta(db, "store_id")
        assert identity
        for name in ("revoked", "retained"):
            url = f"https://{name}.example.test/feed"
            if kind == "filing":
                with db:
                    source = signal_store.insert_source(db, name, kind, url, "owner")
            else:
                source = signal_store.propose_source(db, name, kind, url, "owner")
            signal_store.set_source_state(db, source, "approved")
            policy = signal_store.set_source_policy(db, source, ai_permitted=kind == "news")
            item = AdmittedSignalItem(
                source, kind, url, False, policy["ai_epoch"], policy["excerpt_epoch"]
            )
            admitted_sources[name] = AdmittedSignalSet(identity, (item,))
    for name, admitted in admitted_sources.items():
        _project_sealed_run(stores, zones.run_dir().with_name(name), admitted)
    reconciler.reconcile(stores)
    tables = (
        (CATALOG, "public_lib_facts"),
        (HOST, "private_lib_facts"),
        (CATALOG, "fts_public_passages"),
        (HOST, "fts_private_passages"),
    )
    retained = {}
    for name, table in tables:
        assert ae8._rows(stores[name], f"SELECT DISTINCT run_folder FROM {table} ORDER BY 1") == [
            ("retained",),
            ("revoked",),
        ]
        sql = f"SELECT * FROM {table} WHERE run_folder = 'retained' ORDER BY rowid"
        retained[table] = ae8._rows(stores[name], sql)
    revoked = str(admitted_sources["revoked"].items[0].source_id)
    reconciler.reconcile(stores, replace(AUTH, revoked_signal_sources=frozenset({revoked})))
    for name, table in tables:
        assert ae8._rows(stores[name], f"SELECT * FROM {table} ORDER BY rowid") == retained[table]


def test_restore_revokes_signal_ai_entitlement(stores: Paths, tmp_path: Path) -> None:
    ids = _seed_signal(ae8._zones(tmp_path).root, stores[CATALOG])
    signal = stores["signal.db"]
    _seed_signal_stories(signal, ids)
    assert _signal_entitlements(signal, ids) == [True, True]
    meta = "SELECT key,value FROM meta WHERE key IN ('policy_epoch','signal_generation')"
    before = dict(ae8._rows(signal, meta))
    archive = tmp_path / "backup"
    backup(stores, archive)
    files = ae8._zones(tmp_path / "restored").files()
    authority_path = _authority(tmp_path / "authority.json", revoked_source=ids[0])
    restore(archive, files, authority_path=authority_path)

    restored = files["signal.db"]
    assert _signal_entitlements(restored, ids) == [False, True]
    policy = """SELECT state,shared_excerpt_permitted,ai_permitted,excerpt_epoch,ai_epoch
                FROM sources WHERE name IN ('revoked','retained') ORDER BY name DESC"""
    assert ae8._rows(restored, policy) == [("paused", 0, 0, 2, 2), ("approved", 1, 1, 1, 1)]
    assert ae8._rows(restored, "SELECT id,summary FROM stories ORDER BY id") == [
        (1, ""),
        (2, "Excerpt"),
    ]
    for sql in (
        "SELECT story_id FROM issuer_story_ai",
        "SELECT story_id FROM story_ai",
        "SELECT story_id FROM story_ai_tries",
    ):
        assert ae8._rows(restored, sql) == [(2,)]
    expected = {key: str(int(before[key]) + 1) for key in ("policy_epoch", "signal_generation")}
    assert dict(ae8._rows(restored, meta)) == expected
    reconciler.reconcile(files, auth.read_authority(authority_path=authority_path))
    assert dict(ae8._rows(restored, meta)) == expected


def _seed_excerpt_links(signal: Path) -> None:
    _sql(
        signal,
        """INSERT INTO sources (id,name,kind,url,state,proposed_by,created_at,
                                shared_excerpt_permitted,ai_permitted)
               VALUES (1,'News','news','https://news.example.test','approved','owner','',1,1),
                      (2,'Filings','filing','https://sec.example.test','approved','owner','',1,0);
           INSERT INTO stories (id,source_id,title,link,link_key,title_key,
                                published_at,fetched_at,summary)
               VALUES (1,1,'Debt markets','','1','debt markets','','','Acme Energy refinances'),
                      (2,1,'Acme Energy refinances','','2','acme energy','','','Details'),
                      (3,2,'Form 8-K','','3','form 8-k','','','Acme Energy refinances');
           INSERT INTO topics (id,name,keywords,kinds,created_by,created_at)
               VALUES (1,'Refinancing','["refinances"]','["news"]','owner','');
           INSERT INTO issuers (id,name,aliases,source_id,created_by,created_at)
               VALUES (1,'Acme Energy','[]',2,'owner','');
           INSERT INTO topic_stories VALUES (1,1), (1,2);
           INSERT INTO issuer_stories VALUES (1,1), (1,2), (1,3);
           INSERT INTO groups (id,name,visibility,created_by,created_at)
               VALUES (1,'Credit','everyone','owner','');
           INSERT INTO threads (id,group_id,story_id,created_at,topic_id,last_activity_at)
               VALUES (1,1,1,'',1,''), (2,1,2,'',1,'');
           INSERT INTO comments (thread_id,author,body,created_at)
               VALUES (1,'owner','Keep me','');""",
    )


@pytest.mark.parametrize("missing_fts", [False, True], ids=["indexed", "missing-fts"])
def test_reconcile_prunes_only_excerpt_derived_signal_links(
    stores: Paths, missing_fts: bool
) -> None:
    signal = stores["signal.db"]
    _seed_excerpt_links(signal)
    authority = replace(AUTH, revoked_signal_sources=frozenset({"1", "2"}))
    if missing_fts:
        _sql(signal, "DROP TRIGGER stories_au; DROP TABLE stories_fts;")
        with pytest.raises(auth.AuthorityUnavailableError) as refused:
            reconciler.reconcile(stores, authority)
        cause = refused.value.__cause__
        assert isinstance(cause, StoreError)
        assert str(cause) == "Missing stories_fts for Signal excerpt link pruning."
        assert ae8._rows(signal, "SELECT summary FROM stories WHERE id = 1") == [
            ("Acme Energy refinances",)
        ]
        return

    reconciler.reconcile(stores, authority)

    assert ae8._rows(signal, "SELECT id,summary FROM stories ORDER BY id") == [
        (1, ""),
        (2, ""),
        (3, ""),
    ]
    assert ae8._rows(signal, "SELECT topic_id,story_id FROM topic_stories") == [(1, 2)]
    assert ae8._rows(signal, "SELECT issuer_id,story_id FROM issuer_stories ORDER BY story_id") == [
        (1, 2),
        (1, 3),
    ]
    assert ae8._rows(signal, "SELECT id,topic_id FROM threads ORDER BY id") == [(1, None), (2, 1)]
    assert ae8._rows(signal, "SELECT thread_id,body FROM comments") == [(1, "Keep me")]


@pytest.mark.parametrize("missing_fts", [False, True], ids=["indexed", "missing-fts"])
def test_reconcile_clears_residual_thread_topic_after_match_removal(
    stores: Paths, missing_fts: bool
) -> None:
    signal = stores["signal.db"]
    _seed_excerpt_links(signal)
    _sql(
        signal,
        """DELETE FROM topic_stories WHERE topic_id = 1 AND story_id = 1;
           DELETE FROM issuer_stories WHERE issuer_id = 1 AND story_id = 1;
           UPDATE stories SET summary = '' WHERE source_id = 1;
           UPDATE sources SET state = 'paused', shared_excerpt_permitted = 0, ai_permitted = 0
               WHERE id = 1;""",
    )
    authority = replace(AUTH, revoked_signal_sources=frozenset({"1"}))
    if missing_fts:
        _sql(
            signal,
            "DROP TABLE topic_stories; DROP TABLE issuer_stories; "
            "DROP TRIGGER stories_au; DROP TABLE stories_fts;",
        )
        with pytest.raises(auth.AuthorityUnavailableError) as refused:
            reconciler.reconcile(stores, authority)
        cause = refused.value.__cause__
        assert isinstance(cause, StoreError)
        assert str(cause) == "Missing stories_fts for Signal excerpt link pruning."
        return

    meta = "SELECT value FROM meta WHERE key IN ('policy_epoch','signal_generation') ORDER BY key"
    expected = [(str(int(value) + 1),) for (value,) in ae8._rows(signal, meta)]
    reconciler.reconcile(stores, authority)

    assert ae8._rows(signal, "SELECT id,topic_id FROM threads ORDER BY id") == [(1, None), (2, 1)]
    assert ae8._rows(signal, "SELECT thread_id,body FROM comments") == [(1, "Keep me")]
    assert ae8._rows(signal, "SELECT topic_id,story_id FROM topic_stories") == [(1, 2)]
    assert ae8._rows(signal, meta) == expected
    reconciler.reconcile(stores, authority)
    assert ae8._rows(signal, meta) == expected


@pytest.mark.parametrize("paused", [False, True])
def test_reconcile_scrubs_signal_after_reapproval_with_permissions_off(
    stores: Paths, tmp_path: Path, paused: bool
) -> None:
    source, retained = _seed_signal(ae8._zones(tmp_path).root, stores[CATALOG])
    signal = stores["signal.db"]
    authority = replace(AUTH, revoked_signal_sources=frozenset({str(source)}))
    reconciler.reconcile(stores, authority)
    with closing(signal_store.open_db(ae8._zones(tmp_path).root)) as db:
        signal_store.set_source_state(db, source, "approved")
        _seed_signal_stories(signal, (source, retained))
        if paused:
            signal_store.set_source_state(db, source, "paused")
    _sql(
        signal,
        """INSERT INTO topics (id,name,keywords,kinds,created_by,created_at)
           VALUES (1,'Excerpt matches','["Excerpt"]','["news"]','owner','');
           INSERT INTO topic_stories VALUES (1,1), (1,2);""",
    )
    epochs = f"SELECT excerpt_epoch,ai_epoch FROM sources WHERE id = {source}"
    meta = "SELECT value FROM meta WHERE key IN ('policy_epoch','signal_generation') ORDER BY key"
    before = ae8._rows(signal, epochs)
    expected = [(str(int(value) + 1),) for (value,) in ae8._rows(signal, meta)]
    reconciler.reconcile(stores, authority)
    assert ae8._rows(signal, "SELECT id,summary FROM stories ORDER BY id") == [
        (1, ""),
        (2, "Excerpt"),
    ]
    assert ae8._rows(signal, "SELECT rowid FROM stories_fts WHERE stories_fts MATCH 'Excerpt'") == [
        (2,)
    ]
    assert ae8._rows(signal, "SELECT story_id FROM topic_stories") == [(2,)]
    for table in ("story_ai", "story_ai_tries", "issuer_story_ai"):
        assert ae8._rows(signal, f"SELECT story_id FROM {table}") == [(2,)]
    assert ae8._rows(signal, epochs) == before
    assert ae8._rows(signal, meta) == expected
    digests = ae8._digests(signal)
    reconciler.reconcile(stores, authority)
    assert ae8._digests(signal) == digests


@pytest.mark.parametrize(("table", "column"), [("topics", "keywords"), ("issuers", "aliases")])
@pytest.mark.parametrize("value", ['"Acme"', "{}", "[1]", "[" * 1500 + "]" * 1500])
def test_reconcile_refuses_invalid_signal_link_metadata(
    stores: Paths, table: str, column: str, value: str
) -> None:
    signal = stores["signal.db"]
    _seed_excerpt_links(signal)
    with closing(connect(signal)) as db, db:
        db.execute(f"UPDATE {table} SET {column} = ? WHERE id = 1", (value,))
    before = {name: ae8._digests(path) for name, path in stores.items()}
    with pytest.raises(auth.AuthorityUnavailableError):
        reconciler.reconcile(stores, replace(AUTH, revoked_signal_sources=frozenset({"1"})))
    assert {name: ae8._digests(path) for name, path in stores.items()} == before


@pytest.mark.parametrize(
    ("key", "value"),
    [
        (key, value)
        for key in ("excerpt_epoch", "ai_epoch", "signal_generation", "policy_epoch")
        for value in ((1 << 63) - 1, (1 << 63) - 2, -1, "junk", 1.5)
    ]
    + [("signal_generation", "1e3"), ("policy_epoch", "1e3")],
)
def test_reconcile_checks_signal_counter_increment(stores: Paths, key: str, value: object) -> None:
    signal = stores["signal.db"]
    _seed_excerpt_links(signal)
    source_epoch = key in ("excerpt_epoch", "ai_epoch")
    with closing(connect(signal)) as db, db:
        db.execute("PRAGMA ignore_check_constraints = ON")
        if source_epoch:
            db.execute(f"UPDATE sources SET {key} = ? WHERE id = 1", (value,))
            select = f"SELECT {key},typeof({key}) FROM sources WHERE id = 1"
        else:
            db.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (key, value))
            select = f"SELECT value,typeof(value) FROM meta WHERE key = '{key}'"
    before = {name: ae8._digests(path) for name, path in stores.items()}
    authority = replace(AUTH, generation=3, revoked_signal_sources=frozenset({"1"}))
    if value == (1 << 63) - 2:
        reconciler.reconcile(stores, authority)
        maximum = (1 << 63) - 1
        expect = (maximum, "integer") if source_epoch else (str(maximum), "text")
        assert ae8._rows(signal, select) == [expect]
        reconciler.reconcile(stores, authority)
        assert ae8._rows(signal, select) == [expect]
    else:
        with pytest.raises(auth.AuthorityUnavailableError):
            reconciler.reconcile(stores, authority)
        assert {name: ae8._digests(path) for name, path in stores.items()} == before


def _assert_public_edition(iq_path: Path, host_path: Path, *, visible: bool) -> None:
    reader = notes.PublicationReader(23, ())
    with closing(connect(iq_path)) as iq, closing(connect(host_path)) as host:
        iq.row_factory = Row
        note = notes._note(iq, 41)
        assert note is not None
        assert note.status == ("published" if visible else "withdrawn")
        assert notes.publication_visible(host, note, ("id:issuer",), reader, None) is visible


def test_w2_e01_reconcile_tuesday_revocations(
    stores: Paths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _sql(stores[HOST], _HOST_ROWS)
    _sql(stores[IQ], _IQ_ROWS)
    _assert_public_edition(stores[IQ], stores[HOST], visible=True)
    revoked, retained = _seed_signal(ae8._zones(tmp_path).root, stores[CATALOG])
    key, now = ProofKey(), datetime.now(UTC)
    activation, config = key.envelope([1], [21]), key.config
    with closing(connect(stores[HOST])) as host, host:
        publication.record_activation(host, activation, actor_id=1, config=config, now=now)
        assert publication.active_grant(host, config=config, now=now) is not None
        publication.revoke_activation(host, actor_id=1, now=now)
        params = (json.dumps(activation), publication.ACTIVATION_KEY)
        host.execute("UPDATE adm_settings SET value_json=? WHERE key=?", params)
    archive = tmp_path / "backup"
    backup(stores, archive)
    path = _authority(tmp_path / "tuesday.json", revoked_source=revoked)
    target = ae8._zones(tmp_path / "restored")
    files = target.files()
    restore(archive, files, authority_path=path, require_authority=True)
    authority = auth.read_authority(authority_path=path)
    assert (authority.generation, authority.revision) == (3, "AR-1")
    assert _health(files, authority, isolated_snapshot=True).reads_closed_stores == frozenset()
    db = files[HOST]
    roster = "SELECT desk_id,account_id,status FROM desk_roster ORDER BY desk_id"
    shares = "SELECT status,revoked_reason FROM app_shares"
    assert ae8._rows(db, "SELECT issuer_id,user_id FROM deal_entitlements") == [("other", 23)]
    assert ae8._rows(db, roster) == [("credit", 1, "removed"), ("other", 21, "removed")]
    assert ae8._rows(db, shares) == [("revoked", "restore_generation_bump")]
    assert ae8._rows(db, "SELECT note_id FROM fts_notes") == [("42",)]
    assert ae8._rows(files[CATALOG], "SELECT source_id FROM fts_signal") == [(retained,)]
    _assert_public_edition(files[IQ], db, visible=False)
    with closing(connect(files[IQ])) as iq, closing(connect(db)) as host:
        assert publication.active_grant(host, config=config, now=now) is None
        host.execute("DELETE FROM adm_settings WHERE key = ?", (publication.ACTIVATION_KEY,))
        assert publication.active_grant(host, config=config, now=now) is None
        host.rollback()  # The rights check sees the restored activation and durable revocation.
        monkeypatch.setenv(auth.AUTHORITY_ENV, str(path))
        iq.row_factory = Row
        note, version = notes._note(iq, 42), thesis.latest_version(iq, 42)
        assert note is not None and version is not None
        edition = Edition(note, thesis.idea(iq, 42), version)
        operation = iq.execute("SELECT * FROM pub_operations WHERE note_id = 42").fetchone()
        assert operation is not None
        evidence = EvidenceConfig(
            Layout(target.root), None, (db.parent,), lambda _: False, lambda _: 1
        )
        ctx = edition_rights.RightsContext(iq, host, evidence, lambda *_: pytest.fail("Early call"))
        actions = ("display", "process", "quote", "redistribute", "export")
        for reason in ("authority_revoked", "authority_unavailable"):
            rights = edition_rights.source_rights(ctx, edition, operation, recipient_id=21)
            assert not any(rights[key] for key in actions)
            assert rights["components"][0]["reasons"] == [reason]
            monkeypatch.delenv(auth.AUTHORITY_ENV, raising=False)


def test_same_generation_revokes_shares_and_bumps_roster(stores: Paths, tmp_path: Path) -> None:
    extra = """INSERT INTO app_definitions VALUES ('b',1,1,22,'','','issuer','as_of_date',
               'private','{}','{}',lower(hex(zeroblob(32))),lower(hex(zeroblob(32))),22,'Monday');
INSERT INTO desk_roster VALUES ('other', 1, 'active', 1, 1, 'Monday'),
               ('other', 23, 'active', 1, 1, 'Monday');
INSERT INTO app_shares VALUES ('disabled','a',1,22,'credit',1,1,'active',NULL,'Monday','Monday'),
    ('disabled-owner','b',22,23,'credit',1,1,'active',NULL,'Monday','Monday'),
    ('retained','a',1,23,'other',1,1,'active',NULL,'Monday','Monday');"""
    _sql(stores[HOST], _HOST_ROWS + extra)
    authority = auth.read_authority(authority_path=_authority(tmp_path / "tuesday.json"))
    shares = "SELECT share_id,status,revoked_reason FROM app_shares ORDER BY share_id"
    expected = [
        ("disabled", "revoked", "account_disabled"),
        ("disabled-owner", "revoked", "account_disabled"),
        ("retained", "active", None),
        ("share", "revoked", "roster_member_removed"),
    ]
    revision = "SELECT value FROM schema_meta WHERE key = 'desk_roster_rev'"
    for _ in range(2):
        reconciler.reconcile(stores, authority)
        assert ae8._rows(stores[HOST], shares) == expected
        assert ae8._rows(stores[HOST], revision) == [("2",)]


def test_reconcile_removes_canonical_issuer_grants(stores: Paths) -> None:
    _sql(
        stores[HOST],
        """INSERT INTO deal_entitlements VALUES
           ('Acme',21,'private_read',NULL,''), ('ID:Acme',21,'private_read',NULL,''),
           ('ID:Acme',23,'private_read',NULL,''), ('vendor:Acme',21,'private_read',NULL,''),
           ('vendor:acme',21,'private_read',NULL,''), ('NAME:Acme',21,'private_read',NULL,'');""",
    )
    revoked = frozenset({(21, "acme"), (21, "vendor:acme"), (21, "name:acme")})
    reconciler.reconcile(stores, replace(AUTH, revoked_grants=revoked))
    assert ae8._rows(
        stores[HOST], "SELECT issuer_id,user_id FROM deal_entitlements ORDER BY issuer_id"
    ) == [("ID:Acme", 23), ("vendor:Acme", 21)]


@pytest.mark.parametrize("prefix", ["", "id:", "ID:", "Id:"])
@pytest.mark.parametrize(("revoked", "retained"), [("Acme", "acme"), ("acme", "Acme")])
def test_reconcile_preserves_other_namespaced_issuer_case(
    stores: Paths, tmp_path: Path, prefix: str, revoked: str, retained: str
) -> None:
    spellings = ("", "id:", "ID:", "Id:")
    pairs = [(f"{key}vendor:{name}", 21) for name in (revoked, retained) for key in spellings]
    pairs.append((f"id:vendor:{revoked}", 23))
    insert = "INSERT INTO deal_entitlements VALUES (?,?,'private_read',NULL,'2026-12-01T00:00:00Z')"
    with closing(connect(stores[HOST])) as host, host:
        host.executemany(insert, pairs)
    path = _authority(tmp_path / "authority.json")
    wire = json.loads(path.read_bytes())
    wire["revoked_grants"] = [{"actor_id": 21, "issuer_id": f"{prefix}vendor:{revoked}"}]
    wire["disabled_accounts"] = wire["withdrawn_notes"] = []
    path.write_text(json.dumps(wire), encoding="utf-8")
    authority = auth.read_authority(authority_path=path)
    assert authority.revoked_issuers(21) == {f"vendor:{revoked}"}
    reconciler.reconcile(stores, authority)
    with closing(connect(stores[HOST])) as host:
        keys = "SELECT issuer_id,user_id FROM deal_entitlements"
        assert set(host.execute(keys)) == {
            *((f"{key}vendor:{retained}", 21) for key in spellings),
            (f"id:vendor:{revoked}", 23),
        }
        assert entitlements.get_entitlement_for_issuer(host, f"vendor:{revoked}", 21) is None
        assert entitlements.get_entitlement_for_issuer(host, f"vendor:{retained}", 21)


def test_restore_enforces_session_and_feature_revocations(stores: Paths, tmp_path: Path) -> None:
    now = datetime(2026, 1, 7, 12, tzinfo=UTC)
    account_path = stores["accounts.db"]
    _sql(account_path, _ACCOUNT_ROWS)
    with closing(connect(account_path)) as db:
        db.row_factory = Row
        stale = sessions.mint_session(db, 21, now=now - timedelta(hours=1))
        boundary = sessions.mint_session(db, 21, now=now)
        newer = sessions.mint_session(db, 21, now=now + timedelta(hours=1))
        disabled = sessions.mint_session(db, 22, now=now)
        # Textually later than the cutoff, but earlier as an instant.
        with db:
            db.execute(
                "UPDATE sessions SET created_at = '2026-01-07T13:00:00+02:00'"
                " WHERE created_at = '2026-01-07T11:00:00+00:00'"
            )
        assert all(sessions.session_account(db, token, now=now) for token in (stale, disabled))
    _sql(
        stores[HOST],
        """INSERT INTO user_feature_grants VALUES
           (21,'iq_workspace_preview',1,1,'Monday'),
           (21,'credit_snapshot',1,1,'Monday'),
           (22,'credit_snapshot',1,1,'Monday');""",
    )
    archive = tmp_path / "backup"
    backup(stores, archive)
    authority_path = _authority(tmp_path / "tuesday.json")
    wire = json.loads(authority_path.read_bytes())
    wire["invalidated_sessions_before"] = now.isoformat()
    wire["revoked_feature_grants"] = [{"actor_id": 21, "feature": "IQ_WORKSPACE_PREVIEW"}]
    authority_path.write_text(json.dumps(wire))
    files = ae8._zones(tmp_path / "restored").files()
    restore(archive, files, authority_path=authority_path)
    with closing(connect(files["accounts.db"])) as db, closing(connect(files[HOST])) as host:
        db.row_factory = Row
        assert sessions.session_account(db, stale, now=now) is None
        assert sessions.session_account(db, disabled, now=now) is None
        assert db.execute("SELECT disabled FROM accounts WHERE id=22").fetchone()[0] == 1
        assert all(sessions.session_account(db, token, now=now) for token in (boundary, newer))
        assert not entitlements.has_feature(host, 21, "iq_workspace_preview")
        assert entitlements.has_feature(host, 21, "credit_snapshot")
        assert not entitlements.has_feature(host, 22, "credit_snapshot")


def test_restore_purges_disabled_account_sign_in_state(stores: Paths, tmp_path: Path) -> None:
    account_path = stores["accounts.db"]
    _sql(account_path, _ACCOUNT_ROWS)
    buckets: dict[int, str] = {}
    with closing(connect(account_path)) as db, db:
        db.row_factory = Row
        db.execute("BEGIN IMMEDIATE")
        for actor in (21, 22):
            db.execute(
                "INSERT INTO invites VALUES (?, X'01', X'02', ?, ?)",
                (actor, AUTH.now.isoformat(), (AUTH.now + timedelta(days=1)).isoformat()),
            )
            token = attempts.mint_device_in(db, actor, now=AUTH.now)
            buckets[actor] = attempts.device_bucket(token)
            assert attempts.count_in(db, buckets[actor], now=AUTH.now) is not None

    archive = tmp_path / "backup"
    backup(stores, archive)
    target = ae8._zones(tmp_path / "restored").files()
    restore(archive, target, authority_path=_authority(tmp_path / "tuesday.json"))

    restored = target["accounts.db"]
    assert ae8._rows(restored, "SELECT account_id FROM invites") == [(21,)]
    assert ae8._rows(restored, "SELECT account_id FROM devices") == [(21,)]
    assert ae8._rows(restored, "SELECT bucket FROM sign_in_attempts") == [(buckets[21],)]


def test_same_generation_invalidates_only_stale_previews(stores: Paths) -> None:
    _sql(
        stores[HOST],
        """INSERT INTO app_screen_refs VALUES
           ('a','stale',1,'old',1,1,'projected','2026-01-07T13:00:00+02:00'),
           ('a','retained',1,'new',1,2,'projected','2026-01-07T12:00:00Z');""",
    )
    screens_path = stores["screens.db"]
    _sql(
        screens_path,
        """INSERT INTO screens (id,owner,record,shared,desk_default,created_at,updated_at)
           VALUES ('stale',1,'{}',0,0,'',''), ('retained',1,'{}',0,0,'','');
           INSERT INTO screen_app_refs VALUES
           ('stale',1,'old',1,1,'2026-01-07T13:00:00+02:00'),
           ('retained',1,'new',1,2,'2026-01-07T12:00:00Z');""",
    )
    cutoff = datetime(2026, 1, 7, 12, tzinfo=UTC)
    authority = replace(AUTH, now=cutoff, invalidated_previews_before=cutoff)
    screens = ScreenStore(screens_path.parent)
    assert screens.get_app_ref("stale") is not None
    reconciler.reconcile(stores, authority)
    assert screens.get_app_ref("stale") is None
    assert screens.get_app_ref("retained") is not None
    assert ae8._rows(
        stores[HOST], "SELECT screen_id,projection_state FROM app_screen_refs ORDER BY screen_id"
    ) == [("retained", "projected"), ("stale", "invalidated")]


def test_sub_microsecond_cutoffs_refuse_sessions_and_both_preview_stores(
    stores: Paths, tmp_path: Path
) -> None:
    now = datetime(2026, 1, 7, 12, tzinfo=UTC)
    account = stores["accounts.db"]
    screen = stores["screens.db"]
    _sql(account, _ACCOUNT_ROWS)
    with closing(connect(account)) as db:
        db.row_factory = Row
        token = sessions.mint_session(db, 21, now=now)
    _sql(
        screen,
        """INSERT INTO screens (id,owner,record,shared,desk_default,created_at,updated_at)
           VALUES ('s',21,'{}',0,0,'','');
           INSERT INTO screen_app_refs VALUES ('s',21,'ref',1,1,'2026-01-07T12:00:00Z');""",
    )
    _sql(
        stores[HOST],
        """INSERT INTO app_screen_refs VALUES
           ('a','s',21,'ref',1,1,'projected','2026-01-07T12:00:00Z');""",
    )
    path = tmp_path / "cutoff.json"
    wire: dict[str, object] = {
        "authority_revision": AUTH.revision,
        "restore_generation": AUTH.generation,
        "dated_at": now.isoformat(),
        "revoked_grants": [],
    }
    for fraction in ("", ".0000009"):
        stamp = f"2026-01-07T12:00:00{fraction}Z"
        wire["invalidated_sessions_before"] = wire["invalidated_previews_before"] = stamp
        path.write_text(json.dumps(wire), encoding="utf-8")
        read = partial(auth.read_authority, authority_path=path, clock=lambda: now + timedelta(1))
        if fraction:
            with pytest.raises(auth.AuthorityUnavailableError):
                read()
        else:
            reconciler.reconcile(stores, read())
        with closing(connect(account)) as db:
            db.row_factory = Row
            assert sessions.session_account(db, token, now=now)
        assert ae8._rows(screen, "SELECT screen_id FROM screen_app_refs") == [("s",)]
        assert ae8._rows(stores[HOST], "SELECT projection_state FROM app_screen_refs") == [
            ("projected",)
        ]


def test_cutoffs_purge_nullable_legacy_primary_keys(stores: Paths) -> None:
    account, screen = stores["accounts.db"], stores["screens.db"]
    _sql(
        account,
        _ACCOUNT_ROWS + "INSERT INTO sessions VALUES (NULL,21,'2026-01-07T11:00:00Z','','');",
    )
    _sql(screen, "INSERT INTO screen_app_refs VALUES (NULL,21,'ref',1,1,'2026-01-07T11:00:00Z');")
    cutoff = datetime(2026, 1, 7, 12, tzinfo=UTC)
    authority = replace(
        AUTH, now=cutoff, invalidated_sessions_before=cutoff, invalidated_previews_before=cutoff
    )
    reconciler.reconcile(stores, authority)
    assert ae8._rows(account, "SELECT token_hash FROM sessions") == []
    assert ae8._rows(screen, "SELECT screen_id FROM screen_app_refs") == []


def test_preview_cutoff_accepts_legacy_screen_store(stores: Paths) -> None:
    _sql(stores["screens.db"], "DROP TABLE screen_app_refs;")
    authority = replace(AUTH, generation=3, invalidated_previews_before=AUTH.now)
    reconciler.reconcile(stores, authority)
    assert ae8._rows(stores[HOST], "SELECT generation FROM host_restore_state") == [(3,)]


def test_reconcile_refuses_noninteger_persisted_generation(stores: Paths) -> None:
    _sql(stores[HOST], "UPDATE host_restore_state SET generation='corrupt';")
    with pytest.raises(StoreError, match="Invalid host restore generation"):
        reconciler.reconcile(stores, AUTH)
    assert ae8._rows(stores[HOST], "SELECT generation FROM host_restore_state") == [("corrupt",)]


@pytest.mark.parametrize(
    ("name", "fault"),
    [
        ("accounts.db", "omitted"),
        ("iq.db", "omitted"),
        ("screens.db", "omitted"),
        ("iq.db", "missing"),
        ("screens.db", "missing"),
        ("screens.db", "invalid-preview"),
        ("screens.db", "submicro-preview"),
        (CATALOG, "rejected-delete"),
    ],
)
@pytest.mark.parametrize("restoring", [True, False])
def test_revocation_write_failure_preserves_stores(
    stores: Paths, name: str, fault: str, restoring: bool
) -> None:
    _sql(stores["accounts.db"], _ACCOUNT_ROWS + _DISABLED_SIGN_IN_ROWS)
    _sql(stores[IQ], _IQ_ROWS)
    _sql(
        stores[CATALOG],
        """INSERT INTO fts_signal VALUES ('item','issuer',17,1,1,'news','Title','Excerpt');
           INSERT INTO public_lib_facts
               (issuer_id,run_folder,run_digest,module,metric_key,period,lifecycle,
                source_locator,updated_at)
           VALUES ('issuer','run','digest','CP-2','metric','2025','revoked','','');""",
    )
    authority = replace(
        AUTH,
        revision="AR-new",
        generation=3,
        disabled_accounts=frozenset({22}),
        withdrawn_notes=frozenset({"41"}),
        invalidated_previews_before=AUTH.now,
        revoked_signal_sources=frozenset({"17"}),
    )
    supplied = dict(stores)
    if fault == "omitted":
        del supplied[name]
    elif fault == "missing":
        absent = stores[name].parent / "absent"
        absent.mkdir()
        supplied[name] = absent / name
    elif fault in ("invalid-preview", "submicro-preview"):
        stamp = "not a timestamp" if fault == "invalid-preview" else "2026-01-07T12:00:00.0000009Z"
        _sql(
            stores[name],
            f"""INSERT INTO screens (id,owner,record,shared,desk_default,created_at,updated_at)
               VALUES ('invalid',22,'{{}}',0,0,'','');
               INSERT INTO screen_app_refs VALUES ('invalid',22,'ref',1,1,'{stamp}');""",
        )
    else:
        _sql(
            stores[name],
            """CREATE TRIGGER reject_fact_delete BEFORE DELETE ON public_lib_facts
               BEGIN SELECT RAISE(ABORT, 'rejected fact deletion'); END;""",
        )
    error = IntegrityError if fault == "rejected-delete" else auth.AuthorityUnavailableError
    with pytest.raises(error):
        reconciler.reconcile(supplied, authority, restoring=restoring)
    _assert_revocation_rows_unchanged(stores)


@pytest.mark.parametrize("omitted", [True, False], ids=["missing-key", "missing-file"])
def test_signal_store_preflight_preserves_all_stores(
    stores: Paths, tmp_path: Path, omitted: bool
) -> None:
    revoked, _ = _seed_signal(ae8._zones(tmp_path).root, stores[CATALOG])
    _sql(stores["accounts.db"], _ACCOUNT_ROWS + _DISABLED_SIGN_IN_ROWS)
    _sql(stores[IQ], _IQ_ROWS)
    before = {name: ae8._digests(path) for name, path in stores.items()}
    supplied = dict(stores)
    if omitted:
        del supplied["signal.db"]
    else:
        supplied["signal.db"] = tmp_path / "signal.db"
    authority = replace(
        AUTH,
        generation=3,
        revision="AR-new",
        disabled_accounts=frozenset({22}),
        withdrawn_notes=frozenset({"41"}),
        revoked_signal_sources=frozenset({str(revoked)}),
    )
    with pytest.raises(auth.AuthorityUnavailableError):
        reconciler.reconcile(supplied, authority, restoring=True)
    assert not (tmp_path / "signal.db").exists()
    assert {name: ae8._digests(path) for name, path in stores.items()} == before


@pytest.mark.parametrize("direct", [False, True], ids=["reconcile", "reconcile-restore"])
def test_source_reader_lock_leaves_all_stores_unchanged(
    stores: Paths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, direct: bool
) -> None:
    source, _ = _seed_signal(ae8._zones(tmp_path).root, stores[CATALOG])
    _sql(stores["accounts.db"], _ACCOUNT_ROWS + _DISABLED_SIGN_IN_ROWS)
    _sql(stores[IQ], _IQ_ROWS)
    authority = replace(
        AUTH,
        generation=3,
        revision="AR-new",
        disabled_accounts=frozenset({22}),
        withdrawn_notes=frozenset({"41"}),
        revoked_signal_sources=frozenset({str(source)}),
    )
    before = _store_snapshots(stores)
    open_writer = reconciler._open_writer

    def no_wait(stack: ExitStack, path: Path) -> Connection:
        writer = open_writer(stack, path)
        writer.execute("PRAGMA busy_timeout = 0")
        return writer

    monkeypatch.setattr(reconciler, "_open_writer", no_wait)
    with closing(connect(stores[IQ])) as reader, closing(connect(stores[HOST])) as host, host:
        reader.execute("BEGIN")
        assert reader.execute("SELECT status FROM research_notes WHERE idea_id=41").fetchone() == (
            "published",
        )
        with pytest.raises(auth.AuthorityUnavailableError) as failed:
            if direct:
                reconciler._reconcile_restore(host, authority, files=stores, restoring=True)
            else:
                reconciler.reconcile(stores, authority, restoring=True)
        assert isinstance(failed.value.__cause__, OperationalError)
        assert "locked" in str(failed.value.__cause__)
    assert _store_snapshots(stores) == before


def _store_snapshots(stores: Paths) -> dict[str, tuple[bytes, dict[str, str]]]:
    return {name: (path.read_bytes(), ae8._digests(path)) for name, path in stores.items()}


@pytest.mark.parametrize("shared_first", [True, False])
def test_reconcile_locks_by_path_and_commits_in_store_order(
    stores: Paths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, shared_first: bool
) -> None:
    if shared_first:
        earlier = tmp_path / "a-shared"
        earlier.mkdir()
        stores = stores | {CATALOG: stores[CATALOG].rename(earlier / CATALOG)}
    events: list[tuple[str, Path]] = []
    open_writer = reconciler._open_writer

    def record(sql: str, path: Path) -> None:
        if sql in ("BEGIN EXCLUSIVE", "COMMIT"):
            events.append((sql, path))

    def traced_writer(stack: ExitStack, path: Path) -> Connection:
        writer = open_writer(stack, path)
        writer.set_trace_callback(partial(record, path=path))
        return writer

    monkeypatch.setattr(reconciler, "_open_writer", traced_writer)
    authority = replace(
        AUTH,
        disabled_accounts=frozenset({999}),
        withdrawn_notes=frozenset({"999"}),
        revoked_signal_sources=frozenset({"999"}),
    )
    reconciler.reconcile(stores, authority)
    commit_paths = [stores[name] for name in ("accounts.db", IQ, "signal.db", CATALOG, HOST)]
    lock_paths = sorted(commit_paths, key=lambda path: str(path.resolve()))
    assert events == [
        *(("BEGIN EXCLUSIVE", path) for path in lock_paths),
        *(("COMMIT", path) for path in commit_paths),
    ]


def _assert_revocation_rows_unchanged(stores: Paths) -> None:
    state = "SELECT generation, authority_revision FROM host_restore_state"
    assert ae8._rows(stores[HOST], state) == [(2, "AR-2")]
    assert ae8._rows(stores[CATALOG], "SELECT source_id FROM fts_signal") == [(17,)]
    assert ae8._rows(stores[CATALOG], "SELECT lifecycle FROM public_lib_facts") == [("revoked",)]
    accounts = stores["accounts.db"]
    assert ae8._rows(accounts, "SELECT disabled FROM accounts WHERE id=22") == [(0,)]
    assert ae8._rows(accounts, "SELECT token_hash FROM sessions WHERE account_id=22") == [
        ("session",)
    ]
    assert ae8._rows(accounts, "SELECT account_id FROM invites") == [(22,)]
    assert ae8._rows(accounts, "SELECT token_hash FROM devices") == [("device",)]
    assert ae8._rows(accounts, "SELECT bucket FROM sign_in_attempts") == [("p:dev:device",)]
    assert ae8._rows(stores[IQ], "SELECT status FROM research_notes WHERE idea_id=41") == [
        ("published",)
    ]


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE meta SET value = X'0102' WHERE key = 'chat_schema_sha256'",
        "INSERT INTO meta (key, value) VALUES (X'0102', 'text')",
        "INSERT INTO meta (key, value) VALUES ('extra', X'0102')",
    ],
)
def test_w2_e02a_iq_meta_requires_text(stores: Paths, sql: str) -> None:
    _sql(stores[IQ], sql)
    report = _health(stores, AUTH)
    assert (report.status, report.reads_closed_stores) == ("unhealthy", {IQ})
    assert [f.code for f in report.findings if f.reads_closed] == ["schema_mismatch"]


def test_live_iq_accepts_connector_host_marker_but_rejects_extra_table(stores: Paths) -> None:
    marker = """CREATE TABLE IF NOT EXISTS schema_meta
                        (key TEXT PRIMARY KEY, value TEXT NOT NULL) WITHOUT ROWID;
    INSERT INTO schema_meta VALUES ('connector_host_required', '1');"""
    _sql(stores[IQ], marker)
    assert not _health(stores, AUTH).reads_closed_stores
    _sql(stores[IQ], "PRAGMA journal_mode=WAL")
    assert _health(stores, AUTH).reads_closed_stores == {IQ}
    assert not _health(stores, AUTH, allow_live_iq_wal=True).reads_closed_stores
    _sql(stores[IQ], "CREATE TABLE unexpected (id INTEGER PRIMARY KEY)")
    report = _health(stores, AUTH, allow_live_iq_wal=True)
    assert report.reads_closed_stores == {IQ}
    assert [f.code for f in report.findings if f.reads_closed] == ["schema_mismatch"]


@pytest.mark.parametrize("lock", ["IMMEDIATE", "EXCLUSIVE"])
def test_nonempty_journal_uses_sqlite_lock_state(stores: Paths, lock: str) -> None:
    with closing(connect(stores[IQ])) as writer:
        writer.execute(f"BEGIN {lock}")
        writer.execute("UPDATE ideas SET title = 'Uncommitted' WHERE id = 1")
        assert stores[IQ].with_name("iq.db-journal").stat().st_size > 0
        report = _health(stores, AUTH)
        expected = [] if lock == "IMMEDIATE" else ["store_busy"]
        assert [f.code for f in report.findings if f.reads_closed] == expected


_DAMAGE_SQL = {
    "market": (MARKET, "PRAGMA user_version=1"),
    "iq_meta": (IQ, "UPDATE meta SET value='invalid' WHERE key='schema_version'"),
    "host_meta": (HOST, "UPDATE schema_meta SET value='0' WHERE key='schema_version'"),
}


def _damage_files(paths, record, edition, damage):
    if damage in _DAMAGE_SQL:
        store, sql = _DAMAGE_SQL[damage]
        _sql(paths[store], sql)
    elif damage == "edition":
        edition.write_bytes(b"Changed after reconciliation")
    elif damage in {"missing_editions", "cleanup"}:
        shutil.rmtree(edition.parent)
        if damage == "cleanup":
            edition.parent.write_bytes(b"An editions path that rmtree cannot traverse")
    elif damage == "wal_journal":
        host = paths[HOST]
        wal_seed = "PRAGMA wal_autocheckpoint=0; INSERT INTO schema_meta VALUES('w','1')"
        with closing(connect(host)) as writer:
            writer.executescript(wal_seed)
            assert host.with_suffix(".db-wal").stat().st_size > 0
            host.with_suffix(".db-journal").write_bytes(b"Unexpected rollback journal")
            report = _health(paths, record, isolated_snapshot=True)
            assert (report.status, report.reads_closed_stores) == ("unhealthy", {HOST})
            assert any(f.code == "hot_journal_present" for f in report.findings)


@pytest.mark.parametrize(
    "damage",
    tuple(_DAMAGE_SQL)
    + ("unbound", "unbound_schema", "wal_journal", "cleanup", "edition")
    + ("missing_editions", "incomplete", "completion_withdrawn"),
)
def test_w2_e02_restore_health_and_rollback(
    stores: Paths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, damage: str
) -> None:
    monkeypatch.delenv(auth.AUTHORITY_ENV, raising=False)
    path = _authority(tmp_path / "ar.json", complete=damage != "incomplete")
    original = path.read_bytes()
    incomplete = json.dumps(json.loads(original) | {"reconciliation_complete": False}).encode()
    unbound = damage.startswith("unbound")
    if unbound:
        stores = make_current_stores(tmp_path / "unbound").files()
    if damage == "unbound_schema":
        _sql(stores[MARKET], _DAMAGE_SQL["market"][1])
    editions = stores[HOST].parent / "editions"
    editions.mkdir(mode=0o700)
    (editions / _EDITION).write_bytes(_HTML)
    archive, files = tmp_path / "backup", ae8._zones(tmp_path / "restored").files()
    backup(stores, archive)
    run_restore = partial(restore, archive, files, authority_path=None if unbound else path)
    restored_edition = files[HOST].parent / "editions" / _EDITION
    reconcile = reconciler.reconcile

    def damage_after_reconcile(paths, record, *, restoring):
        reconcile(paths, record, restoring=restoring)
        assert all(path.is_file() for path in paths.values())
        assert restored_edition.read_bytes() == _HTML
        if damage == "completion_withdrawn":
            path.write_bytes(incomplete)
        _damage_files(paths, record, restored_edition, damage)

    monkeypatch.setattr(reconciler, "reconcile", damage_after_reconcile)
    if damage == "unbound":
        run_restore()
        assert _health(files, isolated_snapshot=True).reads_closed_stores == {HOST}
        return
    refused = damage in {"incomplete", "completion_withdrawn"}
    message = "library cannot be read" if refused else "post-reconciliation health check"
    if damage == "wal_journal":
        message = "Restored host_private.db could not be opened for edition verification"
    with pytest.raises(auth.AuthorityUnavailableError if refused else StoreError, match=message):
        run_restore()
    assert path.read_bytes() == (incomplete if damage == "completion_withdrawn" else original)
    _assert_rolled_back(files)


def _assert_rolled_back(files: Paths) -> None:
    for path in files.values():
        assert not any(Path(f"{path}{tail}").exists() for tail in ("", "-wal", "-shm", "-journal"))
    assert not (files[HOST].parent / "editions").exists()


def test_restore_rolls_back_if_published_edition_digest_is_a_blob(
    stores: Paths, tmp_path: Path
) -> None:
    digest = hashlib.sha256(_HTML).hexdigest()
    editions = stores[HOST].parent / "editions"
    editions.mkdir(mode=0o700)
    (editions / f"{digest}.html").write_bytes(_HTML)
    sql = f"""INSERT INTO deliv_revisions VALUES ('revision-7','i','run','digest',1,
             'public','','published',0,1,NULL,'{{}}',CAST('{digest}' AS BLOB),'')"""
    _sql(stores[HOST], sql)
    archive, targets = tmp_path / "backup", ae8._zones(tmp_path / "restored").files()
    backup(stores, archive)
    assert (archive / "editions" / f"{digest}.html").read_bytes() == _HTML
    authority = _authority(tmp_path / "ar.json")
    original = authority.read_bytes()

    with pytest.raises(StoreError, match="Restored published edition digest is invalid"):
        restore(archive, targets, authority_path=authority)

    _assert_rolled_back(targets)
    assert authority.read_bytes() == original
    assert auth.read_authority(authority_path=authority).generation == 2


@pytest.mark.parametrize("omit_all", [True, False], ids=["no-manifest-key", "partial-manifest"])
def test_restore_rolls_back_if_manifest_omits_a_published_edition(
    stores: Paths, tmp_path: Path, omit_all: bool
) -> None:
    digest = hashlib.sha256(_HTML).hexdigest()
    name = f"{digest}.html"
    editions = stores[HOST].parent / "editions"
    editions.mkdir(mode=0o700)
    (editions / name).write_bytes(_HTML)
    (editions / _EDITION).write_bytes(b"Another archived edition")
    sql = f"""INSERT INTO deliv_revisions VALUES ('revision-7','i','run','digest',1,
             'public','','published',0,1,NULL,'{{}}','{digest}','')"""
    _sql(stores[HOST], sql)
    archive, targets = tmp_path / "backup", ae8._zones(tmp_path / "restored").files()
    metadata = backup(stores, archive)
    manifest = archive / "manifest.json"
    entries = metadata.pop("editions")
    assert {entry["file"] for entry in entries} == {f"editions/{name}", f"editions/{_EDITION}"}
    if not omit_all:
        metadata["editions"] = [entry for entry in entries if entry["file"] != f"editions/{name}"]
    manifest.write_text(json.dumps(metadata), encoding="utf-8")
    authority = _authority(tmp_path / "ar.json")
    original = authority.read_bytes()

    with pytest.raises(StoreError, match="Restored published editions are incomplete"):
        restore(archive, targets, authority_path=authority)

    _assert_rolled_back(targets)
    assert authority.read_bytes() == original
    assert auth.read_authority(authority_path=authority).generation == 2


@pytest.mark.parametrize("revision_changes", [1, 3])
def test_restore_retries_from_original_backup(stores, tmp_path, monkeypatch, revision_changes):
    _sql(stores[HOST], _HOST_ROWS)
    archive, files = tmp_path / "backup", ae8._zones(tmp_path / "restored").files()
    backup(stores, archive)
    path = _authority(tmp_path / "ar.json")
    winning = dict(json.loads(path.read_bytes()), disabled_accounts=[])
    winning["revoked_grants"] = [{"actor_id": 23, "issuer_id": "other"}]
    reconcile = reconciler.reconcile
    grants = "SELECT user_id FROM deal_entitlements ORDER BY user_id"
    revisions = []

    def reconcile_then_update(paths, record, *, restoring):
        assert restoring and record.generation == 3
        assert ae8._rows(paths[HOST], grants) == [(21,), (22,), (23,)]
        reconcile(paths, record, restoring=restoring)
        revisions.append(record.revision)
        if len(revisions) == 1:
            assert ae8._rows(paths[HOST], grants) == [(23,)]
        if len(revisions) <= revision_changes:
            next_revision = dict(winning, authority_revision=f"AR-win-{len(revisions)}")
            path.write_text(json.dumps(next_revision))

    monkeypatch.setattr(reconciler, "reconcile", reconcile_then_update)
    run_restore = partial(restore, archive, files, authority_path=path)
    if revision_changes == 3:
        with pytest.raises(auth.AuthorityUnavailableError):
            run_restore()
        _assert_rolled_back(files)
        expected = (2, "AR-win-3", ["AR-1", "AR-win-1", "AR-win-2"])
    else:
        run_restore()
        assert ae8._rows(files[HOST], grants) == [(21,), (22,)]
        state = "SELECT generation,authority_revision FROM host_restore_state"
        assert ae8._rows(files[HOST], state) == [(3, "AR-win-1")]
        expected = (3, "AR-win-1", ["AR-1", "AR-win-1"])
    current = auth.read_authority(authority_path=path)
    assert (current.generation, current.revision, revisions) == expected
