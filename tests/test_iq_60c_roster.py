"""Offline service checks for frozen EX-60C-05, EX-60C-07 and EX-60C-09."""

from contextlib import closing
from dataclasses import replace
from functools import partial

import pytest
import test_iq_60a_catalogue as fixture
from test_iq_60a_catalogue import ALICE, AUTH, BOB, NOW, STAMP, app, host
from test_iq_60a_store import _fails

from deploy_workflow.accounts.store import open_db, write_transaction
from deploy_workflow.iq import app_preview
from deploy_workflow.iq import app_roster as roster
from deploy_workflow.iq import app_store as store
from deploy_workflow.storage_core.reconciler import _reconcile_app_state

__all__ = ["app", "host"]

ADMIN = replace(ALICE, id=99, profile_type="admin")
SCOPE = {"actor": ADMIN, "authority": AUTH, "now": NOW}
DESK, APP = "DESK-1", "rv_app"
CHANGE = {"desk_id": DESK, "account_id": BOB.id, "reason": "Roster review"}
DEFAULT = {"desk_id": DESK, "app_id": APP, "approved_version": 1, "reason": "Desk template"}
_default = partial(roster.set_desk_default, status="active", **(SCOPE | DEFAULT))


def _update(db, rev, action="add", **changes):
    request = SCOPE | CHANGE | {"action": action, "expected_roster_rev": rev}
    return roster.update_desk_roster(db, **(request | changes))


def _create(db, definition, key=APP, *, actor=ALICE):
    return store.create_app(db, key, definition=definition, **_create_request(actor))


def _create_request(actor=ALICE, rev=0, op="op") -> store._Write:
    return {"actor": actor, "authority": AUTH, "now": NOW, "expected_rev": rev, "operation_id": op}


@pytest.mark.parametrize("actor", [ALICE, replace(ADMIN, disabled=True)])
def test_admin_only(host, actor):
    scope = SCOPE | {"actor": actor, "authority": None}
    for read in (roster.get_desk_roster, roster.list_desk_defaults):
        _fails(403, "forbidden", read, host, **scope)
    _fails(403, "forbidden", _update, host, 0, **scope)
    _fails(403, "forbidden", _default, host, **scope)


def test_request_validation_and_stale_roster(host):
    for changes in ({"reason": "  "}, {"reason": "bad\0text"}, {"account_id": True}):
        _fails(422, "invalid_request", _update, host, 0, **changes)
    _fails(422, "invalid_request", _update, host, True)
    for changes in ({"reason": "  "}, {"desk_id": "DESK.1"}, {"desk_id": "DESK-1\n"}):
        _fails(422, "invalid_request", _default, host, **changes)
    _fails(422, "invalid_request", _update, host, 0, now=NOW.replace(tzinfo=None))
    _fails(409, "stale_roster_rev", _update, host, 1)
    assert roster.get_desk_roster(host, **SCOPE) == {"rosterRev": 0, "members": [], "audit": []}
    with host:
        host.execute("UPDATE schema_meta SET value='-1' WHERE key='desk_roster_rev'")
    _fails(503, "unavailable", roster.current_roster_rev, host)


def test_ex_60c_05_removal_and_rejoin(host, app):
    _create(host, app)
    _create(host, app, "bob_app", actor=BOB)
    _update(host, 0, account_id=ALICE.id)
    _update(host, 1)
    shares = "INSERT INTO app_shares VALUES (?, ?, ?, ?, ?, 2, 1, 'active', NULL, ?, ?)"
    entries = [
        ("in", APP, ALICE.id, BOB.id, DESK, STAMP, STAMP),
        ("out", "bob_app", BOB.id, ALICE.id, DESK, STAMP, STAMP),
        ("other-desk", "bob_app", BOB.id, 21, "DESK-2", STAMP, STAMP),
    ]
    with host:
        host.executemany(shares, entries)
    assert _update(host, 2, "remove", reason="Desk transfer") == {
        "deskId": DESK,
        "accountId": BOB.id,
        "action": "remove",
        "status": "removed",
        "rosterRev": 3,
        "revokedShares": 2,
    }
    snapshot = roster.get_desk_roster(host, **SCOPE)
    assert snapshot["rosterRev"] == 3
    audit = snapshot["audit"][0]
    assert (audit["action"], audit["reason"], audit["actor_id"]) == ("remove", "Desk transfer", 99)
    sql = "SELECT share_id, status, revoked_reason FROM app_shares ORDER BY share_id"
    expected = [
        ("in", "revoked", "roster_member_removed"),
        ("other-desk", "active", None),
        ("out", "revoked", "roster_member_removed"),
    ]
    assert host.execute(sql).fetchall() == expected
    assert _update(host, 3)["rosterRev"] == 4
    assert host.execute(sql).fetchall() == expected


@pytest.fixture
def private_app(host, app):
    with host:
        audience = fixture.PRIVATE | {"issuer_ids": ["ID:Dogwood"], "account_ids": [10, 99]}
        fixture._version(host, "conn_dogwood", audience=audience)
        fixture._field(host, "conn_dogwood")
        fixture._state(host, "conn_dogwood")
        host.execute(fixture.GRANT, ("ID:Dogwood", ALICE.id, STAMP))
    app["blocks"][1]["capabilityPin"]["connectorId"] = "conn_dogwood"
    _create(host, app | {"title": "Unrelated Public Co"})
    return app


@pytest.mark.parametrize("state", ["missing", "disabled", "entitled"])
def test_activation_looks_up_saved_owner(host, private_app, tmp_path, monkeypatch, state):
    _update(host, 0)
    monkeypatch.setenv(roster.ACCOUNTS_DIR_ENV, str(tmp_path))
    with closing(open_db(tmp_path)) as db, db:
        sql = """INSERT INTO accounts
            (id, identity_key, display_name, email, profile_type, created_at, disabled)
            VALUES (?, ?, ?, ?, 'analyst', ?, ?)"""
        db.execute(sql, (BOB.id, "bob", "Bob", "bob@example.test", STAMP, 0))
        if state != "missing":
            db.execute(sql, (ALICE.id, "alice", "Alice", ALICE.email, STAMP, state == "disabled"))
    activate = partial(_default, host, sharing_enabled=True, recipients=None)
    if state == "entitled":
        assert activate()["status"] == "active"
    else:
        with host:
            host.execute(fixture.GRANT, ("ID:Dogwood", ADMIN.id, STAMP))
        _fails(422, "recipient_unavailable", activate)


@pytest.mark.parametrize(
    "title",
    [
        "Review Dogwood  Tiles Feed",
        "Check Dogwood\tTiles Feed",
        "Review &#68;ogwood trends",
        "Check Dog%77ood feed",
        r"Check Dog\x77ood feed",
        "Review Do\u0301gwood trends",
    ],
)
def test_private_title_normalization(host, title):
    term = "Dogwood Tiles Feed" if "Tiles" in title else "Dogwood"
    fixture._version(host, "conn_tiles", audience=fixture.PRIVATE | {"issuer_ids": [term]})
    draft = {"title": title}
    _fails(422, "private_value_forbidden", roster.check_private_text_disclosure, host, draft)


def test_short_private_issuer_does_not_block_unrelated_default(host, app):
    audience = fixture.PRIVATE | {"issuer_ids": ["ID:ON", "ID:completionStatus"]}
    with host:
        fixture._version(host, "conn_on", audience=audience)
    app["blocks"][2]["pauseRule"] = None
    _create(host, app | {"title": "Completion, action, version"})
    _update(host, 0)
    activate = partial(_default, host, sharing_enabled=True, recipients={10: ALICE, 11: BOB})
    assert activate()["status"] == "active"
    _create(host, app | {"title": "Review id:on"}, "private_title")
    _fails(422, "private_value_forbidden", activate, app_id="private_title")


def test_ex_60c_07_hold_disclosure_and_withdrawal(host, private_app, monkeypatch):
    _update(host, 0)
    _update(host, 1, account_id=ALICE.id)
    for held in (False, "false"):
        _fails(409, "sharing_held_pending_d04a", _default, host, sharing_enabled=held)
    activate = partial(_default, host, sharing_enabled=True, recipients={10: ALICE, 11: BOB})
    _create(host, private_app | {"title": "Review DoGwOoD trends"}, "private_title")
    _fails(422, "private_value_forbidden", activate, app_id="private_title")
    for bad in (ALICE, replace(BOB, disabled=True)):
        _fails(422, "recipient_unavailable", activate, recipients={10: ALICE, 11: bad})
    assert roster.list_desk_defaults(host, **SCOPE) == {"rosterRev": 2, "defaults": []}

    preview = app_preview.preview_app
    attempted = []

    def checked(db, **scope):
        assert db.in_transaction
        attempted.append(scope["actor"].id)
        result = preview(db, **scope)
        assert result["completionStatus"] == "incomplete" and result["modelCalls"] == 0
        if scope["actor"] == BOB:
            return result | {"nested": {"source": "CONN_DOG%57OOD"}}
        return result

    monkeypatch.setattr(app_preview, "preview_app", checked)
    _fails(422, "private_value_forbidden", activate)
    assert attempted == [ALICE.id, BOB.id]
    assert roster.list_desk_defaults(host, **SCOPE)["defaults"] == []
    monkeypatch.setattr(app_preview, "preview_app", preview)
    with host:
        host.execute(fixture.GRANT, ("Unrelated Public Co", ALICE.id, STAMP))
    assert activate() == {
        "deskId": DESK,
        "appId": APP,
        "approvedVersion": 1,
        "status": "active",
        "rosterRev": 2,
    }
    (approved,) = roster.list_desk_defaults(host, **SCOPE)["defaults"]
    assert (approved["approved_by"], approved["status"]) == (ADMIN.id, "active")
    _update(host, 2, "remove")
    _update(host, 3, "remove", account_id=ALICE.id)
    store.archive_app(host, APP, **_create_request(rev=1, op="archive"))
    assert _default(host, status="withdrawn")["status"] == "withdrawn"
    assert host.execute("SELECT status FROM app_desk_defaults").fetchone() == ("withdrawn",)


def test_ex_60c_09_other_desk_update_after_restore(host, app):
    _create(host, app)
    _update(host, 0)
    with write_transaction(host):
        _reconcile_app_state(host, AUTH, same_generation=False)
    assert _update(host, 2, desk_id="DESK-2")["rosterRev"] == 3
    _fails(409, "roster_unavailable_or_stale", _default, host, sharing_enabled=True)
    assert roster.list_desk_defaults(host, **SCOPE)["defaults"] == []


def test_create_participates_in_outer_write(host, app):
    req = _create_request()
    expected = {"appId": APP, "version": 1, "rev": 1, "status": "private", "replayed": False}
    with pytest.raises(RuntimeError, match="open write transaction"):
        store._create_app_in_tx(host, APP, app, req)
    with pytest.raises(InterruptedError), write_transaction(host):
        receipt = store._create_app_in_tx(host, APP, app, req)
        assert receipt == expected
        assert store._create_app_in_tx(host, APP, app, req) == receipt | {"replayed": True}
        raise InterruptedError
    counts = """SELECT (SELECT COUNT(*) FROM app_state), (SELECT COUNT(*) FROM app_definitions),
        (SELECT COUNT(*) FROM app_validation_ops)"""
    assert host.execute(counts).fetchone() == (0, 0, 0)
    assert _create(host, app) == receipt
