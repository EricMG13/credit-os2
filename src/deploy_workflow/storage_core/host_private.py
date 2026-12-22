"""Host-only settings, delivery revisions, and private search projections."""

import os
import sqlite3
import stat
from pathlib import Path
from typing import Final

from deploy_workflow.storage_core import _open_sqlite, _reject_link
from deploy_workflow.storage_core.protocols import TrustZoneViolation

HOST_PRIVATE_FILE: Final = "host_private.db"
HOST_PRIVATE_SCHEMA_VERSION: Final = 1

_DDL = (
    """CREATE TABLE IF NOT EXISTS adm_settings (
        key TEXT PRIMARY KEY,
        value_json TEXT NOT NULL CHECK (json_valid(value_json)),
        updated_by INTEGER,
        updated_at TEXT NOT NULL
    ) WITHOUT ROWID""",
    """CREATE TABLE IF NOT EXISTS adm_audit_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        actor_id INTEGER,
        action TEXT NOT NULL,
        target TEXT NOT NULL,
        before_json TEXT,
        after_json TEXT,
        reason TEXT NOT NULL,
        created_at TEXT NOT NULL
    )""",
    """CREATE TRIGGER IF NOT EXISTS adm_audit_log_no_update BEFORE UPDATE ON adm_audit_log
    BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END""",
    """CREATE TRIGGER IF NOT EXISTS adm_audit_log_no_delete BEFORE DELETE ON adm_audit_log
    BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END""",
    # REPLACE's implicit delete does not fire delete triggers by default.
    """CREATE TRIGGER IF NOT EXISTS adm_audit_log_no_replace BEFORE INSERT ON adm_audit_log
    WHEN EXISTS (SELECT 1 FROM adm_audit_log WHERE id = NEW.id)
    BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END""",
    """CREATE TABLE IF NOT EXISTS user_feature_grants (
        user_id INTEGER NOT NULL,
        feature TEXT NOT NULL,
        enabled INTEGER NOT NULL CHECK (enabled IN (0, 1)),
        granted_by INTEGER,
        updated_at TEXT NOT NULL,
        PRIMARY KEY (user_id, feature)
    ) WITHOUT ROWID""",
    """CREATE TABLE IF NOT EXISTS coverage_owners (
        issuer_id TEXT PRIMARY KEY,
        owner_user_id INTEGER NOT NULL,
        assigned_by INTEGER,
        updated_at TEXT NOT NULL
    ) WITHOUT ROWID""",
    """CREATE TABLE IF NOT EXISTS deal_entitlements (
        issuer_id TEXT NOT NULL,
        user_id INTEGER NOT NULL,
        clearance TEXT NOT NULL CHECK (clearance IN ('private_read', 'private_write', 'owner')),
        granted_by INTEGER,
        updated_at TEXT NOT NULL,
        PRIMARY KEY (issuer_id, user_id)
    ) WITHOUT ROWID""",
    """CREATE TABLE IF NOT EXISTS deliv_revisions (
        id TEXT PRIMARY KEY,
        issuer_id TEXT NOT NULL,
        run_folder TEXT NOT NULL,
        run_digest TEXT NOT NULL,
        owner_id INTEGER NOT NULL,
        mnpi_label TEXT NOT NULL CHECK (mnpi_label IN ('public', 'private')),
        entitlement_scope TEXT NOT NULL,
        state TEXT NOT NULL CHECK (state IN ('draft', 'published', 'superseded', 'withdrawn')),
        base_version INTEGER NOT NULL CHECK (
            typeof(base_version) = 'integer' AND base_version >= 0
        ),
        version INTEGER NOT NULL CHECK (typeof(version) = 'integer' AND version >= 1),
        supersedes_id TEXT REFERENCES deliv_revisions(id),
        analyst_state_json TEXT NOT NULL CHECK (json_valid(analyst_state_json)),
        html_sha256 TEXT NOT NULL,
        created_at TEXT NOT NULL,
        UNIQUE (issuer_id, run_folder, version)
    ) WITHOUT ROWID""",
    """CREATE TABLE IF NOT EXISTS note_links (
        note_id TEXT NOT NULL,
        snapshot_revision_id TEXT NOT NULL REFERENCES deliv_revisions(id),
        html_sha256 TEXT NOT NULL,
        run_folder TEXT NOT NULL,
        run_digest TEXT NOT NULL,
        created_at TEXT NOT NULL,
        PRIMARY KEY (note_id, snapshot_revision_id)
    ) WITHOUT ROWID""",
    """CREATE TABLE IF NOT EXISTS stale_note_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        note_id TEXT NOT NULL,
        issuer_id TEXT NOT NULL,
        trigger_kind TEXT NOT NULL CHECK (trigger_kind IN ('signal', 'rv_spread', 'new_run')),
        delta_bps REAL,
        source_ref TEXT NOT NULL,
        detected_at TEXT NOT NULL,
        acknowledged_at TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS private_lib_facts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        issuer_id TEXT NOT NULL,
        run_folder TEXT NOT NULL,
        run_digest TEXT NOT NULL,
        module TEXT NOT NULL,
        metric_key TEXT NOT NULL,
        period TEXT NOT NULL,
        value_exact TEXT,
        unit TEXT,
        currency TEXT,
        lifecycle TEXT NOT NULL CHECK (
            lifecycle IN ('staged', 'published', 'superseded', 'revoked', 'withheld')
        ),
        source_locator TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )""",
    """CREATE VIRTUAL TABLE IF NOT EXISTS fts_notes USING fts5(
        note_id UNINDEXED, issuer_id UNINDEXED, mnpi_label UNINDEXED, owner_id UNINDEXED,
        title, body, tokenize='unicode61'
    )""",
    """CREATE VIRTUAL TABLE IF NOT EXISTS fts_private_passages USING fts5(
        passage_id UNINDEXED, issuer_id UNINDEXED, run_folder UNINDEXED, run_digest UNINDEXED,
        source_name UNINDEXED, page_ref UNINDEXED, body, tokenize='unicode61'
    )""",
    """CREATE TABLE IF NOT EXISTS adm_metrics_proj (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        event_kind TEXT NOT NULL,
        issuer_id TEXT,
        pathway TEXT,
        duration_ms INTEGER,
        status TEXT NOT NULL,
        trust_evidence TEXT,
        trust_grounding TEXT,
        trust_readiness TEXT,
        payload_json TEXT NOT NULL CHECK (json_valid(payload_json)),
        recorded_at TEXT NOT NULL
    )""",
)


def _prepare_private_file(folder: Path, path: Path) -> None:
    info = folder.stat()
    if info.st_uid != os.geteuid() or info.st_mode & (stat.S_IRWXG | stat.S_IRWXO):
        raise TrustZoneViolation("The host storage folder must be private.")
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        info = path.lstat()
        if (
            info.st_uid != os.geteuid()
            or not stat.S_ISREG(info.st_mode)
            or info.st_mode & (stat.S_IRWXG | stat.S_IRWXO)
        ):
            raise TrustZoneViolation("The host database must be a private regular file.") from None
    else:
        try:
            os.fchmod(fd, 0o600)
        finally:
            os.close(fd)


def _make_private_folder(folder: Path) -> None:
    folder.parent.mkdir(parents=True, exist_ok=True)
    try:
        folder.mkdir(mode=0o700)
    except FileExistsError:
        if not folder.is_dir():
            raise
    else:
        if os.name == "posix":
            folder.chmod(0o700)


def open_host_private(folder: Path, *, shared_root: Path | None = None) -> sqlite3.Connection:
    """Open or create the host database in a private folder."""
    _reject_link(folder)
    folder = folder.resolve()
    if shared_root is not None and folder.is_relative_to(shared_root.resolve()):
        raise TrustZoneViolation("The host storage folder must be outside the shared root.")
    _make_private_folder(folder)
    path = folder / HOST_PRIVATE_FILE
    _reject_link(path)
    if os.name == "posix":
        _prepare_private_file(folder, path)
    return _open_sqlite(path, _DDL, HOST_PRIVATE_SCHEMA_VERSION)
