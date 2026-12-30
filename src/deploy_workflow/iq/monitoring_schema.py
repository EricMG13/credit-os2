"""Additive IQ schema for monitoring facts, document pins and review history."""

import sqlite3
from typing import Final

from deploy_workflow.iq import install

V1_DDL = (
    """CREATE TABLE doc_versions (
        doc_id TEXT PRIMARY KEY NOT NULL,
        canonical_doc_key TEXT NOT NULL,
        issuer_id TEXT NOT NULL,
        raw_issuer TEXT NOT NULL,
        instrument_id TEXT NOT NULL,
        stage TEXT NOT NULL CHECK (stage IN ('preliminary', 'executed')),
        release_at TEXT NOT NULL,
        run_folder TEXT NOT NULL,
        run_digest TEXT NOT NULL
            CHECK (length(run_digest) = 64 AND run_digest NOT GLOB '*[^0-9a-f]*'),
        doc_sha256 TEXT NOT NULL
            CHECK (length(doc_sha256) = 64 AND doc_sha256 NOT GLOB '*[^0-9a-f]*'),
        evidence_url TEXT NOT NULL,
        mnpi_label TEXT NOT NULL CHECK (mnpi_label IN ('public', 'private')),
        owner_id INTEGER,
        source_ref TEXT NOT NULL,
        title TEXT NOT NULL,
        verified_by INTEGER NOT NULL,
        verified_at TEXT NOT NULL,
        UNIQUE (issuer_id, instrument_id, canonical_doc_key),
        UNIQUE (issuer_id, instrument_id, stage, doc_sha256)
    )""",
    """CREATE TABLE doc_version_aliases (
        alias_ref TEXT PRIMARY KEY NOT NULL,
        doc_id TEXT NOT NULL REFERENCES doc_versions(doc_id),
        doc_sha256 TEXT NOT NULL
            CHECK (length(doc_sha256) = 64 AND doc_sha256 NOT GLOB '*[^0-9a-f]*'),
        recorded_at TEXT NOT NULL
    )""",
    """CREATE TABLE doc_replacements (
        replacement_id TEXT PRIMARY KEY NOT NULL,
        issuer_id TEXT NOT NULL,
        instrument_id TEXT NOT NULL,
        preliminary_doc_id TEXT NOT NULL REFERENCES doc_versions(doc_id),
        executed_doc_id TEXT NOT NULL REFERENCES doc_versions(doc_id),
        summary TEXT NOT NULL CHECK (length(trim(summary)) > 0),
        verified_by INTEGER NOT NULL,
        verified_at TEXT NOT NULL,
        CHECK (preliminary_doc_id != executed_doc_id),
        UNIQUE (issuer_id, instrument_id, preliminary_doc_id, executed_doc_id)
    )""",
    """CREATE TABLE note_doc_pins (
        note_id INTEGER NOT NULL REFERENCES research_notes(idea_id),
        doc_id TEXT NOT NULL REFERENCES doc_versions(doc_id),
        issuer_id TEXT NOT NULL,
        instrument_id TEXT NOT NULL,
        role TEXT NOT NULL CHECK (role IN ('current_basis', 'historical_comparison')),
        claim_id TEXT,
        pinned_at TEXT NOT NULL,
        PRIMARY KEY (note_id, doc_id)
    )""",
    """CREATE UNIQUE INDEX idx_note_doc_pins_one_current_basis
        ON note_doc_pins(note_id, issuer_id, instrument_id) WHERE role = 'current_basis'""",
    """CREATE TABLE note_doc_pin_ops (
        note_id INTEGER NOT NULL REFERENCES research_notes(idea_id),
        actor_id INTEGER NOT NULL,
        operation_id TEXT NOT NULL,
        payload_digest TEXT NOT NULL,
        result_rev INTEGER NOT NULL,
        recorded_at TEXT NOT NULL,
        PRIMARY KEY (note_id, actor_id, operation_id)
    )""",
    """CREATE TABLE monitoring_publish_ops (
        note_id INTEGER PRIMARY KEY NOT NULL REFERENCES research_notes(idea_id),
        operation_id TEXT NOT NULL,
        addressed_event_ids_json TEXT NOT NULL CHECK (json_valid(addressed_event_ids_json)),
        doc_pins_json TEXT NOT NULL CHECK (json_valid(doc_pins_json)),
        handover_completed INTEGER NOT NULL DEFAULT 0 CHECK (handover_completed IN (0, 1)),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )""",
    """CREATE TABLE monitoring_jobs (
        job_name TEXT PRIMARY KEY NOT NULL CHECK (job_name IN ('signal_spread', 'executed_terms')),
        cursor_json TEXT NOT NULL CHECK (json_valid(cursor_json)),
        last_success_at TEXT,
        retry_count INTEGER NOT NULL DEFAULT 0 CHECK (retry_count >= 0),
        max_retries INTEGER NOT NULL DEFAULT 3 CHECK (max_retries BETWEEN 1 AND 10),
        last_error TEXT,
        paused INTEGER NOT NULL DEFAULT 0 CHECK (paused IN (0, 1)),
        updated_at TEXT NOT NULL
    )""",
    """CREATE TABLE review_events (
        event_id TEXT PRIMARY KEY NOT NULL,
        lineage_root_id INTEGER NOT NULL REFERENCES research_notes(idea_id),
        origin_note_id INTEGER NOT NULL REFERENCES research_notes(idea_id),
        current_note_id INTEGER NOT NULL REFERENCES research_notes(idea_id),
        event_rev INTEGER NOT NULL DEFAULT 1 CHECK (event_rev >= 1),
        trigger_kind TEXT NOT NULL CHECK (trigger_kind IN ('signal_spread', 'executed_terms')),
        idempotency_key TEXT NOT NULL UNIQUE,
        issuer_id TEXT NOT NULL,
        instrument_id TEXT,
        scope_level TEXT NOT NULL CHECK (scope_level IN ('issuer', 'instrument')),
        status TEXT NOT NULL CHECK (status IN ('open', 'revised', 'no_change', 'withdrawn')),
        reason_summary TEXT NOT NULL,
        evidence_json TEXT NOT NULL CHECK (json_valid(evidence_json)),
        opened_at TEXT NOT NULL,
        closed_at TEXT,
        closed_by INTEGER,
        disposition_note_id INTEGER REFERENCES research_notes(idea_id),
        disposition_reason TEXT
            CHECK (disposition_reason IS NULL OR length(trim(disposition_reason)) > 0),
        updated_at TEXT NOT NULL,
        CHECK (status != 'revised' OR disposition_note_id IS NOT NULL)
    )""",
    """CREATE TABLE review_disposition_ops (
        event_id TEXT NOT NULL REFERENCES review_events(event_id),
        actor_id INTEGER NOT NULL,
        operation_id TEXT NOT NULL,
        payload_digest TEXT NOT NULL,
        result_status TEXT NOT NULL,
        result_rev INTEGER NOT NULL,
        recorded_at TEXT NOT NULL,
        PRIMARY KEY (event_id, actor_id, operation_id)
    )""",
    """CREATE TABLE review_event_history (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        event_id TEXT NOT NULL REFERENCES review_events(event_id),
        from_status TEXT,
        to_status TEXT NOT NULL,
        note_id INTEGER NOT NULL REFERENCES research_notes(idea_id),
        actor_id INTEGER,
        detail_json TEXT NOT NULL CHECK (json_valid(detail_json)),
        recorded_at TEXT NOT NULL
    )""",
)
FAMILY: Final[install.Family] = install.Family(name="monitoring", version=1, ddl=V1_DDL)


def has_monitoring_tables(iq: sqlite3.Connection) -> bool:
    tables = iq.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    return FAMILY.tables.issubset(name for (name,) in tables)
