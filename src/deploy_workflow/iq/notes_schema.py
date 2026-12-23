"""Additive IQ schema for Research Notes and their attachment scans."""

from typing import Final

from deploy_workflow.iq import install

DDL: tuple[str, ...] = (
    """CREATE TABLE research_notes (
        idea_id INTEGER PRIMARY KEY NOT NULL REFERENCES ideas(id),
        note_kind TEXT NOT NULL CHECK (
            note_kind IN ('note', 'brief', 'comparison', 'committee_memo')
        ),
        mnpi_label TEXT NOT NULL CHECK (mnpi_label IN ('public', 'private')),
        owner_id INTEGER NOT NULL,
        status TEXT NOT NULL CHECK (
            status IN ('draft', 'in_review', 'published', 'superseded', 'withdrawn')
        ),
        supersedes_id INTEGER REFERENCES research_notes(idea_id),
        cos_default INTEGER NOT NULL DEFAULT 1 CHECK (cos_default IN (0, 1)),
        web_lock_reason TEXT,
        snapshot_revision_id TEXT,
        snapshot_html_sha256 TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    ) WITHOUT ROWID""",
    """CREATE TABLE note_file_scans (
        file_id INTEGER PRIMARY KEY NOT NULL REFERENCES files(id),
        idea_id INTEGER NOT NULL REFERENCES research_notes(idea_id),
        scan_status TEXT NOT NULL CHECK (
            scan_status IN ('clean', 'partial_ocr', 'unreadable', 'marker_hit')
        ),
        matched_markers_json TEXT NOT NULL CHECK (
            CASE WHEN json_valid(matched_markers_json)
                 THEN json_type(matched_markers_json) = 'array'
                 ELSE 0 END
        ),
        cleared_by INTEGER,
        cleared_reason TEXT CHECK (cleared_reason IS NULL OR length(trim(cleared_reason)) > 0),
        scanned_at TEXT NOT NULL,
        CHECK ((cleared_by IS NULL) = (cleared_reason IS NULL)),
        CHECK (scan_status <> 'marker_hit' OR cleared_by IS NULL)
    ) WITHOUT ROWID""",
)
FAMILY: Final[install.Family] = install.Family(name="iq2notes", version=1, ddl=DDL)
