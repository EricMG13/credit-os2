"""Offline service checks for frozen EX-60C-05, EX-60C-07 and EX-60C-09."""

from contextlib import closing
from dataclasses import replace
from functools import partial

import pytest
import test_iq_60a_catalogue as fixture
from test_iq_60a_catalogue import ALICE, AUTH, BOB, NOW, STAMP, app, host
from test_iq_60a_store import _create, _fails, _request
from test_iq_60b_preview import _approve, _preview, _record

from deploy_workflow.accounts.store import open_db, write_transaction
from deploy_workflow.iq import app_preview
from deploy_workflow.iq import app_roster as roster
from deploy_workflow.iq import app_store as store
from deploy_workflow.storage_core.reconciler import _reconcile_app_state

__all__ = ["app", "host"]

ADMIN = replace(ALICE, id=99, profile_type="admin")
SCOPE = {"actor": ADMIN, "authority": AUTH, "now": NOW}
DESK, APP = "DESK-1", "rv_app"
DEFAULT = {"desk_id": DESK, "app_id": APP, "approved_version": 1, "reason": "Desk template"}
_default = partial(roster.set_desk_default, status="active", **(SCOPE | DEFAULT))
_activate = partial(_default, sharing_enabled=True, recipients={ALICE.id: ALICE, BOB.id: BOB})
create_app = partial(_create, key=APP, op="op")
_defaults = partial(roster.list_desk_defaults, **SCOPE)


def _update(db, rev, action="add", **changes):
    defaults = {"desk_id": DESK, "account_id": BOB.id, "reason": "Roster review"}
    scope = SCOPE | defaults | changes
    return roster.update_desk_roster(db, action=action, expected_roster_rev=rev, **scope)


@pytest.mark.parametrize("actor", [ALICE, replace(ADMIN, disabled=True)])
def test_admin_only(host, actor):
    scope = SCOPE | {"actor": actor, "authority": None}
    for read in (roster.get_desk_roster, roster.list_desk_defaults):
        _fails(403, "forbidden", read, host, **scope)
    _fails(403, "forbidden", _update, host, 0, **scope)
    _fails(403, "forbidden", _default, host, reason="  ", sharing_enabled=False, **scope)


def test_request_validation_and_stale_roster(host):
    for changes in ({"reason": "  "}, {"reason": "bad\0text"}, {"account_id": True}):
        _fails(422, "invalid_request", _update, host, 0, **changes)
    _fails(422, "invalid_request", _update, host, True)
    for changes in ({"reason": "  "}, {"desk_id": "DESK.1"}, {"desk_id": "DESK-1\n"}):
        _fails(422, "invalid_request", _default, host, sharing_enabled=True, **changes)
    _fails(422, "invalid_request", _update, host, 0, now=NOW.replace(tzinfo=None))
    _fails(409, "stale_roster_rev", _update, host, 1)
    assert roster.get_desk_roster(host, **SCOPE) == {"rosterRev": 0, "members": [], "audit": []}
    with host:
        host.execute("UPDATE schema_meta SET value='-1' WHERE key='desk_roster_rev'")
    _fails(503, "unavailable", roster.current_roster_rev, host)


def test_ex_60c_05_removal_and_rejoin(host, app):
    create_app(host, app)
    create_app(host, app, key="bob_app", actor=BOB)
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
    member = {"deskId": DESK, "accountId": BOB.id}
    removed = {"action": "remove", "status": "removed", "rosterRev": 3, "revokedShares": 2}
    assert _update(host, 2, "remove", reason="Desk transfer") == member | removed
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
    create_app(host, app | {"title": "Unrelated Public Co"})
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
    if state == "entitled":
        assert _activate(host, recipients=None)["status"] == "active"
    else:
        with host:
            host.execute(fixture.GRANT, ("ID:Dogwood", ADMIN.id, STAMP))
        _fails(422, "recipient_unavailable", _activate, host, recipients=None)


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
    scan = roster.check_private_text_disclosure
    _fails(422, "private_value_forbidden", scan, host, {"title": title})


def test_short_private_issuer_does_not_block_unrelated_default(host, app):
    terms = ["ID:ON", "ID:Complete", "ID:completionStatus", "ID:Dogwood", "ID:Not recorded"]
    with host:
        fixture._version(host, "conn_on", audience=fixture.PRIVATE | {"issuer_ids": terms})
    _update(host, 0)
    drafts = {"on_title": "Review id:on", "rv_draft": "dogwood_review", "dogwood_app": app["title"]}
    for key, title in drafts.items():
        create_app(host, app | {"title": title}, key=key)
        _fails(422, "private_value_forbidden", _activate, host, app_id=key)
        assert _defaults(host)["defaults"] == []
    create_app(host, app | {"title": "Completion, action, version"})
    assert _activate(host)["status"] == "active"


@pytest.mark.parametrize("location", ["title", "observation"])
def test_default_approval_checks_each_recipients_restricted_labels(host, app, location):
    label = "Granite Vault Signal"
    with host:
        _approve(host, "conn_named", audience=fixture.NAMED, label=label)
        if location == "observation":
            _approve(host, "conn_other")
            for index in range(55):
                _record(host, f"extra_{index:03}", connector="conn_other")
                _record(host, f"issuer_{index:03}")
            _record(host, "issuer_z", display=f"Attributed to {label}")
    _update(host, 0, account_id=ALICE.id)
    _update(host, 1)
    create_app(host, (app | {"title": f"Review {label}"}) if location == "title" else app)
    _fails(422, "private_value_forbidden", _activate, host)
    assert _defaults(host)["defaults"] == []


def test_default_approval_fails_closed_when_pinned_issuers_exceed_ceiling(host, app):
    with host:
        _approve(host, "conn_named", audience=fixture.NAMED, label="Granite Vault Signal")
        for index in range(501):
            _record(host, f"issuer_{index:03}")
    _update(host, 0)
    create_app(host, app)
    _fails(422, "private_value_forbidden", _activate, host)
    assert _defaults(host)["defaults"] == []


def test_default_approval_accepts_private_issuer_granted_to_each_recipient(host, app):
    issuer, source = "Dogwood", "conn_dogwood"
    audience = fixture.PRIVATE | {"issuer_ids": [issuer], "account_ids": []}
    with host:
        _approve(host, source, audience=audience, label="Private metric")
        host.execute(fixture.GRANT, (issuer, ALICE.id, STAMP))
        _record(host, issuer, connector=source, display="Dogwood private spread")
    app["blocks"][1]["capabilityPin"]["connectorId"] = source
    create_app(host, app | {"title": "Review Dogwood"})
    _update(host, 0, account_id=ALICE.id)
    _update(host, 1)
    _fails(422, "private_value_forbidden", _activate, host)
    assert _defaults(host)["defaults"] == []
    with host:
        host.execute(fixture.GRANT, (issuer, BOB.id, STAMP))
    assert _activate(host)["status"] == "active"
    preview = _preview(host, (issuer,), app_id=APP, actor=BOB, owners={ALICE.id: ALICE})
    assert preview["blocks"][1]["rows"][0]["displayText"] == "Dogwood private spread"


def test_default_approval_ignores_structural_keys_matching_restricted_labels(host, app):
    with host:
        _approve(host, "conn_named", audience=fixture.NAMED, label="Title")
    _update(host, 0)
    create_app(host, app)
    assert _activate(host)["status"] == "active"


def test_ex_60c_07_hold_disclosure_and_withdrawal(host, private_app, monkeypatch):
    _update(host, 0)
    _update(host, 1, account_id=ALICE.id)
    for held in (False, "false"):
        _fails(409, "sharing_held_pending_d04a", _default, host, sharing_enabled=held)
    _fails(409, "sharing_held_pending_d04a", _default, host, reason="  ", sharing_enabled=False)
    activate = partial(_activate, host)
    create_app(host, private_app | {"title": "Review DoGwOoD trends"}, key="private_title")
    _fails(422, "private_value_forbidden", activate, app_id="private_title")
    for bad in (ALICE, replace(BOB, disabled=True)):
        _fails(422, "recipient_unavailable", activate, recipients={10: ALICE, 11: bad})
    assert _defaults(host) == {"rosterRev": 2, "defaults": []}
    preview = app_preview.preview_app
    attempted = []

    def checked(db, **scope):
        assert db.in_transaction
        attempted.append(scope["actor"].id)
        result = preview(db, **scope)
        assert result["completionStatus"] == "incomplete" and result["modelCalls"] == 0
        extra = {"nested": {"source": "CONN_DOG%57OOD"}} if scope["actor"] == BOB else {}
        return result | extra

    monkeypatch.setattr(app_preview, "preview_app", checked)
    _fails(422, "private_value_forbidden", activate)
    assert attempted == [ALICE.id, BOB.id]
    assert _defaults(host)["defaults"] == []
    monkeypatch.setattr(app_preview, "preview_app", preview)
    with host:
        host.execute(fixture.GRANT, ("Unrelated Public Co", ALICE.id, STAMP))
    target = {"deskId": DESK, "appId": APP, "approvedVersion": 1}
    assert activate() == target | {"status": "active", "rosterRev": 2}
    (approved,) = _defaults(host)["defaults"]
    assert (approved["approved_by"], approved["status"]) == (ADMIN.id, "active")
    _update(host, 2, "remove")
    _update(host, 3, "remove", account_id=ALICE.id)
    store.archive_app(host, APP, **_request("archive"))
    assert _default(host, status="withdrawn")["status"] == "withdrawn"
    assert host.execute("SELECT status FROM app_desk_defaults").fetchone() == ("withdrawn",)


def test_ex_60c_09_other_desk_update_after_restore(host, app):
    create_app(host, app)
    _update(host, 0)
    with write_transaction(host):
        _reconcile_app_state(host, AUTH, same_generation=False)
    assert _update(host, 2, desk_id="DESK-2")["rosterRev"] == 3
    _fails(409, "roster_unavailable_or_stale", _default, host, sharing_enabled=True)
    assert _defaults(host)["defaults"] == []


def test_create_participates_in_outer_write(host, app):
    req = _request("op", rev=0)
    expected = {"appId": APP, "version": 1, "rev": 1, "status": "private", "replayed": False}
    with pytest.raises(RuntimeError, match="open write transaction"):
        store._create_app_in_tx(host, APP, app, req)
    with pytest.raises(InterruptedError), write_transaction(host):
        receipt = store._create_app_in_tx(host, APP, app, req)
        assert receipt == expected
        assert store._create_app_in_tx(host, APP, app, req) == receipt | {"replayed": True}
        raise InterruptedError
    for table in ("app_state", "app_definitions", "app_validation_ops"):
        assert host.execute(f"SELECT COUNT(*) FROM {table}").fetchone() == (0,)
    assert create_app(host, app) == receipt
