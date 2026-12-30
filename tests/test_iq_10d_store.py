"""Offline examples for Wave 2 draft assembly and its isolated store."""

import json
import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime
from shutil import copyfile

import pytest

import react_frontend
from deploy_workflow.accounts import entitlements
from deploy_workflow.accounts.store import write_transaction
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import chat, holds, install, notes_schema, store, thesis, workbench_schema
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.note_assembly import (
    AccessPolicy,
    AudienceRestriction,
    BoundNote,
    InvalidRequest,
    KeepAnswer,
    NotFound,
    Operation,
    OperationConflict,
    RevisionConflict,
    keep_answer,
    read_binding,
    read_entries,
    start_bound_note,
)
from deploy_workflow.storage_core.publications import DealEntitlementDto

NOW = datetime(2026, 12, 26, tzinfo=UTC)
BODY = "ANS-1: cash generation depends on working capital."
AUTHOR, READER = 17, 21


def _open(tmp_path):
    accounts = tmp_path / "accounts"
    accounts.mkdir(mode=0o700)
    _, chats = react_frontend._open_iq(accounts, Layout(tmp_path / "shared"), None)
    assert chats is not None
    return accounts / "iq.db"


@pytest.fixture
def stores(tmp_path, monkeypatch):
    authority = tmp_path / "authority.json"
    monkeypatch.setenv("CREDIT_OS_IQ_AUTHORITY", str(authority))
    _authority(authority)
    with (
        install.connect(_open(tmp_path)) as db,
        closing(entitlements.open_host_private(tmp_path / "host")) as host,
    ):
        yield db, host, authority


def _authority(path, revoked=()):
    grants = [{"actor_id": AUTHOR, "issuer_id": issuer} for issuer in revoked]
    state = {
        "authority_revision": "fixture",
        "restore_generation": 0,
        "dated_at": NOW.isoformat(),
        "revoked_grants": grants,
    }
    path.write_text(json.dumps(state))


def _grant(host, issuer, user=AUTHOR):
    with host:
        entitlements.grant_entitlement(
            host, DealEntitlementDto(issuer, user, "private_read", None, NOW.isoformat())
        )


def _op(operation_id):
    return Operation(AUTHOR, operation_id, NOW)


def _answer(db, *, issuer=None, run=None, session_id=None):
    with write_transaction(db):
        session = (
            chat.session(db, session_id)
            if session_id is not None
            else chat.new_session(db, AUTHOR, holds.DEFAULT_MODEL, context_bytes=0, now=NOW)
        )
        pins = (chat.Pin("id:" + issuer, run, "a" * 64, "private"),) if issuer else ()
        _, answer = chat.add_turn(
            db, session, text="Assess liquidity", pins=pins, raise_private=bool(pins), now=NOW
        )
        # Fixture for an already retained answer. No provider is called.
        db.execute("UPDATE messages SET state='complete', body=? WHERE id=?", (BODY, answer.id))
    return KeepAnswer(session.id, answer.id)


def _slot(db, host, title="N-5", issuer="xp"):
    _, result = start_bound_note(db, _op(title), BoundNote(142, title, issuer), host_db=host)
    return result["note"]


def _integrity(db):
    assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert db.execute("PRAGMA foreign_key_check").fetchall() == []


def test_fresh_open_installs_the_note_foreign_keys_in_iq(tmp_path):
    with install.connect(_open(tmp_path)) as db:
        for table in ("note_bindings", "note_operations", "note_entries"):
            keys = {
                row[3]: (row[2], row[4]) for row in db.execute(f"PRAGMA foreign_key_list({table})")
            }
            assert keys["note_id"] == ("ideas", "id")
            if table == "note_entries":
                assert keys["version_id"] == ("thesis_versions", "id")
        _integrity(db)


@pytest.mark.parametrize("version", [1, 2, 3, 4, 5])
def test_direct_upgrade_keeps_a_legacy_chat_unbound(tmp_path, version):
    tmp_path.chmod(0o700)
    store.Store(tmp_path)
    ChatStore(tmp_path)
    install.ensure(tmp_path, thesis.FAMILY)
    family = workbench_schema.FAMILY
    prior = next(m for m in family.migrations if m.from_version == version)
    install.ensure(tmp_path, install.Family(family.name, version, prior.from_ddl))
    live = tmp_path / "iq.db"
    with install.connect(live) as db:
        answer = _answer(db)
        assert read_binding(db, 1) is None
    install.ensure(tmp_path, family)
    install.ensure(tmp_path, notes_schema.FAMILY)
    with install.connect(live) as db:
        assert install.installed(db, live, family)
        assert chat.transcript(db, answer.source_session_id)[-1].body == BODY
        assert db.execute("SELECT idea_id FROM sessions").fetchone()[0] is None
        assert db.execute("SELECT count(*) FROM note_bindings").fetchone()[0] == 0
        _integrity(db)


def test_keep_receipt_and_read_are_write_free_on_retry(stores):
    db, host, _ = stores
    request = _answer(db)
    assert db.execute("SELECT count(*) FROM research_notes").fetchone()[0] == 0
    replayed, receipt = keep_answer(db, host, _op("OP-K5"), request)
    note = receipt["note"]
    assert (replayed, receipt["replayed"], receipt["operation_id"]) == (False, False, "OP-K5")
    assert (note["id"], note["author_id"]) == (1, AUTHOR)
    assert note["status"] == "draft" and note["text"] == BODY
    assert note["entries"] == [
        {
            "id": 1,
            "author_id": AUTHOR,
            "source_session_id": request.source_session_id,
            "source_message_id": request.source_message_id,
            "source_label": "public",
            "verification_state": "unchecked",
            "body": BODY,
            "created_at": "2026-12-26T00:00:00+00:00",
        }
    ]
    live = db.execute("PRAGMA database_list").fetchone()[2]
    with closing(sqlite3.connect(live)) as observer:
        before = observer.execute("PRAGMA data_version").fetchone()
        assert keep_answer(db, host, _op("OP-K5"), request) == (True, receipt | {"replayed": True})
        assert read_entries(db, 1) == note["entries"] and read_binding(db, 1) is None
        with pytest.raises(OperationConflict):
            keep_answer(db, host, _op("OP-K5"), replace(request, body="ANS-1"))
        assert observer.execute("PRAGMA data_version").fetchone() == before
        assert observer.execute("SELECT count(*) FROM research_notes").fetchone() == (1,)


def test_bound_note_retry_and_existing_session_conflict(stores):
    db, host, _ = stores
    op, draft = _op("start"), BoundNote(142)
    replayed, receipt = start_bound_note(db, op, draft, host_db=host)
    note = receipt["note"]
    assert not replayed and note["session_id"] == read_binding(db, 1)
    assert start_bound_note(db, op, draft, host_db=host) == (True, receipt | {"replayed": True})
    assert tuple(db.execute("SELECT idea_id, model, label FROM sessions").fetchone()) == (
        1,
        holds.DEFAULT_MODEL,
        "private",
    )
    before = install.table_digests(db)
    with pytest.raises(InvalidRequest):
        start_bound_note(
            db, _op("another"), replace(draft, session_id=note["session_id"]), host_db=host
        )
    assert install.table_digests(db) == before


def test_failed_binding_rolls_back_even_the_new_session(stores):
    db, host, _ = stores
    before = install.table_digests(db)
    db.execute(
        "CREATE TEMP TRIGGER refuse_binding BEFORE INSERT ON note_bindings "
        "BEGIN SELECT RAISE(ABORT, 'binding failed'); END"
    )
    with pytest.raises(sqlite3.IntegrityError, match="binding failed"):
        _slot(db, host)
    assert install.table_digests(db) == before


def test_append_sticks_to_target_then_refuses_a_stale_revision(stores):
    db, host, _ = stores
    _slot(db, host)
    other = _slot(db, host, "N-6")
    request = replace(_answer(db), note_id=1, expected_rev=1)
    _answer(db)  # A later conversation leaves the pending source and target unchanged.
    _, receipt = keep_answer(db, host, _op("append"), request)
    assert receipt["note"]["text"] == BODY and receipt["note"]["rev"] == 2
    assert read_entries(db, other["id"]) == []
    before = install.table_digests(db)
    with pytest.raises(RevisionConflict) as exc:
        keep_answer(db, host, _op("stale"), request)
    assert (exc.value.current_rev, exc.value.current_text) == (2, BODY)
    assert install.table_digests(db) == before


def test_unpinned_private_keep_checks_bound_draft_scope_without_partial_writes(stores):
    db, host, _ = stores
    unscoped = _slot(db, host, "Unscoped-bound-draft", issuer=None)
    scoped = _slot(db, host, "Issuer-scoped-bound-draft", issuer="a")

    own_answer = _answer(db, session_id=unscoped["session_id"])
    own_keep = replace(own_answer, note_id=unscoped["id"], expected_rev=1)
    _, receipt = keep_answer(db, host, _op("OP-UNSCOPED-BOUND"), own_keep)
    [entry] = read_entries(db, unscoped["id"])
    assert receipt["note"]["rev"] == 2
    assert (entry["source_label"], entry["source_message_id"]) == (
        "private",
        own_answer.source_message_id,
    )

    scoped_answer = _answer(db, session_id=scoped["session_id"])
    scoped_keep = replace(scoped_answer, note_id=scoped["id"], expected_rev=1)
    before = install.table_digests(db)
    with pytest.raises(AudienceRestriction):
        keep_answer(db, host, _op("OP-SCOPED-BOUND"), scoped_keep)
    assert install.table_digests(db) == before


@pytest.mark.parametrize(
    "label, issuer, run",
    [
        ("public", "xp", "RUN-AP"),
        ("private", "cp", "RUN-CP"),
        ("private", "xp", "RUN-AP"),
    ],
)
def test_private_answers_cannot_widen_the_audience(stores, label, issuer, run):
    db, host, _ = stores
    _slot(db, host)
    with db:
        db.execute("UPDATE research_notes SET mnpi_label=? WHERE idea_id=1", (label,))
    _grant(host, issuer)
    _grant(host, "xp", READER)
    policy = (
        AccessPolicy(target_readers_can_read=lambda _note, _issuers, _authority: False)
        if (label, issuer) == ("private", "xp")
        else AccessPolicy()
    )
    request = replace(_answer(db, issuer=issuer, run=run), note_id=1, expected_rev=1)
    before = install.table_digests(db)
    with pytest.raises(AudienceRestriction):
        keep_answer(db, host, _op("keep"), request, policy=policy)
    assert install.table_digests(db) == before


@pytest.mark.parametrize("external", [False, True])
def test_pending_keep_rechecks_private_access(stores, external):
    db, host, authority = stores
    _slot(db, host)
    _grant(host, "xp")
    request = replace(_answer(db, issuer="xp", run="RUN-AP"), note_id=1, expected_rev=1)
    before = install.table_digests(db)
    if external:
        _authority(authority, ("xp",))
    else:
        with host:
            entitlements.revoke_entitlement(host, "xp", AUTHOR)
    with pytest.raises(NotFound):
        keep_answer(db, host, _op("keep"), request)
    with pytest.raises(NotFound):
        keep_answer(db, host, _op("keep"), replace(request, body="A guessed passage"))
    assert install.table_digests(db) == before


def test_physical_iq_backup_restores_the_bound_draft_and_kept_passage(stores, tmp_path):
    db, host, _ = stores
    bound = _slot(db, host)
    request = replace(_answer(db, issuer="xp", run="RUN-AP"), note_id=1, expected_rev=1)
    _grant(host, "xp")
    _, receipt = keep_answer(db, host, _op("keep"), request)
    live = tmp_path / "accounts" / "iq.db"
    copy = install.verified_copy(live, "iq.db.wave2")
    isolated = tmp_path / "isolated"
    isolated.mkdir(mode=0o700)
    restored = isolated / "iq.db"
    copyfile(copy, restored)
    restored.chmod(0o600)
    with install.connect(restored) as recovered:
        assert install.table_digests(recovered) == install.table_digests(db)
        assert read_binding(recovered, 1) == bound["session_id"]
        assert read_entries(recovered, 1) == receipt["note"]["entries"]
        assert thesis.latest_version(recovered, 1).text == BODY
        _integrity(recovered)
