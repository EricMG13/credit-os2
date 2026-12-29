"""Offline service coverage of frozen EX-60C-01 through EX-60C-06 and EX-60C-09."""

import json
from contextlib import closing
from dataclasses import replace
from functools import partial
from sqlite3 import OperationalError, connect

import pytest
import test_iq_60a_catalogue as fixture
from test_iq_60a_catalogue import ALICE, AUTH, BOB, NOW, STAMP, app, host
from test_iq_60a_store import _fails
from test_iq_60b_preview import UNAVAILABLE, _approve, _preview, _record
from test_iq_60c_roster import APP, DESK, _create, _create_request, _default, _update

from deploy_workflow.accounts.store import write_transaction
from deploy_workflow.iq import app_sharing as sharing
from deploy_workflow.iq import app_store as store
from deploy_workflow.storage_core.reconciler import _reconcile_app_state

__all__ = ["app", "host"]

OWNER = {"actor": ALICE, "authority": AUTH, "now": NOW}
COLLABORATOR = {**OWNER, "actor": BOB}
CLONE = "coll_app_1"
_share = partial(
    sharing.share_app,
    app_id=APP,
    recipient_id=BOB.id,
    desk_id=DESK,
    expected_roster_rev=2,
    recipients={BOB.id: BOB},
    **OWNER,
)
_open = partial(sharing.open_shared_or_owned_app, app_id=APP, **COLLABORATOR)
_clone = partial(
    sharing.clone_app, source_app_id=APP, new_app_id=CLONE, operation_id="clone", **COLLABORATOR
)


def _members(db):
    _update(db, 0, account_id=ALICE.id)
    _update(db, 1)


def test_ex_60c_01_hold_and_whole_response_redaction(host, app):
    source, issuer = "conn_dogwood", "Dogwood"
    audience = fixture.PRIVATE | {"issuer_ids": [issuer]}
    with host:
        _approve(host, source, audience=audience, label="Dogwood Tiles Rate")
        host.execute(fixture.GRANT, (issuer, ALICE.id, STAMP))
        _record(host, issuer, connector=source)
    for block in app["blocks"][1:3]:
        block["capabilityPin"]["connectorId"] = source
    _create(host, app)
    _members(host)
    _fails(409, "sharing_held_pending_d04a", _share, host)
    _fails(409, "sharing_held_pending_d04a", _share, host, sharing_enabled=1)
    _create(host, app | {"title": "Review Dogwood quarterly"}, "titled")
    _fails(422, "private_value_forbidden", _share, host, app_id="titled", sharing_enabled=True)
    assert sharing.list_app_shares(host, APP, **OWNER) == []
    share = _share(host, sharing_enabled=True)
    assert (share["grantedVersion"], share["grantedRosterRev"], share["status"]) == (1, 2, "active")
    assert _preview(host, (issuer,), app_id=APP)["blocks"][1]["rows"][0]["valueText"] == "180"
    opened = _open(host)
    assert opened["definition"]["blocks"][1]["capabilityPin"] == {"unavailable": True}
    assert opened["liveStatus"] == "capability_unavailable"
    preview = _preview(host, (issuer,), app_id=APP, actor=BOB)
    assert preview["blocks"][1:] == [UNAVAILABLE] * 3
    assert preview["completionStatus"] == "incomplete"
    assert all(term not in json.dumps([opened, preview]).lower() for term in ("dogwood", "oas_bps"))


def test_ex_60c_02_and_03_clone_is_private_and_has_live_results(host, app):
    _record(host, "issuer_a")
    host.commit()
    _create(host, app)
    _members(host)
    assert _preview(host, app_id=APP)["blocks"][1]["rows"][0]["valueText"] == "180"
    _share(host, sharing_enabled=True)
    assert _clone(host)["version"] == 1
    clone = _open(host, app_id=CLONE)
    assert clone["accessRole"] == "owner" and clone["definition"] == app
    changed = app | {"title": "Collaborator copy", "blocks": list(reversed(app["blocks"]))}
    store.save_app_version(
        host, CLONE, definition=changed, **_create_request(BOB, rev=1, op="edit-clone")
    )
    assert _open(host, app_id=CLONE)["definition"] == changed
    assert _open(host, actor=ALICE)["definition"] == app
    fixture._state(host, "conn_rv", status="suspended")
    preview = _preview(host, app_id=CLONE, actor=BOB)
    assert preview["blocks"][1:] == [UNAVAILABLE] * 3
    assert (preview["completionStatus"], preview["completionLabel"]) == (
        "incomplete",
        "Not complete",
    )


def test_ex_60c_02_clone_serializes_with_revoke(host, app, monkeypatch):
    _create(host, app)
    _members(host)
    share = _share(host, sharing_enabled=True)
    revoke = partial(sharing.revoke_app_share, app_id=APP, share_id=share["shareId"], **OWNER)
    create = store._create_app_in_tx
    path = host.execute("PRAGMA database_list").fetchone()[2]
    with closing(connect(path, timeout=0, isolation_level=None)) as other:

        def attempt_revoke(db, key, value, req):
            with pytest.raises(OperationalError, match="database is locked"):
                revoke(other)
            return create(db, key, value, req)

        monkeypatch.setattr(store, "_create_app_in_tx", attempt_revoke)
        assert _clone(host)["appId"] == CLONE
        assert revoke(other)["revokedReason"] == "owner_revoked"
        _fails(404, "unavailable", _clone, host, new_app_id="after_revoke")
        rows = host.execute("SELECT app_id, owner_id FROM app_state ORDER BY app_id").fetchall()
        assert rows == [(CLONE, BOB.id), (APP, ALICE.id)]


def test_ex_60c_04_roster_and_deal_grants(host, app):
    _create(host, app)
    enabled = partial(_share, sharing_enabled=True)
    _fails(409, "roster_unavailable_or_stale", enabled, host, expected_roster_rev=0)
    _update(host, 0, account_id=ALICE.id)
    _update(host, 1, desk_id="DESK-2")
    host.execute(fixture.GRANT, ("issuer_a", BOB.id, STAMP))
    host.commit()
    _fails(403, "cross_desk_forbidden", enabled, host)
    _fails(409, "roster_unavailable_or_stale", enabled, host, expected_roster_rev=1)
    assert sharing.list_app_shares(host, APP, **OWNER) == []


def test_ex_60c_05_removal_rejoin_and_fresh_grant(host, app):
    _create(host, app)
    _members(host)
    share = _share(host, sharing_enabled=True)
    _fails(404, "unavailable", sharing.list_app_shares, host, APP, **COLLABORATOR)
    revoke = partial(sharing.revoke_app_share, app_id=APP, share_id=share["shareId"])
    _fails(404, "unavailable", revoke, host, **COLLABORATOR)
    for rev, action in ((2, "remove"), (3, "add")):
        _update(host, rev, action)
        for key in (APP, "unknown"):
            _fails(404, "unavailable", _open, host, app_id=key)
        assert sharing.list_accessible_apps(host, **COLLABORATOR) == []
    renewed = _share(host, sharing_enabled=True, expected_roster_rev=4)
    assert renewed["shareId"] != share["shareId"]
    assert _open(host)["accessRole"] == "shared"


def test_ex_60c_06_explicit_upgrade_and_rollback(host, app):
    _create(host, app)
    _members(host)
    share = _share(host, sharing_enabled=True)
    v2 = app | {"title": "New version"}
    store.save_app_version(host, APP, definition=v2, **_create_request(rev=1, op="v2"))
    assert _open(host)["grantedVersion"] == 1
    confirm = partial(
        sharing.confirm_share_version,
        host,
        APP,
        share_id=share["shareId"],
        target_version=2,
        expected_roster_rev=2,
        recipients={BOB.id: BOB},
        **OWNER,
    )
    _fails(409, "sharing_held_pending_d04a", confirm)
    _fails(422, "invalid_target_version", confirm, sharing_enabled=True, target_version=3)
    _fails(422, "recipient_unavailable", confirm, sharing_enabled=True, recipients={BOB.id: ALICE})
    assert _open(host)["grantedVersion"] == 1
    assert confirm(sharing_enabled=True)["grantedVersion"] == 2
    assert _open(host)["definition"] == v2
    fixture._state(host, "conn_rv", status="suspended")
    host.commit()
    store.rollback_app_pointer(host, APP, target_version=1, **_create_request(rev=2, op="rollback"))
    for actor, version in ((ALICE, 1), (BOB, 2)):
        opened = _open(host, actor=actor)
        assert (opened["version"], opened["liveStatus"]) == (version, "capability_unavailable")
        preview = _preview(host, app_id=APP, actor=actor)
        assert preview["completionLabel"] == "Not complete" and preview["blocks"][1] == UNAVAILABLE


def test_ex_60c_09_restore_and_unrelated_roster_edit(host, app):
    _create(host, app)
    _members(host)
    share = _share(host, sharing_enabled=True)
    _default(host, sharing_enabled=True, recipients={ALICE.id: ALICE, BOB.id: BOB})
    assert _open(host)["accessRole"] == "shared"
    sharing.revoke_app_share(host, APP, share_id=share["shareId"], **OWNER)
    (listed,) = sharing.list_accessible_apps(host, **COLLABORATOR)
    assert (listed["accessRole"], listed["approvedVersion"]) == ("desk_default", 1)
    assert _open(host)["accessRole"] == "desk_default"
    _share(host, sharing_enabled=True)
    restored = replace(AUTH, generation=AUTH.generation + 1)
    with write_transaction(host):
        _reconcile_app_state(host, restored, same_generation=False)
    rev = _update(host, 3, desk_id="DESK-2")["rosterRev"]
    _fails(404, "unavailable", _open, host)
    assert sharing.list_accessible_apps(host, **COLLABORATOR) == []
    _fails(403, "cross_desk_forbidden", _share, host, sharing_enabled=True, expected_roster_rev=rev)
