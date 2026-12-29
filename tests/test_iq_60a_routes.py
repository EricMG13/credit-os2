"""Frozen 60A examples at the HTTP boundary, using offline stores and live sessions."""

import json
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import replace
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from sqlite3 import Connection, OperationalError
from types import SimpleNamespace
from typing import Any, NamedTuple, Never, cast

import pytest
from account_fixtures import make_account
from test_iq_50a_schema_migration import _write_authority
from test_iq_60a_catalogue import GRANT, RIGHTS, STAMP, _field, _state, _version, host
from test_iq_60a_validation import app
from test_p4_01e_wiring import _request
from web_serving import serving, short_root, write_web_folder

from deploy_workflow.accounts import sessions, store
from deploy_workflow.accounts.screens import Store
from deploy_workflow.http_base import Reply
from deploy_workflow.iq import install
from deploy_workflow.storage_core.external_authority import AUTHORITY_ENV
from deploy_workflow.storage_core.host_private import open_host_private
from react_frontend import Server, _AppRoutes, _SignalReplies, routes_apps

__all__ = ["app", "host"]
APPS = "/connected/iq/apps"
CATALOGUE = "/connected/iq/app-catalogue"
VALIDATE = APPS + "/validate"
ITEM = APPS + "/rv_app_1"
VERSIONS = ITEM + "/versions"
UNAVAILABLE = b'{"error": "unavailable"}'
WRONG_METHODS = (
    ("POST", CATALOGUE, "GET"),
    ("GET", VALIDATE, "POST"),
    ("DELETE", APPS, "GET, POST"),
    ("POST", ITEM, "GET"),
    ("DELETE", VERSIONS, "GET, POST"),
    ("GET", ITEM + "/rollback-pointer", "POST"),
    ("GET", ITEM + "/archive", "POST"),
    ("GET", ITEM + "/screen-ref", "POST"),
)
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

    def request(
        self, method: str, path: str, body: object = None, *, token: str | None = None
    ) -> tuple[int, dict[str, str], bytes]:
        raw = body if isinstance(body, bytes) else json.dumps(body).encode()
        cookie = self.owner if token is None else token
        return _request(self.server, method, path, token=cookie, body=raw)

    def call(self, method: str, path: str, body: object = None) -> tuple[int, dict[str, Any]]:
        status, _, raw = self.request(method, path, body)
        return status, json.loads(raw)


@pytest.fixture
def live(tmp_path: Path, host: Connection, monkeypatch: pytest.MonkeyPatch) -> Iterator[Live]:
    sql = "SELECT last_success_at FROM connector_state WHERE connector_id='conn_rv'"
    assert host.execute(sql).fetchone() == (None,)
    accounts, authority = tmp_path / "accounts", tmp_path / "authority.json"
    _write_authority(authority, dated_at="2025-01-01T00:00:00Z", revoked_grants=[])
    monkeypatch.setenv(AUTHORITY_ENV, str(authority))
    now = datetime.now(UTC)
    with closing(store.open_db(accounts)) as db:
        owner = make_account(db, "Owner", "owner@example.test", "analyst", now=now)
        other = make_account(db, "Other", "other@example.test", "analyst", now=now)
        reader = make_account(db, "Reader", "reader@example.test", "reader", now=now)
        tokens = tuple(
            sessions.mint_session(db, user.id, now=now) for user in (owner, other, reader)
        )
    web = write_web_folder(tmp_path / "web")
    with (
        contextmanager(short_root)() as root,
        serving(root, web, accounts_dir=accounts, host_private_dir=tmp_path / "host") as server,
    ):
        yield Live(server, accounts, tmp_path / "host", owner.id, other.id, *tokens)


def _create(draft: object, key: str = "rv_app_1", op: str = "op-create-1") -> dict[str, object]:
    return {"appId": key, "operationId": op, "definition": draft}


def _operation(rev: int, op: str, **fields: object) -> dict[str, object]:
    return {"expectedRev": rev, "operationId": op, **fields}


def test_catalogue_validation_and_create(live: Live, app: dict, host: Connection) -> None:
    status, _, raw = live.request("GET", CATALOGUE)
    assert status == 200
    catalogue = json.loads(raw)
    (source,) = catalogue["capabilities"]
    assert (source["connectorId"], source["freshness"]) == ("conn_rv", "unavailable")
    assert [field["fieldId"] for field in source["fields"]] == ["lev_x", "oas_bps"]
    assert len(catalogue["blockKinds"]) == 10
    for private in (b"OLD_KEY_V1", b"ops@example.test", b"/Users/", b"retry", b"spend"):
        assert private not in raw

    status, result = live.call("POST", VALIDATE, app)
    assert status == 200 and result["valid"] is True
    assert result["executionOrder"] == ["ctx", "m1", "m2", "cmp"]
    assert set(result["dependencyHashes"]) == {"ctx", "m1", "m2", "cmp"}
    assert result["capabilityPins"] == [app["blocks"][i]["capabilityPin"] for i in (1, 2)]
    payload = _create(app)
    assert live.call("POST", APPS, payload) == (201, FIRST)
    assert live.call("POST", APPS, payload) == (200, FIRST | {"replayed": True})
    changed = app | {"title": "Second draft"}
    assert live.call("POST", APPS, _create(changed)) == (409, {"error": "operation_conflict"})
    assert live.call("POST", APPS, _create(app, op="different")) == (409, {"error": "app_exists"})
    assert live.request("POST", APPS, payload, token=live.other)[::2] == (404, UNAVAILABLE)
    assert live.call("GET", ITEM)[1]["liveStatus"] == "current"
    assert live.call("GET", APPS)[1]["apps"][0]["title"] == app["title"]
    for table in ("app_definitions", "app_state", "app_validation_ops"):
        assert host.execute(f"SELECT count(*) FROM {table}").fetchone() == (1,)


def test_validate_size_read_only_and_aged_session(
    live: Live, app: dict, host: Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    opens = []

    def open_reader(folder: Path, *, shared_root: Path, read_only: bool) -> Connection:
        assert folder == live.host and read_only
        db = open_host_private(folder, shared_root=shared_root, read_only=read_only)
        with pytest.raises(OperationalError, match="readonly"):
            db.execute("UPDATE schema_meta SET value=value WHERE key='app_projection_seq'")
        opens.append(folder)
        return db

    monkeypatch.setattr(routes_apps, "open_host_private", open_reader)
    now = datetime.now(UTC)
    with closing(store.open_db(live.accounts)) as db:
        token = sessions.mint_session(db, live.owner_id, now=now - 2 * sessions.REFRESH_AFTER)
        assert sessions.refresh_due(db, token, now=now)
        sql = "SELECT last_used_at, expires_at FROM sessions ORDER BY token_hash"
        before = db.execute(sql).fetchall()
        digest = install.table_digests(host)
        post = partial(live.request, "POST", VALIDATE, token=token)
        raw = json.dumps(app).encode().ljust(65536)
        assert post(raw)[0] == 200
        assert db.execute(sql).fetchall() == before
        assert post(b"{}")[0] == 422
        assert db.execute(sql).fetchall() == before
        assert post(raw + b" ")[::2] == (413, b'{"error": "payload_too_large"}')
        for method, path, allow in WRONG_METHODS:
            status, headers, _ = live.request(method, path, token=token)
            assert (status, headers["Allow"]) == (405, allow)
            assert "Set-Cookie" not in headers and db.execute(sql).fetchall() == before
        assert live.request("TRACE", ITEM, token=token)[1]["Allow"] == "GET"
        assert db.execute(sql).fetchall() == before
        assert install.table_digests(host) == digest
        assert opens == [live.host] * 3
        assert live.request("GET", CATALOGUE, token=token)[0] == 200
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
    ],
)
def test_definition_refusal_parity(live: Live, host: Connection, app: dict, case: tuple) -> None:
    parts, value, code = case
    target = app
    for part in parts[:-1]:
        target = target[part]
    target[parts[-1]] = value
    before = install.table_digests(host)
    status, validation = live.call("POST", VALIDATE, app)
    assert status == 422 and validation["valid"] is False
    assert validation["refusals"][0]["code"] == code
    assert live.call("POST", APPS, _create(app)) == (
        422,
        {"error": code, "refusals": validation["refusals"]},
    )
    assert install.table_digests(host) == before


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
    assert live.call("GET", APPS + "/%76alidate") == (404, {"error": "unavailable"})


def test_live_drift_over_http(live: Live, host: Connection, app: dict) -> None:
    assert live.call("POST", APPS, _create(app)) == (201, FIRST)
    with host:
        _version(host, "conn_rv", 2)
        _field(host, "conn_rv", 2, digest="c" * 64, scale="100")
        _state(host, "conn_rv", 2)
    expected = {
        "connectorId": "conn_rv",
        "fieldId": "oas_bps",
        "pinnedVersion": 1,
        "activeVersion": 2,
        "pinnedSchemaSha256": "a" * 64,
        "activeSchemaSha256": "c" * 64,
        "fieldChanges": {"scale": ["1", "100"]},
    }
    status, result = live.call("POST", VALIDATE, app)
    assert status == 422 and result["refusals"][0]["code"] == "obsolete_capability_schema"
    assert result["migrationPreview"] == expected
    status, result = live.call("GET", ITEM)
    assert status == 200 and result["liveStatus"] == "obsolete_capability_schema"
    assert result["migrationPreview"] == expected and result["definition"] == app
    with host:
        sql = "INSERT INTO app_method_registry VALUES ('whats-changed','MV-2','verified',10,?)"
        host.execute(sql, (STAMP,))
    for block in app["blocks"][1:3]:
        block["capabilityPin"].update(descriptorVersion=2, schemaSha256="c" * 64)
    assert live.call("POST", VALIDATE, app)[1]["refusals"][0]["code"] == "method_unverified"
    assert live.call("GET", ITEM)[1]["liveStatus"] == "unverified_migration_required"


def test_private_connector_refusals_are_byte_identical(
    live: Live, host: Connection, app: dict
) -> None:
    audience = {
        "scope": "private_issuer",
        "account_ids": [live.owner_id],
        "issuer_ids": ["ID:Acme"],
    }
    with host:
        _version(host, "conn_priv", audience=audience)
        _version(host, "conn_draft", action="register")
        _version(host, "conn_denied", rights=RIGHTS | {"display": False})
        for key, state in (
            ("conn_priv", "approved"),
            ("conn_draft", "registered"),
            ("conn_denied", "approved"),
        ):
            _field(host, key)
            _state(host, key, status=state)
        host.execute(GRANT, ("acme", live.other_id, STAMP))
    expected = {
        "valid": False,
        "refusals": [
            {
                "code": "unknown_field",
                "path": "blocks[1].capabilityPin",
                "message": "Capability or field is unavailable in the approved catalogue.",
            }
        ],
    }
    pin = app["blocks"][1]["capabilityPin"]
    for key, user in (
        ("conn_nope", live.owner),
        ("conn_priv", live.other),
        ("conn_priv", live.owner),
        ("conn_draft", live.owner),
        ("conn_denied", live.owner),
    ):
        pin["connectorId"] = key
        assert live.request("POST", VALIDATE, app, token=user)[::2] == (
            422,
            json.dumps(expected).encode(),
        )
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
    assert status == 200
    assert [(v["version"], v["definition"]) for v in result["versions"]] == [(1, app), (2, v2)]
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
        sql = """INSERT INTO screens
            (id, owner, record, shared, desk_default, created_at, updated_at)
            VALUES ('screen_1', ?, '{}', 0, 0, ?, ?)"""
        db.execute(sql, (live.owner_id, STAMP, STAMP))
    assert live.call("POST", APPS, _create(app))[0] == 201
    assert live.call("POST", APPS, _create(app, "rv_app_2"))[0] == 201
    body = _operation(1, "project", screenId="screen_1")
    first, second = ITEM + "/screen-ref", APPS + "/rv_app_2/screen-ref"
    status, receipt = live.call("POST", first, body)
    assert status == 200 and "projectionSeq" not in receipt
    assert live.call("POST", first, body) == (200, receipt | {"replayed": True})
    status, winner = live.call("POST", second, body)
    assert status == 200 and "projectionSeq" not in winner
    with screens._write() as db:
        before = tuple(db.execute("SELECT * FROM screen_app_refs").fetchone())
    assert len(before) == 6
    assert before[:5] == ("screen_1", live.owner_id, winner["refToken"], 1, 2)
    assert live.call("POST", first, body) == (409, {"error": "projection_invalidated"})
    assert live.call("POST", second, body) == (200, winner | {"replayed": True})
    with screens._write() as db:
        assert tuple(db.execute("SELECT * FROM screen_app_refs").fetchone()) == before
    sql = "SELECT app_id, projection_state FROM app_screen_refs ORDER BY projection_seq"
    assert host.execute(sql).fetchall() == [("rv_app_1", "invalidated"), ("rv_app_2", "projected")]


def test_auth_precedence_and_d17(live: Live, app: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    assert live.call("POST", APPS, _create(app))[0] == 201
    for method, path, allow in WRONG_METHODS:
        status, headers, _ = live.request(method, path, token="")
        assert (status, headers["Allow"]) == (405, allow)
    with closing(store.open_db(live.accounts)) as db:
        with db:
            db.execute("UPDATE accounts SET disabled=1 WHERE id=?", (live.other_id,))
        for token in ("", live.other):
            assert live.request("GET", ITEM, token=token)[::2] == (
                401,
                b'{"error": "sign in first"}',
            )
        with db:
            db.execute("UPDATE accounts SET disabled=0 WHERE id=?", (live.other_id,))
        actor = store.account_by_id(db, live.owner_id)
    assert actor is not None
    mock = SimpleNamespace(command="GET", account=replace(actor, disabled=True))
    with pytest.raises(Reply) as disabled:
        routes_apps.request(cast("_SignalReplies", mock), ITEM, cast("_AppRoutes", None))
    assert (disabled.value.status, disabled.value.body) == (404, {"error": "unavailable"})

    reader = partial(live.request, token=live.reader)
    for method, path in (("GET", APPS), ("POST", APPS), ("POST", VALIDATE), ("GET", CATALOGUE)):
        assert reader(method, path, b"{")[::2] == (403, b'{"error": "forbidden"}')
    denied = ((ITEM, live.reader), (ITEM, live.other), (APPS + "/unknown", live.other))
    for method, suffix in (
        ("GET", ""),
        ("GET", "/versions"),
        ("POST", "/versions"),
        ("POST", "/rollback-pointer"),
        ("POST", "/archive"),
        ("POST", "/screen-ref"),
    ):
        payloads = [b"{", _operation(99, "stale", targetVersion=1)]
        if (method, suffix) == ("POST", "/versions"):
            payloads.append(b" " * 65537)
        for payload in payloads:
            responses = [
                live.request(method, path + suffix, payload, token=token) for path, token in denied
            ]
            for status, headers, body in responses:
                assert (status, body) == (404, UNAVAILABLE)
                headers.pop("Date")  # Generated by the HTTP server at send time.
            assert responses[0] == responses[1] == responses[2]
    monkeypatch.delenv(AUTHORITY_ENV)
    for path in (ITEM, APPS + "/unknown", APPS, CATALOGUE):
        assert reader("GET", path)[::2] == (503, UNAVAILABLE)


def test_host_open_failure_precedes_grants(live: Live, monkeypatch: pytest.MonkeyPatch) -> None:
    def unavailable(*args: object, read_only: bool, **kwargs: object) -> Never:
        assert read_only
        raise OperationalError("host store is unreadable")

    monkeypatch.setattr(routes_apps, "open_host_private", unavailable)
    for token in (live.reader, live.owner):
        for method, path in (("GET", APPS), ("GET", ITEM), ("POST", APPS), ("POST", VERSIONS)):
            assert live.request(method, path, token=token)[::2] == (503, UNAVAILABLE)
