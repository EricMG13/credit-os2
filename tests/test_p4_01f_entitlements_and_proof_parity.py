"""Regression checks for private issuer grants, audit history, and proof context sizing."""

import json
import sqlite3
from contextlib import ExitStack
from dataclasses import replace
from pathlib import Path

import pytest

from deploy_workflow.accounts import entitlements
from deploy_workflow.accounts.store import Account, write_transaction
from deploy_workflow.http_base import Reply
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import notes, runtime
from deploy_workflow.iq.inputs import RunRef
from deploy_workflow.storage_core.host_private import HOST_PRIVATE_FILE
from deploy_workflow.storage_core.publications import (
    Clearance,
    DealEntitlementDto,
    DelivRevisionDto,
    UserFeatureGrantDto,
)
from proof import iq_chat_serve
from react_frontend import (
    _iq_chat_deps,
    _open_iq,
    iq_chat,
    library,
    routes_admin_users,
    routes_notes,
)
from react_frontend.coverage_engine.authz import Principal
from tests import test_p2_14b1_notes_leading as note_cases

stores = note_cases.stores
_NOW = note_cases._NOW
_AT = _NOW.isoformat()
_READER = Account(
    id=note_cases._READER,
    identity_key="reader",
    display_name="Reader",
    email="reader@example.test",
    given_name=None,
    family_name=None,
    profile_type="analyst",
    created_at=_NOW,
    disabled=False,
)
_OWNER = replace(_READER, id=note_cases._OWNER)
_ADMIN = replace(_READER, id=1, profile_type="admin")


def _grant(db: sqlite3.Connection, key: str, clearance: Clearance) -> None:
    with write_transaction(db):
        entitlements.grant_entitlement(
            db, DealEntitlementDto(key, _READER.id, clearance, _ADMIN.id, _AT)
        )


@pytest.mark.parametrize(("actor", "allowed"), [(_OWNER.id, True), (_READER.id, False)])
def test_private_note_without_issuers_is_owner_only(
    stores: note_cases._Stores, actor: int, allowed: bool
) -> None:
    with write_transaction(stores.host):
        entitlements.grant_feature(
            stores.host, UserFeatureGrantDto(_OWNER.id, "iq_research_notes", True, _ADMIN.id, _AT)
        )
    status, draft = routes_notes.handle_notes_create_post(
        _OWNER,
        stores=routes_notes.NoteStores(stores.iq, stores.host),
        payload={"title": "Desk note", "text": "Refinancing outlook", "mnpi_label": "private"},
    )
    note_id = draft["id"]
    assert status == 201 and isinstance(note_id, int)
    edition = routes_notes._read_edition(stores.iq, note_id)
    assert edition.version.issuers == ()
    assert (
        notes._can_read(stores.host, edition.note, edition.version, actor),
        library._may_read_edition(stores.host, "private", (), _OWNER.id, actor),
    ) == (allowed, allowed)


def test_legacy_only_grant_allows_published_note_and_evidence_reads(
    tmp_path: Path, stores: note_cases._Stores
) -> None:
    note_id = note_cases._new_draft(stores.iq, label="private", issuers=("acme",))
    note_cases._publish(stores, note_id)
    _grant(stores.host, "id:acme", "private_read")
    assert entitlements.get_entitlement(stores.host, "acme", _READER.id) is None

    note_stores = routes_notes.NoteStores(stores.iq, stores.host)
    status, shown = routes_notes.handle_note_get(_READER, note_id, stores=note_stores)
    assert (status, shown["id"], shown["status"], shown["text"]) == (
        200,
        note_id,
        "published",
        note_cases._TEXT,
    )
    assert routes_notes.handle_notes_list_get(_READER, stores=note_stores, issuer_id="acme") == (
        200,
        {"notes": [shown]},
    )
    ref = RunRef("private-run", "acme", "Acme", None, None, "a" * 64, None, "private")
    layout = Layout(tmp_path / "shared")
    evidence = routes_notes._evidence_ref((ref,), "id:acme", _READER.id, layout, tmp_path / "host")
    assert evidence == ref
    assert library._may_read_edition(stores.host, "private", ("acme",), _OWNER.id, _READER.id)
    hits = notes.search(stores.iq, stores.host, "Refinancing", actor_id=_READER.id)
    assert [(hit.idea_id, hit.body) for hit in hits] == [(note_id, note_cases._TEXT)]


def test_bare_grant_takes_precedence_for_snapshot_access(stores: note_cases._Stores) -> None:
    revision = DelivRevisionDto(
        id=None,
        issuer_id="id:acme",
        run_folder="private-run",
        run_digest="a" * 64,
        owner_id=_OWNER.id,
        mnpi_label="private",
        entitlement_scope="issuer",
        state="draft",
        base_version=0,
        version=1,
        supersedes_id=None,
        analyst_state_json="{}",
        html_sha256="",
        created_at=_AT,
    )
    _grant(stores.host, "id:acme", "owner")
    assert entitlements.can_write_private(stores.host, revision, _READER.id)
    padded = replace(revision, issuer_id=" id: acme ")
    assert entitlements.can_read_private(stores.host, padded, _READER.id)
    assert entitlements.can_write_private(stores.host, padded, _READER.id)
    malformed = replace(revision, issuer_id="id:id:acme")
    assert entitlements.can_read_private(stores.host, malformed, _OWNER.id)
    assert entitlements.can_write_private(stores.host, malformed, _OWNER.id)
    assert not entitlements.can_read_private(stores.host, malformed, _READER.id)
    assert not entitlements.can_write_private(stores.host, malformed, _READER.id)
    public_malformed = replace(malformed, mnpi_label="public")
    assert entitlements.can_read_private(stores.host, public_malformed, _READER.id)
    _grant(stores.host, "acme", "private_read")
    grant = entitlements.get_entitlement_for_issuer(stores.host, "id:acme", _READER.id)
    assert grant == DealEntitlementDto("acme", _READER.id, "private_read", _ADMIN.id, _AT)
    assert entitlements.can_read_private(stores.host, revision, _READER.id)
    assert not entitlements.can_write_private(stores.host, revision, _READER.id)
    _grant(stores.host, "id:", "owner")
    for issuer_id in ("", "id:", "id:   "):
        assert entitlements.get_entitlement_for_issuer(stores.host, issuer_id, _READER.id) is None


def test_padded_issuer_allows_private_note(stores: note_cases._Stores) -> None:
    issuer = " id: acme "
    issuers = (issuer, "peer")
    note_id = note_cases._new_draft(stores.iq, label="private", issuers=issuers)
    note_cases._publish(stores, note_id)
    _grant(stores.host, "acme", "private_read")
    _grant(stores.host, "id:peer", "private_read")

    edition = routes_notes._read_edition(stores.iq, note_id)
    assert edition.version.issuers == issuers
    assert routes_notes._can_read(edition, stores.host, _READER.id)
    assert notes._can_read(stores.host, edition.note, edition.version, _READER.id)
    assert library._may_read_edition(stores.host, "private", issuers, _OWNER.id, _READER.id)
    assert entitlements.canonical_issuer_id(issuer) == "acme"


@pytest.mark.parametrize("issuer", ["id:id:acme", " id: id:acme ", "id:"])
@pytest.mark.parametrize("other_issuers", [(), ("acme",)])
def test_invalid_issuer_denies_private_note(
    stores: note_cases._Stores, issuer: str, other_issuers: tuple[str, ...]
) -> None:
    issuers = (*other_issuers, issuer)
    note_id = note_cases._new_draft(stores.iq, label="private", issuers=issuers)
    note_cases._publish(stores, note_id)
    _grant(stores.host, "acme", "private_read")
    _grant(stores.host, "id:acme", "owner")

    note_stores = routes_notes.NoteStores(stores.iq, stores.host)
    with pytest.raises(Reply) as denied:
        routes_notes.handle_note_get(_READER, note_id, stores=note_stores)
    assert (denied.value.status, denied.value.body) == (403, {"error": "forbidden"})
    assert routes_notes.handle_notes_list_get(_READER, stores=note_stores) == (200, {"notes": []})
    assert entitlements.get_entitlement_for_issuer(stores.host, issuer, _READER.id) is None
    edition = routes_notes._read_edition(stores.iq, note_id)
    assert not notes._can_read(stores.host, edition.note, edition.version, _READER.id)
    assert not library._may_read_edition(stores.host, "private", issuers, _OWNER.id, _READER.id)
    assert entitlements.canonical_issuer_id(issuer) is None


def test_double_prefixed_issuer_denies_private_evidence(
    tmp_path: Path, stores: note_cases._Stores
) -> None:
    _grant(stores.host, "acme", "private_read")
    _grant(stores.host, "id:acme", "owner")
    issuer = "id:id:acme"
    ref = RunRef("private-run", issuer, "Acme", None, None, "a" * 64, None, "private")
    layout = Layout(tmp_path / "shared")
    host = tmp_path / "host"
    # Library issuer keys add a prefix to the stored ID.
    assert routes_notes._evidence_ref((ref,), f"id:{issuer}", _READER.id, layout, host) is None


def test_admin_rejects_double_prefix_without_writing(
    tmp_path: Path, stores: note_cases._Stores
) -> None:
    _grant(stores.host, "acme", "private_read")
    _grant(stores.host, "id:acme", "owner")
    select = "SELECT * FROM deal_entitlements ORDER BY issuer_id"
    before = stores.host.execute(select).fetchall()
    assert routes_admin_users.handle_deal_entitlements_post(
        Principal(_ADMIN, "account"),
        host_private_db_path=tmp_path / "host" / HOST_PRIVATE_FILE,
        payload={
            "issuer_id": "id:id:acme",
            "user_id": _READER.id,
            "clearance": "private_write",
            "before": "owner",
            "reason": "Change access",
        },
    ) == (400, {"error": "invalid deal entitlement"})
    assert stores.host.execute(select).fetchall() == before
    assert entitlements.list_adm_audit_log(stores.host) == []


def test_revoke_audits_both_entitlement_clearances(
    tmp_path: Path, stores: note_cases._Stores
) -> None:
    _grant(stores.host, "acme", "private_read")
    _grant(stores.host, "id:acme", "owner")
    key = {"issuer_id": "acme", "user_id": _READER.id}
    assert routes_admin_users.handle_deal_entitlements_post(
        Principal(_ADMIN, "account"),
        host_private_db_path=tmp_path / "host" / HOST_PRIVATE_FILE,
        payload={**key, "clearance": None, "before": "private_read", "reason": "Revoke access"},
    ) == (200, {"ok": True})
    assert entitlements.list_deal_entitlements(stores.host) == []
    (before_json,) = stores.host.execute(
        "SELECT before_json FROM adm_audit_log WHERE action = 'revoke_deal_entitlement'"
    ).fetchone()
    assert json.loads(before_json) == {
        **key,
        "clearance": "private_read",
        "retired_legacy_clearance": "owner",
    }


def _no_client(_request: runtime.ClientRequest) -> runtime.IqClient:
    raise AssertionError("Building IQ dependencies must not call a provider")


def test_proof_base_bytes_matches_runner(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    tmp_path = tmp_path.resolve()
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    root, accounts = tmp_path / "shared", tmp_path / "private"
    accounts.mkdir(mode=0o700)
    deps, chats = _open_iq(accounts, Layout(root), None)
    with ExitStack() as stack:
        wired = _iq_chat_deps(stack, deps, chats, None, (_no_client, {}, None))
        assert isinstance(wired, iq_chat.Deps)
        assert iq_chat_serve._base_bytes(root, accounts) == wired.runner.base_bytes
