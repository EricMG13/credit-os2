"""Account endpoints and the existing run activity projection."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any
from urllib.parse import SplitResult

from deploy_vii.live.schema import too_deep
from deploy_workflow import http_base
from deploy_workflow.accounts import store as account_store
from deploy_workflow.accounts.cost_visibility import without_costs
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.run_start import service

from . import run_activity

_RUN_ACTIVITY_JS = "window.RUN_ACTIVITY="
_ACTIVITY_SUFFIXES = frozenset({";window.onRunActivity&&window.onRunActivity();", ";", ""})
_SAFE_ACTIVITY_REASONS = frozenset({run_activity._CAPPED, *run_activity._STOPS.values()})


def _reject_json_constant(constant: str) -> Any:
    raise ValueError(f"invalid JSON constant {constant}")


def _sanitize_activity_row(row: Any) -> dict[str, Any] | None:
    """The row without cost keys and cap reasons; ``None`` for a row that is not an object, which
    fails closed (the caller drops it) because nothing in it can be checked."""
    if not isinstance(row, dict):
        logging.getLogger("react_frontend").warning("non-object activity row dropped fail-closed")
        return None
    clean = without_costs(row)
    reason = clean.get("reason")
    if isinstance(reason, str) and reason not in _SAFE_ACTIVITY_REASONS:
        clean["reason"] = service.visible_cost_error(reason)
    return clean


def _sanitized_rows(rows: Any) -> list[dict[str, Any]]:
    """The rows, cleaned; anything but a list gives none, and non-object rows are dropped."""
    if not isinstance(rows, list):
        logging.getLogger("react_frontend").warning("non-list activity rows dropped fail-closed")
        return []
    return [row for row in map(_sanitize_activity_row, rows) if row is not None]


def _strip_activity_js_payload(raw: bytes) -> bytes | None:
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as error:
        logging.getLogger("react_frontend").warning("activity.js decode failed: %s", error)
        return None
    if not text.startswith(_RUN_ACTIVITY_JS) or too_deep(text):
        return None
    try:
        payload, end = json.JSONDecoder(parse_constant=_reject_json_constant).raw_decode(
            text, len(_RUN_ACTIVITY_JS)
        )
    except (ValueError, RecursionError) as error:
        logging.getLogger("react_frontend").warning("activity.js JSON parse failed: %s", error)
        return None
    suffix = text[end:]
    if not isinstance(payload, dict) or suffix.rstrip() not in _ACTIVITY_SUFFIXES:
        return None
    clean = without_costs(payload)
    if isinstance(payload.get("held"), str):
        clean["held"] = payload["held"]
    if "runs" in clean:
        rows = clean["runs"]
        if not isinstance(rows, list):
            logging.getLogger("react_frontend").warning(
                "non-list activity.js runs emptied fail-closed"
            )
            rows = []
        clean["runs"] = [row for row in map(_sanitize_activity_row, rows) if row is not None]
    try:
        encoded = json.dumps(clean, ensure_ascii=True, allow_nan=False).replace("<", "\\u003c")
    except (ValueError, RecursionError) as error:
        logging.getLogger("react_frontend").warning("activity.js JSON encode failed: %s", error)
        return None
    return f"{_RUN_ACTIVITY_JS}{encoded}{suffix}".encode()


def _sanitized_activity_js(reply: http_base.Reply) -> http_base.Reply:
    """Serve /activity.js with cost keys stripped, failing closed on non-standard payloads."""
    body = _strip_activity_js_payload(reply.body) if isinstance(reply.body, bytes) else None
    if body is None:
        logging.getLogger("react_frontend").warning(
            "non-standard activity.js sanitized fail-closed"
        )
        body = b'window.RUN_ACTIVITY={"runs":[]};\n'
    return http_base.Reply(reply.status, body, reply.headers)


def _activity_reply(layout: Layout, run_id: str | None, show_costs: bool) -> http_base.Reply:
    """One run by its ID, or the runs in progress; replies strip cost figures and cap reasons."""
    if not run_id:
        listed = run_activity.listing(layout)
        if show_costs:
            return listed
        if not isinstance(listed.body, dict):
            logging.getLogger("react_frontend").warning(
                "non-object activity listing emptied fail-closed"
            )
            return http_base.Reply(listed.status, {"runs": [], "ended": []}, listed.headers)
        body = {
            **listed.body,
            "runs": _sanitized_rows(listed.body.get("runs", [])),
            "ended": _sanitized_rows(listed.body.get("ended", [])),
        }
        return http_base.Reply(listed.status, body, listed.headers)
    one = run_activity.reply(layout, run_id)
    if show_costs:
        return one
    return http_base.Reply(one.status, _sanitize_activity_row(one.body) or {}, one.headers)


def _auth_me(
    accounts: Path | None,
    url: SplitResult,
    account: account_store.Account | None,
    *,
    local: bool = False,
) -> None:
    """Where sign-in is on, answer ``GET /auth/me``: the signed-in account, or none."""
    _auth_me_get(accounts, url, account, local=local)


def _auth_me_get(
    accounts: Path | None,
    url: SplitResult,
    account: account_store.Account | None,
    *,
    local: bool,
) -> None:
    if accounts is None or url.path != "/auth/me":
        return
    headers = {} if local else {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}
    if not local and (url.query or url.fragment):
        raise http_base.Reply(400, {"error": "invalid account request"}, headers)
    shown: dict[str, Any] | None = None
    if account is not None:
        shown = {
            "id": account.id,
            "display_name": account.display_name,
            "profile_type": account.profile_type,
        }
        if local:
            shown["local"] = True
    raise http_base.Reply(200, {"account": shown}, headers)


def _only_get(accounts: Path | None, path: str) -> None:
    """``/auth/me`` answers GET only (reached with a session; the gate refused the rest)."""
    if accounts is not None and path == "/auth/me":
        raise http_base.Reply(405, {"error": "method not allowed"}, {"Allow": "GET"})


def _run_access(
    accounts: Path | None, account: account_store.Account | None
) -> dict[str, Any] | None:
    """The per-request runner role and display name, only when account sign-in is enabled."""
    if accounts is None:
        return None
    can_prepare = account is not None and account.profile_type in service.PREPARERS
    name = account_store.effective_analyst_name(account) if can_prepare and account else None
    return {"can_prepare": can_prepare, "analyst_name": name}
