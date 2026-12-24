"""P4-01b Admin handler contracts against real SQLite stores."""

import hashlib
import hmac
import json
import os
import sqlite3
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone
from functools import partial
from pathlib import Path
from unittest.mock import patch

import pytest
from account_fixtures import account, make_account

from deploy_workflow.accounts import entitlements, sessions, store
from deploy_workflow.iq import chat
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.store import Store as IqStore
from react_frontend import routes_admin_users as routes
from react_frontend.coverage_engine.authz import Principal

_ADMIN = account(1, "Admin User", "admin@example.org", "admin")
_PRINCIPAL = Principal(_ADMIN, "account")
_KEY = b"synthetic test HMAC key"
_ISSUER = "issuer-1"
_FEATURE = "iq_research_notes"
_REASON = "Approved by governance"


@pytest.fixture
def private_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    return tmp_path


@pytest.fixture
def host_path(private_root: Path) -> Path:
    folder = private_root / "host"
    entitlements.open_host_private(folder).close()
    return folder / "host_private.db"


def _audit_snapshots(db: sqlite3.Connection) -> list[tuple[str, str]]:
    rows = db.execute("SELECT before_json, after_json FROM adm_audit_log ORDER BY id")
    return [(str(before), str(after)) for before, after in rows]


def test_session_operations_require_a_key_even_with_no_sessions(private_root: Path) -> None:
    with closing(store.open_db(private_root / "accounts")) as db:
        with pytest.raises(ValueError, match="hmac_key must be non-empty"):
            sessions.list_active_sessions(db, hmac_key=b"")
        with pytest.raises(ValueError, match="hmac_key must be non-empty"):
            sessions.revoke_session_by_opaque_id(db, "0" * 32, hmac_key=b"")


def test_session_revocation_checks_all_candidates_after_a_match(private_root: Path) -> None:
    now = datetime.now(UTC)
    with closing(store.open_db(private_root / "accounts")) as db:
        admin = make_account(db, "Admin User", "admin@example.org", "admin", now=now)
        for _ in range(2):
            sessions.mint_session(db, admin.id, now=now)
        first_hash = db.execute("SELECT token_hash FROM sessions").fetchall()[0][0]
        opaque_id = hmac.digest(_KEY, first_hash.encode("utf-8"), "sha256").hex()[:32]
        with patch.object(hmac, "compare_digest", wraps=hmac.compare_digest) as compare:
            assert sessions.revoke_session_by_opaque_id(db, opaque_id, hmac_key=_KEY)
        assert compare.call_count == 2


def test_sessions_project_an_opaque_id_and_revoke_only_its_session(private_root: Path) -> None:
    folder = private_root / "accounts"
    path = folder / "accounts.db"
    now = datetime.now(UTC)
    with closing(store.open_db(folder)) as db:
        admin = make_account(db, "Admin User", "admin@example.org", "admin", now=now)
        token = sessions.mint_session(db, admin.id, now=now)
        expired = sessions.mint_session(db, admin.id, now=now - sessions.SESSION_LENGTH)
        analyst = make_account(db, "Analyst User", "analyst@example.org", "analyst", now=now)
        sessions.mint_session(db, analyst.id, now=now)
        store.disable_account(db, analyst.id)
        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        opaque_id = hmac.digest(_KEY, token_hash.encode("utf-8"), "sha256").hex()[:32]
        expected = {
            "id": opaque_id,
            "user_id": admin.id,
            "created_at": now.isoformat(),
            "expires_at": (now + sessions.SESSION_LENGTH).isoformat(),
        }
        assert sessions.list_active_sessions(db, hmac_key=_KEY, now=now) == [expected]
    principal = Principal(admin, "account")
    status, body = routes.handle_auth_sessions_get(principal, accounts_db_path=path, hmac_key=_KEY)
    assert (status, body) == (200, {"sessions": [expected]})
    wire = json.dumps(body)
    assert all(value not in wire for value in ("token_hash", token, token_hash, token_hash[:32]))

    revoke = partial(routes.handle_auth_sessions_revoke_post, principal, accounts_db_path=path)
    assert revoke(payload={"session_id": token_hash}, hmac_key=_KEY)[0] == 400
    assert revoke(payload={"session_id": "é" * 32}, hmac_key=_KEY)[0] == 400
    assert revoke(payload={"session_id": token_hash[:32]}, hmac_key=_KEY)[0] == 404
    assert revoke(payload={"session_id": opaque_id}, hmac_key=b"different key")[0] == 404
    assert revoke(payload={"session_id": opaque_id}, hmac_key=_KEY) == (200, {"ok": True})
    assert revoke(payload={"session_id": opaque_id}, hmac_key=_KEY)[0] == 404
    assert routes.handle_auth_sessions_get(principal, accounts_db_path=path, hmac_key=_KEY) == (
        200,
        {"sessions": []},
    )

    with closing(store.open_db(folder, create=False)) as db:
        assert sessions.session_account(db, token, now=now) is None
        assert sessions.session_account(db, expired, now=now - sessions.SESSION_LENGTH) == admin


def test_feature_grant_checks_before_and_audits_the_edit(host_path: Path) -> None:
    get = partial(routes.handle_feature_grants_get, _PRINCIPAL, host_private_db_path=host_path)
    post = partial(routes.handle_feature_grants_post, _PRINCIPAL, host_private_db_path=host_path)
    grant = {"user_id": 2, "feature": _FEATURE, "enabled": True}
    assert get() == (200, {"grants": []})
    assert post(payload={**grant, "reason": _REASON, "before": False}) == (200, {"ok": True})
    assert get() == (200, {"grants": [grant]})
    disable = {**grant, "enabled": False, "reason": _REASON}
    assert post(payload={**disable, "before": False}) == (409, {"error": "grant changed"})
    assert post(payload={**disable, "before": 1})[0] == 400
    assert post(payload={**disable, "user_id": True})[0] == 400
    assert post(payload={**disable, "reason": " "})[0] == 400
    assert get() == (200, {"grants": [grant]})
    assert post(payload=disable) == (200, {"ok": True})
    assert get() == (200, {"grants": [{**grant, "enabled": False}]})
    with closing(entitlements.open_host_private(host_path.parent, read_only=True)) as db:
        entries = entitlements.list_adm_audit_log(db)
        disabled = '{"enabled":false,"feature":"iq_research_notes","user_id":2}'
        enabled = '{"enabled":true,"feature":"iq_research_notes","user_id":2}'
        assert _audit_snapshots(db) == [(disabled, enabled), (enabled, disabled)]
    assert [entry["action"] for entry in entries] == ["disable_feature", "enable_feature"]
    assert all(entry["actor_id"] == _ADMIN.id and entry["reason"] == _REASON for entry in entries)


def test_coverage_owner_sets_and_clears_with_audited_before_check(host_path: Path) -> None:
    get = partial(routes.handle_coverage_owners_get, _PRINCIPAL, host_private_db_path=host_path)
    post = partial(routes.handle_coverage_owners_post, _PRINCIPAL, host_private_db_path=host_path)
    owner = {"issuer_id": _ISSUER, "owner_user_id": 2}
    assert get() == (200, {"coverage_owners": []})
    assign = {**owner, "reason": _REASON, "before": None}
    for issuer_id in ("id:", "id:   "):
        assert post(payload={**assign, "issuer_id": issuer_id})[0] == 400
    assert post(payload={**assign, "issuer_id": f"id:{_ISSUER}"}) == (200, {"ok": True})
    assert get() == (200, {"coverage_owners": [owner]})
    clear = {**owner, "owner_user_id": None, "reason": _REASON}
    assert post(payload={**clear, "before": None})[0] == 409
    assert post(payload={**clear, "before": 2.0})[0] == 400
    assert post(payload={"issuer_id": _ISSUER, "reason": _REASON})[0] == 400
    assert get() == (200, {"coverage_owners": [owner]})
    assert post(payload={**clear, "before": 2}) == (200, {"ok": True})
    assert get() == (200, {"coverage_owners": []})
    with closing(entitlements.open_host_private(host_path.parent, read_only=True)) as db:
        entries = entitlements.list_adm_audit_log(db)
        cleared = '{"issuer_id":"issuer-1","owner_user_id":null}'
        assigned = '{"issuer_id":"issuer-1","owner_user_id":2}'
        assert _audit_snapshots(db) == [(cleared, assigned), (assigned, cleared)]
    assert [entry["action"] for entry in entries] == ["clear_coverage_owner", "set_coverage_owner"]
    assert all(entry["target"] == _ISSUER and entry["actor_id"] == _ADMIN.id for entry in entries)


@pytest.mark.parametrize("revoke", [None, "revoked", "public"])
def test_deal_entitlement_checks_before_then_revokes_private_access(
    host_path: Path, revoke: str | None
) -> None:
    get = partial(routes.handle_deal_entitlements_get, _PRINCIPAL, host_private_db_path=host_path)
    post = partial(routes.handle_deal_entitlements_post, _PRINCIPAL, host_private_db_path=host_path)
    key = {"issuer_id": _ISSUER, "user_id": 2}
    grant = {**key, "clearance": "private", "reason": _REASON}
    assert get() == (200, {"deal_entitlements": []})
    pending = {**grant, "before": None}
    for issuer_id in ("id:", "id:   "):
        assert post(payload={**pending, "issuer_id": issuer_id})[0] == 400
    assert post(payload={**pending, "issuer_id": f"id:{_ISSUER}"}) == (200, {"ok": True})
    assert get() == (200, {"deal_entitlements": [{**key, "clearance": "private_read"}]})
    upgrade = {**grant, "clearance": "private_write"}
    assert post(payload={**upgrade, "before": "public"})[0] == 409
    assert post(payload={**grant, "clearance": []})[0] == 400
    assert post(payload={**upgrade, "before": "private_read"}) == (200, {"ok": True})
    assert get() == (200, {"deal_entitlements": [{**key, "clearance": "private_write"}]})
    assert post(payload={**grant, "clearance": revoke, "before": "private_write"}) == (
        200,
        {"ok": True},
    )
    assert get() == (200, {"deal_entitlements": []})
    with closing(entitlements.open_host_private(host_path.parent, read_only=True)) as db:
        entries = entitlements.list_adm_audit_log(db)
        revoked = '{"clearance":null,"issuer_id":"issuer-1","user_id":2}'
        reader = '{"clearance":"private_read","issuer_id":"issuer-1","user_id":2}'
        writer = '{"clearance":"private_write","issuer_id":"issuer-1","user_id":2}'
        assert _audit_snapshots(db) == [(revoked, reader), (reader, writer), (writer, revoked)]
    assert [entry["action"] for entry in entries] == [
        "revoke_deal_entitlement",
        "grant_deal_entitlement",
        "grant_deal_entitlement",
    ]


@pytest.mark.parametrize(
    ("post", "count_rows", "change"),
    [
        (
            routes.handle_feature_grants_post,
            "SELECT COUNT(*) FROM user_feature_grants",
            {"user_id": 2, "feature": _FEATURE, "enabled": True},
        ),
        (
            routes.handle_coverage_owners_post,
            "SELECT COUNT(*) FROM coverage_owners",
            {"issuer_id": _ISSUER, "owner_user_id": 2},
        ),
        (
            routes.handle_deal_entitlements_post,
            "SELECT COUNT(*) FROM deal_entitlements",
            {"issuer_id": _ISSUER, "user_id": 2, "clearance": "owner"},
        ),
    ],
)
def test_audit_insert_failure_rolls_back_governance_edit(
    host_path: Path,
    post: Callable[..., routes.Response],
    count_rows: str,
    change: Mapping[str, object],
) -> None:
    with closing(entitlements.open_host_private(host_path.parent)) as db:
        db.execute(
            """CREATE TRIGGER reject_test_audit BEFORE INSERT ON adm_audit_log
               BEGIN SELECT RAISE(ABORT, 'audit insert refused'); END"""
        )
        with pytest.raises(sqlite3.IntegrityError, match="audit insert refused"):
            post(_PRINCIPAL, host_private_db_path=host_path, payload={**change, "reason": _REASON})
        assert db.execute(count_rows).fetchone() == (0,)
        assert entitlements.list_adm_audit_log(db) == []


def test_two_edits_with_same_before_only_commit_once(host_path: Path) -> None:
    payload = {"issuer_id": _ISSUER, "owner_user_id": 2, "before": None, "reason": _REASON}
    post = partial(
        routes.handle_coverage_owners_post,
        _PRINCIPAL,
        host_private_db_path=host_path,
        payload=payload,
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = pool.submit(post), pool.submit(post)
        assert sorted([first.result(timeout=5)[0], second.result(timeout=5)[0]]) == [200, 409]
    with closing(entitlements.open_host_private(host_path.parent, read_only=True)) as db:
        assert len(entitlements.list_adm_audit_log(db)) == 1


def test_audit_log_merges_d1019_and_supports_iq_unavailable(host_path: Path) -> None:
    earlier = datetime(2026, 12, 22, 1, tzinfo=timezone(timedelta(hours=2)))
    later = datetime(2026, 12, 22, tzinfo=UTC)
    with (
        closing(entitlements.open_host_private(host_path.parent)) as db,
        store.write_transaction(db),
    ):
        entitlements.record_governance_audit(
            db,
            actor_id=None,
            action="set_coverage_owner",
            target=_ISSUER,
            reason=_REASON,
            created_at=earlier.isoformat(),
        )
    private = {
        "id": 1,
        "source": "adm_audit_log",
        "actor_id": None,
        "action": "set_coverage_owner",
        "target": _ISSUER,
        "reason": _REASON,
        "created_at": earlier.isoformat(),
    }
    get = partial(routes.handle_audit_log_get, _PRINCIPAL, host_private_db_path=host_path)
    path = host_path.parent / "iq.db"
    assert get() == (200, {"entries": [private]})
    assert get(iq_db_path=path) == (200, {"entries": [private]})
    assert not path.exists()
    with pytest.raises(ValueError, match="expected the IQ database path"):
        get(iq_db_path=host_path)
    IqStore(path.parent)
    assert get(iq_db_path=path) == (200, {"entries": [private]})

    with ChatStore(path.parent).write() as db:
        session = chat.new_session(db, 2, "gpt-6.2-sol", context_bytes=4096, now=earlier)
        chat.log_admin_read(db, _ADMIN.id, session.id, "Governance review", now=later)
    d1019 = {
        "id": 1,
        "source": "d1019",
        "actor_id": _ADMIN.id,
        "action": "admin_read",
        "target": session.id,
        "reason": "Governance review",
        "created_at": later.isoformat(),
    }
    with patch.object(routes.install, "connect", wraps=routes.install.connect) as connect:
        assert get(iq_db_path=path) == (200, {"entries": [d1019, private]})
    connect.assert_called_once_with(path.absolute(), mode="ro", preserve_wal=True)
    with ChatStore(path.parent).write() as db:
        for _ in range(200):
            chat.log_admin_read(db, _ADMIN.id, session.id, "Governance review", now=later)
    assert get(iq_db_path=path) == (
        200,
        {"entries": [{**d1019, "id": row_id} for row_id in range(201, 1, -1)] + [private]},
    )


@pytest.mark.parametrize(
    "principal",
    [
        Principal(None, "account"),
        Principal(replace(_ADMIN, profile_type="analyst"), "account"),
        Principal(replace(_ADMIN, disabled=True), "account"),
        Principal(replace(_ADMIN, identity_key=store.LOCAL_IDENTITY_KEY), "account"),
        Principal(_ADMIN, "local_user"),
        Principal(_ADMIN, "preview"),
        Principal(_ADMIN, "account", background=True),
    ],
)
def test_only_enabled_signed_in_admins_can_use_any_handler(
    tmp_path: Path, principal: Principal
) -> None:
    private = tmp_path / "host_private.db"
    accounts = tmp_path / "accounts.db"
    denied = (403, {"error": "forbidden"})
    listed = routes.handle_auth_sessions_get(principal, accounts_db_path=accounts, hmac_key=_KEY)
    assert listed == denied
    revoked = routes.handle_auth_sessions_revoke_post(
        principal, accounts_db_path=accounts, payload={}, hmac_key=_KEY
    )
    assert revoked == denied
    for get, post in (
        (routes.handle_feature_grants_get, routes.handle_feature_grants_post),
        (routes.handle_coverage_owners_get, routes.handle_coverage_owners_post),
        (routes.handle_deal_entitlements_get, routes.handle_deal_entitlements_post),
    ):
        assert get(principal, host_private_db_path=private) == denied
        assert post(principal, host_private_db_path=private, payload={}) == denied
    assert routes.handle_audit_log_get(principal, host_private_db_path=private) == denied
