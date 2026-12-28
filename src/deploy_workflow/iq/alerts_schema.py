"""SQLite schema for IQ monitors, retained alerts and cover history.

For deterministic key expressions, the guards work with recursive triggers off.
SQLite can evaluate a deliberately non-deterministic key twice in a single-row
``INSERT … VALUES``. With recursive triggers off, this can reach REPLACE's
conflict handling. This is tampering, like dropping a trigger or editing the
schema. ``PRAGMA ignore_check_constraints`` disables CHECK-enforced rules.
Any connection can write to ``sqlite_sequence``.
"""

import sqlite3

from deploy_workflow.iq import install

TABLES = (
    "monitors",
    "monitor_state",
    "observations",
    "alerts",
    "receipts",
    "covers",
    "cover_access",
)

SCHEMA: str = """
CREATE TABLE monitors (
    id INTEGER PRIMARY KEY AUTOINCREMENT CHECK (typeof(id) = 'integer' AND id >= 1),
    owner_id INTEGER NOT NULL,
    sheet_id INTEGER NOT NULL,
    idea_id INTEGER NOT NULL,
    version_n INTEGER NOT NULL CHECK (typeof(version_n) = 'integer' AND version_n >= 1),
    issuer_key TEXT NOT NULL,
    claim_id TEXT NOT NULL,
    feed_id TEXT NOT NULL,
    instrument TEXT NOT NULL,
    measure TEXT NOT NULL,
    unit TEXT NOT NULL,
    currency TEXT,
    op TEXT NOT NULL CHECK (op IN ('above', 'below')),
    threshold TEXT NOT NULL,
    set_at TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('active', 'ended')),
    rev INTEGER NOT NULL CHECK (typeof(rev) = 'integer' AND rev >= 1),
    ended_by INTEGER,
    ended_at TEXT,
    CHECK ((state = 'ended') = (ended_by IS NOT NULL)),
    CHECK ((state = 'ended') = (ended_at IS NOT NULL))
);

CREATE TABLE monitor_state (
    monitor_id INTEGER PRIMARY KEY REFERENCES monitors(id)
        CHECK (typeof(monitor_id) = 'integer' AND monitor_id >= 1),
    rev INTEGER NOT NULL CHECK (typeof(rev) = 'integer' AND rev >= 0),
    last_attempt_at TEXT,
    last_attempt_failed TEXT,
    last_success_at TEXT,
    last_data_date TEXT,
    last_value TEXT,
    last_condition INTEGER CHECK (last_condition IN (0, 1)),
    next_data_from TEXT,
    next_expected_at TEXT,
    open_gap TEXT,
    CHECK ((last_data_date IS NULL) = (last_value IS NULL)),
    CHECK ((last_value IS NULL) = (last_condition IS NULL)),
    CHECK ((next_data_from IS NULL) = (next_expected_at IS NULL)),
    CHECK (open_gap IS NULL OR (next_expected_at IS NOT NULL AND open_gap = next_expected_at))
);

CREATE TABLE observations (
    id INTEGER PRIMARY KEY AUTOINCREMENT CHECK (typeof(id) = 'integer' AND id >= 1),
    monitor_id INTEGER NOT NULL REFERENCES monitors(id),
    as_of TEXT NOT NULL,
    value TEXT NOT NULL,
    recorded_at TEXT NOT NULL
);

CREATE TABLE alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT CHECK (typeof(id) = 'integer' AND id >= 1),
    monitor_id INTEGER NOT NULL REFERENCES monitors(id),
    kind TEXT NOT NULL CHECK (
        kind IN ('breach_at_set', 'breach_on_return', 'crossed', 'correction', 'no_data')
    ),
    observation_as_of TEXT,
    value TEXT,
    previous_value TEXT,
    breached INTEGER CHECK (breached IN (0, 1)),
    gap_expected_at TEXT,
    last_data_date TEXT,
    last_value TEXT,
    last_success_at TEXT,
    read_failure TEXT,
    freshness TEXT NOT NULL CHECK (
        freshness IN ('on_time', 'overdue', 'read_failed', 'on_publication')
    ),
    stale INTEGER NOT NULL CHECK (stale IN (0, 1)),
    raised_at TEXT NOT NULL,
    CHECK ((kind = 'no_data') = (gap_expected_at IS NOT NULL)),
    CHECK (kind != 'correction' OR previous_value IS NOT NULL)
);

CREATE UNIQUE INDEX alerts_one_no_data_per_gap
ON alerts (monitor_id, gap_expected_at) WHERE kind = 'no_data';

CREATE TABLE receipts (
    id INTEGER PRIMARY KEY AUTOINCREMENT CHECK (typeof(id) = 'integer' AND id >= 1),
    alert_id INTEGER NOT NULL REFERENCES alerts(id),
    recipient_id INTEGER NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('owner', 'cover')),
    cover_ref INTEGER REFERENCES covers(id),
    state TEXT NOT NULL CHECK (state IN ('new', 'seen')),
    rev INTEGER NOT NULL CHECK (typeof(rev) = 'integer' AND rev >= 1),
    created_at TEXT NOT NULL,
    seen_at TEXT,
    decision TEXT CHECK (decision IN ('no_change', 'revise', 'watch')),
    decided_at TEXT,
    UNIQUE (alert_id, recipient_id),
    CHECK ((role = 'cover') = (cover_ref IS NOT NULL)),
    CHECK ((state = 'seen') = (seen_at IS NOT NULL)),
    CHECK (decision IS NULL OR role = 'owner'),
    CHECK ((decision IS NULL) = (decided_at IS NULL)),
    CHECK (decision IS NULL OR state = 'seen')
);

CREATE TABLE covers (
    id INTEGER PRIMARY KEY AUTOINCREMENT CHECK (typeof(id) = 'integer' AND id >= 1),
    owner_id INTEGER NOT NULL,
    cover_id INTEGER NOT NULL,
    topic_ids TEXT NOT NULL,
    issuer_keys TEXT NOT NULL,
    starts TEXT NOT NULL,
    ends TEXT NOT NULL,
    set_by INTEGER NOT NULL,
    set_at TEXT NOT NULL,
    reason TEXT,
    state TEXT NOT NULL CHECK (state IN ('active', 'ended')),
    rev INTEGER NOT NULL CHECK (typeof(rev) = 'integer' AND rev >= 1),
    ended_by INTEGER,
    ended_at TEXT,
    CHECK (typeof(cover_id) = 'integer' AND cover_id != owner_id),
    CHECK (set_by = owner_id OR reason IS NOT NULL),
    CHECK ((state = 'ended') = (ended_by IS NOT NULL)),
    CHECK ((state = 'ended') = (ended_at IS NOT NULL))
);

CREATE TABLE cover_access (
    id INTEGER PRIMARY KEY AUTOINCREMENT CHECK (typeof(id) = 'integer' AND id >= 1),
    cover_ref INTEGER NOT NULL REFERENCES covers(id),
    actor_id INTEGER NOT NULL,
    action TEXT NOT NULL CHECK (
        action IN ('list_alerts', 'mark_seen', 'view_thesis', 'view_questions',
                   'open_session', 'own_view')
    ),
    subject TEXT NOT NULL,
    at TEXT NOT NULL
);

CREATE TRIGGER monitors_keep_rows BEFORE DELETE ON monitors
BEGIN
    SELECT RAISE(ABORT, 'Cannot delete monitors');
END;

CREATE TRIGGER monitor_state_keep_rows BEFORE DELETE ON monitor_state
BEGIN
    SELECT RAISE(ABORT, 'Cannot delete monitor_state');
END;

CREATE TRIGGER observations_keep_rows BEFORE DELETE ON observations
BEGIN
    SELECT RAISE(ABORT, 'Cannot delete observations');
END;

CREATE TRIGGER alerts_keep_rows BEFORE DELETE ON alerts
BEGIN
    SELECT RAISE(ABORT, 'Cannot delete alerts');
END;

CREATE TRIGGER receipts_keep_rows BEFORE DELETE ON receipts
BEGIN
    SELECT RAISE(ABORT, 'Cannot delete receipts');
END;

CREATE TRIGGER covers_keep_rows BEFORE DELETE ON covers
BEGIN
    SELECT RAISE(ABORT, 'Cannot delete covers');
END;

CREATE TRIGGER cover_access_keep_rows BEFORE DELETE ON cover_access
BEGIN
    SELECT RAISE(ABORT, 'Cannot delete cover_access');
END;

CREATE TRIGGER monitors_new_key BEFORE INSERT ON monitors
WHEN EXISTS (SELECT 1 FROM monitors WHERE id = NEW.id)
BEGIN
    SELECT RAISE(ABORT, 'Monitor already exists');
END;

CREATE TRIGGER monitor_state_new_key BEFORE INSERT ON monitor_state
WHEN EXISTS (SELECT 1 FROM monitor_state WHERE monitor_id = NEW.monitor_id)
BEGIN
    SELECT RAISE(ABORT, 'Monitor state already exists');
END;

CREATE TRIGGER observations_new_key BEFORE INSERT ON observations
WHEN EXISTS (SELECT 1 FROM observations WHERE id = NEW.id)
BEGIN
    SELECT RAISE(ABORT, 'Observation already exists');
END;

CREATE TRIGGER alerts_new_key BEFORE INSERT ON alerts
WHEN EXISTS (SELECT 1 FROM alerts WHERE id = NEW.id)
    OR (NEW.kind = 'no_data' AND EXISTS (
        SELECT 1 FROM alerts
        WHERE kind = 'no_data' AND monitor_id = NEW.monitor_id
            AND gap_expected_at = NEW.gap_expected_at
    ))
BEGIN
    SELECT RAISE(ABORT, 'Alert already exists');
END;

CREATE TRIGGER receipts_new_key BEFORE INSERT ON receipts
WHEN EXISTS (SELECT 1 FROM receipts WHERE id = NEW.id)
    OR EXISTS (
        SELECT 1 FROM receipts WHERE alert_id = NEW.alert_id AND recipient_id = NEW.recipient_id
    )
BEGIN
    SELECT RAISE(ABORT, 'Receipt already exists');
END;

CREATE TRIGGER covers_new_key BEFORE INSERT ON covers
WHEN EXISTS (SELECT 1 FROM covers WHERE id = NEW.id)
BEGIN
    SELECT RAISE(ABORT, 'Cover already exists');
END;

CREATE TRIGGER cover_access_new_key BEFORE INSERT ON cover_access
WHEN EXISTS (SELECT 1 FROM cover_access WHERE id = NEW.id)
BEGIN
    SELECT RAISE(ABORT, 'Cover access already exists');
END;

CREATE TRIGGER monitors_end_once BEFORE UPDATE ON monitors
WHEN OLD.state IS NOT 'active' OR NEW.state IS NOT 'ended'
    OR NEW.rev IS NOT OLD.rev + 1
    OR NEW.id IS NOT OLD.id
    OR NEW.owner_id IS NOT OLD.owner_id
    OR NEW.sheet_id IS NOT OLD.sheet_id
    OR NEW.idea_id IS NOT OLD.idea_id
    OR NEW.version_n IS NOT OLD.version_n
    OR NEW.issuer_key IS NOT OLD.issuer_key
    OR NEW.claim_id IS NOT OLD.claim_id
    OR NEW.feed_id IS NOT OLD.feed_id
    OR NEW.instrument IS NOT OLD.instrument
    OR NEW.measure IS NOT OLD.measure
    OR NEW.unit IS NOT OLD.unit
    OR NEW.currency IS NOT OLD.currency
    OR NEW.op IS NOT OLD.op
    OR NEW.threshold IS NOT OLD.threshold
    OR NEW.set_at IS NOT OLD.set_at
BEGIN
    SELECT RAISE(ABORT, 'Invalid monitor update');
END;

CREATE TRIGGER monitor_state_advance BEFORE UPDATE ON monitor_state
WHEN NEW.monitor_id IS NOT OLD.monitor_id OR NEW.rev IS NOT OLD.rev + 1
BEGIN
    SELECT RAISE(ABORT, 'Invalid monitor state update');
END;

CREATE TRIGGER observations_immutable BEFORE UPDATE ON observations
BEGIN
    SELECT RAISE(ABORT, 'Cannot update observations');
END;

CREATE TRIGGER alerts_immutable BEFORE UPDATE ON alerts
BEGIN
    SELECT RAISE(ABORT, 'Cannot update alerts');
END;

CREATE TRIGGER receipts_advance BEFORE UPDATE ON receipts
WHEN NEW.state IS NOT 'seen'
    OR (OLD.state = 'seen' AND (OLD.decision IS NOT NULL OR NEW.decision IS NULL))
    OR (OLD.seen_at IS NOT NULL AND NEW.seen_at IS NOT OLD.seen_at)
    OR NEW.rev IS NOT OLD.rev + 1
    OR NEW.id IS NOT OLD.id
    OR NEW.alert_id IS NOT OLD.alert_id
    OR NEW.recipient_id IS NOT OLD.recipient_id
    OR NEW.role IS NOT OLD.role
    OR NEW.cover_ref IS NOT OLD.cover_ref
    OR NEW.created_at IS NOT OLD.created_at
BEGIN
    SELECT RAISE(ABORT, 'Invalid receipt update');
END;

CREATE TRIGGER covers_end_once BEFORE UPDATE ON covers
WHEN OLD.state IS NOT 'active' OR NEW.state IS NOT 'ended'
    OR NEW.rev IS NOT OLD.rev + 1
    OR NEW.id IS NOT OLD.id
    OR NEW.owner_id IS NOT OLD.owner_id
    OR NEW.cover_id IS NOT OLD.cover_id
    OR NEW.topic_ids IS NOT OLD.topic_ids
    OR NEW.issuer_keys IS NOT OLD.issuer_keys
    OR NEW.starts IS NOT OLD.starts
    OR NEW.ends IS NOT OLD.ends
    OR NEW.set_by IS NOT OLD.set_by
    OR NEW.set_at IS NOT OLD.set_at
    OR NEW.reason IS NOT OLD.reason
BEGIN
    SELECT RAISE(ABORT, 'Invalid cover update');
END;

CREATE TRIGGER cover_access_immutable BEFORE UPDATE ON cover_access
BEGIN
    SELECT RAISE(ABORT, 'Cannot update cover_access');
END;
"""


def _cut(schema: str) -> tuple[str, ...]:
    """Cut the schema into its statements, each exactly as written."""
    statements: list[str] = []
    statement = ""
    for line in schema.splitlines(keepends=True):
        statement += line
        if sqlite3.complete_statement(statement):
            statements.append(statement)
            statement = ""
    if statement.strip():
        raise ValueError("Unterminated SQL statement in alerts schema.")
    return tuple(statements)


DDL: tuple[str, ...] = _cut(SCHEMA)
ALERTS = install.Family(name="alerts", version=1, ddl=DDL)


def create_tables(db: sqlite3.Connection) -> None:
    """Install the schema without committing the caller's transaction (unit tests only)."""
    # executescript would commit a pending transaction in legacy transaction mode.
    for statement in DDL:
        db.execute(statement)
