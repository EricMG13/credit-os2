"""Replay a deferred macro lookup through the MCP client with an in-memory wire."""

import hashlib
import json
from collections import deque
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from io import BytesIO
from sqlite3 import Connection
from typing import Literal, cast
from uuid import uuid4

from deploy_workflow.accounts.store import Account
from deploy_workflow.iq import gates, mcp_client, mcp_servers, mcp_tools, outbound
from deploy_workflow.iq.connectors import (
    AuthoritySource,
    ConnectorError,
    ConnectorRights,
    _lookup_with_decision_time,
    _permits,
)
from deploy_workflow.iq.notes import _read_snapshot
from deploy_workflow.research.webfetch import ConnectionTarget

Operation = Literal["catalogue", "call", "reopen"]


def _canonical_json(value: object) -> str:
    if value is None or type(value) in (bool, str):
        return json.dumps(value, ensure_ascii=False)
    if type(value) is int:
        return str(value)
    if type(value) is Decimal or type(value) is float:
        number = value if type(value) is Decimal else Decimal(str(value))
        if not number.is_finite():
            raise ValueError("non-finite JSON number")
        if number.is_zero():
            return "0"
        # Keep extreme exponents compact without rounding in the ambient Decimal context.
        notation = "e" if abs(number.adjusted()) > 1000 else "f"
        digits, _, exponent = format(number, notation).partition("e")
        digits = digits.rstrip("0").rstrip(".") if "." in digits else digits
        return f"{digits}e{exponent}" if exponent else digits
    if type(value) is list:
        return "[" + ",".join(_canonical_json(item) for item in value) + "]"
    if type(value) is dict and all(type(key) is str for key in value):
        pairs = (f"{_canonical_json(key)}:{_canonical_json(value[key])}" for key in sorted(value))
        return "{" + ",".join(pairs) + "}"
    raise TypeError("expected JSON values with string keys")


def canonical_schema_sha256(input_schema: object, output_schema: object) -> str:
    body = _canonical_json({"inputSchema": input_schema, "outputSchema": output_schema})
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class ReplayReply:
    """A scripted POST with a header wait and one wait per body chunk."""

    method: Literal["tools/list", "tools/call"]
    body: bytes
    socket_seconds: float = 0.0
    body_waits: tuple[float, ...] = ()

    def __post_init__(self) -> None:
        delays = (self.socket_seconds, *self.body_waits)
        if not all(0 <= delay <= mcp_client.TOTAL_TIMEOUT_S * 2 for delay in delays):
            raise ValueError("invalid replay delay")


class _Response:
    status = 200

    def __init__(self, reply: ReplayReply, transport: "ReplayTransport") -> None:
        self._body = BytesIO(reply.body)
        self._transport = transport
        self._waits = deque(reply.body_waits)

    def read(self, size: int) -> bytes:
        delay = self._waits.popleft() if self._waits else 0.0
        self._transport.seconds += delay
        if delay > mcp_client.SOCKET_TIMEOUT_S:
            raise TimeoutError("replay socket timeout")
        return self._body.read(min(size, 1) if self._waits else size)

    def getheader(self, name: str) -> str | None:
        return "application/json" if name.lower() == "content-type" else None


@dataclass
class ReplayTransport:
    replies: deque[ReplayReply] = field(default_factory=deque)
    dispatch_count: int = field(init=False, default=0)
    seconds: float = field(init=False, default=0.0)

    def _connect(self, target: ConnectionTarget) -> "_ReplayConnection":
        return _ReplayConnection(self, target.timeout)

    def _wire(self) -> mcp_client.Wire:
        return mcp_client.Wire(
            lambda _host: ["93.184.216.34"],
            self._connect,
            lambda: self.seconds,
            lambda: "offline",
        )


@dataclass
class _ReplayConnection:
    transport: ReplayTransport
    timeout: float
    reply: ReplayReply | None = None

    def request(self, method: str, url: str, body: bytes, headers: dict[str, str]) -> None:
        self.transport.dispatch_count += 1
        if method != "POST" or not self.transport.replies:
            raise OSError("unexpected replay request")
        reply = self.transport.replies.popleft()
        if reply.method != headers.get("Mcp-Method"):
            raise OSError("unexpected replay method")
        self.reply = reply

    def getresponse(self) -> _Response:
        if (reply := self.reply) is None:
            raise OSError("missing replay response")
        self.transport.seconds += reply.socket_seconds
        if reply.socket_seconds > self.timeout:
            raise TimeoutError("replay socket timeout")
        return _Response(reply, self.transport)

    def close(self) -> None:
        pass


@dataclass(frozen=True)
class QualificationScope:
    server_id: int
    connector_id: str
    actor: Account
    tool: str
    schema_sha256: str
    authority: AuthoritySource = None
    guard: outbound.Guard = field(default_factory=outbound.Guard)

    def __post_init__(self) -> None:
        mcp_client.mcp_name(self.tool)
        if len(self.schema_sha256) != 64 or set(self.schema_sha256) - set("0123456789abcdef"):
            raise ValueError("invalid schema pin")


@dataclass(frozen=True)
class ReadUse:
    retain: bool = False
    export: bool = False


@dataclass(frozen=True)
class QualifiedRead:
    values: tuple[str, ...]
    record_id: str | None = None


@dataclass(frozen=True)
class _RetainedRead:
    read: QualifiedRead
    connector_version: int


class QualificationRefused(Exception):
    def __init__(self, code: str, *, status: int = 403) -> None:
        super().__init__(code)
        self.code = code
        self.status = status


@dataclass(frozen=True)
class QualificationRecord:
    schema_sha256: str
    dispatch_counts: dict[Operation, int]
    elapsed_ms: dict[Operation, int]
    permission_outcomes: dict[Operation, str]
    outside_mcp_enabled: bool
    provider: Literal["macro-lookup"] = "macro-lookup"
    version: Literal["offline-fixture-v1"] = "offline-fixture-v1"
    owner: Literal["research-operations"] = "research-operations"
    decision: Literal["deferred"] = "deferred"

    def to_json(self) -> str:
        return json.dumps(asdict(self), sort_keys=True, separators=(",", ":"))


def _tool_schema(scope: QualificationScope, result: dict[str, object]) -> str:
    # Validate with the client, then hash the original, exact schema decimals.
    mcp_client._listing(result)
    tools = cast(list[dict[str, object]], result["tools"])
    matches = [tool for tool in tools if tool.get("name") == scope.tool]
    if len(matches) != 1 or mcp_client._annotated(matches[0]):
        raise QualificationRefused("tool_unavailable", status=404)
    tool = matches[0]
    annotations = tool.get("annotations")
    if type(annotations) is not dict or annotations.get("readOnlyHint") is not True:
        raise QualificationRefused("tool_unavailable", status=404)
    input_schema, output_schema = tool.get("inputSchema"), tool.get("outputSchema")
    valid_output = output_schema is None or type(output_schema) is dict
    if type(input_schema) is not dict or not valid_output:
        raise QualificationRefused("bad_reply", status=503)
    return canonical_schema_sha256(input_schema, output_schema)


def _public_values(text: str) -> tuple[str, ...]:
    # Project only explicitly public values. Vendor prose and metadata can embed withheld counts.
    result = mcp_client._message(text)
    data = result.get("structuredContent")
    rows = data.get("rows") if type(data) is dict else None
    if result.get("isError", False) is not False or type(rows) is not list:
        raise QualificationRefused("bad_reply", status=503)
    return tuple(
        str(row["value"])
        for row in rows
        if type(row) is dict
        and row.get("visibility") == "public"
        and row.get("withheld", False) is False
        and row.get("status", "fresh") in ("fresh", "stale", "partial")
        and type(row.get("value")) in (int, Decimal)
    )


def _require_endpoint(server: mcp_servers.Server, raw: str) -> None:
    try:
        endpoints: object = json.loads(raw)
    except (TypeError, ValueError, RecursionError):
        raise QualificationRefused("unavailable", status=404) from None
    if (
        type(endpoints) is not list
        or not all(type(url) is str for url in endpoints)
        or server.url not in endpoints
    ):
        raise QualificationRefused("unavailable", status=404)


def _require_use(rights: ConnectorRights, use: ReadUse) -> None:
    if not rights.display:
        raise QualificationRefused("unavailable", status=404)
    if use.retain is not False and not rights.retention:
        raise QualificationRefused("retention_not_permitted")
    if use.export is not False and not rights.export:
        raise QualificationRefused("export_not_permitted")


class OfflineQualification:
    """Inspect a current catalogue before exercising saved calls against a pinned tool."""

    def __init__(
        self, iq: Connection, host: Connection, scope: QualificationScope, replay: ReplayTransport
    ) -> None:
        if type(replay) is not ReplayTransport:
            raise TypeError("qualification requires the offline replay transport")
        self._iq = iq
        self._host = host
        self._scope = scope
        self._replay = replay
        self._status: Literal["pending", "ready", "invalidated"] = "pending"
        self._history: dict[str, _RetainedRead] = {}
        self._counts: dict[Operation, int] = {}
        self._elapsed: dict[Operation, int] = {}
        self._outcomes: dict[Operation, str] = {}

    @property
    def status(self) -> str:
        return self._status

    def _access(
        self,
        now: datetime,
        admin_toggle: bool,
        use: ReadUse,
        *,
        original: int | None = None,
    ) -> tuple[mcp_servers.Server, int, datetime]:
        if not gates.is_capability_active("outside_mcp", admin_toggle):
            raise QualificationRefused("switch_off", status=404)
        if self._iq.in_transaction or self._host.in_transaction:
            raise QualificationRefused("unavailable", status=503)
        try:
            server = mcp_servers.get(self._iq, self._scope.server_id)
            if server.label != "public" or not server.host.endswith(".test"):
                raise QualificationRefused("unavailable", status=404)
            with _read_snapshot(self._host):
                view, decision_now = _lookup_with_decision_time(
                    self._host,
                    actor=self._scope.actor,
                    connector_id=self._scope.connector_id,
                    authority=self._scope.authority,
                    now=now,
                )
                if view["sourceClass"] != "external_mcp":
                    raise QualificationRefused("unavailable", status=404)
                sql = """SELECT v.version, v.schema_sha256, v.approved_endpoints_json
                         FROM connector_state s JOIN connector_versions v
                         ON (v.connector_id, v.version) = (s.connector_id, s.active_version)
                         WHERE s.connector_id = ?"""
                version, digest, endpoints = self._host.execute(
                    sql, (self._scope.connector_id,)
                ).fetchone()
                _require_endpoint(server, endpoints)
                self._check_pin(digest)
                _require_use(ConnectorRights.from_policy(view["rights"]), use)
                if original is not None and original != version:
                    self._require_original(server, original, decision_now, use)
        except mcp_servers.Missing as error:
            raise QualificationRefused("unavailable", status=404) from error
        except ConnectorError as error:
            raise QualificationRefused("unavailable", status=error.status) from error
        return server, version, decision_now

    def _require_original(
        self, server: mcp_servers.Server, version: int, now: datetime, use: ReadUse
    ) -> None:
        sql = """SELECT audience_json, rights_json, approved_endpoints_json
                 FROM connector_versions WHERE connector_id=? AND version=?"""
        row = self._host.execute(sql, (self._scope.connector_id, version)).fetchone()
        if row is None or not _permits(json.loads(row[0]), self._scope.actor.id):
            raise QualificationRefused("unavailable", status=404)
        _require_endpoint(server, row[2])
        _require_use(ConnectorRights.from_policy(json.loads(row[1]), now=now), use)

    def _check_pin(self, digest: str) -> None:
        if self._status == "invalidated" or digest != self._scope.schema_sha256:
            self._status = "invalidated"
            raise QualificationRefused("schema_pin_mismatch", status=409)

    def _require_ready(self) -> None:
        if self._status != "ready":
            raise QualificationRefused("tool_unavailable", status=404)

    @contextmanager
    def _measure(self, operation: Operation) -> Iterator[None]:
        started, count = self._replay.seconds, self._replay.dispatch_count
        try:
            yield
        except mcp_client.McpRefused as error:
            self._outcomes[operation] = error.code
            raise QualificationRefused(error.code, status=503) from error
        except QualificationRefused as error:
            self._outcomes[operation] = error.code
            raise
        except Exception:
            self._outcomes[operation] = "error"
            raise
        else:
            self._outcomes[operation] = "permitted"
        finally:
            dispatched = self._replay.dispatch_count - count
            self._counts[operation] = self._counts.get(operation, 0) + dispatched
            elapsed = round((self._replay.seconds - started) * 1000)
            self._elapsed[operation] = self._elapsed.get(operation, 0) + elapsed

    def inspect_catalogue(self, *, now: datetime, admin_toggle: bool) -> None:
        with self._measure("catalogue"):
            server, _, _ = self._access(now, admin_toggle, ReadUse())
            self._status = "pending"
            # Keep the raw decimals for schema pinning.
            request_id, body, media = mcp_client._post(
                server, self._replay._wire(), "tools/list", {"_meta": mcp_client._META}
            )
            try:
                result = mcp_client._result(mcp_client._response(body, media, request_id))
                digest = _tool_schema(self._scope, result)
            except (ValueError, RecursionError):
                raise QualificationRefused("bad_reply", status=503) from None
            self._check_pin(digest)
            self._access(now, admin_toggle, ReadUse())
            self._status = "ready"

    def invoke(
        self, arguments: dict[str, object], *, now: datetime, admin_toggle: bool, use: ReadUse
    ) -> QualifiedRead:
        with self._measure("call"):
            server, version, admitted_now = self._access(now, admin_toggle, use)
            self._require_ready()
            ask = {"server_id": server.id, "tool": self._scope.tool, "arguments": arguments}
            query = mcp_tools._query("mcp_call", ask)
            if query.text is None:
                raise QualificationRefused("bad_request", status=400)
            try:
                outbound.check("public", query, self._scope.guard)
            except outbound.OutboundRefused as error:
                if error.code == "bad_ask":
                    raise QualificationRefused("bad_request", status=400) from None
                raise QualificationRefused(error.code) from None
            committed = json.loads(query.text)
            tool, args = committed["tool"], committed["arguments"]
            started = self._replay.seconds
            text = mcp_client.call_tool(server, self._replay._wire(), tool, args)
            completed = admitted_now + timedelta(seconds=self._replay.seconds - started)
            self._access(completed, admin_toggle, use, original=version)
            values = _public_values(text)
            record = QualifiedRead(values, uuid4().hex if use.retain is True else None)
            if record.record_id is not None:
                self._history[record.record_id] = _RetainedRead(record, version)
            return record

    def reopen(self, record_id: str, *, now: datetime, admin_toggle: bool) -> QualifiedRead:
        with self._measure("reopen"):
            record = self._history.get(record_id)
            original = record.connector_version if record is not None else None
            self._access(now, admin_toggle, ReadUse(retain=True), original=original)
            self._require_ready()
            if record is None:
                raise QualificationRefused("unavailable", status=404)
            return record.read

    def receipt(self) -> QualificationRecord:
        return QualificationRecord(
            self._scope.schema_sha256,
            self._counts.copy(),
            self._elapsed.copy(),
            self._outcomes.copy(),
            outside_mcp_enabled=gates.enabled("outside_mcp"),
        )
