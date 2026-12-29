"""Host-only settings, delivery revisions, and private search projections."""

import errno
import ntpath
import os
import sqlite3
import stat
import sys
from datetime import datetime, timedelta
from pathlib import Path, PurePath, PureWindowsPath
from typing import Final

from deploy_workflow.storage_core import _check_database_paths, _checked_local_folder, _open_sqlite
from deploy_workflow.storage_core.protocols import StoreError, TrustZoneViolation

HOST_PRIVATE_FILE: Final = "host_private.db"
HOST_PRIVATE_SCHEMA_VERSION: Final = 6

_TABLES = frozenset(
    {
        "adm_settings",
        "adm_audit_log",
        "user_feature_grants",
        "coverage_owners",
        "deal_entitlements",
        "deliv_revisions",
        "note_links",
        "note_publications",
        "stale_note_events",
        "private_lib_facts",
        "fts_notes",
        "fts_private_passages",
        "adm_metrics_proj",
    }
)
_TRIGGERS = frozenset(
    (
        "adm_audit_log_no_update",
        "adm_audit_log_no_delete",
        "adm_audit_log_no_replace",
        "note_publications_no_update",
        "note_publications_no_delete",
        "note_publications_no_replace",
    )
)
_ACL_ATTRIBUTES = {"system.posix_acl_access", "system.posix_acl_default"}

_V1: tuple[str, ...] = (
    """CREATE TABLE IF NOT EXISTS adm_settings (
        key TEXT PRIMARY KEY,
        value_json TEXT NOT NULL CHECK (json_valid(value_json)),
        updated_by INTEGER,
        updated_at TEXT NOT NULL
    ) WITHOUT ROWID""",
    """CREATE TABLE IF NOT EXISTS adm_audit_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT CHECK (id >= 1),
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
    # A publication receipt records an event. The live note lifecycle remains in iq2notes.
    """CREATE TABLE IF NOT EXISTS note_publications (
        note_id INTEGER PRIMARY KEY NOT NULL,
        published_at TEXT NOT NULL
    ) WITHOUT ROWID""",
    """CREATE TRIGGER IF NOT EXISTS note_publications_no_update BEFORE UPDATE ON note_publications
    BEGIN SELECT RAISE(ABORT, 'note publication is immutable'); END""",
    """CREATE TRIGGER IF NOT EXISTS note_publications_no_delete BEFORE DELETE ON note_publications
    BEGIN SELECT RAISE(ABORT, 'note publication is immutable'); END""",
    """CREATE TRIGGER IF NOT EXISTS note_publications_no_replace BEFORE INSERT ON note_publications
    WHEN EXISTS (SELECT 1 FROM note_publications WHERE note_id = NEW.note_id)
    BEGIN SELECT RAISE(ABORT, 'note publication is immutable'); END""",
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


_V2 = (
    """CREATE TABLE iq_selections (
        ref TEXT PRIMARY KEY, actor INTEGER NOT NULL,
        version INTEGER NOT NULL, expires_at TEXT NOT NULL) WITHOUT ROWID""",
    """CREATE TABLE iq_selection_versions (
        ref TEXT REFERENCES iq_selections ON DELETE CASCADE, version INTEGER, payload TEXT
        NOT NULL CHECK(json_valid(payload)), PRIMARY KEY(ref, version)) WITHOUT ROWID""",
    """CREATE TABLE iq_selection_receipts (
        actor INTEGER, action TEXT, operation_id TEXT,
        target TEXT NOT NULL, body_digest TEXT NOT NULL, result_ref TEXT NOT NULL,
        version INTEGER NOT NULL, outcome TEXT NOT NULL,
        view_revision TEXT, expires_at TEXT NOT NULL, committed_at TEXT NOT NULL,
        PRIMARY KEY(actor, action, operation_id)) WITHOUT ROWID""",
    """CREATE TABLE iq_operation_capabilities (
        operation_id TEXT PRIMARY KEY, actor INTEGER NOT NULL, action TEXT NOT NULL, target TEXT
        NOT NULL, generation INTEGER NOT NULL, expires_at TEXT NOT NULL) WITHOUT ROWID""",
    """CREATE TABLE iq_starter_handles (
        handle TEXT PRIMARY KEY, actor INTEGER NOT NULL, generation INTEGER NOT NULL, expires_at
        TEXT NOT NULL, payload TEXT NOT NULL CHECK(json_valid(payload))) WITHOUT ROWID""",
    """CREATE TABLE host_restore_state (
        singleton INTEGER PRIMARY KEY CHECK(singleton = 1), generation INTEGER NOT NULL,
        authority_revision TEXT NOT NULL)""",
)
IQ_SELECTION_TABLES = frozenset(statement.split()[2] for statement in _V2)
_V3 = (
    """CREATE TABLE IF NOT EXISTS note_lineage_order (
        seq INTEGER PRIMARY KEY AUTOINCREMENT,
        lineage_root_id INTEGER NOT NULL, note_id INTEGER NOT NULL,
        kind TEXT NOT NULL CHECK (kind IN ('receipt', 'withdrawal')),
        operation_id TEXT NOT NULL,
        event_verdicts_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(event_verdicts_json)),
        recorded_at TEXT NOT NULL, UNIQUE (note_id, kind)
    )""",
    """CREATE TRIGGER note_lineage_order_no_update BEFORE UPDATE ON note_lineage_order
       BEGIN SELECT RAISE(ABORT, 'Note lineage order is append-only'); END""",
    """CREATE TRIGGER note_lineage_order_no_delete BEFORE DELETE ON note_lineage_order
       BEGIN SELECT RAISE(ABORT, 'Note lineage order is append-only'); END""",
    """CREATE TRIGGER note_lineage_order_no_replace BEFORE INSERT ON note_lineage_order
       WHEN EXISTS (SELECT 1 FROM note_lineage_order
                    WHERE seq = NEW.seq OR (note_id, kind) = (NEW.note_id, NEW.kind))
       BEGIN SELECT RAISE(ABORT, 'Note lineage order is append-only'); END""",
    """CREATE TRIGGER v2_receipt_no_insert BEFORE INSERT ON schema_meta
       WHEN NEW.key GLOB 'v2_receipt:*'
       BEGIN SELECT RAISE(ABORT, 'v2 receipt marker is migration-only'); END""",
    """CREATE TRIGGER v2_receipt_no_update BEFORE UPDATE ON schema_meta
       WHEN OLD.key GLOB 'v2_receipt:*' OR NEW.key GLOB 'v2_receipt:*'
       BEGIN SELECT RAISE(ABORT, 'v2 receipt marker is migration-only'); END""",
)
_V4 = (
    """CREATE TABLE connector_versions (
        connector_id TEXT NOT NULL CHECK (
            typeof(connector_id) = 'text' AND length(trim(connector_id)) > 0
        ),
        version INTEGER NOT NULL CHECK (typeof(version) = 'integer' AND version >= 1),
        display_name TEXT NOT NULL,
        operator_name TEXT NOT NULL,
        operator_contact TEXT NOT NULL,
        source_class TEXT NOT NULL CHECK (source_class IN (
            'internal_documents', 'coverage_rv', 'portfolios', 'sec_filings',
            'macro', 'signal_vendor', 'external_mcp'
        )),
        approved_endpoints_json TEXT NOT NULL CHECK (json_valid(approved_endpoints_json)),
        credential_binding_name TEXT,
        schema_sha256 TEXT NOT NULL CHECK (
            typeof(schema_sha256) = 'text' AND length(schema_sha256) = 64
            AND schema_sha256 NOT GLOB '*[^0-9a-f]*' AND instr(schema_sha256, char(0)) = 0
        ),
        audience_json TEXT NOT NULL CHECK (json_valid(audience_json)),
        supported_dimensions_json TEXT NOT NULL CHECK (json_valid(supported_dimensions_json)),
        max_age_seconds INTEGER NOT NULL CHECK (
            typeof(max_age_seconds) = 'integer' AND max_age_seconds >= 0
        ),
        cutoff_policy TEXT NOT NULL CHECK (cutoff_policy IN (
            'as_of_date', 'accepted_utc_inclusive', 'release_vintage_inclusive'
        )),
        rights_json TEXT NOT NULL CHECK (json_valid(rights_json)),
        created_by INTEGER NOT NULL CHECK (typeof(created_by) = 'integer'),
        created_at TEXT NOT NULL,
        PRIMARY KEY (connector_id, version)
    ) WITHOUT ROWID""",
    """CREATE TABLE connector_state (
        connector_id TEXT PRIMARY KEY NOT NULL CHECK (
            typeof(connector_id) = 'text' AND length(trim(connector_id)) > 0
        ),
        active_version INTEGER NOT NULL CHECK (
            typeof(active_version) = 'integer' AND active_version >= 1
        ),
        status TEXT NOT NULL
            CHECK (status IN ('registered', 'validated', 'approved', 'suspended', 'retired')),
        rev INTEGER NOT NULL DEFAULT 1 CHECK (typeof(rev) = 'integer' AND rev >= 1),
        policy_epoch INTEGER NOT NULL DEFAULT 1 CHECK (
            typeof(policy_epoch) = 'integer' AND policy_epoch >= 1
        ),
        invalidation_seq INTEGER NOT NULL DEFAULT 0 CHECK (
            typeof(invalidation_seq) = 'integer' AND invalidation_seq >= 0
        ),
        last_success_at TEXT,
        next_check_at TEXT,
        last_error_at TEXT,
        last_error_code TEXT,
        observed_latency_ms INTEGER CHECK (
            observed_latency_ms IS NULL
            OR (typeof(observed_latency_ms) = 'integer' AND observed_latency_ms >= 0)
        ),
        updated_at TEXT NOT NULL,
        FOREIGN KEY (connector_id, active_version)
            REFERENCES connector_versions(connector_id, version)
    ) WITHOUT ROWID""",
    """CREATE TABLE field_descriptors (
        connector_id TEXT NOT NULL CHECK (
            typeof(connector_id) = 'text' AND length(trim(connector_id)) > 0
        ),
        descriptor_version INTEGER NOT NULL CHECK (typeof(descriptor_version) = 'integer'),
        field_id TEXT NOT NULL,
        label TEXT NOT NULL,
        unit TEXT NOT NULL,
        scale TEXT NOT NULL,
        currency TEXT,
        period_kind TEXT NOT NULL,
        definition TEXT NOT NULL,
        limitations TEXT NOT NULL,
        value_kind TEXT NOT NULL CHECK (value_kind IN ('decimal', 'text', 'date', 'ratio')),
        rights_override_json TEXT CHECK (
            rights_override_json IS NULL OR json_valid(rights_override_json)
        ),
        schema_sha256 TEXT NOT NULL CHECK (
            typeof(schema_sha256) = 'text' AND length(schema_sha256) = 64
            AND schema_sha256 NOT GLOB '*[^0-9a-f]*' AND instr(schema_sha256, char(0)) = 0
        ),
        PRIMARY KEY (connector_id, descriptor_version, field_id),
        FOREIGN KEY (connector_id, descriptor_version)
            REFERENCES connector_versions(connector_id, version)
    ) WITHOUT ROWID""",
    """CREATE TABLE connector_observations (
        connector_id TEXT NOT NULL CHECK (
            typeof(connector_id) = 'text' AND length(trim(connector_id)) > 0
        ),
        descriptor_version INTEGER NOT NULL CHECK (typeof(descriptor_version) = 'integer'),
        observation_id TEXT NOT NULL,
        observation_version TEXT NOT NULL,
        field_id TEXT NOT NULL,
        issuer_id TEXT NOT NULL,
        raw_issuer TEXT NOT NULL,
        perimeter TEXT NOT NULL,
        instrument_id TEXT,
        period TEXT NOT NULL,
        source_locator TEXT NOT NULL,
        value_text TEXT,
        display_text TEXT,
        unit TEXT NOT NULL,
        scale TEXT NOT NULL,
        currency TEXT,
        definition TEXT NOT NULL,
        limitations TEXT NOT NULL,
        observation_time TEXT NOT NULL,
        publication_time TEXT,
        release_vintage TEXT,
        ingestion_time TEXT NOT NULL,
        timezone TEXT NOT NULL,
        status TEXT NOT NULL CHECK (status IN (
            'fresh', 'stale', 'partial', 'missing', 'incompatible', 'withheld',
            'suspended', 'unavailable'
        )),
        created_at TEXT NOT NULL,
        PRIMARY KEY (connector_id, descriptor_version, observation_id, observation_version),
        FOREIGN KEY (connector_id, descriptor_version, field_id)
            REFERENCES field_descriptors(connector_id, descriptor_version, field_id)
    ) WITHOUT ROWID""",
    """CREATE TABLE connector_audit_ops (
        connector_id TEXT NOT NULL CHECK (
            typeof(connector_id) = 'text' AND length(trim(connector_id)) > 0
        ),
        actor_id INTEGER NOT NULL CHECK (typeof(actor_id) = 'integer'),
        operation_id TEXT NOT NULL,
        action TEXT NOT NULL CHECK (action IN (
            'register', 'validate', 'approve', 'suspend', 'retire', 'apply_repair'
        )),
        payload_digest TEXT NOT NULL,
        expected_rev INTEGER NOT NULL CHECK (typeof(expected_rev) = 'integer'),
        result_rev INTEGER NOT NULL CHECK (typeof(result_rev) = 'integer'),
        result_status TEXT NOT NULL,
        result_json TEXT NOT NULL CHECK (json_valid(result_json)),
        recorded_at TEXT NOT NULL,
        PRIMARY KEY (connector_id, actor_id, operation_id)
    ) WITHOUT ROWID""",
    """CREATE TABLE note_connector_pins (
        note_id INTEGER NOT NULL CHECK (typeof(note_id) = 'integer'),
        connector_id TEXT NOT NULL CHECK (
            typeof(connector_id) = 'text' AND length(trim(connector_id)) > 0
        ),
        descriptor_version INTEGER NOT NULL CHECK (typeof(descriptor_version) = 'integer'),
        observation_id TEXT NOT NULL,
        observation_version TEXT NOT NULL,
        role TEXT NOT NULL CHECK (role IN ('current_basis', 'historical_comparison')),
        pinned_by INTEGER NOT NULL CHECK (typeof(pinned_by) = 'integer'),
        pinned_at TEXT NOT NULL,
        PRIMARY KEY (
            note_id, connector_id, descriptor_version, observation_id, observation_version
        ),
        FOREIGN KEY (connector_id, descriptor_version, observation_id, observation_version)
            REFERENCES connector_observations(
                connector_id, descriptor_version, observation_id, observation_version
            )
    ) WITHOUT ROWID""",
    """CREATE TRIGGER connector_versions_no_update BEFORE UPDATE ON connector_versions
       BEGIN SELECT RAISE(ABORT, 'Connector version is append-only'); END""",
    """CREATE TRIGGER connector_versions_no_delete BEFORE DELETE ON connector_versions
       BEGIN SELECT RAISE(ABORT, 'Connector version is append-only'); END""",
    """CREATE TRIGGER connector_versions_no_replace BEFORE INSERT ON connector_versions
       WHEN EXISTS (SELECT 1 FROM connector_versions
                    WHERE connector_id = NEW.connector_id AND version = NEW.version)
       BEGIN SELECT RAISE(ABORT, 'Connector version is append-only'); END""",
    """CREATE TRIGGER field_descriptors_no_update BEFORE UPDATE ON field_descriptors
       BEGIN SELECT RAISE(ABORT, 'Field descriptor is append-only'); END""",
    """CREATE TRIGGER field_descriptors_no_delete BEFORE DELETE ON field_descriptors
       BEGIN SELECT RAISE(ABORT, 'Field descriptor is append-only'); END""",
    """CREATE TRIGGER field_descriptors_no_replace BEFORE INSERT ON field_descriptors
       WHEN EXISTS (SELECT 1 FROM field_descriptors WHERE connector_id = NEW.connector_id
                    AND descriptor_version = NEW.descriptor_version AND field_id = NEW.field_id)
       BEGIN SELECT RAISE(ABORT, 'Field descriptor is append-only'); END""",
    """CREATE TRIGGER connector_observations_no_update BEFORE UPDATE ON connector_observations
       BEGIN SELECT RAISE(ABORT, 'Connector observation is append-only'); END""",
    """CREATE TRIGGER connector_observations_no_delete BEFORE DELETE ON connector_observations
       BEGIN SELECT RAISE(ABORT, 'Connector observation is append-only'); END""",
    """CREATE TRIGGER connector_observations_no_replace BEFORE INSERT ON connector_observations
       WHEN EXISTS (SELECT 1 FROM connector_observations WHERE connector_id = NEW.connector_id
                    AND descriptor_version = NEW.descriptor_version
                    AND observation_id = NEW.observation_id
                    AND observation_version = NEW.observation_version)
       BEGIN SELECT RAISE(ABORT, 'Connector observation is append-only'); END""",
    """CREATE TRIGGER connector_audit_ops_no_update BEFORE UPDATE ON connector_audit_ops
       BEGIN SELECT RAISE(ABORT, 'Connector audit operation is append-only'); END""",
    """CREATE TRIGGER connector_audit_ops_no_delete BEFORE DELETE ON connector_audit_ops
       BEGIN SELECT RAISE(ABORT, 'Connector audit operation is append-only'); END""",
    """CREATE TRIGGER connector_audit_ops_no_replace BEFORE INSERT ON connector_audit_ops
       WHEN EXISTS (SELECT 1 FROM connector_audit_ops WHERE connector_id = NEW.connector_id
                    AND actor_id = NEW.actor_id AND operation_id = NEW.operation_id)
       BEGIN SELECT RAISE(ABORT, 'Connector audit operation is append-only'); END""",
)
_V5 = (
    """CREATE TABLE app_definitions (
        app_id TEXT NOT NULL,
        version INTEGER NOT NULL CHECK (typeof(version) = 'integer' AND version >= 1),
        schema_version INTEGER NOT NULL CHECK (
            typeof(schema_version) = 'integer' AND schema_version = 1
        ),
        owner_id INTEGER NOT NULL CHECK (typeof(owner_id) = 'integer' AND owner_id > 0),
        title TEXT NOT NULL,
        purpose TEXT NOT NULL,
        subject_type TEXT NOT NULL
            CHECK (subject_type IN ('issuer', 'cohort', 'instrument', 'period_review')),
        default_cutoff_policy TEXT NOT NULL CHECK (default_cutoff_policy IN (
            'as_of_date', 'accepted_utc_inclusive', 'release_vintage_inclusive'
        )),
        audience_request TEXT NOT NULL CHECK (audience_request IN ('private')),
        definition_json TEXT NOT NULL CHECK (json_valid(definition_json)),
        capability_pins_json TEXT NOT NULL CHECK (json_valid(capability_pins_json)),
        definition_sha256 TEXT NOT NULL CHECK (
            typeof(definition_sha256) = 'text' AND length(definition_sha256) = 64
            AND definition_sha256 NOT GLOB '*[^0-9a-f]*' AND instr(definition_sha256, char(0)) = 0
        ),
        catalogue_digest TEXT NOT NULL CHECK (
            typeof(catalogue_digest) = 'text' AND length(catalogue_digest) = 64
            AND catalogue_digest NOT GLOB '*[^0-9a-f]*' AND instr(catalogue_digest, char(0)) = 0
        ),
        created_by INTEGER NOT NULL CHECK (typeof(created_by) = 'integer' AND created_by > 0),
        created_at TEXT NOT NULL,
        PRIMARY KEY (app_id, version)
    ) WITHOUT ROWID""",
    """CREATE TABLE app_state (
        app_id TEXT PRIMARY KEY NOT NULL,
        owner_id INTEGER NOT NULL CHECK (typeof(owner_id) = 'integer' AND owner_id > 0),
        active_version INTEGER NOT NULL CHECK (
            typeof(active_version) = 'integer' AND active_version >= 1
        ),
        status TEXT NOT NULL CHECK (status IN ('private', 'archived')),
        rev INTEGER NOT NULL DEFAULT 1 CHECK (typeof(rev) = 'integer' AND rev >= 1),
        invalidation_seq INTEGER NOT NULL DEFAULT 0 CHECK (
            typeof(invalidation_seq) = 'integer' AND invalidation_seq >= 0
        ),
        updated_at TEXT NOT NULL,
        FOREIGN KEY (app_id, active_version) REFERENCES app_definitions(app_id, version)
    ) WITHOUT ROWID""",
    """CREATE TABLE app_validation_ops (
        app_id TEXT NOT NULL,
        actor_id INTEGER NOT NULL CHECK (typeof(actor_id) = 'integer' AND actor_id > 0),
        operation_id TEXT NOT NULL,
        action TEXT NOT NULL CHECK (action IN (
            'create', 'save_version', 'archive', 'rollback_pointer', 'project_screen_ref'
        )),
        payload_digest TEXT NOT NULL CHECK (
            typeof(payload_digest) = 'text' AND length(payload_digest) = 64
            AND payload_digest NOT GLOB '*[^0-9a-f]*' AND instr(payload_digest, char(0)) = 0
        ),
        expected_rev INTEGER NOT NULL CHECK (
            typeof(expected_rev) = 'integer' AND expected_rev >= 0
        ),
        result_rev INTEGER NOT NULL CHECK (typeof(result_rev) = 'integer' AND result_rev >= 1),
        result_version INTEGER NOT NULL CHECK (
            typeof(result_version) = 'integer' AND result_version >= 1
        ),
        result_status TEXT NOT NULL,
        result_json TEXT NOT NULL CHECK (json_valid(result_json)),
        recorded_at TEXT NOT NULL,
        PRIMARY KEY (app_id, actor_id, operation_id)
    ) WITHOUT ROWID""",
    """CREATE TABLE app_screen_refs (
        app_id TEXT NOT NULL,
        screen_id TEXT NOT NULL,
        owner_id INTEGER NOT NULL CHECK (typeof(owner_id) = 'integer' AND owner_id > 0),
        ref_token TEXT NOT NULL UNIQUE,
        projected_version INTEGER NOT NULL CHECK (
            typeof(projected_version) = 'integer' AND projected_version >= 1
        ),
        projection_seq INTEGER NOT NULL CHECK (
            typeof(projection_seq) = 'integer' AND projection_seq > 0
        ),
        projection_state TEXT NOT NULL CHECK (
            projection_state IN ('pending', 'projected', 'invalidated')
        ),
        updated_at TEXT NOT NULL,
        PRIMARY KEY (app_id, screen_id),
        FOREIGN KEY (app_id, projected_version) REFERENCES app_definitions(app_id, version)
    ) WITHOUT ROWID""",
    """CREATE TABLE app_method_registry (
        method_id TEXT PRIMARY KEY NOT NULL,
        method_version TEXT NOT NULL,
        verification_status TEXT NOT NULL CHECK (
            verification_status IN ('verified', 'unverified', 'revoked', 'held')
        ),
        updated_by INTEGER NOT NULL CHECK (typeof(updated_by) = 'integer' AND updated_by > 0),
        updated_at TEXT NOT NULL
    ) WITHOUT ROWID""",
    "INSERT OR IGNORE INTO schema_meta (key, value) VALUES ('app_projection_seq', '0')",
    """CREATE UNIQUE INDEX app_screen_refs_active_screen ON app_screen_refs(screen_id)
       WHERE projection_state IN ('pending', 'projected')""",
    """CREATE TRIGGER app_definitions_no_update BEFORE UPDATE ON app_definitions
       BEGIN SELECT RAISE(ABORT, 'App definition is append-only'); END""",
    """CREATE TRIGGER app_definitions_no_delete BEFORE DELETE ON app_definitions
       BEGIN SELECT RAISE(ABORT, 'App definition is append-only'); END""",
    """CREATE TRIGGER app_definitions_no_replace BEFORE INSERT ON app_definitions
       WHEN EXISTS (SELECT 1 FROM app_definitions
                    WHERE app_id = NEW.app_id AND version = NEW.version)
       BEGIN SELECT RAISE(ABORT, 'App definition is append-only'); END""",
    """CREATE TRIGGER app_validation_ops_no_update BEFORE UPDATE ON app_validation_ops
       BEGIN SELECT RAISE(ABORT, 'App validation operation is append-only'); END""",
    """CREATE TRIGGER app_validation_ops_no_delete BEFORE DELETE ON app_validation_ops
       BEGIN SELECT RAISE(ABORT, 'App validation operation is append-only'); END""",
    """CREATE TRIGGER app_validation_ops_no_replace BEFORE INSERT ON app_validation_ops
       WHEN EXISTS (SELECT 1 FROM app_validation_ops WHERE app_id = NEW.app_id
                    AND actor_id = NEW.actor_id AND operation_id = NEW.operation_id)
       BEGIN SELECT RAISE(ABORT, 'App validation operation is append-only'); END""",
)
_V6 = (
    """CREATE TABLE desk_roster (
        desk_id TEXT NOT NULL CHECK (
            typeof(desk_id) = 'text' AND length(trim(desk_id)) > 0 AND instr(desk_id, char(0)) = 0
        ),
        account_id INTEGER NOT NULL CHECK (typeof(account_id) = 'integer' AND account_id > 0),
        status TEXT NOT NULL CHECK (status IN ('active', 'removed')),
        roster_rev INTEGER NOT NULL CHECK (typeof(roster_rev) = 'integer' AND roster_rev >= 1),
        updated_by INTEGER NOT NULL CHECK (typeof(updated_by) = 'integer' AND updated_by > 0),
        updated_at TEXT NOT NULL,
        PRIMARY KEY (desk_id, account_id)
    ) WITHOUT ROWID""",
    """CREATE TABLE desk_roster_audit (
        audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
        desk_id TEXT NOT NULL CHECK (
            typeof(desk_id) = 'text' AND length(trim(desk_id)) > 0 AND instr(desk_id, char(0)) = 0
        ),
        account_id INTEGER NOT NULL CHECK (typeof(account_id) = 'integer' AND account_id > 0),
        action TEXT NOT NULL CHECK (action IN ('add', 'remove')),
        roster_rev INTEGER NOT NULL CHECK (typeof(roster_rev) = 'integer' AND roster_rev >= 1),
        reason TEXT NOT NULL CHECK (
            typeof(reason) = 'text' AND length(trim(reason)) > 0 AND instr(reason, char(0)) = 0
        ),
        actor_id INTEGER NOT NULL CHECK (typeof(actor_id) = 'integer' AND actor_id > 0),
        recorded_at TEXT NOT NULL
    )""",
    """CREATE TABLE app_shares (
        share_id TEXT PRIMARY KEY NOT NULL CHECK (
            typeof(share_id) = 'text' AND length(trim(share_id)) > 0
            AND instr(share_id, char(0)) = 0
        ),
        app_id TEXT NOT NULL,
        owner_id INTEGER NOT NULL CHECK (typeof(owner_id) = 'integer' AND owner_id > 0),
        recipient_id INTEGER NOT NULL CHECK (
            typeof(recipient_id) = 'integer' AND recipient_id > 0 AND recipient_id != owner_id
        ),
        desk_id TEXT NOT NULL CHECK (
            typeof(desk_id) = 'text' AND length(trim(desk_id)) > 0 AND instr(desk_id, char(0)) = 0
        ),
        granted_roster_rev INTEGER NOT NULL CHECK (
            typeof(granted_roster_rev) = 'integer' AND granted_roster_rev >= 1
        ),
        granted_version INTEGER NOT NULL CHECK (
            typeof(granted_version) = 'integer' AND granted_version >= 1
        ),
        status TEXT NOT NULL CHECK (status IN ('active', 'revoked')),
        revoked_reason TEXT CHECK (
            (status = 'active' AND revoked_reason IS NULL)
            OR (status = 'revoked' AND typeof(revoked_reason) = 'text'
                AND length(trim(revoked_reason)) > 0 AND instr(revoked_reason, char(0)) = 0)
        ),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        FOREIGN KEY (app_id, granted_version) REFERENCES app_definitions(app_id, version)
    ) WITHOUT ROWID""",
    """CREATE TABLE app_desk_defaults (
        desk_id TEXT NOT NULL CHECK (
            typeof(desk_id) = 'text' AND length(trim(desk_id)) > 0 AND instr(desk_id, char(0)) = 0
        ),
        app_id TEXT NOT NULL,
        approved_version INTEGER NOT NULL CHECK (
            typeof(approved_version) = 'integer' AND approved_version >= 1
        ),
        status TEXT NOT NULL CHECK (status IN ('active', 'withdrawn')),
        approved_by INTEGER NOT NULL CHECK (typeof(approved_by) = 'integer' AND approved_by > 0),
        reason TEXT NOT NULL CHECK (
            typeof(reason) = 'text' AND length(trim(reason)) > 0 AND instr(reason, char(0)) = 0
        ),
        updated_at TEXT NOT NULL,
        PRIMARY KEY (desk_id, app_id),
        FOREIGN KEY (app_id, approved_version) REFERENCES app_definitions(app_id, version)
    ) WITHOUT ROWID""",
    """CREATE UNIQUE INDEX app_shares_active_pair ON app_shares (app_id, recipient_id)
       WHERE status = 'active'""",
    """CREATE TRIGGER desk_roster_audit_no_update BEFORE UPDATE ON desk_roster_audit
       BEGIN SELECT RAISE(ABORT, 'desk_roster_audit is append-only'); END""",
    """CREATE TRIGGER desk_roster_audit_no_delete BEFORE DELETE ON desk_roster_audit
       BEGIN SELECT RAISE(ABORT, 'desk_roster_audit is append-only'); END""",
    """CREATE TRIGGER desk_roster_audit_no_replace BEFORE INSERT ON desk_roster_audit
       WHEN EXISTS (SELECT 1 FROM desk_roster_audit WHERE audit_id = NEW.audit_id)
       BEGIN SELECT RAISE(ABORT, 'desk_roster_audit is append-only'); END""",
    "INSERT OR IGNORE INTO schema_meta (key, value) VALUES ('desk_roster_rev', '0')",
)
_DDL = _V1 + _V3 + _V4 + _V5 + _V6
_V3_TRIGGERS = frozenset(statement.split()[2] for statement in _V3[1:])
_V2_TABLES = _TABLES | IQ_SELECTION_TABLES
_V4_TABLES = frozenset(sql.split()[2] for sql in _V4 if sql.startswith("CREATE TABLE "))
_V4_TRIGGERS = frozenset(sql.split()[2] for sql in _V4 if sql.startswith("CREATE TRIGGER "))
_V5_TABLES = frozenset(sql.split()[2] for sql in _V5 if sql.startswith("CREATE TABLE "))
_V5_TRIGGERS = frozenset(sql.split()[2] for sql in _V5 if sql.startswith("CREATE TRIGGER "))
_V6_TABLES = frozenset(sql.split()[2] for sql in _V6 if sql.startswith("CREATE TABLE "))
_V6_TRIGGERS = frozenset(sql.split()[2] for sql in _V6 if sql.startswith("CREATE TRIGGER "))
# Only the upgrade transaction can attest which immutable receipts predate V3.
# IQ supplies the lineage and operation IDs when a writer first visits each root.
_MARK_V2 = """INSERT INTO schema_meta (key, value)
              SELECT 'v2_receipt:' || note_id, published_at FROM note_publications"""
_MIGRATIONS = (
    (_TABLES, _TRIGGERS, _V2),
    (_V2_TABLES, _TRIGGERS, (_MARK_V2, *_V3)),
    (_V2_TABLES | {"note_lineage_order"}, _TRIGGERS | _V3_TRIGGERS, _V4),
    (
        _V2_TABLES | {"note_lineage_order"} | _V4_TABLES,
        _TRIGGERS | _V3_TRIGGERS | _V4_TRIGGERS,
        _V5,
    ),
    (
        _V2_TABLES | {"note_lineage_order"} | _V4_TABLES | _V5_TABLES,
        _TRIGGERS | _V3_TRIGGERS | _V4_TRIGGERS | _V5_TRIGGERS,
        _V6,
    ),
)


def parse_iq_expiry(value: str) -> datetime | None:
    try:
        expiry = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return expiry if expiry.utcoffset() == timedelta(0) else None


_PURGE_IQ_SQL: Final = (
    ("DELETE FROM iq_selections WHERE iq_expired(expires_at, ?)", 0),
    ("DELETE FROM iq_selection_receipts WHERE iq_expired(expires_at, ?)", 30),
    ("DELETE FROM iq_operation_capabilities WHERE iq_expired(expires_at, ?)", 0),
    ("DELETE FROM iq_starter_handles WHERE iq_expired(expires_at, ?)", 0),
)


def purge_iq_retention(db: sqlite3.Connection, now: datetime) -> None:
    def expired(value: str, days: int) -> bool:
        expiry = parse_iq_expiry(value)
        return expiry is None or expiry <= now - timedelta(days=days)

    db.create_function("iq_expired", 2, expired, deterministic=True)
    for sql, days in _PURGE_IQ_SQL:
        db.execute(sql, (days,))


def iq_workspace_flags(db: sqlite3.Connection, actor: int) -> tuple[bool, bool, bool]:
    preview = db.execute(
        "SELECT enabled FROM user_feature_grants WHERE user_id = ? AND feature = ?",
        (actor, "iq_workspace_preview"),
    ).fetchone() == (1,)
    sql = "SELECT value_json FROM adm_settings WHERE key = ?"
    send, writes = (
        db.execute(sql, (key,)).fetchone() == ("true",)
        for key in ("iq_preview_send_enabled", "iq_selection_writes_enabled")
    )
    return preview, send, writes


def _same_file(path: Path, root: Path) -> bool:
    try:
        return os.path.samefile(path, root)
    except FileNotFoundError:
        return False


def _is_inside(folder: Path, root: Path) -> bool:
    return folder.is_relative_to(root) or any(
        _same_file(path, root) for path in (folder, *folder.parents)
    )


def _is_absolute_local_windows(path: PureWindowsPath) -> bool:
    return path.is_absolute() and not path.drive.startswith("\\\\")


def _inside_local_appdata(folder: PurePath, local_appdata: str | None) -> bool:
    if not local_appdata:
        return False
    paths = (PureWindowsPath(local_appdata), PureWindowsPath(str(folder)))
    if not all(_is_absolute_local_windows(path) for path in paths):
        return False
    base, target = (
        [part.casefold() for part in PureWindowsPath(ntpath.normpath(str(path))).parts]
        for path in paths
    )
    return target[: len(base)] == base


def _check_windows_folder(folder: Path) -> None:
    local = os.environ.get("LOCALAPPDATA", "")
    if not _is_absolute_local_windows(PureWindowsPath(local)) or not _inside_local_appdata(
        folder, os.path.realpath(local)
    ):
        raise TrustZoneViolation("The host storage folder must be inside your own %LOCALAPPDATA%.")


def _check_no_acl(target: Path) -> None:
    if not sys.platform.startswith("linux"):
        return
    try:
        attributes = os.listxattr(target)
    except OSError as error:
        if error.errno in (errno.ENOTSUP, errno.EOPNOTSUPP):
            return  # An unsupported filesystem cannot carry a POSIX ACL.
        raise
    if _ACL_ATTRIBUTES.intersection(attributes):
        raise TrustZoneViolation(f"The host storage path has a POSIX access-control list: {target}")


def _check_owner_only(info: os.stat_result, message: str) -> None:
    if info.st_uid != os.geteuid() or info.st_mode & 0o077:
        raise TrustZoneViolation(message)


def _create_private_file(path: Path) -> None:
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        pass  # The file is checked after creation, including when another opener made it.
    else:
        try:
            os.fchmod(fd, 0o600)
        finally:
            os.close(fd)


def _check_private_file(path: Path) -> None:
    try:
        info = path.lstat()
    except FileNotFoundError as error:
        raise StoreError("The host database does not exist.") from error
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise TrustZoneViolation("The host database must be a private regular file with one link.")
    _check_owner_only(info, "The host database must be a private regular file.")
    _check_no_acl(path)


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


def open_host_private(
    folder: Path, *, shared_root: Path | None = None, read_only: bool = False
) -> sqlite3.Connection:
    """Open the host database in a private folder, creating it only for a writer."""
    if os.name == "nt" and not folder.is_absolute():
        raise TrustZoneViolation("The host storage folder must be an absolute Windows path.")
    folder = _checked_local_folder(folder)
    if os.name == "nt":
        _check_windows_folder(folder)
    if shared_root is not None:
        shared = shared_root.resolve()
        if _is_inside(folder, shared) or _is_inside(shared, folder):
            raise TrustZoneViolation("The host storage folder must be outside the shared root.")
    if not read_only:
        _make_private_folder(folder)
    path = folder / HOST_PRIVATE_FILE
    _check_database_paths(path)
    if os.name == "posix":
        _check_owner_only(folder.lstat(), "The host storage folder must be private.")
        _check_no_acl(folder)
        if not read_only:
            _create_private_file(path)
        _check_private_file(path)
    return _open_sqlite(
        path,
        (HOST_PRIVATE_SCHEMA_VERSION, _DDL + _V2, _MIGRATIONS),
        tables=_V2_TABLES | {"note_lineage_order"} | _V4_TABLES | _V5_TABLES | _V6_TABLES,
        triggers=_TRIGGERS | _V3_TRIGGERS | _V4_TRIGGERS | _V5_TRIGGERS | _V6_TRIGGERS,
        read_only=read_only,
    )
