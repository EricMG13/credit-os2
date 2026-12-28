"""The additive, independent IQ scenario checkpoint and transfer family."""

import sqlite3
from typing import Final

from deploy_workflow.iq import install

DDL: tuple[str, ...] = (
    """CREATE TABLE scenario_checkpoints (
        id TEXT PRIMARY KEY CHECK (length(id) = 32 AND id NOT GLOB '*[^0-9a-f]*'),
        actor_id INTEGER NOT NULL,
        operation_id TEXT NOT NULL CHECK (length(trim(operation_id)) > 0),
        issuer_id TEXT NOT NULL,
        session_id TEXT,
        baseline_run_folder TEXT NOT NULL,
        baseline_edition INTEGER NOT NULL CHECK (baseline_edition >= 1),
        baseline_digest TEXT NOT NULL,
        title TEXT NOT NULL,
        revision INTEGER NOT NULL DEFAULT 1 CHECK (revision = 1),
        tax_wc_mode TEXT NOT NULL CHECK (tax_wc_mode IN ('separate', 'combined')),
        assumptions_json TEXT NOT NULL CHECK (json_valid(assumptions_json)),
        dated_liquidity_json TEXT NOT NULL CHECK (json_valid(dated_liquidity_json)),
        outputs_json TEXT NOT NULL CHECK (json_valid(outputs_json)),
        created_at TEXT NOT NULL,
        UNIQUE(actor_id, operation_id)
    ) WITHOUT ROWID""",
    """CREATE TABLE scenario_transfers (
        id TEXT PRIMARY KEY CHECK (length(id) = 32 AND id NOT GLOB '*[^0-9a-f]*'),
        checkpoint_id TEXT NOT NULL REFERENCES scenario_checkpoints(id),
        actor_id INTEGER NOT NULL,
        operation_id TEXT NOT NULL CHECK (length(trim(operation_id)) > 0),
        source_snapshot_revision_id TEXT NOT NULL,
        expected_snapshot_version INTEGER NOT NULL CHECK (expected_snapshot_version >= 1),
        committed_snapshot_revision_id TEXT,
        committed_snapshot_version INTEGER,
        status TEXT NOT NULL CHECK (
            status IN ('checkpoint_only', 'transferred', 'conflict', 'baseline_changed')
        ),
        receipt_json TEXT CHECK (receipt_json IS NULL OR json_valid(receipt_json)),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        CHECK ((committed_snapshot_revision_id IS NOT NULL) = (status = 'transferred')),
        CHECK ((committed_snapshot_version IS NOT NULL) = (status = 'transferred')),
        CHECK (
            status <> 'transferred' OR committed_snapshot_version = expected_snapshot_version + 1
        ),
        UNIQUE(checkpoint_id, operation_id)
    ) WITHOUT ROWID""",
)

FAMILY: Final[install.Family] = install.Family("scenarios", 1, DDL, migrations=())


def has_scenario_tables(db: sqlite3.Connection) -> bool:
    count = db.execute(
        """SELECT COUNT(*) FROM sqlite_schema WHERE type = 'table'
           AND name IN ('scenario_checkpoints', 'scenario_transfers')"""
    ).fetchone()[0]
    return int(count) == 2
