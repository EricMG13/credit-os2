"""Frozen EX-50E-01 through EX-50E-06 over real policy stores and an offline MCP wire."""

import hashlib
import json
from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from sqlite3 import Connection

import pytest
from iq_1b_fixtures import iq_db

from deploy_workflow.accounts.store import Account, ensure_local_admin, open_db
from deploy_workflow.iq import claims_policy, connectors, feeds, gates, mcp_client, mcp_servers
from deploy_workflow.iq.external_qualification import (
    OfflineQualification,
    QualificationRefused,
    QualificationScope,
    ReadUse,
    ReplayReply,
    ReplayTransport,
    canonical_schema_sha256,
)
from deploy_workflow.research import webfetch
from deploy_workflow.storage_core.host_private import open_host_private

NOW = datetime(2026, 12, 29, 12, tzinfo=UTC)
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


def _register(host, admin, server, **policy):
    rights = asdict(connectors.ConnectorRights(display=True, retention=True)) | policy
    definition = {
        "version": 1,
        "display_name": f"Macro archive for {ISSUER}",
        "source_class": "external_mcp",
        "operator_name": "Fixture operator",
        "operator_contact": "private-admin@example.test",
        "credential_binding_name": "FIXTURE_KEY",
        "supported_dimensions": ["period"],
        "approved_endpoints": [server.url],
        "schema_sha256": HASH,
        "max_age_seconds": 0,
        "cutoff_policy": "release_vintage_inclusive",
        "audience": {"scope": "all_analysts", "account_ids": [], "issuer_ids": []},
        "rights": rights,
    }
    scope = {"actor": admin, "connector_id": CONNECTOR, "now": NOW}
    connectors.register_connector(
        host, **scope, expected_rev=0, operation_id="add", definition=definition
    )
    allowed = {"account_id": admin.id, "right": "display", "permitted": True}
    denied = allowed | {"right": "export", "permitted": False}
    connectors.validate_connector(
        host, **scope, expected_rev=1, operation_id="verify", checks=[allowed, denied]
    )
    connectors.approve_connector(host, **scope, expected_rev=2, operation_id="approve")


@pytest.fixture
def case(tmp_path, request, monkeypatch):
    def deny_real_network(*_args, **_kwargs):
        pytest.fail("qualification attempted to use the live transport")

    monkeypatch.setattr(webfetch, "system_resolver", deny_real_network)
    monkeypatch.setattr(webfetch, "_pinned_json_post_connection", deny_real_network)
    with closing(open_db(tmp_path / "accounts")) as accounts:
        admin = ensure_local_admin(accounts, "Fixture reviewer", now=NOW)
    with iq_db() as iq, closing(open_host_private(tmp_path / "host")) as host:
        new_server = mcp_servers.NewServer(AUTH_MARKER, URL, "public")
        server = mcp_servers.approve(iq, admin, new_server, now=NOW)
        _register(host, admin, server, **getattr(request, "param", {}))
        scope = QualificationScope(server.id, CONNECTOR, admin, TOOL, HASH)
        transport = ReplayTransport()
        harness = OfflineQualification(iq, host, scope, transport)
        yield Case(iq, host, admin, server, transport, harness)


@pytest.fixture
def enabled(monkeypatch):
    monkeypatch.setattr(gates, "ON", frozenset({"outside_mcp"}))


def _tool(**changes):
    return {
        "name": TOOL,
        "annotations": {"readOnlyHint": True},
        "inputSchema": INPUT,
        "outputSchema": OUTPUT,
    } | changes


def _reply(method, result, **delays):
    body = json.dumps({"jsonrpc": "2.0", "id": "offline", "result": result}).encode()
    return ReplayReply(method, body, **delays)


def _catalogue(case, *tools, admin_toggle=True):
    response = {"tools": list(tools) or [_tool()]}
    case.replay.replies.append(_reply("tools/list", response))
    case.harness.inspect_catalogue(now=NOW, admin_toggle=admin_toggle)


def _invoke(case, *, use=None, now=NOW, admin_toggle=True):
    return case.harness.invoke(ASK, now=now, admin_toggle=admin_toggle, use=use or ReadUse())


def _refuses(call, code, status, *args, **kwargs):
    with pytest.raises(QualificationRefused) as caught:
        call(*args, **kwargs)
    assert (str(caught.value), caught.value.code, caught.value.status) == (code, code, status)


def test_switches_with_real_approved_catalogue(case, monkeypatch):
    """EX-50E-01 — both switches must permit the same offline replay path."""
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
    _refuses(_invoke, "switch_off", 404, case, admin_toggle=False)
    assert case.replay.dispatch_count == 0 and case.harness.status == "pending"
    case.harness.inspect_catalogue(now=NOW, admin_toggle=True)
    assert case.replay.dispatch_count == 1 and case.harness.status == "ready"


def test_canonical_schema_sha256_preserves_decimal_and_orders_keys():
    """EX-50E-02 — the canonical bytes are an independent literal oracle."""
    value = Decimal("0.1000000000000000000000000000000001")
    left = {"type": "number", "minimum": value}
    right = {"minimum": value, "type": "number"}
    body = (
        b'{"inputSchema":{"minimum":0.1000000000000000000000000000000001,"type":"number"},'
        b'"outputSchema":null}'
    )
    assert canonical_schema_sha256(left, None) == canonical_schema_sha256(right, None)
    assert canonical_schema_sha256(left, None) == hashlib.sha256(body).hexdigest()
    assert canonical_schema_sha256(left, None) != canonical_schema_sha256({"minimum": 0.1}, None)


def test_schema_drift_blocks_saved_calls_and_templates(case, enabled):
    """EX-50E-02 — a fresh listing cannot silently clear a failed pin."""
    _catalogue(case)
    case.replay.replies.append(_reply("tools/call", VALUES))
    assert _invoke(case).values == ("4.25", "0")
    different_output = {"type": "object", "properties": {"records": {"type": "string"}}}
    _refuses(_catalogue, "schema_pin_mismatch", 409, case, _tool(outputSchema=different_output))
    assert case.harness.status == "invalidated"
    _refuses(_catalogue, "schema_pin_mismatch", 409, case)
    _refuses(_invoke, "schema_pin_mismatch", 409, case)
    _refuses(_invoke, "schema_pin_mismatch", 409, case, use=ReadUse(retain=True))
    assert case.replay.dispatch_count == 3 and len(case.replay.replies) == 1


def test_failed_refresh_removes_prior_catalogue_admission(case, enabled):
    _catalogue(case)
    case.replay.replies.append(ReplayReply("tools/list", b"\xff"))
    _refuses(case.harness.inspect_catalogue, "bad_reply", 503, now=NOW, admin_toggle=True)
    _refuses(_invoke, "tool_unavailable", 404, case)
    assert case.replay.dispatch_count == 2


@pytest.mark.parametrize("revocation", ["server", "connector"])
def test_revocation_refuses_call_and_cached_read_but_keeps_history(case, enabled, revocation):
    """EX-50E-03 — real catalogue or registry change after a successful retained read."""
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
    assert case.harness._history[read.record_id] == read


@pytest.mark.parametrize(
    ("delays", "elapsed_ms"),
    [({"socket_seconds": 10.01}, 10010), ({"body_seconds": 30.01}, 30010)],
)
def test_timeout_is_one_post_and_no_automatic_resend(case, enabled, delays, elapsed_ms):
    """EX-50E-04 — the client's socket and total bounds use a deterministic replay clock."""
    assert (mcp_client.SOCKET_TIMEOUT_S, mcp_client.TOTAL_TIMEOUT_S) == (10.0, 30.0)
    _catalogue(case)
    timed_out = _reply("tools/call", VALUES, **delays)
    case.replay.replies.extend((timed_out, _reply("tools/call", VALUES)))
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
def test_unsafe_tools_are_never_offered_or_invoked(case, enabled, changes):
    """EX-50E-05 — strict readOnlyHint identity and nested header annotations."""
    _refuses(_catalogue, "tool_unavailable", 404, case, _tool(**changes))
    _refuses(_invoke, "tool_unavailable", 404, case)
    assert case.replay.dispatch_count == 1


@pytest.mark.parametrize("case", [{"retention": False}], indirect=True)
def test_disallowed_uses_refuse_before_post_or_logging(case, enabled):
    """EX-50E-05 — retention and export are independently enforced before dispatch."""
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
def test_retention_expiry_withholds_cached_result(case, enabled):
    _catalogue(case)
    case.replay.replies.append(_reply("tools/call", VALUES))
    read = _invoke(case, use=ReadUse(retain=True))
    expires = NOW + timedelta(seconds=1)
    _refuses(
        case.harness.reopen,
        "retention_not_permitted",
        403,
        read.record_id,
        now=expires,
        admin_toggle=True,
    )
    _refuses(_invoke, "retention_not_permitted", 403, case, use=ReadUse(retain=True), now=expires)
    assert case.replay.dispatch_count == 2


def test_only_public_values_and_anonymized_deferred_receipt(case, monkeypatch):
    """EX-50E-05/06 — the count, credentials and issuer context cannot cross the projection."""
    blocked = _tool(name="another_tool", **{"x-mcp-header": "Authorization"})
    listing = {"tools": [_tool(), blocked]}
    assert mcp_client.LEFT_OUT.format(n=1) in mcp_client._listing(listing)
    with monkeypatch.context() as mock:
        mock.setattr(gates, "ON", frozenset({"outside_mcp"}))
        _catalogue(case, *listing["tools"])
        case.replay.replies.append(_reply("tools/call", VALUES, socket_seconds=0.125))
        result = _invoke(case)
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
    for marker in markers:
        assert marker not in serialized
