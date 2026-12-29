"""Admin connector operations and the analyst's rights-filtered source picker."""

import json
import logging
import os
import re
import sqlite3
from collections.abc import Collection, Iterator
from contextlib import closing, contextmanager, nullcontext
from contextvars import ContextVar
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal
from urllib.parse import SplitResult, parse_qs, unquote

from deploy_workflow import http_base
from deploy_workflow.accounts.store import Account, utc_text
from deploy_workflow.accounts.store import StoreError as AccountStoreError
from deploy_workflow.iq import connector_observations, connectors, install
from deploy_workflow.iq.publication_authority import canonical_json
from deploy_workflow.iq.workbench_schema import has_table
from deploy_workflow.storage_core.external_authority import Authority, read_authority
from deploy_workflow.storage_core.host_private import open_host_private
from deploy_workflow.storage_core.protocols import StoreError

from . import iq, routes_admin_ops
from .coverage_engine.authz import Principal

if TYPE_CHECKING:
    from . import _AppRoutes, _SignalReplies

ADMIN_PATH = "/admin/api/data/connectors"
_ADMIN_ITEM = re.compile(r"/admin/api/data/connectors/([^/]+)/(impact-preview|repair)")
_ANALYST_PATH = "/connected/iq/data-sources"
_OBSERVATION = re.compile(r"/connected/iq/data-sources/([^/]+)/observations/([^/]+)")
_BAD_ESCAPE = re.compile(r"%(?![0-9a-fA-F]{2})")
_BAD_SEGMENT = re.compile(r"[/\\\x00-\x1f\x7f-\x9f]")
_CONNECTOR_ID = re.compile(r"(?!.*\.\.)(?!\.$)[A-Za-z0-9._~-]+")
_VERSION = re.compile(r"[1-9][0-9]{0,18}")
_REGISTER_FIELDS = {"action", "connectorId", "definition", "expectedRev", "operationId"}
_DEFINITION_FIELDS = {
    *connectors._DEFINITION_TEXT,
    "approved_endpoints",
    "audience",
    "credential_binding_name",
    "fields",
    "max_age_seconds",
    "rights",
    "supported_dimensions",
    "version",
}
_FIELD_FIELDS = {*connectors._FIELD_TEXT, "currency", "rights_override"}
_ADMIN_VIEW_FIELDS = (
    "connector_id",
    "display_name",
    "status",
    "last_success_at",
    "active_version",
    "rev",
    "credentialBindingName",
    "fields",
    "supported_dimensions_json",
)
_ACTIONS = {
    "register": connectors.register_connector,
    "validate": connectors.validate_connector,
    "approve": connectors.approve_connector,
    "suspend": connectors.suspend_connector,
    "retire": connectors.retire_connector,
}
_STORE_ERRORS = (StoreError, AccountStoreError, sqlite3.Error, OSError)
_LOG = logging.getLogger(__name__)
_ADMIN_OUTSIDE: ContextVar[tuple[Path, ...] | None] = ContextVar(
    "admin_connector_authority_outside", default=None
)


def admin_allow(path: str) -> str | None:
    if path == ADMIN_PATH:
        return "GET, POST"
    if item := _ADMIN_ITEM.fullmatch(path):
        return "GET" if item[2] == "impact-preview" else "POST"
    return None


def skip_session_renewal(path: str, method: str) -> bool:
    """Suppress renewal on impact-preview GETs and connector repair POSTs."""
    return path != ADMIN_PATH and admin_allow(path) == method


def is_analyst_path(path: str) -> bool:
    return path == _ANALYST_PATH or _OBSERVATION.fullmatch(path) is not None


def authority_outside(
    accounts: Path | None, shared_root: Path, host: Path | None, catalog: Path | None
) -> tuple[Path, ...]:
    return tuple(root for root in (accounts, shared_root, host, catalog) if root is not None)


def bind_admin_authority_outside(handler: http_base.Handler, accounts: Path, path: str) -> None:
    """Carry configured roots from authentication to the connector mutation on this request."""
    _ADMIN_OUTSIDE.set(None)
    if handler.command != "POST" or admin_allow(path) is None:
        return
    from . import _SignalReplies

    if isinstance(handler, _SignalReplies) and (routes := handler._routes) is not None:
        _ADMIN_OUTSIDE.set(
            authority_outside(
                accounts, handler._layout.root, routes.host_private_dir, routes.shared_catalog_dir
            )
        )


def _read_admin_authority(outside: tuple[Path, ...] | None) -> Authority:
    if outside is None:
        raise connectors.ConnectorUnavailable()
    return read_authority(outside=outside)


def _segment(raw: str, *, connector: bool = False) -> str:
    try:
        key = unquote(raw, errors="strict")
    except UnicodeDecodeError as error:
        raise connectors.ConnectorNotFound() from error
    if _BAD_ESCAPE.search(raw) or _BAD_SEGMENT.search(key) or key in {".", ".."}:
        raise connectors.ConnectorNotFound()
    if connector and not _CONNECTOR_ID.fullmatch(key):
        raise connectors.ConnectorNotFound()
    return key


def _reply(status: int, payload: dict[str, object]) -> http_base.Reply:
    return http_base.Reply(status, payload, {"Cache-Control": "no-store"})


def _error(error: connectors.ConnectorError) -> http_base.Reply:
    body: dict[str, object] = {"error": error.code}
    if error.message != error.code:
        body["message"] = error.message
    return _reply(error.status, body)


def _target_version(value: object) -> int:
    if type(value) is not int or not 0 < value < 2**63:
        raise connectors.ConnectorError(400, "invalid_request")
    return value


def _preview_target_version(values: list[str]) -> int | None:
    if not values:
        return None
    if len(values) != 1 or not _VERSION.fullmatch(values[0]):
        raise connectors.ConnectorError(400, "invalid_request")
    return _target_version(int(values[0]))


@contextmanager
def _impact_stores(
    host: Path, path: Path | None, mode: Literal["ro", "rw"]
) -> Iterator[tuple[sqlite3.Connection, sqlite3.Connection | None]]:
    iq_path = path if path is not None and os.path.lexists(path) else None
    source = install.connect(iq_path, mode) if iq_path is not None else nullcontext()
    with (
        source as iq_db,
        closing(open_host_private(host, read_only=mode == "ro")) as db,
    ):
        if iq_db is None or not has_table(iq_db, "research_notes"):
            sql = "SELECT 1 FROM note_connector_pins LIMIT 1"
            if db.execute(sql).fetchone() is not None:
                raise connectors.ConnectorUnavailable()
        yield db, iq_db


def _preview(
    host: Path, iq_path: Path | None, actor: Account, url: SplitResult, key: str
) -> dict[str, object]:
    params = parse_qs(url.query, keep_blank_values=True)
    actions = params.get("action", [])
    if len(actions) != 1 or actions[0] not in connectors._ACTIONS:
        raise connectors.ConnectorError(400, "invalid_action")
    target = _preview_target_version(params.get("targetVersion", []))
    with _impact_stores(host, iq_path, "ro") as (db, iq_db):
        return connectors.preview_connector_impact(
            db,
            actor=actor,
            connector_id=key,
            action=actions[0],
            iq=iq_db,
            target_version=target,
        )


def _objects(value: object) -> tuple[dict[str, Any], ...]:
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise connectors.ConnectorError(400, "invalid_request")
    return tuple(value)


def _registration_definition(key: str, payload: dict[str, object]) -> dict[str, Any]:
    if not _CONNECTOR_ID.fullmatch(key):
        raise connectors.ConnectorRefused("invalid_connector_id")
    definition = payload.get("definition")
    if payload.keys() - _REGISTER_FIELDS or not isinstance(definition, dict):
        raise connectors.ConnectorError(400, "invalid_request")
    if definition.keys() - _DEFINITION_FIELDS or any(
        field.keys() - _FIELD_FIELDS for field in _objects(definition.get("fields", []))
    ):
        raise connectors.ConnectorError(400, "invalid_request")
    return definition


def _mutation_request(
    actor: Account, key: object, action: str, payload: dict[str, object]
) -> connectors._Request:
    revision, operation = payload.get("expectedRev"), payload.get("operationId")
    if type(revision) is not int or type(operation) is not str or type(key) is not str:
        raise connectors.ConnectorError(400, "invalid_request")
    outside = _ADMIN_OUTSIDE.get()
    _ADMIN_OUTSIDE.set(None)
    request: connectors._Request = {
        "actor": actor,
        "connector_id": key,
        "expected_rev": revision,
        "operation_id": operation,
        "now": datetime.now(UTC),
        "authority": partial(_read_admin_authority, outside),
        "outside": outside or (),
    }
    if action == "register":
        request["definition"] = _registration_definition(key, payload)
    if action == "validate":
        request["checks"] = _objects(payload.get("checks", []))
    if action in ("approve", "repair") and "targetVersion" in payload:
        request["target_version"] = _target_version(payload["targetVersion"])
    return request


def _mutate(
    host: Path,
    iq_path: Path | None,
    actor: Account,
    key: str | None,
    payload: dict[str, object],
) -> dict[str, object]:
    action = payload.get("action")
    allowed = connectors._ACTIONS if key is not None else _ACTIONS
    if type(action) is not str or action not in allowed:
        raise connectors.ConnectorError(400, "invalid_action")
    if key is None:
        request = _mutation_request(actor, payload.get("connectorId"), action, payload)
        with closing(open_host_private(host)) as db:
            return _ACTIONS[action](db, **request)
    reason = payload.get("reason")
    if type(reason) is not str or not reason.strip():
        raise connectors.ConnectorError(400, "reason_required")
    request = _mutation_request(actor, key, "repair", payload)
    if "expectedImpactDigest" in payload:
        digest = payload["expectedImpactDigest"]
        if type(digest) is not str:
            raise connectors.ConnectorError(400, "invalid_request")
        request["expected_impact_digest"] = digest
    with _impact_stores(host, iq_path, "rw") as (db, iq_db):
        request["action"] = action
        request["reason"] = reason
        request["iq"] = iq_db
        return connectors.apply_connector_repair(db, **request)


def _project_policy(raw: object, fields: Collection[str]) -> str:
    if not isinstance(raw, str):
        raise connectors.ConnectorUnavailable()
    try:
        policy = json.loads(raw)
    except json.JSONDecodeError as error:
        raise connectors.ConnectorUnavailable() from error
    if not isinstance(policy, dict):
        raise connectors.ConnectorUnavailable()
    return canonical_json({field: policy[field] for field in fields if field in policy})


def _admin_view(row: connectors.Projection) -> connectors.Projection:
    view = {field: row[field] for field in _ADMIN_VIEW_FIELDS}
    view["rights_json"] = _project_policy(row["rights_json"], connectors._POLICY_KEYS)
    audience = row["audience_json"]
    view["audience_json"] = _project_policy(audience, connectors._AUDIENCE_KEYS)
    return view


def admin_reply(
    url: SplitResult,
    principal: Principal,
    host: Path | None,
    iq_source: Path | iq.Off | None,
    payload: dict[str, object] | None,
) -> http_base.Reply:
    actor = routes_admin_ops._require_admin(principal)
    try:
        connectors._require_admin(actor)
        if host is None:
            raise connectors.ConnectorUnavailable()
        item = _ADMIN_ITEM.fullmatch(url.path)
        key = _segment(item[1], connector=True) if item is not None else None
        if key is not None and isinstance(iq_source, iq.Off):
            raise connectors.ConnectorUnavailable()
        iq_path = iq_source if isinstance(iq_source, Path) else None
        if payload is not None:
            result = _mutate(host, iq_path, actor, key, payload)
        elif key is not None:
            result = _preview(host, iq_path, actor, url, key)
        else:
            with closing(open_host_private(host, read_only=True)) as db:
                rows = connectors.list_connectors_admin(db, actor)
                result = {"connectors": [_admin_view(row) for row in rows]}
    except connectors.ConnectorError as error:
        return _error(error)
    except (OverflowError, UnicodeError):
        return _reply(400, {"error": "invalid_request"})
    except _STORE_ERRORS as error:
        _LOG.warning("Admin connector store unavailable (%s)", type(error).__name__)
        return _reply(503, {"error": "unavailable"})
    return _reply(200, result)


def _observation_dto(item: connector_observations.ConnectorObservation) -> dict[str, object]:
    return {
        "connectorId": item.connector_id,
        "descriptorVersion": item.descriptor_version,
        "observationId": item.observation_id,
        "observationVersion": item.observation_version,
        "fieldId": item.field_id,
        "issuerId": item.issuer_id,
        "period": item.period,
        "valueText": item.value_text,
        "displayText": item.display_text,
        "unit": item.unit,
        "scale": item.scale,
        "currency": item.currency,
        "definition": item.definition,
        "limitations": item.limitations,
        "observationTime": utc_text(item.observation_time),
        "publicationTime": utc_text(item.publication_time) if item.publication_time else None,
        "releaseVintage": utc_text(item.release_vintage) if item.release_vintage else None,
        "ingestionTime": utc_text(item.ingestion_time),
        "timezone": item.timezone,
        "status": item.status,
        "rights": {key: getattr(item.rights, key) for key in connectors._RIGHTS},
    }


def analyst_request(handler: "_SignalReplies", url: SplitResult, routes: "_AppRoutes") -> None:
    if handler.command != "GET":
        raise iq._method_not_allowed("GET")
    actor, host = handler.account, routes.host_private_dir
    if actor is None or not connectors._enabled(actor):
        raise _reply(404, {"error": "unavailable"})
    if routes.preview or host is None or not isinstance(routes.iq, iq.Deps):
        raise _reply(503, {"error": "unavailable"})
    outside = authority_outside(
        routes.iq.accounts, routes.iq.layout.root, host, routes.shared_catalog_dir
    )
    authority = partial(read_authority, outside=outside)
    response: dict[str, object]
    try:
        with closing(open_host_private(host, read_only=True)) as db:
            if match := _OBSERVATION.fullmatch(url.path):
                item = connector_observations.resolve_observation(
                    db,
                    connector_id=_segment(match[1], connector=True),
                    observation_id=_segment(match[2]),
                    actor=actor,
                    authority=authority,
                    outside=outside,
                    now=datetime.now(UTC),
                    requested_use="display",
                )
                response = {"observation": _observation_dto(item)}
            else:
                response = {
                    "connectors": connectors.list_connectors_analyst(
                        db, actor, authority=authority, outside=outside
                    )
                }
    except connectors.ConnectorError as error:
        raise _reply(503 if error.status == 503 else 404, {"error": "unavailable"}) from error
    except _STORE_ERRORS as error:
        _LOG.warning("Analyst connector store unavailable (%s)", type(error).__name__)
        raise _reply(503, {"error": "unavailable"}) from error
    raise _reply(200, response)
