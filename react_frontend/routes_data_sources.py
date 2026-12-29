"""Admin connector operations and the analyst's rights-filtered source picker."""

import logging
import os
import re
import sqlite3
from contextlib import closing, nullcontext
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import SplitResult, parse_qs, unquote

from deploy_workflow import http_base
from deploy_workflow.accounts.store import Account, utc_text
from deploy_workflow.accounts.store import StoreError as AccountStoreError
from deploy_workflow.iq import connector_observations, connectors, install
from deploy_workflow.storage_core.external_authority import read_authority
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
_ACTIONS = {
    "register": connectors.register_connector,
    "validate": connectors.validate_connector,
    "approve": connectors.approve_connector,
    "suspend": connectors.suspend_connector,
    "retire": connectors.retire_connector,
}
_STORE_ERRORS = (StoreError, AccountStoreError, sqlite3.Error, OSError)
_LOG = logging.getLogger(__name__)


def admin_allow(path: str) -> str | None:
    if path == ADMIN_PATH:
        return "GET, POST"
    if item := _ADMIN_ITEM.fullmatch(path):
        return "GET" if item[2] == "impact-preview" else "POST"
    return None


def is_impact_preview(path: str) -> bool:
    item = _ADMIN_ITEM.fullmatch(path)
    return item is not None and item[2] == "impact-preview"


def is_analyst_path(path: str) -> bool:
    return path == _ANALYST_PATH or _OBSERVATION.fullmatch(path) is not None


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


def _preview(host: Path, iq_path: Path | None, url: SplitResult, key: str) -> dict[str, object]:
    actions = parse_qs(url.query, keep_blank_values=True).get("action", [])
    if len(actions) != 1 or actions[0] not in connectors._ACTIONS:
        raise connectors.ConnectorError(400, "invalid_action")
    iq_context = install.connect(iq_path, "ro") if iq_path is not None else nullcontext()
    with iq_context as iq, closing(open_host_private(host, read_only=True)) as db:
        return connectors.preview_connector_impact(db, connector_id=key, action=actions[0], iq=iq)


def _objects(value: object) -> tuple[dict[str, Any], ...]:
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise connectors.ConnectorError(400, "invalid_request")
    return tuple(value)


def _mutation_request(
    actor: Account, key: object, action: str, payload: dict[str, object]
) -> connectors._Request:
    revision, operation = payload.get("expectedRev"), payload.get("operationId")
    if type(revision) is not int or type(operation) is not str or type(key) is not str:
        raise connectors.ConnectorError(400, "invalid_request")
    request: connectors._Request = {
        "actor": actor,
        "connector_id": key,
        "expected_rev": revision,
        "operation_id": operation,
        "now": datetime.now(UTC),
    }
    if action == "register":
        if not _CONNECTOR_ID.fullmatch(key):
            raise connectors.ConnectorRefused("invalid_connector_id")
        definition = payload.get("definition")
        if not isinstance(definition, dict):
            raise connectors.ConnectorError(400, "invalid_request")
        if "fields" in definition:
            _objects(definition["fields"])
        request["definition"] = definition
    if action == "validate":
        request["checks"] = _objects(payload.get("checks", []))
    if action == "approve" and "targetVersion" in payload:
        target = payload["targetVersion"]
        if type(target) is not int:
            raise connectors.ConnectorError(400, "invalid_request")
        request["target_version"] = target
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
    with (
        install.connect(iq_path) if iq_path is not None else nullcontext() as iq_db,
        closing(open_host_private(host)) as db,
    ):
        request["action"] = action
        request["reason"] = reason
        request["iq"] = iq_db
        return connectors.apply_connector_repair(db, **request)


def admin_reply(
    url: SplitResult,
    principal: Principal,
    host: Path | None,
    iq_path: Path | None,
    payload: dict[str, object] | None,
) -> http_base.Reply:
    actor = routes_admin_ops._require_admin(principal)
    try:
        connectors._require_admin(actor)
        if host is None:
            raise connectors.ConnectorUnavailable()
        item = _ADMIN_ITEM.fullmatch(url.path)
        key = _segment(item[1], connector=True) if item is not None else None
        existing_iq = iq_path if iq_path is not None and os.path.lexists(iq_path) else None
        if payload is not None:
            result = _mutate(host, existing_iq, actor, key, payload)
        elif key is not None:
            result = _preview(host, existing_iq, url, key)
        else:
            with closing(open_host_private(host, read_only=True)) as db:
                result = {"connectors": connectors.list_connectors_admin(db, actor)}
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
    outside = (routes.iq.accounts, routes.iq.layout.root, host)
    if routes.shared_catalog_dir is not None:
        outside += (routes.shared_catalog_dir,)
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
                    now=datetime.now(UTC),
                    requested_use="display",
                )
                response = {"observation": _observation_dto(item)}
            else:
                suspended = authority().suspended_connectors
                views = connectors.list_connectors_analyst(db, actor)
                response = {"connectors": [r for r in views if r["connectorId"] not in suspended]}
    except connectors.ConnectorError as error:
        raise _reply(503 if error.status == 503 else 404, {"error": "unavailable"}) from error
    except _STORE_ERRORS as error:
        _LOG.warning("Analyst connector store unavailable (%s)", type(error).__name__)
        raise _reply(503, {"error": "unavailable"}) from error
    raise _reply(200, response)
