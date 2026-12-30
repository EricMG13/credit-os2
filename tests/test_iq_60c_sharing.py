"""Offline service coverage of frozen EX-60C-01 through EX-60C-06 and EX-60C-09."""

import json
from contextlib import closing
from dataclasses import replace
from functools import partial
from sqlite3 import OperationalError, connect

import pytest
import test_iq_60a_catalogue as fixture
from test_iq_60a_catalogue import ALICE, AUTH, BOB, NOW, STAMP, app, host
from test_iq_60a_store import _fails, _request
from test_iq_60b_preview import UNAVAILABLE, _approve, _preview, _record
from test_iq_60c_roster import APP, DESK, _default, _update, create_app

from deploy_workflow.accounts.store import write_transaction
from deploy_workflow.iq import app_sharing as sharing
from deploy_workflow.iq import app_store as store
from deploy_workflow.storage_core.reconciler import _reconcile_app_state

__all__ = ["app", "host"]

OWNER = {"actor": ALICE, "authority": AUTH, "now": NOW}
COLLABORATOR = {**OWNER, "actor": BOB}
OWNERS = {ALICE.id: ALICE}
GRANT = {**OWNER, "expected_roster_rev": 2, "recipients": {BOB.id: BOB}, "sharing_enabled": True}
CLONE = "coll_app_1"
TITLES = ("Acme", "Field label", "Alice Secret V1", "Secret V1 Label", "Title overview", None)
_share = partial(sharing.share_app, app_id=APP, recipient_id=BOB.id, desk_id=DESK, **GRANT)
_confirm = partial(sharing.confirm_share_version, app_id=APP, target_version=2, **GRANT)
_open = partial(sharing.open_shared_or_owned_app, app_id=APP, owners=OWNERS, **COLLABORATOR)
_clone = partial(
    sharing.clone_app,
    source_app_id=APP,
    new_app_id=CLONE,
    operation_id="clone",
    owners=OWNERS,
    **COLLABORATOR,
)
_list = partial(sharing.list_accessible_apps, owners=OWNERS, **COLLABORATOR)


def _setup(db, definition):
    create_app(db, definition)
    _update(db, 0, account_id=ALICE.id)
    _update(db, 1)


@pytest.mark.parametrize("owners", [None, {}, {ALICE.id: BOB}])
def test_recipient_access_requires_current_owner_authority(host, app, owners):
    _setup(host, app)
    _share(host)
    assert _open(host)["accessRole"] == "shared"
    assert _list(host, owners=owners) == []
    for operation in (_open, _clone):
        _fails(404, "unavailable", operation, host, owners=owners)
    _fails(404, "unavailable", _preview, host, app_id=APP, actor=BOB, owners=owners)


@pytest.mark.parametrize("restricted_term", ["Granite Vault Signal", "Dogwood"])
def test_restricted_observation_text_blocks_commit_and_live_recipient_preview(
    host, app, restricted_term
):
    with host:
        _approve(host, "conn_named", audience=fixture.NAMED, label="Granite Vault Signal")
        audience = fixture.PRIVATE | {"issuer_ids": ["Dogwood"]}
        _approve(host, "conn_private", audience=audience, label="Private metric")
        _approve(host, "conn_other")
        for index in range(501):
            _record(host, f"extra_{index:03}", connector="conn_other")
        _record(host, "issuer_a")
    _setup(host, app)
    share = _share(host)
    viewer = {"app_id": APP, "actor": BOB, "owners": OWNERS}
    assert _preview(host, **viewer)["blocks"][1]["rows"][0]["displayText"] == "Display"
    display = f"Attributed to {restricted_term}"
    with host:
        _record(host, "issuer_b", display=display)
    owner = _preview(host, ("issuer_b",), app_id=APP)
    assert owner["blocks"][1]["rows"][0]["displayText"] == display
    _fails(
        422, "private_value_forbidden", _confirm, host, share_id=share["shareId"], target_version=1
    )
    _fails(404, "unavailable", _preview, host, ("issuer_b",), **viewer)
    assert _preview(host, **viewer)["completionStatus"] == "complete"


def test_entitled_issuer_can_be_shared_and_previewed_on_both_connectors(host, app):
    issuer, source = "Dogwood", "conn_dogwood"
    audience = fixture.PRIVATE | {"issuer_ids": [issuer], "account_ids": []}
    with host:
        _approve(host, source, audience=audience, label="Private metric")
        host.execute(fixture.GRANT, ("ID:DOGWOOD", ALICE.id, STAMP))
        _record(host, issuer, connector=source, display="Dogwood private spread")
        _record(host, issuer, display="Dogwood public spread")
    app["blocks"][2]["capabilityPin"]["connectorId"] = source
    _setup(host, app | {"title": "Review Dogwood"})
    _fails(422, "private_value_forbidden", _share, host)
    with host:
        host.execute(fixture.GRANT, ("ID:DOGWOOD", BOB.id, STAMP))
    share = _share(host)
    assert _confirm(host, share_id=share["shareId"], target_version=1)["grantedVersion"] == 1
    assert _open(host)["definition"]["title"] == "Review Dogwood"
    assert [row["title"] for row in _list(host)] == ["Review Dogwood"]
    viewer = {"app_id": APP, "actor": BOB, "owners": OWNERS}
    result = _preview(host, (issuer,), **viewer)
    assert [block["rows"][0]["displayText"] for block in result["blocks"][1:3]] == [
        "Dogwood public spread",
        "Dogwood private spread",
    ]
    with host:
        _approve(host, "conn_named", audience=fixture.NAMED, label="Dogwood internal metric")
        _record(host, "issuer_b", display="Derived from Dogwood internal metric")
    _fails(404, "unavailable", _preview, host, ("issuer_b",), **viewer)
    revoked = replace(AUTH, revoked_grants=frozenset({(BOB.id, "ID:DOGWOOD")}))
    _fails(404, "unavailable", _preview, host, (issuer,), authority=revoked, **viewer)


def test_ex_60c_01_hold_and_whole_response_redaction(host, app):
    source, issuer, label = "conn_private_rv", "Dogwood", "Secured spread signal"
    with host:
        _approve(host, source, audience=fixture.PRIVATE | {"issuer_ids": [issuer]}, label=label)
        host.execute(fixture.GRANT, (issuer, ALICE.id, STAMP))
        _record(host, issuer, connector=source)
        _record(host, "issuer_a")
    app["blocks"][2]["capabilityPin"]["connectorId"] = source
    _setup(host, app)
    for held in (False, 1):
        _fails(409, "sharing_held_pending_d04a", _share, host, sharing_enabled=held)
    assert sharing.list_app_shares(host, APP, **OWNER) == []
    share = _share(host)
    assert (share["grantedVersion"], share["grantedRosterRev"], share["status"]) == (1, 2, "active")
    assert _preview(host, (issuer,), app_id=APP)["blocks"][2]["rows"][0]["valueText"] == "180"
    created = _clone(host)
    assert (created["version"], created["status"]) == (1, "private")
    assert _clone(host) == created | {"replayed": True}
    save = partial(store.save_app_version, host, app_id=CLONE)
    clone = _open(host, app_id=CLONE)["definition"]
    cmp, redacted, entitled, ctx = reversed(clone["blocks"])
    edited = clone | {"title": "Collaborator copy", "blocks": [cmp, redacted, entitled, ctx]}
    receipt = save(definition=edited, **_request("edit", actor=BOB))
    assert (receipt["version"], receipt["rev"]) == (2, 2)
    for key, role, version, index in ((APP, "shared", 1, 2), (CLONE, "owner", 2, 1)):
        opened = _open(host, app_id=key)
        assert opened["version"] == version
        assert opened["definition"]["blocks"][index]["capabilityPin"] == {"unavailable": True}
        assert (opened["accessRole"], opened["liveStatus"]) == (role, "capability_unavailable")
        preview = _preview(host, app_id=key, actor=BOB, owners=OWNERS)
        observed = preview["blocks"][1]
        assert (observed["status"], observed["rows"][0]["valueText"]) == ("available", "180")
        assert preview["blocks"][2:] == [UNAVAILABLE] * 2
        assert (preview["completionStatus"], preview["modelCalls"]) == ("incomplete", 0)
        assert preview["completionLabel"] == "Not complete"
        payload = json.dumps([opened, preview]).casefold()
        restricted = (source, issuer, "Spread catalogue", label, "__unavailable__")
        assert all(term.casefold() not in payload for term in restricted)
    assert opened["definition"] == edited
    for op, block in (
        ("new_block", redacted | {"blockId": "added", "order": 4}),
        ("new_kind", redacted | {"kind": "cited_table"}),
        ("integer", redacted | {"capabilityPin": {"unavailable": 1}}),
    ):
        blocks = [*edited["blocks"], block] if op == "new_block" else [cmp, block, entitled, ctx]
        forged = edited | {"blocks": blocks}
        _fails(422, "missing_field", save, definition=forged, **_request(op, 2, actor=BOB))
    _fails(422, "missing_field", save, app_id=APP, definition=edited, **_request("forge"))
    assert _open(host, app_id=CLONE) == opened
    owner = _open(host, actor=ALICE)
    assert (owner["version"], owner["rev"], owner["definition"]) == (1, 1, app)
    redacted["capabilityPin"] = entitled["capabilityPin"]
    save(definition=edited, **_request("replace", 2, actor=BOB))
    assert _open(host, app_id=CLONE)["liveStatus"] == "current"


def test_redacted_clone_reports_method_drift(host, app):
    with host:
        _approve(host, "conn_named", audience=fixture.NAMED)
    app["blocks"][2]["capabilityPin"]["connectorId"] = "conn_named"
    _setup(host, app)
    _share(host)
    _clone(host)
    status = partial(store.evaluate_app_live_status, host, CLONE, **COLLABORATOR)
    _approve(host, "conn_rv", 2, digest=fixture.C, scale="100")
    assert status() == {"liveStatus": "capability_unavailable"}
    method = ("whats-changed", "MV-2", "verified", 10, STAMP)
    host.execute("INSERT INTO app_method_registry VALUES (?, ?, ?, ?, ?)", method)
    assert status() == {"liveStatus": "unverified_migration_required"}


@pytest.mark.parametrize("public_v2", [False, True])
@pytest.mark.parametrize("title", TITLES)
def test_restricted_metadata_blocks_share_and_recipient_access(host, app, title, public_v2):
    _setup(host, app | {"title": title or "Credit Check"})
    share_id = _share(host)["shareId"]
    v2_name = "Public V2" if public_v2 else "Team V2"
    team = fixture.NAMED | {"account_ids": [ALICE.id, BOB.id]}
    source = "conn_named"
    v1_label = "Title" if title in ("Title overview", None) else "Secret V1 Label"
    with host:
        if title in ("Acme", "Field label"):
            _approve(host, "conn_private", audience=fixture.PRIVATE, label="Field label")
        elif public_v2 and v1_label != "Title":
            _approve(host, "conn_other", label=title)
        sql = """INSERT INTO connector_versions SELECT ?, ?, ?, operator_name, operator_contact,
            source_class, approved_endpoints_json, credential_binding_name, schema_sha256, ?,
            supported_dimensions_json, max_age_seconds, cutoff_policy, rights_json, created_by,
            created_at FROM connector_versions WHERE connector_id='conn_rv' AND version=1"""
        audit = "INSERT INTO connector_audit_ops VALUES (?,100,?,'approve',?,0,?,'approved',?,?)"
        for version, name, label, audience in (
            (1, "Alice Secret V1", v1_label, fixture.NAMED),
            (2, v2_name, "Public V2 Label", fixture.PUBLIC if public_v2 else team),
        ):
            host.execute(sql, (source, version, name, json.dumps(audience)))
            receipt = json.dumps({"activeVersion": version})
            host.execute(audit, (source, str(version), fixture.B, version, receipt, STAMP))
            fixture._field(host, source, version, label=label)
        fixture._state(host, source, 2)
        if title is None:
            # Seed a stored definition with settings outside the current save schema.
            settings = app | {"displaySettings": {"Title": True}}
            store._insert_definition(host, (APP, 2), settings, fixture._load(host), OWNER)
            host.execute("UPDATE app_shares SET granted_version=2 WHERE share_id=?", (share_id,))
    target = 2 if title is None else 1
    _fails(422, "private_value_forbidden", _share, host, granted_version=target)
    _fails(422, "private_value_forbidden", _confirm, host, share_id=share_id, target_version=target)
    _fails(404, "unavailable", _open, host)
    assert _list(host) == []
    for key, allowed_title in (("team", v2_name), ("public", "Public V2 Label")):
        create_app(host, app | {"title": allowed_title}, key=key)
        assert _share(host, app_id=key)["status"] == "active"


def test_ex_60c_02_and_03_clone_is_private_and_serializes_with_revoke(host, app, monkeypatch):
    _setup(host, app)
    share = _share(host)
    revoke = partial(sharing.revoke_app_share, app_id=APP, share_id=share["shareId"], **OWNER)
    create, path = store._create_app_in_tx, host.execute("PRAGMA database_list").fetchone()[2]
    with closing(connect(path, timeout=0, isolation_level=None)) as other:

        def attempt_revoke(db, key, value, req):
            with pytest.raises(OperationalError, match="database is locked"):
                revoke(other)
            return create(db, key, value, req)

        monkeypatch.setattr(store, "_create_app_in_tx", attempt_revoke)
        created = _clone(host)
        assert (created["appId"], created["version"]) == (CLONE, 1)
        assert revoke(other)["revokedReason"] == "owner_revoked"
    _fails(404, "unavailable", _clone, host, new_app_id="after_revoke")
    sql = "SELECT app_id, owner_id FROM app_state ORDER BY app_id"
    assert host.execute(sql).fetchall() == [(CLONE, BOB.id), (APP, ALICE.id)]
    clone = _open(host, app_id=CLONE)
    assert clone["accessRole"] == "owner" and clone["definition"] == app
    changed = app | {"title": "Collaborator copy", "blocks": list(reversed(app["blocks"]))}
    store.save_app_version(host, CLONE, definition=changed, **_request("edit-clone", actor=BOB))
    assert _open(host, app_id=CLONE)["definition"] == changed
    assert _open(host, actor=ALICE)["definition"] == app
    fixture._state(host, "conn_rv", status="suspended")
    preview = _preview(host, app_id=CLONE, actor=BOB)
    assert preview["blocks"][1:] == [UNAVAILABLE] * 3
    assert preview["completionStatus"] == "incomplete"
    assert preview["completionLabel"] == "Not complete"


def test_ex_60c_04_05_09_roster_removal_rejoin_and_restore(host, app):
    create_app(host, app)
    _fails(409, "roster_unavailable_or_stale", _share, host, expected_roster_rev=0)
    _update(host, 0, account_id=ALICE.id)
    _update(host, 1, desk_id="DESK-2")
    host.execute(fixture.GRANT, ("issuer_a", BOB.id, STAMP))
    host.commit()
    _fails(403, "cross_desk_forbidden", _share, host)
    _fails(409, "roster_unavailable_or_stale", _share, host, expected_roster_rev=1)
    assert sharing.list_app_shares(host, APP, **OWNER) == []
    _update(host, 2)
    share = _share(host, expected_roster_rev=3)
    _fails(404, "unavailable", sharing.list_app_shares, host, APP, **COLLABORATOR)
    revoke = partial(sharing.revoke_app_share, app_id=APP, share_id=share["shareId"])
    _fails(404, "unavailable", revoke, host, **COLLABORATOR)
    for rev, action in ((3, "remove"), (4, "add")):
        _update(host, rev, action)
        for key in (APP, "unknown"):
            _fails(404, "unavailable", _open, host, app_id=key)
        assert _list(host) == []
    renewed = _share(host, expected_roster_rev=5)
    assert renewed["shareId"] != share["shareId"]
    _default(host, sharing_enabled=True, recipients={ALICE.id: ALICE, BOB.id: BOB})
    assert _open(host)["accessRole"] == "shared"
    sharing.revoke_app_share(host, APP, share_id=renewed["shareId"], **OWNER)
    (listed,) = _list(host)
    assert (listed["accessRole"], listed["approvedVersion"]) == ("desk_default", 1)
    assert _open(host)["accessRole"] == "desk_default"
    _share(host, expected_roster_rev=5)
    restored = replace(AUTH, generation=AUTH.generation + 1)
    with write_transaction(host):
        _reconcile_app_state(host, restored, same_generation=False)
    rev = _update(host, 6, desk_id="DESK-2")["rosterRev"]
    _fails(404, "unavailable", _open, host)
    assert _list(host) == []
    _fails(403, "cross_desk_forbidden", _share, host, expected_roster_rev=rev)


def test_ex_60c_06_explicit_upgrade_and_rollback(host, app):
    with host:
        audience = fixture.PRIVATE | {"issuer_ids": ["ID:Complete", "ID:ON"]}
        _approve(host, "conn_aliases", audience=audience, label="Title")
    _setup(host, app | {"title": "Credit Check"})
    share = _share(host)
    v2 = app | {"title": "Credit Check", "purpose": "Compare peer spreads."}
    store.save_app_version(host, APP, definition=v2, **_request("v2"))
    assert _open(host)["grantedVersion"] == 1
    confirm = partial(_confirm, host, share_id=share["shareId"])
    _fails(409, "sharing_held_pending_d04a", confirm, sharing_enabled=False)
    _fails(422, "invalid_target_version", confirm, target_version=3)
    _fails(422, "recipient_unavailable", confirm, recipients={BOB.id: ALICE})
    assert (_open(host)["grantedVersion"], confirm()["grantedVersion"]) == (1, 2)
    assert _open(host)["definition"] == v2 and _list(host)[0]["title"] == "Credit Check"
    assert _preview(host, app_id=APP, actor=BOB, owners=OWNERS)["completionStatus"] == "complete"
    fixture._state(host, "conn_rv", status="suspended")
    host.commit()
    store.rollback_app_pointer(host, APP, target_version=1, **_request("rollback", rev=2))
    for actor, version in ((ALICE, 1), (BOB, 2)):
        opened = _open(host, actor=actor)
        assert (opened["version"], opened["liveStatus"]) == (version, "capability_unavailable")
        preview = _preview(host, app_id=APP, actor=actor, owners=OWNERS)
        assert preview["completionLabel"] == "Not complete" and preview["blocks"][1] == UNAVAILABLE
