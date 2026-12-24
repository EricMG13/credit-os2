"""Host handlers for authenticated Admin analytics, identity review, and store health."""

import json
import logging
import re
import sqlite3
import threading
from collections.abc import Callable, Mapping
from contextlib import closing
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal
from uuid import uuid4

from deploy_workflow import http_base
from deploy_workflow.accounts.store import LOCAL_IDENTITY_KEY, Account
from deploy_workflow.storage_core import _check_database_paths, _checked_local_folder
from deploy_workflow.storage_core.analytics_proj import InvalidMetricTimestamp, summarize_operations
from deploy_workflow.storage_core.host_private import HOST_PRIVATE_FILE, open_host_private
from deploy_workflow.storage_core.identity import (
    VerifiedInstrument,
    batch_approve_exact_figi,
    list_unmatched_candidates,
)
from deploy_workflow.storage_core.protocols import StoreError

from .coverage_engine.authz import Principal

_LOG = logging.getLogger(__name__)
_MAINTENANCE_LOCK = threading.Lock()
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
_STORE_STATUSES = {"healthy", "unavailable", "not_configured", "degraded"}
_FORBIDDEN_COPY = re.compile(
    r"usd|spend|spent|\$|\b(?:caps?|costs?|pric(?:es?|ing)|budgets?|charg(?:es?|ed))\b",
    re.IGNORECASE,
)
_DRILL_PATHS = {
    "library.db": "shared/_engine/library/library.db",
    "_engine/market.sqlite": "shared/_engine/market.sqlite",
    "signal.db": "shared/signal/signal.db",
    "shared_catalog.db": "shared/shared_catalog.db",
}
_SQLITE_OPERATIONS = {
    "doctor": "PRAGMA quick_check",
    "integrity-check": "PRAGMA integrity_check",
    "wal-checkpoint": "PRAGMA wal_checkpoint(PASSIVE)",
    "gc": "VACUUM",
}
_Zones = Mapping[str, Path | None]
_AdminResult = tuple[int, dict[str, object]]
_Status = Literal["ok", "degraded", "failed"]


def _admin_error(principal: Principal) -> str | None:
    account = principal.account
    if (
        principal.mode != "account"
        or principal.background
        or account is None
        or account.disabled
        or account.identity_key == LOCAL_IDENTITY_KEY
    ):
        return "auth_required"
    return "forbidden" if account.profile_type != "admin" else None


def _require_admin(principal: Principal) -> Account:
    error, account = _admin_error(principal), principal.account
    if error or account is None:
        raise http_base.refuse(403, error or "auth_required")
    return account


def handle_admin_overview_get(
    principal: Principal,
    *,
    store_statuses: Mapping[str, str],
    release_commit: str,
    release_profile: str,
) -> _AdminResult:
    if error := _admin_error(principal):
        return 403, {"error": error}
    return 200, {
        "release": {
            name: "" if _FORBIDDEN_COPY.search(value) else value
            for name, value in (("commit", release_commit), ("profile", release_profile))
        },
        "stores": [
            {"name": name, "status": status}
            for name, status in store_statuses.items()
            if name in _STORES and status in _STORE_STATUSES
        ],
    }


def handle_admin_analytics_get(
    principal: Principal,
    *,
    open_private: Callable[[], sqlite3.Connection],
    since_iso: str | None = None,
    since: str | None = None,
) -> http_base.Reply:
    """GET /admin/api/analytics using a host-private read connection."""
    _require_admin(principal)
    try:
        with closing(open_private()) as conn:
            cutoff = since if since is not None else since_iso
            return http_base.Reply(200, summarize_operations(conn, since_iso=cutoff))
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


def _store_status(store: str, probe: Callable[[], bool | Literal["degraded"]] | None) -> str:
    if probe is None:
        return "not_configured"
    try:
        result = probe()
        return "degraded" if result == "degraded" else "healthy" if result else "unavailable"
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


def handle_admin_maintenance_jobs_get(
    principal: Principal, *, host_private_dir: Path | None
) -> _AdminResult:
    """Read configured schedules and recorded job receipts from the host-private store."""
    if error := _admin_error(principal):
        return 403, {"error": error}
    try:
        if host_private_dir is None or not (host_private_dir / HOST_PRIVATE_FILE).exists(
            follow_symlinks=False
        ):
            return 200, {"schedule": [], "logs": []}
        with closing(open_host_private(host_private_dir, read_only=True)) as db, db:
            db.execute("BEGIN")
            row = db.execute(
                "SELECT value_json FROM adm_settings WHERE key = 'maintenance.schedule'"
            ).fetchone()
            schedule = [] if row is None else json.loads(row[0])
            if not isinstance(schedule, list):
                raise StoreError("Maintenance schedule must be a list.")
            logs = db.execute(
                """SELECT target, created_at, json_extract(after_json, '$.status'), reason
                   FROM adm_audit_log WHERE action = 'maintenance_job' ORDER BY id DESC LIMIT 100"""
            ).fetchall()
    except (StoreError, OSError, sqlite3.Error, ValueError) as error:
        _LOG.warning("Maintenance history unavailable (%s)", type(error).__name__)
        return 503, {"error": "maintenance_history_unavailable"}
    return 200, {
        "schedule": schedule,
        "logs": [
            {"name": name, "at": at, "status": status, "message": message}
            for name, at, status, message in logs
        ],
    }


def _zone_path(zones: _Zones, name: str) -> Path | None:
    fallback = zones.get("_engine/market.sqlite") if name == "market.sqlite" else None
    return zones.get(name, fallback)


def _run_sqlite_operation(path: Path, action: str) -> bool | Literal["degraded"]:
    path = _checked_local_folder(path.parent) / path.name
    _check_database_paths(path)
    mode = "ro" if action in ("doctor", "integrity-check") else "rw"
    timeout = 5.0 if action == "gc" else 0.25
    with closing(sqlite3.connect(f"{path.as_uri()}?mode={mode}", uri=True, timeout=timeout)) as db:
        if db.execute("SELECT 1 FROM sqlite_schema WHERE type = 'table'").fetchone() is None:
            return False
        rows = db.execute(_SQLITE_OPERATIONS[action]).fetchall()
        if action == "wal-checkpoint":
            ((busy, frames, written),) = rows
            if busy == 0 and frames != written:
                return "degraded"
            return bool(busy == 0)
        return action == "gc" or rows == [("ok",)]


def _maintenance_store_statuses(zones: _Zones, action: str) -> dict[str, str]:
    statuses = {}
    for name in _STORES:
        path = _zone_path(zones, name)
        probe = None if path is None else partial(_run_sqlite_operation, path, action)
        statuses[name] = _store_status(name, probe)
    return statuses


def _maintenance_receipt(status: _Status, message: str, log: str) -> dict[str, object]:
    return {"ok": status != "failed", "status": status, "message": message, "log": log}


def _status_log(statuses: Mapping[str, str]) -> str:
    return "\n".join(f"{name} — {status}" for name, status in statuses.items())


def handle_admin_maintenance_doctor_get(principal: Principal, *, zones: _Zones) -> _AdminResult:
    if error := _admin_error(principal):
        return 403, {"error": error}
    if not _MAINTENANCE_LOCK.acquire(blocking=False):
        return 409, {"error": "maintenance_in_progress"}
    try:
        statuses = _maintenance_store_statuses(zones, "doctor")
    finally:
        _MAINTENANCE_LOCK.release()
    healthy = list(statuses.values()).count("healthy")
    status: _Status = "ok" if healthy == len(_STORES) else "degraded" if healthy else "failed"
    return 200, _maintenance_receipt(
        status, f"{healthy} of {len(_STORES)} stores passed the quick check.", _status_log(statuses)
    )


def _backup_or_restore(action: str, zones: _Zones, backup_dir: Path | None) -> str:
    from tools import backup_stores

    files = {
        "_engine/market.sqlite" if name == "market.sqlite" else name: path
        for name in _STORES
        if (path := _zone_path(zones, name)) is not None
    }
    if action == "backup":
        if backup_dir is None:
            raise StoreError("A backup directory is not configured.")
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        backup_stores.backup(files, backup_dir / f"backup-{stamp}-{uuid4().hex}")
        return "Verified backup of all nine stores."
    private = files.get(HOST_PRIVATE_FILE)
    if private is None:
        raise StoreError("The host-private store is not configured.")
    # Keep restored private copies inside the configured private folder, also on Windows.
    with TemporaryDirectory(prefix="credit-os-restore-", dir=private.parent) as scratch:
        root = Path(scratch)
        if backup_dir is None:
            backup_dir = root / "backup"
            backup_stores.backup(files, backup_dir)
        else:
            folders = (manifest.parent for manifest in backup_dir.glob("backup-*/manifest.json"))
            backup_dir = max(
                (folder for folder in folders if not (folder.is_symlink() or folder.is_junction())),
                default=backup_dir,
            )
        targets = {name: root / _DRILL_PATHS.get(name, f"private/{name}") for name in files}
        backup_stores.restore(backup_dir, targets)
    return "Backup restored and verified in isolated store paths."


def _record_maintenance(
    zones: _Zones, action: str, actor_id: int, status: _Status, message: str
) -> bool:
    path = zones.get(HOST_PRIVATE_FILE)
    if path is None:
        return True
    try:
        if path.name != HOST_PRIVATE_FILE or not path.exists(follow_symlinks=False):
            return False
        catalog = zones.get("shared_catalog.db")
        shared_root = None if catalog is None else catalog.parent
        db = open_host_private(path.parent, shared_root=shared_root, read_only=False)
        with closing(db), db:
            at = datetime.now(UTC).isoformat()
            db.execute(
                "INSERT INTO adm_audit_log "
                "(actor_id, action, target, after_json, reason, created_at) "
                "VALUES (?, 'maintenance_job', ?, ?, ?, ?)",
                (actor_id, action, json.dumps({"status": status}), message, at),
            )
    except (StoreError, OSError, sqlite3.Error) as error:
        _LOG.warning("Could not record maintenance receipt (%s)", type(error).__name__)
        return False
    return True


def _execute_maintenance(
    action: str, zones: _Zones, backup_dir: Path | None
) -> tuple[_Status, str, str]:
    if action in ("backup", "restore-drill"):
        try:
            message = _backup_or_restore(action, zones, backup_dir)
        except (ImportError, StoreError, OSError, sqlite3.Error) as error:
            _LOG.warning("Maintenance %s failed (%s)", action, type(error).__name__)
            return "failed", f"Could not complete {action}.", ""
        return "ok", message, message
    statuses = _maintenance_store_statuses(zones, action)
    states, log = set(statuses.values()), _status_log(statuses)
    if "unavailable" in states or states.isdisjoint({"healthy", "degraded"}):
        return "failed", f"Could not complete {action}.", log
    if "degraded" in states:
        return "degraded", "The WAL checkpoint partially completed.", log
    return "ok", f"Completed {action} on the configured stores.", log


def handle_admin_maintenance_action_post(
    principal: Principal, *, action: str, zones: _Zones, backup_dir: Path | None = None
) -> _AdminResult:
    try:
        account = _require_admin(principal)
    except http_base.Reply as denied:
        return denied.status, denied.body
    if action not in ("backup", "integrity-check", "restore-drill", "wal-checkpoint", "gc"):
        return 400, {"error": "unknown_maintenance_action"}
    if not _MAINTENANCE_LOCK.acquire(blocking=False):
        return 409, {"error": "maintenance_in_progress"}
    try:
        status, message, log = _execute_maintenance(action, zones, backup_dir)
        if not _record_maintenance(zones, action, account.id, status, message):
            log = f"{log}\nThe maintenance history could not be updated.".strip()
    finally:
        _MAINTENANCE_LOCK.release()
    return (500 if status == "failed" else 200), _maintenance_receipt(status, message, log)
