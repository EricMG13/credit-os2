"""Host handlers for authenticated Admin analytics, identity review, and store health."""

import logging
import sqlite3
from collections.abc import Callable, Mapping
from contextlib import closing
from datetime import UTC, datetime

from deploy_workflow import http_base
from deploy_workflow.accounts.store import LOCAL_IDENTITY_KEY, Account
from deploy_workflow.storage_core.analytics_proj import InvalidMetricTimestamp, summarize_operations
from deploy_workflow.storage_core.identity import (
    VerifiedInstrument,
    batch_approve_exact_figi,
    list_unmatched_candidates,
)
from deploy_workflow.storage_core.protocols import StoreError

from .coverage_engine.authz import Principal

_LOG = logging.getLogger(__name__)
_MAX_APPROVAL_BODY = 16 * 1024
_SQLITE_MAX_ID = (1 << 63) - 1
_STORES = (
    "accounts.db",
    "watchlists.db",
    "screens.db",
    "iq.db",
    "host_private.db",
    "library.db",
    "market.sqlite",
    "signal.db",
    "shared_catalog.db",
)


def _require_admin(principal: Principal) -> Account:
    account = principal.account
    if (
        principal.mode != "account"
        or principal.background
        or account is None
        or account.disabled
        or account.identity_key == LOCAL_IDENTITY_KEY
    ):
        raise http_base.refuse(403, "auth_required")
    if account.profile_type != "admin":
        raise http_base.refuse(403, "forbidden")
    return account


def handle_admin_analytics_get(
    principal: Principal,
    *,
    open_private: Callable[[], sqlite3.Connection],
    since_iso: str | None = None,
) -> http_base.Reply:
    """GET /admin/api/analytics using a host-private read connection."""
    _require_admin(principal)
    try:
        with closing(open_private()) as conn:
            return http_base.Reply(200, summarize_operations(conn, since_iso=since_iso))
    except InvalidMetricTimestamp as error:
        raise http_base.refuse(400, "invalid_since") from error


def handle_admin_match_queue_get(
    principal: Principal, *, open_catalog: Callable[[], sqlite3.Connection]
) -> http_base.Reply:
    """GET /admin/api/data/unmatched using a shared-catalog read connection."""
    _require_admin(principal)
    with closing(open_catalog()) as conn:
        return http_base.Reply(200, {"candidates": list_unmatched_candidates(conn)})


def _approval_input(body: object) -> tuple[list[int], str]:
    if not isinstance(body, dict) or body.keys() != {"candidate_ids", "reason"}:
        raise http_base.refuse(400, "invalid_figi_approval")
    ids, reason = body["candidate_ids"], body["reason"]
    if not isinstance(ids, list) or not ids or not isinstance(reason, str) or not reason.strip():
        raise http_base.refuse(400, "invalid_figi_approval")
    for candidate_id in ids:
        if (
            not isinstance(candidate_id, int)
            or isinstance(candidate_id, bool)
            or not 1 <= candidate_id <= _SQLITE_MAX_ID
        ):
            raise http_base.refuse(400, "invalid_figi_approval")
    return ids, reason.strip()


def handle_admin_match_batch_approve_post(
    principal: Principal,
    read_json: Callable[[int], object],
    *,
    open_catalog: Callable[[], sqlite3.Connection],
    open_private: Callable[[], sqlite3.Connection],
    verified_instruments: Mapping[str, VerifiedInstrument] | None = None,
) -> http_base.Reply:
    """POST /admin/api/data/batch-approve-figi after the HTTP base's origin check."""
    account = _require_admin(principal)
    ids, reason = _approval_input(read_json(_MAX_APPROVAL_BODY))
    with closing(open_catalog()) as catalog, closing(open_private()) as private:
        result = batch_approve_exact_figi(
            catalog,
            private,
            ids,
            actor_id=account.id,
            reason=reason,
            now_iso=datetime.now(UTC).isoformat(),
            verified_instruments=verified_instruments or {},
        )
    return http_base.Reply(200, result)


def _store_status(store: str, probe: Callable[[], bool] | None) -> str:
    if probe is None:
        return "not_configured"
    try:
        return "healthy" if probe() else "unavailable"
    except (StoreError, sqlite3.Error, OSError, ValueError):
        _LOG.warning("Admin health probe failed for %s", store)
        return "unavailable"


def handle_admin_maintenance_status_get(
    principal: Principal, *, store_probes: Mapping[str, Callable[[], bool]]
) -> http_base.Reply:
    """GET /admin/api/maintenance/status using each store owner's read-only probe."""
    _require_admin(principal)
    return http_base.Reply(
        200, {"stores": {store: _store_status(store, store_probes.get(store)) for store in _STORES}}
    )
