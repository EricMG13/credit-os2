"""HTTP routes for account-scoped Coverage watchlists."""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import SplitResult

from deploy_workflow import http_base
from deploy_workflow.accounts.store import Account
from deploy_workflow.accounts.watchlists import (
    RESPONSE_LIMIT_MESSAGE,
    BudgetExceeded,
    ConfirmTarget,
    Forbidden,
    Missing,
    ResponseTooLarge,
    RevisionConflict,
    SaveInput,
    WatchlistError,
    WatchlistStore,
)
from deploy_workflow.storage_core.external_authority import (
    AUTHORITY_ENV,
    AuthorityUnavailableError,
)

PREFIX = "/connected/watchlists"
ITEM = re.compile(r"/connected/watchlists/([0-9A-Za-z]{1,64})")
MAX_BODY = 64 * 1024
MAX_RESPONSE_BYTES = 4 * 1024 * 1024
_LEGACY_SAVE_CREATE_KEYS = frozenset(
    {"createOperationId", "copiedFromId", "copiedFromRevisionToken", "displayedView"}
)


def is_watchlist_path(path: str) -> bool:
    return path == PREFIX or path.startswith(PREFIX + "/")


def _error(status: int, code: str, message: str) -> http_base.Reply:
    return http_base.Reply(status, {"error": code, "message": message})


def _guard[T](call: Callable[[], T]) -> T:
    try:
        return call()
    except WatchlistError as error:
        raise _error(400, "invalid_watchlist", str(error)) from None
    except Forbidden as error:
        raise _error(403, "forbidden", str(error)) from None
    except Missing as error:
        raise _error(404, "not_found", str(error)) from None
    except RevisionConflict as error:
        raise _error(409, "revision_conflict", str(error)) from None
    except AuthorityUnavailableError as error:
        raise _error(409, "library_unavailable", str(error)) from None
    except BudgetExceeded as error:
        raise _error(409, error.code, str(error)) from None
    except ResponseTooLarge as error:
        raise _error(413, "response_too_large", str(error)) from None


def _body_error(reply: http_base.Reply, invalid_code: str) -> http_base.Reply:
    codes = {400: invalid_code, 411: "length_required", 413: "body_too_large"}
    message = reply.body.get("error") if isinstance(reply.body, dict) else None
    return _error(
        reply.status,
        codes.get(reply.status, "invalid_request"),
        message if isinstance(message, str) else "Invalid request.",
    )


def _read_json(handler: http_base.Handler) -> Any:
    try:
        return handler.json_body(MAX_BODY)
    except http_base.Reply as reply:
        raise _body_error(reply, "invalid_json") from None


def _now() -> datetime:
    return datetime.now(UTC)


def _method_not_allowed(allow: str) -> http_base.Reply:
    return http_base.Reply(
        405, {"error": "method_not_allowed", "message": "Method not allowed."}, {"Allow": allow}
    )


def _collection_reply(
    handler: http_base.Handler, store: WatchlistStore, account: Account
) -> http_base.Reply:
    if handler.command == "GET":
        revision, items = _guard(lambda: store.snapshot_for(account, max_bytes=MAX_RESPONSE_BYTES))
        payload: dict[str, Any] = {"watchlists": items, "revision": revision}
        if AUTHORITY_ENV in os.environ:
            payload["saveAuthority"] = True
        encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        if len(encoded) > MAX_RESPONSE_BYTES:
            raise _error(413, "response_too_large", RESPONSE_LIMIT_MESSAGE)
        headers = {"Content-Type": http_base.JSON, "Cache-Control": "no-store"}
        return http_base.Reply(200, encoded, headers)
    if handler.command == "POST":
        body = _read_json(handler)
        if not isinstance(body, dict):
            raise _error(400, "invalid_watchlist", "Send a JSON object.")
        if AUTHORITY_ENV in os.environ or _LEGACY_SAVE_CREATE_KEYS & body.keys():
            payload, save = _guard(lambda: SaveInput.split(body, create=True))
            created = _guard(lambda: store.create(account, payload, now=_now(), save=save))
            _confirm_save(handler, store, created["id"], save.operation)
            return http_base.Reply(201, created)
        created = _guard(lambda: store.create(account, body, now=_now(), save=None))
        return http_base.Reply(201, created)
    raise _method_not_allowed("GET, POST")


def _update(
    handler: http_base.Handler, store: WatchlistStore, account: Account, raw_id: str
) -> http_base.Reply:
    body = _read_json(handler)
    if not isinstance(body, dict):
        message = (
            "Send a JSON object."
            if AUTHORITY_ENV in os.environ
            else "Expected revision must be an integer."
        )
        raise _error(400, "invalid_watchlist", message)
    if AUTHORITY_ENV in os.environ or "expectedSourceRevision" in body:
        payload, save = _guard(lambda: SaveInput.split(body, create=False))
        updated = _guard(
            lambda: store.update(account, raw_id, payload, expected_revision=save, now=_now())
        )
        _confirm_save(handler, store, raw_id, save.operation)
        return http_base.Reply(200, updated)
    if type(expected_revision := body.get("revision")) is not int:
        raise _error(400, "invalid_watchlist", "Expected revision must be an integer.")
    payload = {key: value for key, value in body.items() if key != "revision"}
    updated = _guard(
        lambda: store.update(
            account, raw_id, payload, expected_revision=expected_revision, now=_now()
        )
    )
    return http_base.Reply(200, updated)


def _confirm_save(handler: http_base.Handler, store: WatchlistStore, key: str, op: str) -> None:
    routes = getattr(handler, "_routes", None)
    folder = getattr(routes, "host_private_dir", None)
    root = getattr(getattr(handler, "_layout", None), "root", None)
    catalog = getattr(routes, "shared_catalog_dir", None)
    outside = (catalog,) if isinstance(catalog, Path) else ()
    target = ConfirmTarget(folder, root, outside)
    store._saves.confirm(store._write, target, key, op)


def _item_reply(
    handler: http_base.Handler, store: WatchlistStore, account: Account, path: str
) -> http_base.Reply:
    segment = path.removeprefix(PREFIX + "/")
    if not segment or "/" in segment:
        raise _error(404, "not_found", "Watchlist not found.")
    if handler.command not in ("GET", "PUT", "DELETE"):
        raise _method_not_allowed("GET, PUT, DELETE")
    match = ITEM.fullmatch(path)
    if match is None:
        raise _error(404, "not_found", "Watchlist not found.")
    raw_id = match[1]
    if handler.command == "GET":
        return http_base.Reply(200, _guard(lambda: store.get(account, raw_id)))
    if handler.command == "PUT":
        return _update(handler, store, account, raw_id)
    if "Content-Length" in handler.headers or "Transfer-Encoding" in handler.headers:
        try:
            handler.sized_body(MAX_BODY)
        except http_base.Reply as reply:
            raise _body_error(reply, "invalid_request") from None
    _guard(lambda: store.delete(account, raw_id))
    return http_base.Reply(200, {"deleted": raw_id})


def reply(
    handler: http_base.Handler,
    url: SplitResult,
    store: WatchlistStore | None,
    account: Account | None,
) -> http_base.Reply | None:
    if not is_watchlist_path(url.path):
        return None
    if store is None:
        raise _error(404, "not_available", "Watchlists are unavailable here.")
    if account is None or account.disabled:
        raise _error(401, "unauthorized", "Sign in first.")
    if url.query or url.fragment:
        raise _error(400, "invalid_request", "Invalid request.")
    if url.path == PREFIX:
        return _collection_reply(handler, store, account)
    if url.path == PREFIX + "/save-capability":
        if handler.command != "POST":
            raise _method_not_allowed("POST")
        return http_base.Reply(200, _guard(lambda: store.save_capability(account)))
    return _item_reply(handler, store, account, url.path)
