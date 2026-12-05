"""HTTP routes for account-scoped Coverage watchlists."""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import UTC, datetime
from urllib.parse import SplitResult

from deploy_workflow import http_base
from deploy_workflow.accounts.store import Account
from deploy_workflow.accounts.watchlists import (
    Forbidden,
    Missing,
    RevisionConflict,
    WatchlistError,
    WatchlistStore,
)

PREFIX = "/connected/watchlists"
ITEM = re.compile(r"/connected/watchlists/([0-9A-Za-z_-]{1,64})")
MAX_BODY = 64 * 1024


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
        revision, items = store.snapshot_for(account)
        return http_base.Reply(200, {"watchlists": items, "revision": revision})
    if handler.command == "POST":
        body = handler.json_body(MAX_BODY)
        created = _guard(lambda: store.create(account, body, now=_now()))
        return http_base.Reply(201, created)
    raise _method_not_allowed("GET, POST")


def _update(
    handler: http_base.Handler, store: WatchlistStore, account: Account, raw_id: str
) -> http_base.Reply:
    body = handler.json_body(MAX_BODY)
    if not isinstance(body, dict) or type(expected_revision := body.get("revision")) is not int:
        raise _error(400, "invalid_watchlist", "Expected revision must be an integer.")
    payload = {key: value for key, value in body.items() if key != "revision"}
    updated = _guard(
        lambda: store.update(
            account, raw_id, payload, expected_revision=expected_revision, now=_now()
        )
    )
    return http_base.Reply(200, updated)


def _item_reply(
    handler: http_base.Handler, store: WatchlistStore, account: Account, raw_id: str
) -> http_base.Reply:
    if not raw_id or "/" in raw_id:
        raise http_base.refuse(404, "Watchlist not found.")
    if handler.command not in ("GET", "PUT", "DELETE"):
        raise _method_not_allowed("GET, PUT, DELETE")
    if not raw_id.isalnum() or len(raw_id) > 64:
        raise http_base.refuse(404, "Watchlist not found.")
    if handler.command == "GET":
        return http_base.Reply(200, _guard(lambda: store.get(account, raw_id)))
    if handler.command == "PUT":
        return _update(handler, store, account, raw_id)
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
        raise http_base.refuse(404, "Watchlists are unavailable here.")
    if account is None or account.disabled:
        raise http_base.refuse(401, "Sign in first.")
    if url.query or url.fragment:
        raise http_base.refuse(400, "Invalid request.")
    if url.path == PREFIX:
        return _collection_reply(handler, store, account)
    return _item_reply(handler, store, account, url.path[len(PREFIX) + 1 :])
