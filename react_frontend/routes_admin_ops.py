"""Host handlers for authenticated Admin analytics, identity review, and store health."""

import errno
import hashlib
import json
import logging
import os
import re
import sqlite3
import stat
import threading
import unicodedata
from collections.abc import Callable, Mapping
from contextlib import ExitStack, closing, suppress
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal, NamedTuple
from uuid import uuid4

from deploy_vii.platform_io import flags, regular_open
from deploy_vii.prose import is_blank
from deploy_workflow import http_base
from deploy_workflow.accounts.store import LOCAL_IDENTITY_KEY, Account
from deploy_workflow.storage_core import _check_database_paths, _checked_local_folder, ops_health
from deploy_workflow.storage_core import _check_entry as _check_manifest_entry
from deploy_workflow.storage_core import external_authority as auth
from deploy_workflow.storage_core.analytics_proj import InvalidMetricTimestamp, summarize_operations
from deploy_workflow.storage_core.host_private import (
    HOST_PRIVATE_FILE,
    _check_no_acl,
    _check_owner_only,
    _check_windows_folder,
    _is_inside,
    open_host_private,
)
from deploy_workflow.storage_core.identity import (
    VerifiedInstrument,
    batch_approve_exact_figi,
    list_unmatched_candidates,
)
from deploy_workflow.storage_core.protocols import StoreError

from .coverage_engine.authz import Principal

_LOG = logging.getLogger(__name__)
_MAINTENANCE_LOCK = threading.Lock()
_BACKUP_VERIFY_LOCK = threading.Lock()
_Verification = tuple[bool, str | None]
_BackupFileState = tuple[int, int, int, int, int, str]
_VERIFIED_BACKUP_CACHE: dict[Path, tuple[tuple[_BackupFileState, ...], _Verification]] = {}
_MAX_APPROVAL_BODY = 16 * 1024
_MAX_AUTHORITY_BYTES = 16 * 1024 * 1024
_SQLITE_MAX_ID = (1 << 63) - 1
_SQLITE_WAL_HEADER_BYTES = 32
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
_SCHEMA_FINDINGS = re.compile(
    r"schema_mismatch|store_missing|integrity_check_failed|foreign_key_violation|"
    r"hot_journal_present|store_busy|snapshot_inconsistent"
)
_BACKUP_ID = re.compile(r"backup-(?!.*\.\.)[A-Za-z0-9._-]+")
_BACKUP_STAMP = re.compile(r"backup-([0-9]{8}T[0-9]{6})([0-9]{6})?Z(?:-|$)")
_PUBLISHED_DIGESTS = "SELECT DISTINCT html_sha256 FROM deliv_revisions WHERE state = 'published'"
_RESTORE_PINS = "SELECT generation, authority_revision FROM host_restore_state WHERE singleton = 1"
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


class _MaintenanceOutcome(NamedTuple):
    status: _Status
    message: str
    log: str = ""
    backup_id: str | None = None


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


def _ops_text(value: object) -> str:
    if not isinstance(value, str):
        return "Unavailable"
    return value if value.strip() and not _FORBIDDEN_COPY.search(value) else "Unavailable"


def _file_stamp(path: Path) -> tuple[int, int, int, int, int]:
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise StoreError("Store path is not a standalone regular file.")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _write_wal_snapshot(reader: sqlite3.Connection, target: Path) -> Path:
    from tools import backup_stores

    for suffix in ("", "-journal", "-wal", "-shm"):
        target.with_name(target.name + suffix).unlink(missing_ok=True)
    with closing(sqlite3.connect(target)) as writer:
        reader.backup(writer, progress=backup_stores._backup_progress)
        if writer.execute("PRAGMA journal_mode = wal").fetchone() != ("wal",):
            raise StoreError("The K12 snapshot could not set its journal mode.")
    if backup_stores._has_sidecars(target):
        raise StoreError("The K12 snapshot is not a standalone SQLite file.")
    return target


def _snapshot_live_store(name: str, path: Path, scratch: Path) -> Path:
    from tools import backup_stores

    path = _checked_local_folder(path.parent) / path.name
    _check_database_paths(path)
    journal = path.with_name(path.name + "-journal")
    wal = path.with_name(path.name + "-wal")
    truncated_wal = False
    # SQLite notices a nonempty WAL sidecar before reading the database header.
    with suppress(FileNotFoundError):
        truncated_wal = 0 < wal.lstat().st_size < _SQLITE_WAL_HEADER_BYTES
    if journal.exists(follow_symlinks=False) or truncated_wal:
        return path
    sidecars = (journal, wal, path.with_name(path.name + "-shm"))
    target = scratch / Path(name).name
    before = None if any(p.exists(follow_symlinks=False) for p in sidecars) else _file_stamp(path)
    try:
        with closing(backup_stores._open(path, "ro&immutable=1")) as probe:
            if ops_health._journal_header_mode(path, isolated=False) != "wal":
                return path
            if before is not None:
                _write_wal_snapshot(probe, target)
                if (
                    not any(p.exists(follow_symlinks=False) for p in sidecars)
                    and _file_stamp(path) == before
                ):
                    return target
    except (sqlite3.Error, StoreError) as error:
        _LOG.debug("Retrying K12 snapshot with a read-only connection (%s)", type(error).__name__)
    return _retry_wal_snapshot(path, target, journal)


def _retry_wal_snapshot(path: Path, target: Path, journal: Path) -> Path:
    from tools import backup_stores

    _check_database_paths(path)
    _file_stamp(path)
    if (
        journal.exists(follow_symlinks=False)
        or ops_health._journal_header_mode(path, isolated=False) != "wal"
    ):
        return path
    with closing(backup_stores._open(path, "ro", 0.5)) as reader:
        _write_wal_snapshot(reader, target)
    return target if ops_health._journal_header_mode(path, isolated=False) == "wal" else path


def _published_editions(host: Path, folder: Path) -> dict[str, tuple[str, int]] | None:
    digests: list[str] = []
    try:
        with ExitStack() as stack:
            opened = ops_health._open_ro(HOST_PRIVATE_FILE, host, stack, isolated=False)
            if isinstance(opened, ops_health.HealthFinding):
                return None
            for (digest,) in opened[0].execute(_PUBLISHED_DIGESTS):
                if not isinstance(digest, str):
                    return None
                digests.append(digest)
    except (OSError, sqlite3.Error, StoreError, ValueError) as error:
        _LOG.warning("Published edition references unavailable (%s)", type(error).__name__)
        return None
    expected = {f"{digest}.html": (digest, 0) for digest in digests}
    for name, (digest, _) in expected.items():
        if re.fullmatch(r"[0-9a-f]{64}", digest):
            with suppress(OSError, StoreError):
                expected[name] = digest, (_checked_local_folder(folder) / name).lstat().st_size
    return expected


def _open_private_snapshot_dir(stack: ExitStack, store_paths: _Zones) -> Path | None:
    shared = store_paths.get("shared_catalog.db")
    for name in (HOST_PRIVATE_FILE, "accounts.db"):
        candidate = store_paths.get(name)
        try:
            if candidate is None or not candidate.parent.is_dir():
                continue
            folder = _checked_local_folder(candidate.parent)
            if shared is not None and _is_inside(folder, shared.parent.resolve()):
                continue
            if os.name == "nt":
                _check_windows_folder(folder)
            elif os.name == "posix":
                _check_owner_only(folder.lstat(), "The K12 snapshot folder must be private.")
                _check_no_acl(folder)
            scratch = stack.enter_context(TemporaryDirectory(prefix="credit-os-k12-", dir=folder))
            return Path(scratch)
        except (OSError, StoreError):
            continue
    return None


def evaluate_live_k12_health(
    store_paths: _Zones,
    *,
    authority: auth.Authority | None = None,
    refused_stores: Mapping[str, str] | None = None,
) -> ops_health.HealthReport:
    paths = _store_paths(store_paths)
    refused = refused_stores or {}
    failed_snapshots: list[str] = []
    with ExitStack() as stack:
        folder = _open_private_snapshot_dir(stack, store_paths)
        if folder is None:
            return _live_health_report(None, {}, list(paths), False, refused)
        snap_paths: dict[str, Path] = {}
        for name, path in paths.items():
            try:
                snap_paths[name] = _snapshot_live_store(name, path, folder)
            except (OSError, sqlite3.Error, StoreError, ValueError) as error:
                failed_snapshots.append(name)
                _LOG.warning("K12 snapshot unavailable for %s (%s)", name, type(error).__name__)
        host = store_paths.get(HOST_PRIVATE_FILE)
        editions = host.parent / "editions" if host else None
        host_snapshot_failed = HOST_PRIVATE_FILE in failed_snapshots
        expected: dict[str, tuple[str, int]] | None = {}
        if editions and not host_snapshot_failed:
            expected = _published_editions(snap_paths[HOST_PRIVATE_FILE], editions)
        report = ops_health.evaluate_ops_health(
            snap_paths,
            authority,
            editions_dir=editions,
            expected_editions=expected or {},
            library_is_public_authority=True,
            allow_live_iq_wal=True,
        )
    return _live_health_report(report, snap_paths, failed_snapshots, expected is None, refused)


def _live_health_report(
    report: ops_health.HealthReport | None,
    snapshots: Mapping[str, Path],
    failed_snapshots: list[str],
    editions_unavailable: bool,
    refused_stores: Mapping[str, str],
) -> ops_health.HealthReport:
    if report is None:
        detail = "Private snapshot directory unavailable."
        findings: list[ops_health.HealthFinding] = []
    else:
        detail = "Live WAL snapshot failed; isolated copy required."
        findings = [f for f in report.findings if f.code != "store_missing" or f.store in snapshots]
    findings.extend(
        ops_health._closed(name, "snapshot_inconsistent", detail) for name in failed_snapshots
    )
    findings.extend(
        ops_health._closed(name, "schema_mismatch", f"Store refused at startup ({reason}).")
        for name, reason in refused_stores.items()
    )
    if HOST_PRIVATE_FILE in failed_snapshots and not any(
        f.code == "authority_unreconciled" for f in findings
    ):
        findings.append(ops_health._closed(HOST_PRIVATE_FILE, "authority_unreconciled", detail))
    if editions_unavailable:
        findings.append(
            ops_health.HealthFinding(
                store=HOST_PRIVATE_FILE,
                code="edition_integrity_failed",
                severity="unhealthy",
                detail="Published edition references could not be verified.",
                revision_id="Unavailable",
            )
        )
    default_status: Literal["healthy", "unhealthy"] = "unhealthy" if report is None else "healthy"
    return ops_health.HealthReport(
        status=max((f.severity for f in findings), default=default_status),
        reads_closed_stores=frozenset(f.store for f in findings if f.reads_closed),
        findings=tuple(findings),
    )


def project_k12_health(
    report: ops_health.HealthReport, *, authority: auth.Authority | None = None
) -> dict[str, object]:
    schema, editions, fts, markers = [], [], [], []
    complete = authority is not None and authority.reconciliation_complete is True
    for finding in report.findings:
        code, reason = finding.code, _ops_text(finding.detail)
        if _SCHEMA_FINDINGS.fullmatch(code):
            schema.append({"store": _ops_text(finding.store), "reason": reason})
        elif code == "edition_integrity_failed":
            editions.append({"revisionId": _ops_text(finding.revision_id), "reason": reason})
        elif code.startswith("fts_"):
            fts.append({"index": _ops_text(code), "reason": reason})
        elif code.startswith("pending_"):
            marker: dict[str, object] = {
                "store": _ops_text(finding.store),
                "kind": _ops_text(code),
                "count": finding.count,
            }
            if finding.count is None:
                marker["reason"] = reason
            markers.append(marker)
        elif code in ("authority_unreconciled", "authority_pin_invalid"):
            complete = False
    return {
        "status": _ops_text(report.status),
        "authorityComplete": complete,
        "authorityRevision": _ops_text(authority.revision) if authority is not None else None,
        "schemaMismatches": schema,
        "missingEditions": editions,
        "ftsLag": fts,
        "pendingMarkers": markers,
    }


def handle_admin_overview_get(
    principal: Principal,
    *,
    store_statuses: Mapping[str, str],
    release_commit: str,
    release_profile: str,
    k12_health: Mapping[str, object] | None = None,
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
        **({"k12Health": k12_health} if k12_health is not None else {}),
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


def _backup_permission_denied(error: Exception) -> bool:
    return isinstance(error, PermissionError) or (
        isinstance(error, OSError) and error.errno in (errno.EACCES, errno.EPERM)
    )


def _backup_folder(
    backup_dir: Path | None, backup_id: object, *, inventory: bool = False
) -> Path | None:
    if backup_dir is None or not isinstance(backup_id, str) or not _BACKUP_ID.fullmatch(backup_id):
        return None
    try:
        folder = _checked_local_folder(backup_dir / backup_id)
        _check_manifest_entry(manifest := folder / "manifest.json")
        return folder if stat.S_ISREG(manifest.lstat().st_mode) else None
    except FileNotFoundError:
        return None
    except (OSError, StoreError) as error:
        if inventory and _backup_permission_denied(error):
            raise
        _LOG.warning("Maintenance backup path unavailable (%s)", type(error).__name__)
    return None


def _backup_file_state(path: Path) -> _BackupFileState:
    _checked_local_folder(path.parent)
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise StoreError("Backup files must be standalone regular files.")
    return info.st_dev, info.st_ino, info.st_mtime_ns, info.st_ctime_ns, info.st_size, str(path)


def _verified_manifest(folder: Path, *, cache: bool = True) -> _Verification:
    with _BACKUP_VERIFY_LOCK:
        try:
            return _verify_backup(folder, cache=cache)
        except (OSError, sqlite3.Error, StoreError, ValueError, RecursionError) as error:
            _VERIFIED_BACKUP_CACHE.pop(folder, None)
            _LOG.warning("Maintenance backup manifest unavailable (%s)", type(error).__name__)
            return False, None


def _verify_backup(folder: Path, *, cache: bool) -> _Verification:
    from tools import backup_stores

    manifest_state = _backup_file_state(manifest_path := folder / "manifest.json")
    records = (manifest := backup_stores._load_manifest(folder))["stores"]
    if records.keys() != ops_health.STORE_SCHEMA_CHECKS.keys():
        raise StoreError("The backup manifest must contain all nine stores.")
    copies = {name: backup_stores._entry(folder, record) for name, record in records.items()}
    stores = tuple(path for path, _ in copies.values())
    entries = backup_stores._edition_entries(manifest)
    expected = {name: (digest, size) for name, digest, size in entries}
    root = folder / "editions"
    paths = (manifest_path, *stores, *(root / name for name in expected))
    key = tuple(map(_backup_file_state, paths))
    if key[0] != manifest_state or len({info[:2] for info in key}) != len(key):
        raise StoreError("Backup files must be distinct and stable.")
    if any(map(backup_stores._has_sidecars, stores)):
        raise StoreError("Backup copies must have no sidecars.")
    if (cached := _VERIFIED_BACKUP_CACHE.get(folder)) is not None and cached[0] == key:
        return cached[1]
    _verify_backup_contents(copies, root, expected)
    if (
        any(map(backup_stores._has_sidecars, stores))
        or tuple(map(_backup_file_state, paths)) != key
    ):
        raise StoreError("Backup files changed during verification.")
    verified = True, datetime.now(UTC).isoformat()
    if cache:
        _VERIFIED_BACKUP_CACHE[folder] = key, verified
    return verified


def _verify_backup_contents(
    copies: Mapping[str, tuple[Path, str]], root: Path, expected: Mapping[str, tuple[str, int]]
) -> None:
    from tools import backup_stores

    for name, (path, digest) in copies.items():
        backup_stores._verify_copy(path, digest, iq=name == "iq.db")
    stores = {name: path for name, (path, _) in copies.items()}
    with closing(backup_stores._open(stores[HOST_PRIVATE_FILE], "ro&immutable=1")) as host:
        # Before the first reconciliation, the pin row is optional.
        if (pins := host.execute(_RESTORE_PINS).fetchone()) is not None:
            generation, revision = pins
            if not auth._valid_generation(generation) or not auth._valid_revision(revision):
                raise StoreError("The backup contains invalid restore pins.")
        for (digest,) in host.execute(_PUBLISHED_DIGESTS):
            if (entry := expected.get(f"{digest}.html")) is None or entry[0] != digest:
                raise StoreError("A published edition is missing or mismatched in the backup.")
    report = ops_health.evaluate_ops_health(
        stores,
        editions_dir=root,
        expected_editions=expected,
        check_fts=False,
        isolated_snapshot=True,
    )
    if any(
        f.code in ("edition_integrity_failed", "authority_pin_invalid")
        or (f.reads_closed and (f.store, f.code) != (HOST_PRIVATE_FILE, "authority_unreconciled"))
        for f in report.findings
    ):
        raise StoreError("The backup failed the K12 health check.")


def _backup_candidates(backup_dir: Path) -> list[tuple[datetime, Path]]:
    try:
        candidates = list(_checked_local_folder(backup_dir).iterdir())
    except FileNotFoundError:
        return []
    backups = []
    for candidate in candidates:
        if (folder := _backup_folder(backup_dir, candidate.name, inventory=True)) is None:
            continue
        try:
            if stamp := _BACKUP_STAMP.match(folder.name):
                created = datetime.fromisoformat(f"{stamp[1]}.{stamp[2] or '0'}Z")
            else:
                created = datetime.fromtimestamp((folder / "manifest.json").lstat().st_mtime, UTC)
        except (OSError, OverflowError, ValueError) as error:
            if _backup_permission_denied(error):
                raise
            _LOG.warning("Maintenance backup timestamp unavailable (%s)", type(error).__name__)
            continue
        backups.append((created, folder))
    return sorted(backups, key=lambda item: (item[0], item[1].name), reverse=True)


def _backups(backup_dir: Path) -> list[tuple[datetime, Path, _Verification]]:
    with _BACKUP_VERIFY_LOCK:
        candidates = _backup_candidates(backup_dir)
        root = backup_dir.resolve()
        present = {folder for _, folder in candidates}
        for folder in tuple(_VERIFIED_BACKUP_CACHE):
            if folder.parent == root and folder not in present:
                del _VERIFIED_BACKUP_CACHE[folder]
    return [(at, path, _verified_manifest(path)) for at, path in candidates]


def _authority_state(folder: Path, authority: auth.Authority | None) -> dict[str, object] | None:
    try:
        if not (folder / HOST_PRIVATE_FILE).exists(follow_symlinks=False):
            return None
        with closing(open_host_private(folder, read_only=True)) as db:
            generation, revision = db.execute(_RESTORE_PINS).fetchone() or (None, None)
    except (OSError, sqlite3.Error, StoreError) as error:
        _LOG.warning("Maintenance authority state unavailable (%s)", type(error).__name__)
        return {"complete": False, "revision": None}
    if not isinstance(revision, str) or not revision.strip():
        return {"complete": False, "revision": None}
    complete = type(generation) is int and auth.is_reconciliation_complete(
        authority, expected_generation=generation, expected_revision=revision
    )
    return {"complete": complete, "revision": _ops_text(revision)}


def handle_admin_maintenance_status_get(
    principal: Principal,
    *,
    store_probes: Mapping[str, Callable[[], bool]],
    backup_dir: Path | None = None,
    host_private_dir: Path | None = None,
    authority: auth.Authority | None = None,
) -> http_base.Reply:
    """GET /admin/api/maintenance/status using each store owner's read-only probe."""
    _require_admin(principal)
    reply = http_base.Reply(
        200, {"stores": {store: _store_status(store, store_probes.get(store)) for store in _STORES}}
    )
    if backup_dir is not None:
        try:
            backups = _backups(backup_dir)
        except (OSError, StoreError) as error:
            _LOG.warning("Maintenance backup directory unavailable (%s)", type(error).__name__)
            raise http_base.refuse(503, "Backup inventory is unavailable.") from error
        reply.body["backups"] = [
            {"id": folder.name, "createdAt": created.isoformat(), "verified": verified}
            for created, folder, (verified, _) in backups
        ]
        reply.body["lastVerifiedBackup"] = next(
            ({"id": p.name, "verifiedAt": at} for _, p, (ok, at) in backups if ok), None
        )
    if host_private_dir is not None:
        reply.body["authorityState"] = _authority_state(host_private_dir, authority)
    return reply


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
                """SELECT target, created_at, json_extract(after_json, '$.status'),
                          COALESCE(json_extract(after_json, '$.message'), reason),
                          json_extract(after_json, '$.backup_id')
                   FROM adm_audit_log WHERE action = 'maintenance_job' ORDER BY id DESC LIMIT 100"""
            ).fetchall()
    except (StoreError, OSError, sqlite3.Error, ValueError) as error:
        _LOG.warning("Maintenance history unavailable (%s)", type(error).__name__)
        return 503, {"error": "maintenance_history_unavailable"}
    return 200, {
        "schedule": schedule,
        "logs": [
            {
                "name": name,
                "at": at,
                "status": status,
                "message": message,
                **({"backup_id": backup_id} if backup_id is not None else {}),
            }
            for name, at, status, message, backup_id in logs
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


def overview_store_statuses(
    zones: _Zones,
    report: ops_health.HealthReport,
    *,
    refused_stores: Mapping[str, str] | None = None,
) -> dict[str, str]:
    refused = refused_stores or {}
    closed = dict.fromkeys(refused, "unavailable")
    # k12Health reports fts_public_lag and authority_unreconciled per iq-proof-p7-ops.mjs.
    for finding in report.findings:
        if _SCHEMA_FINDINGS.fullmatch(finding.code) or finding.code == "authority_pin_invalid":
            closed[finding.store.removeprefix("_engine/")] = "unavailable"
    return {
        name: closed.get(name, "healthy")
        if name in refused or _zone_path(zones, name) is not None
        else "not_configured"
        for name in _STORES
    }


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


def _copy_drill_authority(root: Path, outside: set[Path], path: Path | None) -> Path | None:
    from tools.backup_stores import _make_private_file

    if not (configured := path or os.getenv(auth.AUTHORITY_ENV)):
        return None
    if not (authority_path := Path(configured)).is_absolute():
        raise StoreError("The drill authority requires an absolute path.")
    authority_path = _checked_local_folder(authority_path.parent) / authority_path.name
    if any(authority_path.is_relative_to(zone.resolve()) for zone in outside):
        raise StoreError("The drill authority must be outside the live store folders.")
    fd = regular_open(authority_path, os.O_RDONLY | flags("O_NONBLOCK", "O_CLOEXEC"))
    with os.fdopen(fd, "rb") as source:
        info = os.fstat(source.fileno())
        if info.st_nlink != 1 or not os.path.samestat(info, authority_path.lstat()):
            raise StoreError("The drill authority is not a bounded standalone file.")
        content = source.read(_MAX_AUTHORITY_BYTES + 1)
    if len(content) > _MAX_AUTHORITY_BYTES:
        raise StoreError("The drill authority exceeds the size limit.")
    target = root / "drill-authority.json"
    _make_private_file(target)
    target.write_bytes(content)
    return target


def _store_paths(zones: _Zones) -> dict[str, Path]:
    return {
        "_engine/market.sqlite" if name == "market.sqlite" else name: path
        for name in _STORES
        if (path := _zone_path(zones, name)) is not None
    }


def _verify_restored_editions(restored_host: Path, restored_editions: Path) -> None:
    from tools import backup_stores

    error = "Restored published edition failed verification."
    with closing(backup_stores._open(restored_host, "ro&immutable=1")) as host:
        digests = host.execute(_PUBLISHED_DIGESTS).fetchall()
    if not digests:
        return
    try:
        editions_folder = _checked_local_folder(restored_editions)
        for (digest,) in digests:
            if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
                raise StoreError(error)
            edition = editions_folder / f"{digest}.html"
            fd = regular_open(edition, os.O_RDONLY | flags("O_NONBLOCK", "O_CLOEXEC"))
            with os.fdopen(fd, "rb") as stream:
                info = os.fstat(fd)
                if info.st_nlink != 1 or not os.path.samestat(info, edition.lstat()):
                    raise StoreError(error)
                if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                    raise StoreError(error)
    except (OSError, StoreError) as cause:
        raise StoreError(error) from cause


def _run_backup(files: Mapping[str, Path], backup_dir: Path | None) -> _MaintenanceOutcome:
    from tools import backup_stores

    if backup_dir is None:
        raise StoreError("A backup directory is not configured.")
    backup_dir = _checked_local_folder(backup_dir)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    dest = backup_dir / f"backup-{stamp}-{uuid4().hex}"
    backup_stores.backup(files, dest)
    if not _verified_manifest(dest, cache=False)[0]:
        return _MaintenanceOutcome("failed", "Backup created but failed verification.")
    message = "Verified backup of all nine stores."
    return _MaintenanceOutcome("ok", message, message)


def _select_drill_backup(files: Mapping[str, Path], backup_dir: Path | None, root: Path) -> Path:
    from tools import backup_stores

    if backup_dir is None:
        folder = root / "backup"
        backup_stores.backup(files, folder)
        return folder
    for _, folder in _backup_candidates(backup_dir):
        if _verified_manifest(folder)[0]:
            return folder
    raise StoreError("No verified backup is available.")


def _run_restore_drill(
    files: Mapping[str, Path],
    folder: Path,
    root: Path,
    authority_path: Path | None,
    *,
    persistent: bool,
) -> _MaintenanceOutcome:
    from tools import backup_stores

    backup_id = folder.name if persistent else None
    try:
        if not _verified_manifest(folder, cache=persistent)[0]:
            raise StoreError("Selected backup failed verification.")
        outside = {path.parent for path in files.values()} | backup_stores._shared_roots(files)
        drill_auth = _copy_drill_authority(root, outside, authority_path)
        targets = {name: root / _DRILL_PATHS.get(name, f"private/{name}") for name in files}
        backup_stores.restore(_checked_local_folder(folder), targets, authority_path=drill_auth)
        restored_host = targets[HOST_PRIVATE_FILE]
        _verify_restored_editions(restored_host, restored_host.parent / "editions")
    except (StoreError, OSError, sqlite3.Error) as error:
        _LOG.warning("Maintenance restore-drill failed (%s)", type(error).__name__)
        return _MaintenanceOutcome(
            "failed", "Could not complete restore-drill.", backup_id=backup_id
        )
    message = "Backup restored and verified in isolated store paths."
    return _MaintenanceOutcome("ok", message, message, backup_id)


def _backup_or_restore(
    action: str,
    zones: _Zones,
    backup_dir: Path | None,
    *,
    selected_backup: Path | None = None,
    authority_path: Path | None = None,
) -> _MaintenanceOutcome:
    files = _store_paths(zones)
    if action == "backup":
        return _run_backup(files, backup_dir)
    if (private := files.get(HOST_PRIVATE_FILE)) is None or len(files) != len(_STORES):
        raise StoreError("Exactly the nine SQLite stores are required.")
    if selected_backup is not None and backup_dir is None:
        raise StoreError("A backup directory is not configured.")
    # Keep restored private copies inside the configured private folder, also on Windows.
    with TemporaryDirectory(prefix="credit-os-restore-", dir=private.parent) as scratch:
        root = Path(scratch)
        folder = selected_backup or _select_drill_backup(files, backup_dir, root)
        return _run_restore_drill(
            files, folder, root, authority_path, persistent=backup_dir is not None
        )


def _record_maintenance(
    zones: _Zones, action: str, actor_id: int, outcome: Mapping[str, str], reason: str | None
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
            after = outcome
            if reason is None and action != "backup":
                after = {"status": outcome["status"]}
            db.execute(
                "INSERT INTO adm_audit_log "
                "(actor_id, action, target, after_json, reason, created_at) "
                "VALUES (?, 'maintenance_job', ?, ?, ?, ?)",
                (actor_id, action, json.dumps(after), reason or outcome["message"], at),
            )
    except (StoreError, OSError, sqlite3.Error) as error:
        _LOG.warning("Could not record maintenance receipt (%s)", type(error).__name__)
        return False
    return True


def _execute_maintenance(
    action: str, zones: _Zones, backup_dir: Path | None, selected: Path | None
) -> _MaintenanceOutcome:
    if action in ("backup", "restore-drill"):
        try:
            return _backup_or_restore(action, zones, backup_dir, selected_backup=selected)
        except (ImportError, StoreError, OSError, sqlite3.Error) as error:
            _LOG.warning("Maintenance %s failed (%s)", action, type(error).__name__)
            return _MaintenanceOutcome(
                "failed",
                f"Could not complete {action}.",
                backup_id=selected.name if selected else None,
            )
    statuses = _maintenance_store_statuses(zones, action)
    states, log = set(statuses.values()), _status_log(statuses)
    if "unavailable" in states or states.isdisjoint({"healthy", "degraded"}):
        return _MaintenanceOutcome("failed", f"Could not complete {action}.", log)
    if "degraded" in states:
        return _MaintenanceOutcome("degraded", "The WAL checkpoint partially completed.", log)
    return _MaintenanceOutcome("ok", f"Completed {action} on the configured stores.", log)


def _audited_maintenance_receipt(
    action: str,
    zones: _Zones,
    account_id: int,
    reason: str | None,
    outcome: _MaintenanceOutcome,
) -> _AdminResult:
    status, message, log, backup_id = outcome
    drill_succeeded = action == "restore-drill" and status != "failed"
    after = {"status": status, "message": message}
    if backup_id is not None:
        after["backup_id"] = backup_id
    recorded = _record_maintenance(zones, action, account_id, after, reason)
    if not recorded:
        log = f"{log}\nThe maintenance history could not be updated.".strip()
    if drill_succeeded and not recorded:
        message = "The restore drill completed, but its audit record could not be saved."
        return 500, {
            **_maintenance_receipt("failed", message, log),
            "error": "restore_drill_audit_failed",
            **({"backup_id": backup_id} if backup_id is not None else {}),
        }
    receipt = _maintenance_receipt(status, message, log)
    if backup_id is not None:
        receipt["backup_id"] = backup_id
    return (500 if status == "failed" else 200), receipt


def _restore_reason(raw_reason: object) -> str:
    if not isinstance(raw_reason, str) or not (reason := raw_reason.strip()[:500]):
        raise http_base.refuse(400, "reason_required")
    if any(unicodedata.category(ch) in ("Cc", "Cf", "Cs") for ch in raw_reason):
        raise http_base.refuse(400, "invalid_request")
    if is_blank(reason) or not any(ch.isprintable() and not ch.isspace() for ch in reason):
        raise http_base.refuse(400, "reason_required")
    return reason


def handle_admin_maintenance_action_post(
    principal: Principal,
    *,
    action: str,
    zones: _Zones,
    backup_dir: Path | None = None,
    payload: Mapping[str, object] | None = None,
) -> _AdminResult:
    reason = selected = None
    try:
        account = _require_admin(principal)
        if action == "restore-drill":
            data = payload or {}
            reason = _restore_reason(data.get("reason"))
            drill_id = data.get("backup_id")
            if drill_id is not None and (selected := _backup_folder(backup_dir, drill_id)) is None:
                raise http_base.refuse(400, "invalid_backup_id")
    except http_base.Reply as denied:
        return denied.status, denied.body
    if action not in ("backup", "integrity-check", "restore-drill", "wal-checkpoint", "gc"):
        return 400, {"error": "unknown_maintenance_action"}
    if not _MAINTENANCE_LOCK.acquire(blocking=False):
        return 409, {"error": "maintenance_in_progress"}
    try:
        outcome = _execute_maintenance(action, zones, backup_dir, selected)
        return _audited_maintenance_receipt(action, zones, account.id, reason, outcome)
    finally:
        _MAINTENANCE_LOCK.release()
