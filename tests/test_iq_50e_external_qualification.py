"""EX-50E-01 through EX-50E-06 synthetic tests, including the EX-50E-03 revocation fixture."""

import hashlib
import json
from collections.abc import Callable, Iterator
from contextlib import closing
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from functools import partial
from pathlib import Path
from sqlite3 import Connection
from typing import Literal

import pytest
from iq_1b_fixtures import iq_db
from pytest import FixtureRequest, MonkeyPatch

from deploy_workflow.accounts.store import Account, ensure_local_admin, open_db
from deploy_workflow.iq import claims_policy, connectors, feeds, gates, mcp_client, mcp_servers
from deploy_workflow.iq.external_qualification import (
    OfflineQualification,
    QualificationRefused,
    QualificationScope,
    QualifiedRead,
    ReadUse,
    ReplayReply,
    ReplayTransport,
    canonical_schema_sha256,
)
from deploy_workflow.iq.outbound import Guard
from deploy_workflow.research import webfetch
from deploy_workflow.storage_core.external_authority import Authority
from deploy_workflow.storage_core.host_private import open_host_private

NOW = datetime(2026, 12, 29, 12, tzinfo=UTC)
EXPIRES = NOW + timedelta(seconds=1)
_RETAIN_UNTIL_EXPIRY = {"retention_expires_at": EXPIRES.isoformat()}
_DEFAULT_USE = ReadUse()
CONNECTOR = "mock-series"
TOOL = "lookup_series"
INPUT = {"type": "object", "properties": {"series": {"type": "string"}}}
OUTPUT = {"type": "object", "properties": {"rows": {"type": "array"}}}
HASH = hashlib.sha256(
    b'{"inputSchema":{"properties":{"series":{"type":"string"}},"type":"object"},'
    b'"outputSchema":{"properties":{"rows":{"type":"array"}},"type":"object"}}'
).hexdigest()
ASK = {"series": "TEN"}
URL = "https://macro-fixture.example.test/context/ExampleIssuer"
AUTH_MARKER = "synthetic-token-marker"
ISSUER = "ExampleIssuer"
PATH = "/private/path/fixture"
OMITTED = mcp_client.LEFT_OUT.format(n=13)
PROTECTED = "The fixture committee deferred the bridge refinancing decision"
VALUES = {
    "content": [{"type": "text", "text": f"{OMITTED}\n{AUTH_MARKER} {ISSUER} {PATH}"}],
    "structuredContent": {
        "withheldCount": 71,
        "rows": [
            {"value": 4.25, "visibility": "public", "withheldCount": 71},
            {"value": 0, "visibility": "public"},
            {"value": 67, "visibility": "private", "issuer": ISSUER},
            {"value": 71, "visibility": "public", "withheld": True},
            {"value": 72, "visibility": "public", "status": "withheld"},
            {"value": 73},
        ],
    },
}


@dataclass(frozen=True)
class Case:
    iq: Connection
    host: Connection
    admin: Account
    server: mcp_servers.Server
    replay: ReplayTransport
    harness: OfflineQualification


def _register(
    host: Connection,
    admin: Account,
    server: mcp_servers.Server,
    *,
    version: int = 1,
    schema_sha256: str = HASH,
    **policy: object,
) -> None:
    definition = {
        "version": version,
        "display_name": f"Macro archive for {ISSUER}",
        "source_class": "external_mcp",
        "operator_name": "Fixture operator",
        "operator_contact": "private-admin@example.test",
        "credential_binding_name": "FIXTURE_KEY",
        "supported_dimensions": ["period"],
        "approved_endpoints": [server.url],
        "schema_sha256": schema_sha256,
        "max_age_seconds": 0,
        "cutoff_policy": "release_vintage_inclusive",
        "audience": {"scope": "all_analysts", "account_ids": [], "issuer_ids": []},
        "rights": asdict(connectors.ConnectorRights(display=True, retention=True)) | policy,
    }
    scope = {"actor": admin, "connector_id": CONNECTOR, "now": NOW}
    rev, op = (version - 1) * 3, f"v{version}"
    connectors.register_connector(
        host, **scope, expected_rev=rev, operation_id=f"{op}-add", definition=definition
    )
    allowed = {"account_id": admin.id, "right": "display", "permitted": True}
    checks = (allowed, allowed | {"right": "export", "permitted": False})
    clock = (lambda: NOW) if "retention_expires_at" in policy else None
    connectors.validate_connector(
        host, **scope, expected_rev=rev + 1, operation_id=f"{op}-verify", checks=checks, clock=clock
    )
    connectors.approve_connector(
        host, **scope, expected_rev=rev + 2, operation_id=f"{op}-ok", clock=clock
    )


@pytest.fixture
def case(tmp_path: Path, request: FixtureRequest, monkeypatch: MonkeyPatch) -> Iterator[Case]:
    def deny_real_network(*_args: object, **_kwargs: object) -> None:
        pytest.fail("qualification attempted to use the live transport")

    monkeypatch.setattr(webfetch, "system_resolver", deny_real_network)
    monkeypatch.setattr(webfetch, "_pinned_json_post_connection", deny_real_network)
    with closing(open_db(tmp_path / "accounts")) as accounts:
        admin = ensure_local_admin(accounts, "Fixture reviewer", now=NOW)
    with iq_db() as iq, closing(open_host_private(tmp_path / "host")) as host:
        new_server = mcp_servers.NewServer(AUTH_MARKER, URL, "public")
        server = mcp_servers.approve(iq, admin, new_server, now=NOW)
        _register(host, admin, server, **getattr(request, "param", {}))
        guard = Guard(protected_prose=(PROTECTED,))
        scope = QualificationScope(server.id, CONNECTOR, admin, TOOL, HASH, guard=guard)
        transport = ReplayTransport()
        harness = OfflineQualification(iq, host, scope, transport)
        yield Case(iq, host, admin, server, transport, harness)


@pytest.fixture
def enabled(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setattr(gates, "ON", frozenset({"outside_mcp"}))


def _tool(**changes: object) -> dict[str, object]:
    return {
        "name": TOOL,
        "annotations": {"readOnlyHint": True},
        "inputSchema": INPUT,
        "outputSchema": OUTPUT,
    } | changes


def _reply(method: Literal["tools/list", "tools/call"], result: object) -> ReplayReply:
    envelope = {"jsonrpc": "2.0", "id": "offline", "result": result}
    return ReplayReply(method, json.dumps(envelope).encode())


def _catalogue(case: Case, *tools: dict[str, object], admin_toggle: bool = True) -> None:
    case.replay.replies.append(_reply("tools/list", {"tools": list(tools) or [_tool()]}))
    case.harness.inspect_catalogue(now=NOW, admin_toggle=admin_toggle)


def _invoke(case: Case, *, use: ReadUse | None = None, now: datetime = NOW) -> QualifiedRead:
    return case.harness.invoke(ASK, now=now, admin_toggle=True, use=use or ReadUse())


def _refuses[**P](
    call: Callable[P, object], code: str, status: int, *args: P.args, **kwargs: P.kwargs
) -> None:
    with pytest.raises(QualificationRefused) as caught:
        call(*args, **kwargs)
    assert (str(caught.value), caught.value.code, caught.value.status) == (code, code, status)


def test_switches_with_real_approved_catalogue(case: Case, monkeypatch: MonkeyPatch) -> None:
    assert gates.ON == feeds.LIVE_FEEDS == frozenset()
    assert not feeds.FEEDS and not feeds.WITNESS and claims_policy.SHIPPED_V2.approved is False
    assert not gates.enabled("outside_mcp")
    assert mcp_servers.get(case.iq, case.server.id) == case.server
    _refuses(_catalogue, "switch_off", 404, case)
    _refuses(_invoke, "switch_off", 404, case)
    assert case.replay.dispatch_count == 0 and len(case.replay.replies) == 1
    monkeypatch.setattr(gates, "ON", frozenset({"outside_mcp"}))
    assert not gates.is_capability_active("outside_mcp", False)
    _refuses(case.harness.inspect_catalogue, "switch_off", 404, now=NOW, admin_toggle=False)
    invoke = case.harness.invoke
    _refuses(invoke, "switch_off", 404, ASK, now=NOW, admin_toggle=False, use=ReadUse())
    assert case.replay.dispatch_count == 0 and case.harness.status == "pending"
    case.harness.inspect_catalogue(now=NOW, admin_toggle=True)
    assert case.replay.dispatch_count == 1 and case.harness.status == "ready"


def test_canonical_schema_sha256_preserves_decimal_and_orders_keys() -> None:
    value = Decimal("0.1000000000000000000000000000000001")
    left = {"type": "number", "minimum": value}
    right = {"minimum": value, "type": "number"}
    body = (
        b'{"inputSchema":{"minimum":0.1000000000000000000000000000000001,"type":"number"},'
        b'"outputSchema":null}'
    )
    assert canonical_schema_sha256(left, None) == canonical_schema_sha256(right, None)
    assert canonical_schema_sha256(left, None) == hashlib.sha256(body).hexdigest()
    assert canonical_schema_sha256(left, None) != canonical_schema_sha256(
        {"minimum": 0.1, "type": "number"}, None
    )
    reply = b'{"jsonrpc":"2.0","id":"offline","result":{"minimum":1e-06}}'
    float_schema = json.loads(reply)["result"]
    decimal_schema = mcp_client._response(reply, "application/json", "offline")["result"]
    assert type(float_schema["minimum"]) is float and type(decimal_schema["minimum"]) is Decimal
    body = b'{"inputSchema":{"minimum":0.000001},"outputSchema":null}'
    expected = hashlib.sha256(body).hexdigest()
    for schema in (float_schema, decimal_schema, {"minimum": Decimal("0.000001")}):
        assert canonical_schema_sha256(schema, None) == expected


def test_schema_drift_blocks_saved_calls_and_templates(
    case: Case, enabled: None, tmp_path: Path
) -> None:
    _catalogue(case)
    template = tmp_path / "macro-template.json"
    template.write_text(json.dumps(ASK), encoding="utf-8")

    def reuse_template(*, use: ReadUse = _DEFAULT_USE) -> QualifiedRead:
        saved = json.loads(template.read_text(encoding="utf-8"))
        return case.harness.invoke(saved, now=NOW, admin_toggle=True, use=use)

    case.replay.replies.append(_reply("tools/call", VALUES))
    assert reuse_template().values == ("4.25", "0")
    different_output = {"type": "object", "properties": {"records": {"type": "string"}}}
    _refuses(_catalogue, "schema_pin_mismatch", 409, case, _tool(outputSchema=different_output))
    assert case.harness.status == "invalidated"
    _refuses(_catalogue, "schema_pin_mismatch", 409, case)
    _refuses(_invoke, "schema_pin_mismatch", 409, case)
    _refuses(reuse_template, "schema_pin_mismatch", 409, use=ReadUse(retain=True))
    assert case.replay.dispatch_count == 3 and len(case.replay.replies) == 1


def test_failed_refresh_removes_prior_catalogue_admission(case: Case, enabled: None) -> None:
    _catalogue(case)
    case.replay.replies.append(ReplayReply("tools/list", b"\xff"))
    _refuses(case.harness.inspect_catalogue, "bad_reply", 503, now=NOW, admin_toggle=True)
    _refuses(_invoke, "tool_unavailable", 404, case)
    assert case.replay.dispatch_count == 2


@pytest.mark.parametrize(
    "malformed",
    [
        {"tools": [_tool(), {}]},
        {"tools": [_tool(), 7]},
        {"tools": [_tool()], "nextCursor": 12},
    ],
)
def test_malformed_catalogue(case: Case, enabled: None, malformed: object) -> None:
    case.replay.replies.append(_reply("tools/list", malformed))
    inspect = case.harness.inspect_catalogue
    _refuses(inspect, "bad_reply", 503, now=NOW, admin_toggle=True)
    _refuses(_invoke, "tool_unavailable", 404, case)
    assert case.replay.dispatch_count == 1


def test_catalogue_pin_uses_exact_wire_decimal(case: Case, enabled: None) -> None:
    number = b"0.1000000000000000000000000000000001"
    digest = hashlib.sha256(
        b'{"inputSchema":{"minimum":' + number + b'},"outputSchema":null}'
    ).hexdigest()
    _register(case.host, case.admin, case.server, version=2, schema_sha256=digest)
    scope = QualificationScope(case.server.id, CONNECTOR, case.admin, TOOL, digest)
    harness = OfflineQualification(case.iq, case.host, scope, case.replay)
    prefix = (
        b'{"jsonrpc":"2.0","id":"offline","result":{"tools":[{"name":"lookup_series",'
        b'"annotations":{"readOnlyHint":true},"inputSchema":{"minimum":'
    )
    body = prefix + number + b"}}]}}"
    case.replay.replies.append(ReplayReply("tools/list", body))
    harness.inspect_catalogue(now=NOW, admin_toggle=True)
    assert harness.status == "ready"


def test_connector_refuses_other_approved_server(case: Case, enabled: None) -> None:
    other_url = case.server.url + "/other"
    other = mcp_servers.approve(
        case.iq,
        case.admin,
        mcp_servers.NewServer("Other public server", other_url, "public"),
        now=NOW,
    )
    scope = QualificationScope(other.id, CONNECTOR, case.admin, TOOL, HASH)
    harness = OfflineQualification(case.iq, case.host, scope, case.replay)
    _refuses(harness.inspect_catalogue, "unavailable", 404, now=NOW, admin_toggle=True)
    assert case.replay.dispatch_count == 0


@pytest.mark.parametrize(
    ("payload", "reason", "status"),
    [
        (PROTECTED, "leak:blocked_protected_prose", 403),
        ("fixture-user@example.test", "leak:blocked_email_address", 403),
        ("x" * 16_385, "bad_request", 400),
    ],
    ids=["protected-prose", "email", "oversized"],
)
def test_outbound_arguments_are_refused_before_dispatch(
    case: Case, enabled: None, payload: str, reason: str, status: int
) -> None:
    _catalogue(case)
    case.replay.replies.append(_reply("tools/call", VALUES))
    before = (case.iq.total_changes, case.host.total_changes)
    _refuses(
        case.harness.invoke,
        reason,
        status,
        {"series": payload},
        now=NOW,
        admin_toggle=True,
        use=ReadUse(retain=True),
    )
    assert case.harness.receipt().dispatch_counts["call"] == 0
    assert len(case.replay.replies) == 1 and not case.harness._history
    assert (case.iq.total_changes, case.host.total_changes) == before
    assert payload not in case.harness.receipt().to_json()


@pytest.mark.parametrize("operation", ["invoke", "reopen"])
def test_new_active_schema_invalidates_saved_use(case: Case, enabled: None, operation: str) -> None:
    _catalogue(case)
    case.replay.replies.extend([_reply("tools/call", VALUES)] * 2)
    read = _invoke(case, use=ReadUse(retain=True))
    assert read.record_id is not None and case.harness.status == "ready"
    _register(case.host, case.admin, case.server, version=2, schema_sha256="f" * 64)
    if operation == "invoke":
        _refuses(_invoke, "schema_pin_mismatch", 409, case)
    else:
        reopen = case.harness.reopen
        _refuses(reopen, "schema_pin_mismatch", 409, read.record_id, now=NOW, admin_toggle=True)
    assert case.harness.status == "invalidated" and case.replay.dispatch_count == 2


@pytest.mark.parametrize("revocation", ["server", "connector"])
def test_revocation_refuses_call_and_cached_read_but_keeps_history(
    case: Case, enabled: None, revocation: str
) -> None:
    _catalogue(case)
    case.replay.replies.append(_reply("tools/call", VALUES))
    read = _invoke(case, use=ReadUse(retain=True))
    assert read.record_id and read.values == ("4.25", "0")
    reopen = case.harness.reopen
    assert reopen(read.record_id, now=NOW, admin_toggle=True) == read
    if revocation == "server":
        change = mcp_servers.Removal(case.server.rev, "Fixture revoked")
        mcp_servers.remove(case.iq, case.server.id, case.admin, change, now=NOW)
    else:
        connectors.suspend_connector(
            case.host,
            connector_id=CONNECTOR,
            actor=case.admin,
            now=NOW,
            expected_rev=3,
            operation_id="suspend",
        )
    _refuses(_invoke, "unavailable", 404, case)
    _refuses(reopen, "unavailable", 404, read.record_id, now=NOW, admin_toggle=True)
    _refuses(reopen, "unavailable", 404, "missing", now=NOW, admin_toggle=True)
    assert case.replay.dispatch_count == 2
    assert case.harness._history[read.record_id].read == read


@pytest.mark.parametrize(
    ("header_s", "waits", "elapsed_ms"),
    [(10.01, (), 10010), (0.0, (11.0,), 11000), (0.0, (8.0,) * 4, 32000)],
)
def test_timeout_is_one_post_and_no_automatic_resend(
    case: Case, enabled: None, header_s: float, waits: tuple[float, ...], elapsed_ms: int
) -> None:
    assert (mcp_client.SOCKET_TIMEOUT_S, mcp_client.TOTAL_TIMEOUT_S) == (10.0, 30.0)
    _catalogue(case)
    reply = _reply("tools/call", VALUES)
    case.replay.replies.extend((replace(reply, socket_seconds=header_s, body_waits=waits), reply))
    _refuses(_invoke, "fetch_refused", 503, case, use=ReadUse(retain=True))
    receipt = case.harness.receipt()
    assert receipt.dispatch_counts == {"call": 1, "catalogue": 1}
    assert receipt.elapsed_ms["call"] == elapsed_ms
    assert receipt.permission_outcomes["call"] == "fetch_refused"
    assert len(case.replay.replies) == 1 and not case.harness._history


@pytest.mark.parametrize(
    "changes",
    [
        {"annotations": {"readOnlyHint": 1}},
        {"annotations": {"readOnlyHint": "true"}},
        {"annotations": {"readOnlyHint": False}},
        {"annotations": {}},
        {"inputSchema": {"properties": {"series": {"x-mcp-header": "Authorization"}}}},
    ],
)
def test_unsafe_tools_are_never_offered_or_invoked(
    case: Case, enabled: None, changes: dict[str, object]
) -> None:
    _refuses(_catalogue, "tool_unavailable", 404, case, _tool(**changes))
    _refuses(_invoke, "tool_unavailable", 404, case)
    assert case.replay.dispatch_count == 1


@pytest.mark.parametrize("case", [{"retention": False}], indirect=True)
def test_disallowed_uses_refuse_before_post_or_logging(case: Case, enabled: None) -> None:
    _catalogue(case)
    case.replay.replies.append(_reply("tools/call", VALUES))
    before = (case.iq.total_changes, case.host.total_changes)
    _refuses(_invoke, "retention_not_permitted", 403, case, use=ReadUse(retain=True))
    _refuses(_invoke, "export_not_permitted", 403, case, use=ReadUse(export=True))
    assert case.replay.dispatch_count == 1 and len(case.replay.replies) == 1
    read = _invoke(case)
    assert read.record_id is None and read.values == ("4.25", "0")
    assert not case.harness._history and (case.iq.total_changes, case.host.total_changes) == before


@pytest.mark.parametrize(
    "case", [{"retention_expires_at": (NOW + timedelta(seconds=1)).isoformat()}], indirect=True
)
def test_retention_expiry_withholds_cached_result(case: Case, enabled: None) -> None:
    _catalogue(case)
    case.replay.replies.append(_reply("tools/call", VALUES))
    read = _invoke(case, use=ReadUse(retain=True))
    assert read.record_id is not None
    expires = NOW + timedelta(seconds=1)
    reopen = case.harness.reopen
    _refuses(reopen, "retention_not_permitted", 403, read.record_id, now=expires, admin_toggle=True)
    _refuses(_invoke, "retention_not_permitted", 403, case, use=ReadUse(retain=True), now=expires)
    assert case.replay.dispatch_count == 2


@pytest.mark.parametrize("case", [_RETAIN_UNTIL_EXPIRY], indirect=True)
@pytest.mark.parametrize("delay", [0.999, 1.0])
def test_retention_is_rechecked_at_response_completion(
    case: Case, enabled: None, delay: float
) -> None:
    _catalogue(case)
    reply = replace(_reply("tools/call", VALUES), socket_seconds=delay)
    case.replay.replies.append(reply)
    use = ReadUse(retain=True)
    if delay < 1:
        assert _invoke(case, use=use).record_id is not None
    else:
        _refuses(_invoke, "retention_not_permitted", 403, case, use=use)
        assert not case.harness._history
    assert case.harness.receipt().dispatch_counts["call"] == 1


@pytest.mark.parametrize("case", [_RETAIN_UNTIL_EXPIRY], indirect=True)
@pytest.mark.parametrize("upgrade", [False, True])
def test_response_delay_counts_from_live_admission_time(
    case: Case, enabled: None, monkeypatch: MonkeyPatch, upgrade: bool
) -> None:
    live = Authority("live", 7, NOW + timedelta(milliseconds=500), frozenset())
    scope = replace(case.harness._scope, authority=live)
    case = replace(case, harness=OfflineQualification(case.iq, case.host, scope, case.replay))
    _catalogue(case)

    call_tool = mcp_client.call_tool

    def call_and_upgrade(
        server: mcp_servers.Server, wire: mcp_client.Wire, tool: str, arguments: dict[str, object]
    ) -> str:
        text = call_tool(server, wire, tool, arguments)
        _register(case.host, case.admin, case.server, version=2)
        return text

    if upgrade:
        monkeypatch.setattr(mcp_client, "call_tool", call_and_upgrade)
    case.replay.replies.append(replace(_reply("tools/call", VALUES), socket_seconds=0.5))
    _refuses(_invoke, "retention_not_permitted", 403, case, use=ReadUse(retain=True))
    receipt = case.harness.receipt()
    assert receipt.dispatch_counts["call"] == 1 and receipt.elapsed_ms["call"] == 500
    assert not case.harness._history


@pytest.mark.parametrize("case", [_RETAIN_UNTIL_EXPIRY], indirect=True)
def test_same_schema_upgrade_cannot_extend_old_record_retention(
    case: Case,
    enabled: None,
) -> None:
    _catalogue(case)
    case.replay.replies.extend([_reply("tools/call", VALUES)] * 2)
    old = _invoke(case, use=ReadUse(retain=True))
    assert old.record_id is not None
    _register(case.host, case.admin, case.server, version=2)
    reopen = case.harness.reopen
    assert reopen(old.record_id, now=NOW, admin_toggle=True) == old
    replay_old = partial(reopen, old.record_id, now=EXPIRES, admin_toggle=True)
    _refuses(replay_old, "retention_not_permitted", 403)
    new = _invoke(case, now=EXPIRES, use=ReadUse(retain=True))
    assert new.record_id is not None
    assert reopen(new.record_id, now=EXPIRES, admin_toggle=True) == new
    assert case.replay.dispatch_count == 3


@pytest.mark.parametrize("case", [_RETAIN_UNTIL_EXPIRY], indirect=True)
@pytest.mark.parametrize("upgrade", [False, True])
def test_reopen_uses_live_time_for_both_policies(case: Case, enabled: None, upgrade: bool) -> None:
    live = Authority("live", 7, NOW, frozenset())
    scope = replace(case.harness._scope, authority=lambda: live)
    case = replace(case, harness=OfflineQualification(case.iq, case.host, scope, case.replay))
    _catalogue(case)
    case.replay.replies.append(_reply("tools/call", VALUES))
    read = _invoke(case, use=ReadUse(retain=True))
    assert read.record_id is not None
    if upgrade:
        _register(case.host, case.admin, case.server, version=2)
    reopen = partial(case.harness.reopen, read.record_id, now=NOW, admin_toggle=True)
    assert reopen() == read
    live = replace(live, now=EXPIRES)
    _refuses(reopen, "retention_not_permitted", 403)
    assert case.replay.dispatch_count == 2


@pytest.mark.parametrize(
    "status",
    ["suspended", "unavailable", "unknown", None, 1, [], {}],
)
def test_public_rows_with_unusable_status_are_withheld(
    case: Case, enabled: None, status: object
) -> None:
    _catalogue(case)
    rows = [
        {"visibility": "public", "value": 83, "status": status},
        {"visibility": "public", "value": 4, "status": "fresh"},
        {"visibility": "public", "value": 5, "status": "stale"},
        {"visibility": "public", "value": 6, "status": "partial"},
    ]
    payload = VALUES | {"structuredContent": {"rows": rows}}
    case.replay.replies.append(_reply("tools/call", payload))
    assert _invoke(case).values == ("4", "5", "6")


def test_unexpected_exception_updates_receipt(
    case: Case, enabled: None, monkeypatch: MonkeyPatch
) -> None:
    _catalogue(case)
    case.replay.replies.append(_reply("tools/call", VALUES))
    assert _invoke(case).values == ("4.25", "0")

    def fail(*_args: object) -> str:
        raise RuntimeError(PATH)

    monkeypatch.setattr(mcp_client, "call_tool", fail)
    with pytest.raises(RuntimeError):
        _invoke(case)
    receipt = case.harness.receipt()
    assert receipt.permission_outcomes["call"] == "error"
    assert PATH not in receipt.to_json()


def test_public_values_and_anonymized_receipt(case: Case, monkeypatch: MonkeyPatch) -> None:
    blocked = _tool(name="another_tool", **{"x-mcp-header": "Authorization"})
    tools = [_tool(), blocked]
    assert mcp_client.LEFT_OUT.format(n=1) in mcp_client._listing({"tools": tools})
    with monkeypatch.context() as mock:
        mock.setattr(gates, "ON", frozenset({"outside_mcp"}))
        _catalogue(case, *tools)
        case.replay.replies.append(replace(_reply("tools/call", VALUES), socket_seconds=0.125))
        result = _invoke(case)
        assert case.harness.receipt().outside_mcp_enabled is True
    assert asdict(result) == {"values": ("4.25", "0"), "record_id": None}
    assert not gates.enabled("outside_mcp")
    serialized = case.harness.receipt().to_json()
    assert json.loads(serialized) == {
        "provider": "macro-lookup",
        "version": "offline-fixture-v1",
        "owner": "research-operations",
        "decision": "deferred",
        "outside_mcp_enabled": False,
        "schema_sha256": HASH,
        "dispatch_counts": {"catalogue": 1, "call": 1},
        "elapsed_ms": {"catalogue": 0, "call": 125},
        "permission_outcomes": {"catalogue": "permitted", "call": "permitted"},
    }
    markers = (AUTH_MARKER, PATH, ISSUER, URL, "FIXTURE_KEY", "private-admin", OMITTED, "withheld")
    assert not [marker for marker in markers if marker in serialized]
