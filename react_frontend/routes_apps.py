"""HTTP routes for private, declarative IQ apps."""

import hmac
import logging
import re
import secrets
import sqlite3
from contextlib import closing
from dataclasses import asdict
from typing import TYPE_CHECKING, Any, NamedTuple, cast

from deploy_workflow import http_base
from deploy_workflow.iq import (
    app_catalogue,
    app_preview,
    app_sharing,
    app_store,
    app_templates,
    app_trial,
    app_validator,
    claims_policy,
    connectors,
)
from deploy_workflow.storage_core.external_authority import read_authority
from deploy_workflow.storage_core.host_private import open_host_private
from deploy_workflow.storage_core.protocols import StoreError

from . import iq, routes_data_sources

if TYPE_CHECKING:
    from pathlib import Path

    from . import _AppRoutes, _SignalReplies

_ITEM = re.compile(
    r"/connected/iq/apps/([^/]+)(?:/(versions|rollback-pointer|archive|screen-ref|shares|clone))?"
)
_SHARE_REVOKE = re.compile(r"/connected/iq/apps/([^/]+)/shares/([^/]+)/revoke")
_TEMPLATE_INSTANTIATE = re.compile(r"/connected/iq/app-templates/([^/]+)/instantiate")
_ID = re.compile(r"[a-z][a-z0-9_-]{0,47}")
_RESERVED = frozenset({"validate", "preview", "trial-grid"})
_READ_ONLY_POST = {
    "/connected/iq/apps/validate": "validate",
    "/connected/iq/apps/preview": "preview",
    "/connected/iq/apps/trial-grid": "trial-grid",
}
_COLLECTIONS = {
    "/connected/iq/app-catalogue": "catalogue",
    "/connected/iq/apps": "apps",
    "/connected/iq/app-templates": "templates",
    **_READ_ONLY_POST,
}
_TRIAL_SECRET = secrets.token_bytes(32)
_LIMIT = app_trial.TRIAL_REQUEST_LIMIT
_SHARING_WRITES = {"shares", "share-revoke", "clone"}
_METHODS = {
    "catalogue": "GET",
    "templates": "GET",
    "instantiate-template": "POST",
    "validate": "POST",
    "preview": "POST",
    "trial-grid": "POST",
    "apps": "GET, POST",
    "item": "GET",
    "versions": "GET, POST",
    "rollback-pointer": "POST",
    "archive": "POST",
    "screen-ref": "POST",
    "shares": "GET, POST",
    "share-revoke": "POST",
    "clone": "POST",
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
    share_segment: str = ""


def _match(path: str) -> _Route | None:
    if action := _COLLECTIONS.get(path):
        return _Route(action)
    if match := _TEMPLATE_INSTANTIATE.fullmatch(path):
        return _Route("instantiate-template", match[1])
    if match := _ITEM.fullmatch(path):
        return _Route(match[2] or "item", match[1])
    if match := _SHARE_REVOKE.fullmatch(path):
        return _Route("share-revoke", match[1], match[2])
    return None


def allow_header(path: str) -> str | None:
    route = _match(path)
    return _METHODS[route.action] if route else None


def _wrong_method(allow: str | None, method: str) -> bool:
    return allow is not None and method not in allow.split(", ")


def skip_session_renewal(path: str, method: str) -> bool:
    return path in _READ_ONLY_POST or _wrong_method(allow_header(path), method)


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


def _segment(segment: str) -> str:
    try:
        return routes_data_sources._segment(segment)
    except connectors.ConnectorNotFound as error:
        raise app_store.AppNotFound() from error


def _app_id(segment: str) -> str:
    key = _segment(segment)
    if not _ID.fullmatch(key) or key in _RESERVED:
        raise app_store.AppNotFound()
    return key


def _body(handler: http_base.Handler, *, allow_empty: bool = False) -> dict[str, Any]:
    if (
        allow_empty
        and "Content-Length" not in handler.headers
        and "Transfer-Encoding" not in handler.headers
    ):
        return {}
    try:
        raw = handler.sized_body(_LIMIT)
    except http_base.Reply as error:
        if error.status != 413:
            raise
        raise http_base.refuse(413, "payload_too_large") from None
    return {} if allow_empty and not raw else app_validator.parse_app_json(raw)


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
    if isinstance(error, app_templates.TemplateMethodHeld):
        body["safeAlternative"] = error.safe_alternative
    if isinstance(error, app_store.AppRefused):
        if error.refusals:
            body["refusals"] = [asdict(refusal) for refusal in error.refusals]
        if error.migration_preview:
            body["migrationPreview"] = error.migration_preview[0]
    return http_base.Reply(error.status, body)


def _json_body(handler: http_base.Handler, *, allow_empty: bool = False) -> dict[str, Any]:
    try:
        return _body(handler, allow_empty=allow_empty)
    except app_validator.InvalidAppJsonError as error:
        body = {"error": "invalid_json", "refusals": [asdict(error.refusal)]}
        raise http_base.Reply(422, body) from None


def _require_fields(payload: dict[str, Any], fields: dict[str, type]) -> None:
    if payload.keys() != fields.keys() or any(type(payload[k]) is not t for k, t in fields.items()):
        raise app_store.AppRefused("invalid_request")


def _envelope(handler: http_base.Handler, action: str) -> dict[str, Any]:
    payload = _json_body(handler)
    fields: dict[str, type] = {"operationId": str, **_EXTRA_FIELDS[action]}
    if action != "apps":
        fields["expectedRev"] = int
    _require_fields(payload, fields)
    return payload


def _preview_envelope(handler: http_base.Handler) -> dict[str, Any]:
    payload = _json_body(handler)
    pins = payload.keys() & {"expectedVersion", "expectedRev"}
    if (
        payload.keys() - {"appId", "definition", "bindings", "simulateRestricted"} - pins
        or "bindings" not in payload
        or ("appId" in payload) == ("definition" in payload)
        or ("appId" in payload and not isinstance(payload["appId"], str))
        or ("definition" in payload and not isinstance(payload["definition"], dict))
        or not isinstance(payload.get("simulateRestricted", False), bool)
        or (pins and "appId" not in payload)
        or any(type(payload[key]) is not int for key in pins)
    ):
        raise app_store.AppRefused("invalid_request")
    # Closed bindings are part of the 422 envelope, before 404/403 access checks.
    app_preview._bindings(payload["bindings"])
    return payload


def _preview_reply(
    handler: "_SignalReplies", db: sqlite3.Connection, scope: app_store._Scope
) -> http_base.Reply:
    payload = _preview_envelope(handler)
    result = app_preview.preview_app(
        db,
        app_id=payload.get("appId"),
        definition=payload.get("definition"),
        bindings=payload["bindings"],
        simulate_restricted=payload.get("simulateRestricted", False),
        accounts_dir=handler.accounts,
        expected_version=payload.get("expectedVersion"),
        expected_rev=payload.get("expectedRev"),
        **scope,
    )
    return http_base.Reply(200, result)


def _trial_reply(
    handler: http_base.Handler, db: sqlite3.Connection, host: "Path", scope: app_store._Scope
) -> http_base.Reply:
    payload = _json_body(handler)
    if (
        payload.keys() - {"definition", "documents", "priorCells", "trialConfirmed", "trialReceipt"}
        or not isinstance(payload.get("definition"), dict)
        or not isinstance(payload.get("documents"), list)
        or not isinstance(payload.get("priorCells"), dict | None)
        or not isinstance(payload.get("trialConfirmed", False), bool)
        or not isinstance(payload.get("trialReceipt"), str | None)
    ):
        raise app_store.AppRefused("invalid_request")
    key = hmac.digest(_TRIAL_SECRET, str(host.resolve()).encode("utf-8"), "sha256")
    result = app_trial.evaluate_trial_grid(
        db,
        definition=payload["definition"],
        documents=payload["documents"],
        prior_cells=payload.get("priorCells"),
        trial_confirmed=payload.get("trialConfirmed", False),
        trial_receipt=payload.get("trialReceipt"),
        hmac_key=key,
        **scope,
    )
    return http_base.Reply(200, result)


def _instantiate_template(
    handler: http_base.Handler, db: sqlite3.Connection, template_id: str, scope: app_store._Scope
) -> http_base.Reply:
    try:
        payload = _body(handler)
    except app_validator.InvalidAppJsonError:
        raise app_store.AppRefused("invalid_request") from None
    optional = {"title", "purpose", "suggestedText"}
    if (
        payload.keys() - (optional | {"appId", "operationId"})
        or not isinstance(payload.get("appId"), str)
        or not isinstance(payload.get("operationId"), str)
        or any(not isinstance(payload.get(key), str | None) for key in optional)
    ):
        raise app_store.AppRefused("invalid_request")
    result = app_templates.instantiate_template(
        db,
        template_id,
        app_id=payload["appId"],
        operation_id=payload["operationId"],
        title=payload.get("title"),
        purpose=payload.get("purpose"),
        suggested_text=payload.get("suggestedText"),
        **scope,
    )
    receipt = cast("dict[str, object]", result["app"])
    return http_base.Reply(200 if receipt["replayed"] else 201, result)


def _write(
    handler: "_SignalReplies",
    routes: "_AppRoutes",
    db: sqlite3.Connection,
    route: _Route,
    scope: app_store._Scope,
) -> http_base.Reply:
    action, key = route.action, route.segment
    if action == "instantiate-template":
        return _instantiate_template(handler, db, key, scope)
    if action in _SHARING_WRITES:
        return _sharing_write(handler, db, route, scope)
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


def _post_share(
    handler: "_SignalReplies", db: sqlite3.Connection, key: str, scope: app_store._Scope
) -> http_base.Reply:
    payload = _json_body(handler)
    confirming = "shareId" in payload
    fields: dict[str, type] = {"expectedRosterRev": int}
    if confirming:
        fields |= {"shareId": str, "targetVersion": int}
    else:
        fields |= {"recipientId": int, "deskId": str}
    if not confirming and "grantedVersion" in payload:
        fields["grantedVersion"] = int
    _require_fields(payload, fields)
    grant: app_sharing._GrantScope = {
        **scope,
        "recipients": None,
        "expected_roster_rev": payload["expectedRosterRev"],
        "accounts_dir": handler.accounts,
        "sharing_enabled": claims_policy.SHIPPED_V2.approved,
    }
    if confirming:
        result = app_sharing.confirm_share_version(
            db, key, share_id=payload["shareId"], target_version=payload["targetVersion"], **grant
        )
        return http_base.Reply(200, result)
    result = app_sharing.share_app(
        db,
        key,
        recipient_id=payload["recipientId"],
        desk_id=payload["deskId"],
        granted_version=payload.get("grantedVersion"),
        **grant,
    )
    return http_base.Reply(201, result)


def _check_sharing_access(
    db: sqlite3.Connection, route: _Route, scope: app_store._Scope, accounts_dir: "Path | None"
) -> None:
    if route.action == "clone":
        app_sharing.open_shared_or_owned_app(db, route.segment, accounts_dir=accounts_dir, **scope)
        return
    app_store._owned(db, route.segment, scope["actor"])
    if route.action == "shares" and claims_policy.SHIPPED_V2.approved is not True:
        raise app_store.AppConflict("sharing_held_pending_d04a")


def _sharing_write(
    handler: "_SignalReplies", db: sqlite3.Connection, route: _Route, scope: app_store._Scope
) -> http_base.Reply:
    key = route.segment
    if route.action == "clone":
        payload = _json_body(handler)
        _require_fields(payload, {"newAppId": str, "operationId": str})
        result = app_sharing.clone_app(
            db,
            key,
            new_app_id=payload["newAppId"],
            operation_id=payload["operationId"],
            accounts_dir=handler.accounts,
            **scope,
        )
        return http_base.Reply(200 if result["replayed"] else 201, result)
    if route.action == "shares":
        return _post_share(handler, db, key, scope)
    share_id = _segment(route.share_segment)
    if _json_body(handler, allow_empty=True):
        raise app_store.AppRefused("invalid_request")
    result = app_sharing.revoke_app_share(db, key, share_id=share_id, **scope)
    return http_base.Reply(200, result)


def _read(
    db: sqlite3.Connection, route: _Route, scope: app_store._Scope, accounts_dir: "Path | None"
) -> dict[str, object]:
    if route.action == "catalogue":
        catalogue = app_catalogue.load_app_catalogue(db, **scope)
        return app_catalogue.public_catalogue_projection(catalogue)
    if route.action == "apps":
        return {"apps": app_sharing.list_accessible_apps(db, accounts_dir=accounts_dir, **scope)}
    if route.action == "templates":
        return app_templates.list_templates(db, **scope)
    key = _app_id(route.segment)
    if route.action == "versions":
        return {"versions": app_store.list_app_versions(db, key, **scope)}
    if route.action == "shares":
        return {"shares": app_sharing.list_app_shares(db, key, **scope)}
    return app_sharing.open_shared_or_owned_app(db, key, accounts_dir=accounts_dir, **scope)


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
            if route.action == "preview":
                raise _preview_reply(handler, db, scope)
            if route.action == "trial-grid":
                raise _trial_reply(handler, db, host, scope)
            if not connectors._enabled(actor):
                raise app_store.AppNotFound() if route.segment else app_store.AppForbidden()
            if route.action == "validate":
                raise _definition_reply(handler, db, scope)
            if handler.command == "GET":
                raise http_base.Reply(200, _read(db, route, scope, handler.accounts))
            if route.segment:
                decode = _segment if route.action == "instantiate-template" else _app_id
                route = route._replace(segment=decode(route.segment))
            if route.action in _SHARING_WRITES:
                _check_sharing_access(db, route, scope, handler.accounts)
        with closing(open_host_private(host, shared_root=root, read_only=False)) as db:
            raise _write(handler, routes, db, route, scope)
    except app_store.AppError as error:
        raise _app_reply(error) from None
    except (StoreError, sqlite3.Error, OSError) as error:
        _LOG.warning("IQ app store unavailable (%s)", type(error).__name__)
        raise http_base.refuse(503, "unavailable") from None
