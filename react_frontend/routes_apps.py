"""HTTP routes for private, declarative IQ apps."""

import logging
import re
import sqlite3
from contextlib import closing
from dataclasses import asdict
from typing import TYPE_CHECKING, Any, NamedTuple

from deploy_workflow import http_base
from deploy_workflow.iq import app_catalogue, app_store, app_validator, connectors
from deploy_workflow.storage_core.external_authority import read_authority
from deploy_workflow.storage_core.host_private import open_host_private
from deploy_workflow.storage_core.protocols import StoreError

from . import iq, routes_data_sources

if TYPE_CHECKING:
    from . import _AppRoutes, _SignalReplies

_ITEM = re.compile(
    r"/connected/iq/apps/([^/]+)(?:/(versions|rollback-pointer|archive|screen-ref))?"
)
_ID = re.compile(r"[a-z][a-z0-9_-]{0,47}")
_LIMIT = 65536
_METHODS = {
    "catalogue": "GET",
    "validate": "POST",
    "apps": "GET, POST",
    "item": "GET",
    "versions": "GET, POST",
    "rollback-pointer": "POST",
    "archive": "POST",
    "screen-ref": "POST",
}
_EXTRA_FIELDS: dict[str, dict[str, type]] = {
    "apps": {"appId": str, "definition": dict},
    "versions": {"definition": dict},
    "rollback-pointer": {"targetVersion": int},
    "archive": {},
    "screen-ref": {"screenId": str},
}
_LOG = logging.getLogger(__name__)


class _Route(NamedTuple):
    action: str
    segment: str = ""


def _match(path: str) -> _Route | None:
    if path == "/connected/iq/app-catalogue":
        return _Route("catalogue")
    if path == "/connected/iq/apps/validate":
        return _Route("validate")
    if path == "/connected/iq/apps":
        return _Route("apps")
    if match := _ITEM.fullmatch(path):
        return _Route(match[2] or "item", match[1])
    return None


def allow_header(path: str) -> str | None:
    route = _match(path)
    return _METHODS[route.action] if route else None


def _wrong_method(allow: str | None, method: str) -> bool:
    return allow is not None and method not in allow.split(", ")


def skip_session_renewal(path: str, method: str) -> bool:
    return path == "/connected/iq/apps/validate" or _wrong_method(allow_header(path), method)


def defer_session_renewal(path: str, method: str) -> bool:
    route = _match(path)
    if route is None or _wrong_method(_METHODS[route.action], method):
        return False
    return bool(route.segment) or (route.action == "apps" and method == "POST")


def _check_method(allow: str | None, method: str) -> None:
    if allow is not None and _wrong_method(allow, method):
        raise iq._method_not_allowed(allow)


def check_method(path: str, method: str) -> None:
    _check_method(allow_header(path), method)


def _app_id(segment: str) -> str:
    try:
        key = routes_data_sources._segment(segment)
    except connectors.ConnectorNotFound as error:
        raise app_store.AppNotFound() from error
    if not _ID.fullmatch(key) or key == "validate":
        raise app_store.AppNotFound()
    return key


def _body(handler: http_base.Handler) -> dict[str, Any]:
    try:
        return app_validator.parse_app_json(handler.sized_body(_LIMIT))
    except http_base.Reply as error:
        if error.status != 413:
            raise
        raise http_base.refuse(413, "payload_too_large") from None


def _definition_reply(
    handler: http_base.Handler, db: sqlite3.Connection, scope: app_store._Scope
) -> http_base.Reply:
    try:
        definition = _body(handler)
    except app_validator.InvalidAppJsonError as error:
        return http_base.Reply(422, {"valid": False, "refusals": [asdict(error.refusal)]})
    catalogue = app_catalogue.load_app_catalogue(db, **scope)
    result = app_validator.validate_app_definition(definition, catalogue)
    if result.valid:
        success = {
            "valid": True,
            "executionOrder": result.execution_order,
            "dependencyHashes": dict(result.dependency_hashes),
            "capabilityPins": result.capability_pins,
        }
        return http_base.Reply(200, success)
    body: dict[str, object] = {"valid": False, "refusals": [asdict(r) for r in result.refusals]}
    if result.migration_preview:
        body["migrationPreview"] = result.migration_preview[0]
    return http_base.Reply(422, body)


def _app_reply(error: app_store.AppError) -> http_base.Reply:
    body: dict[str, object] = {"error": error.code}
    if isinstance(error, app_store.AppRefused):
        if error.refusals:
            body["refusals"] = [asdict(refusal) for refusal in error.refusals]
        if error.migration_preview:
            body["migrationPreview"] = error.migration_preview[0]
    return http_base.Reply(error.status, body)


def _envelope(handler: http_base.Handler, action: str) -> dict[str, Any]:
    try:
        payload = _body(handler)
    except app_validator.InvalidAppJsonError as error:
        body = {"error": "invalid_json", "refusals": [asdict(error.refusal)]}
        raise http_base.Reply(422, body) from None
    fields: dict[str, type] = {"operationId": str, **_EXTRA_FIELDS[action]}
    if action != "apps":
        fields["expectedRev"] = int
    if payload.keys() != fields.keys() or any(type(payload[k]) is not t for k, t in fields.items()):
        raise app_store.AppRefused("invalid_request")
    return payload


def _write(
    handler: "_SignalReplies",
    routes: "_AppRoutes",
    db: sqlite3.Connection,
    route: _Route,
    scope: app_store._Scope,
) -> http_base.Reply:
    action = route.action
    key = _app_id(route.segment) if route.segment else ""
    if key:
        app_store._owned(db, key, scope["actor"])
    payload = _envelope(handler, action)
    request: app_store._Write = {
        **scope,
        "operation_id": payload["operationId"],
        "expected_rev": payload.get("expectedRev", 0),
    }
    if action == "apps":
        result = app_store.create_app(
            db, payload["appId"], definition=payload["definition"], **request
        )
    elif action == "versions":
        result = app_store.save_app_version(db, key, definition=payload["definition"], **request)
    elif action == "rollback-pointer":
        target = payload["targetVersion"]
        result = app_store.rollback_app_pointer(db, key, target_version=target, **request)
    elif action == "archive":
        result = app_store.archive_app(db, key, **request)
    else:
        if routes.screens is None:
            raise app_store.AppUnavailable()
        result = app_store.project_screen_app_ref(
            db, routes.screens, key, screen_id=payload["screenId"], **request
        )
        public = ("appId", "version", "rev", "status", "replayed", "screenId", "refToken")
        result = {key: result[key] for key in public}
    new_version = action in {"apps", "versions"} and not result["replayed"]
    return http_base.Reply(201 if new_version else 200, result)


def _read(db: sqlite3.Connection, route: _Route, scope: app_store._Scope) -> dict[str, object]:
    if route.action == "catalogue":
        catalogue = app_catalogue.load_app_catalogue(db, **scope)
        return app_catalogue.public_catalogue_projection(catalogue)
    if route.action == "apps":
        return {"apps": app_store.list_apps(db, **scope)}
    key = _app_id(route.segment)
    if route.action == "versions":
        return {"versions": app_store.list_app_versions(db, key, **scope)}
    return app_store.get_app(db, key, **scope)


def request(handler: "_SignalReplies", path: str, routes: "_AppRoutes") -> None:
    if (route := _match(path)) is None:
        return
    _check_method(_METHODS[route.action], handler.command)
    actor = handler.account
    if actor is None or actor.disabled is not False:
        raise http_base.refuse(404, "unavailable")
    host = routes.host_private_dir
    if host is None or routes.preview or (route.action == "screen-ref" and routes.screens is None):
        raise http_base.refuse(503, "unavailable")
    root = handler._layout.root
    outside = routes_data_sources.authority_outside(
        handler.accounts, root, host, routes.shared_catalog_dir
    )
    try:
        authority = read_authority(outside=outside)
        scope: app_store._Scope = {"actor": actor, "authority": authority, "now": authority.now}
        with closing(open_host_private(host, shared_root=root, read_only=True)) as db:
            if not connectors._enabled(actor):
                raise app_store.AppNotFound() if route.segment else app_store.AppForbidden()
            if route.action == "validate":
                raise _definition_reply(handler, db, scope)
            if handler.command == "GET":
                raise http_base.Reply(200, _read(db, route, scope))
        with closing(open_host_private(host, shared_root=root, read_only=False)) as db:
            raise _write(handler, routes, db, route, scope)
    except app_store.AppError as error:
        raise _app_reply(error) from None
    except (StoreError, sqlite3.Error, OSError) as error:
        _LOG.warning("IQ app store unavailable (%s)", type(error).__name__)
        raise http_base.refuse(503, "unavailable") from None
