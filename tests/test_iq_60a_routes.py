"""Frozen 60A examples at the HTTP boundary, using offline stores and live sessions."""

import json
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from sqlite3 import Connection, OperationalError
from types import SimpleNamespace
from typing import NamedTuple, Never, cast
from unittest.mock import patch

import pytest
from account_fixtures import make_account
from test_ae8_storage_isolation_backup_answer_key import _rows
from test_auth_deny_by_default import APP_CATALOGUE, APP_METHODS, APPS, GATE_BODY
from test_iq_50a_schema_migration import _write_authority
from test_iq_60a_catalogue import GRANT, RIGHTS, STAMP, _field, _state, _version, host
from test_iq_60a_validation import app
from test_p4_01e_wiring import _request
from web_serving import serving, short_root, write_web_folder

from deploy_workflow.accounts import sessions, store
from deploy_workflow.accounts.screens import Store
from deploy_workflow.http_base import Reply
from deploy_workflow.iq import app_store, install
from deploy_workflow.storage_core.external_authority import AUTHORITY_ENV, read_authority
from deploy_workflow.storage_core.host_private import open_host_private
from deploy_workflow.storage_core.reconciler import _reconcile_app_state
from react_frontend import Server, _AppRoutes, _SignalReplies, routes_apps

__all__ = ["app", "host"]
VALIDATE = APPS + "/validate"
ITEM = APPS + "/rv_app_1"
VERSIONS = ITEM + "/versions"
UNAVAILABLE = b'{"error": "unavailable"}'
UNAVAILABLE_BODY = {"error": "unavailable"}
INVALIDATED = 409, {"error": "projection_invalidated"}
WRONG_METHODS = [
    (next(m for m in ("GET", "POST", "DELETE") if m not in allow.split(", ")), path, allow)
    for path, allow in APP_METHODS.items()
]
SESSION_TIMES = "SELECT last_used_at, expires_at FROM sessions ORDER BY token_hash"
DATA_VERSION = "PRAGMA data_version"
METHOD = "INSERT INTO app_method_registry VALUES ('whats-changed',?,?,10,?)"
FIRST = {"appId": "rv_app_1", "version": 1, "rev": 1, "status": "private", "replayed": False}


class Live(NamedTuple):
    server: Server
    accounts: Path
    host: Path
    owner_id: int
    other_id: int
    owner: str
    other: str
    reader: str

    def request(self, method: str, path: str, body: object = None, *, token: str | None = None):
        raw = body if isinstance(body, bytes) else json.dumps(body).encode()
        return _request(self.server, method, path, self.owner if token is None else token, raw)

    def call(self, method: str, path: str, body: object = None):
        status, _, raw = self.request(method, path, body)
        return status, json.loads(raw)


@pytest.fixture
def live(tmp_path: Path, host: Connection, monkeypatch: pytest.MonkeyPatch) -> Iterator[Live]:
    sql = "SELECT last_success_at FROM connector_state WHERE connector_id='conn_rv'"
    assert host.execute(sql).fetchone() == (None,)
    accounts, policy, private = (tmp_path / name for name in ("accounts", "authority.json", "host"))
    _write_authority(policy, dated_at="2025-01-01T00:00:00Z", revoked_grants=[])
    monkeypatch.setenv(AUTHORITY_ENV, str(policy))
    now = datetime.now(UTC)
    with closing(store.open_db(accounts)) as db:
        owner = make_account(db, "Owner", "owner@example.test", "analyst", now=now)
        other = make_account(db, "Other", "other@example.test", "analyst", now=now)
        reader = make_account(db, "Reader", "reader@example.test", "reader", now=now)
        mint = partial(sessions.mint_session, db, now=now - 2 * sessions.REFRESH_AFTER)
        tokens = mint(owner.id, now=now), mint(other.id), mint(reader.id)
    with contextmanager(short_root)() as root:
        web = write_web_folder(tmp_path / "web")
        with serving(root, web, accounts_dir=accounts, host_private_dir=private) as server:
            yield Live(server, accounts, private, owner.id, other.id, *tokens)


def _create(draft: object, key: str = "rv_app_1", op: str = "op-create-1") -> dict[str, object]:
    return {"appId": key, "operationId": op, "definition": draft}


def _operation(rev: int, op: str, **fields: object) -> dict[str, object]:
    return {"expectedRev": rev, "operationId": op, **fields}


def test_catalogue_validation_and_create(live: Live, app: dict, host: Connection) -> None:
    status, _, raw = live.request("GET", APP_CATALOGUE)
    result = json.loads(raw)
    assert status == 200 and len(result["blockKinds"]) == 10
    (source,) = result["capabilities"]
    assert (source["connectorId"], source["freshness"]) == ("conn_rv", "unavailable")
    assert [field["fieldId"] for field in source["fields"]] == ["lev_x", "oas_bps"]
    for private in (b"OLD_KEY_V1", b"ops@example.test", b"/Users/", b"retry", b"spend"):
        assert private not in raw
    app["blocks"][-1]["blockId"] = "cap_usd"
    status, result = live.call("POST", VALIDATE, app)
    assert status == 200 and result["valid"] is True
    assert result["executionOrder"] == ["ctx", "m1", "m2", "cap_usd"]
    assert set(result["dependencyHashes"]) == {"ctx", "m1", "m2", "cap_usd"}
    assert result["capabilityPins"] == [app["blocks"][i]["capabilityPin"] for i in (1, 2)]
    post = partial(live.call, "POST", APPS)
    assert post(_create(app)) == (201, FIRST)
    assert post(_create(app)) == (200, FIRST | {"replayed": True})
    assert post(_create(app | {"title": "Second draft"})) == (409, {"error": "operation_conflict"})
    assert post(_create(app, op="different")) == (409, {"error": "app_exists"})
    assert live.request("POST", APPS, _create(app), token=live.other)[::2] == (404, UNAVAILABLE)
    status, result = live.call("GET", ITEM)
    assert (status, result["liveStatus"], result["definition"]) == (200, "current", app)
    assert live.call("GET", APPS)[1]["apps"][0]["title"] == app["title"]
    for table in ("app_definitions", "app_state", "app_validation_ops"):
        assert host.execute(f"SELECT count(*) FROM {table}").fetchone() == (1,)


def test_validate_size_read_only_and_aged_session(live, app, host, monkeypatch) -> None:
    opens = []

    def open_reader(folder: Path, *, shared_root: Path, read_only: bool) -> Connection:
        assert folder == live.host and read_only
        db = open_host_private(folder, shared_root=shared_root, read_only=read_only)
        with pytest.raises(OperationalError, match="readonly"):
            db.execute("UPDATE schema_meta SET value=value WHERE key='app_projection_seq'")
        opens.append(folder)
        return db

    monkeypatch.setattr(routes_apps, "open_host_private", open_reader)
    with closing(store.open_db(live.accounts)) as db:
        now = datetime.now(UTC)
        token = sessions.mint_session(db, live.owner_id, now=now - 2 * sessions.REFRESH_AFTER)
        assert sessions.refresh_due(db, token, now=now)
        prior = db.execute(SESSION_TIMES).fetchall()
        digest = install.table_digests(host)
        post = partial(live.request, "POST", VALIDATE, token=token)
        raw = json.dumps(app).encode().ljust(65536)
        for body, expected in ((raw, 200), (b"{}", 422)):
            assert post(body)[0] == expected and db.execute(SESSION_TIMES).fetchall() == prior
        assert post(raw + b" ")[::2] == (413, b'{"error": "payload_too_large"}')
        for cookie in ("", token):
            for method, path, allow in WRONG_METHODS:
                status, headers, _ = live.request(method, path, token=cookie)
                assert (status, headers["Allow"]) == (405, allow)
                assert "Set-Cookie" not in headers and db.execute(SESSION_TIMES).fetchall() == prior
        assert live.request("TRACE", ITEM, token=token)[1]["Allow"] == "GET"
        assert db.execute(SESSION_TIMES).fetchall() == prior
        assert install.table_digests(host) == digest
        assert opens == [live.host] * 3
        assert live.request("GET", APP_CATALOGUE, token=token)[0] == 200
        assert not sessions.refresh_due(db, token, now=datetime.now(UTC))


@pytest.mark.parametrize(
    "case",
    [
        (("blocks", 1, "inputBindings", 0, "from"), "block:m1", "cycle_detected"),
        (("blocks", 1, "inputBindings", 0, "from"), "block:absent", "missing_dependency"),
        (("updatePolicy",), "auto", "self_triggering_action"),
        (("extra",), 1, "unknown_field"),
        (("schemaVersion",), True, "type_mismatch"),
        (("schemaVersion",), 0, "obsolete_schema"),
        (("schemaVersion",), 2, "unsupported_schema_version"),
        (("purpose",), ..., "missing_field"),
        (("inputs", 0, "defaultRef"), {"value": "4.2x"}, "embedded_observation_forbidden"),
        (("suggestedText",), "P\u200beer 3Y DM", "desk_field_forbidden"),
        (("suggestedText",), "OLD_KEY_V1", "path_or_secret_forbidden"),
        (("suggestedText",), "SELECT value FROM observations", "query_forbidden"),
        (("suggestedText",), "mnpi:deal", "private_value_forbidden"),
        (("blocks", 2, "pauseRule", "script"), "return true", "executable_content_forbidden"),
        (("blocks", 1, "kind"), "web_search", "unapproved_operation"),
        (("audienceRequest",), "shared", "unapproved_operation"),
        (("essentialDisclosures", "preserveExclusions"), False, "disclosure_weakened"),
        (("statusTaxonomy", "notAttempted"), "Refused", "invalid_status_taxonomy"),
        (("blocks", 2, "methodRef", "methodId"), "ll-2-loan-grid", "method_unavailable"),
        (("blocks", 2, "methodRef", "methodId"), "whats-changed", "method_revoked"),
    ],
)
def test_definition_refusal_parity(live: Live, host: Connection, app: dict, case: tuple) -> None:
    parts, value, code = case
    target = app
    for part in parts[:-1]:
        target = target[part]
    if value is ...:
        del target[parts[-1]]
    else:
        target[parts[-1]] = value
    if code == "method_revoked":
        with host:
            host.execute(METHOD, ("MV-1", "revoked", STAMP))
    before = install.table_digests(host), host.execute(DATA_VERSION).fetchone()
    status, validation = live.call("POST", VALIDATE, app)
    assert status == 422 and validation["valid"] is False
    assert validation["refusals"][0]["code"] == code
    expected = 422, {"error": code, "refusals": validation["refusals"]}
    assert live.call("POST", APPS, _create(app)) == expected
    assert (install.table_digests(host), host.execute(DATA_VERSION).fetchone()) == before


def test_json_traps_and_reserved_app_id(live: Live, app: dict) -> None:
    assert live.call("POST", APPS, _create(app))[0] == 201
    deep = b'{"a":' + b"[" * 12 + b"0" + b"]" * 12 + b"}"
    for raw in (b'{"a":1,"a":2}', b'{"a":NaN}', b"\xff", b"\x00", deep):
        status, result = live.call("POST", VALIDATE, raw)
        assert status == 422 and result["valid"] is False
        assert result["refusals"][0]["code"] == "invalid_json"
        expected = 422, {"error": "invalid_json", "refusals": result["refusals"]}
        assert live.call("POST", APPS, raw) == live.call("POST", VERSIONS, raw) == expected
    assert live.call("POST", APPS, _create(app, "validate")) == (422, {"error": "invalid_app_id"})
    assert live.call("GET", APPS + "/%76alidate") == (404, UNAVAILABLE_BODY)


def test_live_drift_over_http(live: Live, host: Connection, app: dict) -> None:
    assert live.call("POST", APPS, _create(app)) == (201, FIRST)
    with host:
        _version(host, "conn_rv", 2)
        _field(host, "conn_rv", 2, digest="c" * 64, scale="100")
        _state(host, "conn_rv", 2)
    expected = {"connectorId": "conn_rv", "fieldId": "oas_bps", "pinnedVersion": 1}
    expected.update(activeVersion=2, pinnedSchemaSha256="a" * 64, activeSchemaSha256="c" * 64)
    expected["fieldChanges"] = {"scale": ["1", "100"]}
    status, result = live.call("POST", VALIDATE, app)
    assert status == 422 and result["refusals"][0]["code"] == "obsolete_capability_schema"
    assert result["migrationPreview"] == expected
    status, result = live.call("GET", ITEM)
    assert status == 200 and result["liveStatus"] == "obsolete_capability_schema"
    assert result["migrationPreview"] == expected and result["definition"] == app
    with host:
        host.execute(METHOD, ("MV-2", "verified", STAMP))
    status, result = live.call("POST", VALIDATE, app)
    assert status == 422
    assert {r["code"] for r in result["refusals"]} == {
        "obsolete_capability_schema",
        "method_unverified",
    }
    assert result["migrationPreview"] == expected
    status, result = live.call("GET", ITEM)
    assert status == 200 and result["liveStatus"] == "unverified_migration_required"
    assert "migrationPreview" not in result and result["definition"] == app


def test_private_connector_refusals_are_byte_identical(live: Live, host: Connection, app: dict):
    rules = {"scope": "private_issuer", "account_ids": [live.owner_id], "issuer_ids": ["ID:Acme"]}
    with host:
        _version(host, "conn_priv", audience=rules)
        _version(host, "conn_draft", action="register")
        _version(host, "conn_denied", rights=RIGHTS | {"display": False})
        for key in ("conn_priv", "conn_draft", "conn_denied"):
            _field(host, key)
            _state(host, key, status="registered" if key == "conn_draft" else "approved")
        host.execute(GRANT, ("acme", live.other_id, STAMP))
    message = "Capability or field is unavailable in the approved catalogue."
    refusal = {"code": "unknown_field", "path": "blocks[1].capabilityPin", "message": message}
    expected = 422, json.dumps({"valid": False, "refusals": [refusal]}).encode()
    pin = app["blocks"][1]["capabilityPin"]
    owner_keys = ("conn_nope", "conn_priv", "conn_draft", "conn_denied")
    cases = [(key, live.owner) for key in owner_keys] + [("conn_priv", live.other)]
    for key, user in cases:
        pin["connectorId"] = key
        assert live.request("POST", VALIDATE, app, token=user)[::2] == expected
    with host:
        host.execute(GRANT, ("acme", live.owner_id, STAMP))
    pin["connectorId"] = "conn_priv"
    assert live.call("POST", VALIDATE, app)[0] == 200


def test_versions_rollback_and_archive(live: Live, host: Connection, app: dict) -> None:
    assert live.call("POST", APPS, _create(app))[0] == 201
    v2 = app | {"title": "Updated definition"}
    save = _operation(1, "save", definition=v2)
    saved = FIRST | {"rev": 2, "version": 2}
    assert live.call("POST", VERSIONS, save) == (201, saved)
    assert live.call("POST", VERSIONS, save) == (200, saved | {"replayed": True})
    status, result = live.call("GET", VERSIONS)
    versions = [(v["version"], v["definition"]) for v in result["versions"]]
    assert (status, versions) == (200, [(1, app), (2, v2)])
    with host:
        _state(host, "conn_rv", status="suspended")
    rollback = partial(live.call, "POST", ITEM + "/rollback-pointer")
    assert rollback(_operation(2, "rollback", targetVersion=1)) == (200, FIRST | {"rev": 3})
    assert live.call("GET", ITEM)[1]["liveStatus"] == "capability_unavailable"
    invalid_target = {"error": "invalid_target_version"}
    assert rollback(_operation(3, "same", targetVersion=1)) == (422, invalid_target)
    assert live.call("POST", ITEM + "/archive", _operation(3, "archive"))[1]["status"] == "archived"
    assert rollback(_operation(4, "archived", targetVersion=2)) == (409, {"error": "app_archived"})


def test_projection_receipts_and_displacement(live: Live, host: Connection, app: dict) -> None:
    screens = Store(live.accounts)
    with screens._write() as db:
        screen = {"shared": False, "deskDefault": False}
        screens._insert(db, "screen_1", live.owner_id, screen, datetime.now(UTC))
    assert live.call("POST", APPS, _create(app))[0] == 201
    assert live.call("POST", APPS, _create(app, "rv_app_2"))[0] == 201
    body = _operation(1, "project", screenId="screen_1")
    first, second = ITEM + "/screen-ref", APPS + "/rv_app_2/screen-ref"
    status, receipt = live.call("POST", first, body)
    assert status == 200 and "projectionSeq" not in receipt
    assert live.call("POST", first, body) == (200, receipt | {"replayed": True})
    with patch.object(app_store, "_write_screen", side_effect=InterruptedError):
        assert live.call("POST", second, body) == (503, UNAVAILABLE_BODY)
    sql = "SELECT app_id, projection_state FROM app_screen_refs ORDER BY projection_seq"
    assert host.execute(sql).fetchall() == [("rv_app_1", "invalidated"), ("rv_app_2", "pending")]
    status, winner = live.call("POST", second, body)
    assert status == 200 and "projectionSeq" not in winner and winner["replayed"] is True
    screen_refs = partial(_rows, screens._path, "SELECT * FROM screen_app_refs")
    (before,) = screen_refs()
    assert len(before) == 6 and before[:5] == ("screen_1", live.owner_id, winner["refToken"], 1, 2)
    assert live.call("POST", first, body) == INVALIDATED
    assert live.call("POST", second, body) == (200, winner | {"replayed": True})
    assert screen_refs() == [before]
    assert host.execute(sql).fetchall() == [("rv_app_1", "invalidated"), ("rv_app_2", "projected")]
    with host:
        _reconcile_app_state(host, read_authority(), same_generation=False)
    assert live.call("POST", second, body) == INVALIDATED
    status, fresh = live.call("POST", second, _operation(2, "after-restore", screenId="screen_1"))
    assert status == 200 and fresh["replayed"] is False and "projectionSeq" not in fresh


def test_auth_precedence_and_d17(live: Live, app: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    assert live.call("POST", APPS, _create(app))[0] == 201
    with closing(store.open_db(live.accounts)) as db:
        with db:
            db.execute("UPDATE accounts SET disabled=1 WHERE id=?", (live.other_id,))
        actor = store.account_by_id(db, live.other_id)
        for token in ("", live.other):
            assert live.request("GET", ITEM, token=token)[::2] == (401, GATE_BODY)
        with db:
            db.execute("UPDATE accounts SET disabled=0 WHERE id=?", (live.other_id,))
        _assert_d17_aged_sessions(live, db, app)
    assert actor is not None
    mock = SimpleNamespace(command="GET", account=actor)
    with pytest.raises(Reply) as disabled:
        routes_apps.request(cast("_SignalReplies", mock), ITEM, cast("_AppRoutes", None))
    assert (disabled.value.status, disabled.value.body) == (404, UNAVAILABLE_BODY)
    reader = partial(live.request, token=live.reader)
    for method, path in (("GET", APPS), ("POST", APPS), ("POST", VALIDATE), ("GET", APP_CATALOGUE)):
        assert reader(method, path, b"{")[::2] == (403, b'{"error": "forbidden"}')
    monkeypatch.delenv(AUTHORITY_ENV)
    for path in (ITEM, APPS + "/unknown", APPS, APP_CATALOGUE):
        assert reader("GET", path)[::2] == (503, UNAVAILABLE)


def test_refused_writes_do_not_renew_aged_session(live, app):
    assert live.call("POST", APPS, _create(app))[0] == 201
    with closing(store.open_db(live.accounts)) as db:
        now = datetime.now(UTC)
        token = sessions.mint_session(db, live.owner_id, now=now - 2 * sessions.REFRESH_AFTER)
        assert sessions.refresh_due(db, token, now=now)
        prior = db.execute(SESSION_TIMES).fetchall()
        version = db.execute(DATA_VERSION).fetchone()
        versions = ITEM + "/versions"
        stale = _operation(0, "stale-write", definition=app)
        for body, code in (({}, 422), (stale, 409)):
            status, headers, _ = live.request("POST", versions, body, token=token)
            assert status == code and "Set-Cookie" not in headers
            assert db.execute(SESSION_TIMES).fetchall() == prior
            assert db.execute(DATA_VERSION).fetchone() == version


def _assert_d17_aged_sessions(live: Live, db: Connection, app: dict) -> None:
    now = datetime.now(UTC)
    owner = sessions.mint_session(db, live.owner_id, now=now - 2 * sessions.REFRESH_AFTER)
    assert all(sessions.refresh_due(db, t, now=now) for t in (live.reader, live.other, owner))
    version = db.execute(DATA_VERSION).fetchone()
    _assert_d17_items(live)
    status, headers, body = live.request("POST", APPS, _create(app), token=live.other)
    assert (status, body) == (404, UNAVAILABLE) and "Set-Cookie" not in headers
    assert db.execute(DATA_VERSION).fetchone() == version
    status, headers, _ = live.request("GET", ITEM, token=owner)
    assert status == 200 and "Set-Cookie" in headers
    assert not sessions.refresh_due(db, owner, now=datetime.now(UTC))


def _assert_d17_items(live: Live) -> None:
    for path, allow in APP_METHODS.items():
        if not path.startswith(ITEM):
            continue
        unknown = path.replace(ITEM, APPS + "/unknown", 1)
        denied = ((path, live.reader), (path, live.other), (unknown, live.other))
        for method in allow.split(", "):
            payloads = [b"{", _operation(99, "stale", targetVersion=1)]
            if (method, path) == ("POST", VERSIONS):
                payloads.append(b" " * 65537)
            for payload in payloads:
                replies = [live.request(method, url, payload, token=t) for url, t in denied]
                for status, headers, body in replies:
                    assert (status, body) == (404, UNAVAILABLE) and "Set-Cookie" not in headers
                    headers.pop("Date")  # Generated by the HTTP server at send time.
                assert replies[0] == replies[1] == replies[2]


def test_host_open_failure_precedes_grants(live: Live, monkeypatch: pytest.MonkeyPatch) -> None:
    def unavailable(*args: object, read_only: bool, **kwargs: object) -> Never:
        assert read_only
        raise OperationalError("host store is unreadable")

    monkeypatch.setattr(routes_apps, "open_host_private", unavailable)
    for token in (live.reader, live.owner):
        for method, path in (("GET", APPS), ("GET", ITEM), ("POST", APPS), ("POST", VERSIONS)):
            assert live.request(method, path, token=token)[::2] == (503, UNAVAILABLE)
