"""Fork schema family (`iq1bfork`) for IQ slice 1b."""

from typing import Final

from deploy_workflow.iq import install

DDL: tuple[str, ...] = (
    (
        """CREATE TABLE forks (
    id INTEGER PRIMARY KEY NOT NULL,
    source_session_id TEXT NOT NULL REFERENCES sessions(id) CHECK (
        typeof(source_session_id) = 'text' AND length(source_session_id) = 32
        AND source_session_id NOT GLOB '*[^0-9a-f]*' AND instr(source_session_id, char(0)) = 0
    ),
    target_session_id TEXT NOT NULL UNIQUE REFERENCES sessions(id) CHECK (
        typeof(target_session_id) = 'text' AND length(target_session_id) = 32
        AND target_session_id NOT GLOB '*[^0-9a-f]*' AND instr(target_session_id, char(0)) = 0
    ),
    owner_id INTEGER NOT NULL CHECK (typeof(owner_id) = 'integer' AND owner_id > 0),
    kind TEXT NOT NULL CHECK (kind IN ('edit', 'regenerate', 'branch')),
    source_message_id INTEGER CHECK (
        source_message_id IS NULL OR typeof(source_message_id) = 'integer'
    ),
    boundary_event_id TEXT CHECK (
        boundary_event_id IS NULL OR (
            typeof(boundary_event_id) = 'text' AND length(boundary_event_id) > 0
            AND instr(boundary_event_id, char(0)) = 0
        )
    ),
    source_label TEXT NOT NULL CHECK (source_label IN ('public', 'private')),
    state TEXT NOT NULL CHECK (state IN ('pending', 'ready', 'failed')),
    error_code TEXT CHECK (
"""
        "        (state = 'failed' AND error_code IS NOT NULL "
        "AND error_code IN ('fork_failed', 'start_up_interrupted'))\n"
        """        OR (state <> 'failed' AND error_code IS NULL)
    ),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    CHECK (source_session_id <> target_session_id),
    CHECK ((kind IN ('edit', 'regenerate') AND source_message_id IS NOT NULL) OR kind = 'branch')
);"""
    ),
    "CREATE INDEX forks_by_source ON forks(source_session_id);",
    "CREATE INDEX forks_by_owner_state ON forks(owner_id, state);",
    """CREATE TRIGGER forks_no_replacement BEFORE INSERT ON forks
BEGIN
    SELECT RAISE(ABORT, 'new fork must be pending') WHERE NEW.state <> 'pending';
    SELECT RAISE(ABORT, 'row already exists')
    WHERE EXISTS (
        SELECT 1 FROM forks WHERE id = NEW.id OR target_session_id = NEW.target_session_id
    );
END;""",
    """CREATE TRIGGER forks_positive_rowid AFTER INSERT ON forks
WHEN NEW.rowid <= 0
BEGIN
    SELECT RAISE(ABORT, 'invalid row id');
END;""",
    """CREATE TRIGGER forks_guard_update BEFORE UPDATE ON forks
WHEN NOT (
    OLD.id IS NEW.id
    AND OLD.source_session_id IS NEW.source_session_id
    AND OLD.target_session_id IS NEW.target_session_id
    AND OLD.owner_id IS NEW.owner_id
    AND OLD.kind IS NEW.kind
    AND OLD.source_message_id IS NEW.source_message_id
    AND OLD.boundary_event_id IS NEW.boundary_event_id
    AND OLD.source_label IS NEW.source_label
    AND OLD.created_at IS NEW.created_at
    AND OLD.state = 'pending'
    AND NEW.state IN ('ready', 'failed')
)
BEGIN
    SELECT RAISE(ABORT, 'update refused');
END;""",
    """CREATE TRIGGER forks_no_delete BEFORE DELETE ON forks
BEGIN
    SELECT RAISE(ABORT, 'delete refused');
END;""",
    """CREATE TABLE fork_message_events (
    message_id INTEGER PRIMARY KEY NOT NULL REFERENCES messages(id),
    sdk_event_id TEXT NOT NULL CHECK (
        typeof(sdk_event_id) = 'text' AND length(sdk_event_id) > 0
        AND instr(sdk_event_id, char(0)) = 0
    )
);""",
    "CREATE INDEX fork_message_events_by_event ON fork_message_events(sdk_event_id);",
    """CREATE TRIGGER fork_message_events_no_replacement BEFORE INSERT ON fork_message_events
WHEN EXISTS (SELECT 1 FROM fork_message_events WHERE message_id = NEW.message_id)
BEGIN
    SELECT RAISE(ABORT, 'row already exists');
END;""",
    """CREATE TRIGGER fork_message_events_positive_rowid AFTER INSERT ON fork_message_events
WHEN NEW.rowid <= 0
BEGIN
    SELECT RAISE(ABORT, 'invalid row id');
END;""",
    """CREATE TRIGGER fork_message_events_guard_update BEFORE UPDATE ON fork_message_events
BEGIN
    SELECT RAISE(ABORT, 'update refused');
END;""",
    """CREATE TRIGGER fork_message_events_no_delete BEFORE DELETE ON fork_message_events
BEGIN
    SELECT RAISE(ABORT, 'delete refused');
END;""",
)
FAMILY: Final[install.Family] = install.Family(name="iq1bfork", version=1, ddl=DDL)
