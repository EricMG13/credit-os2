"""IQ slice 1b tables: the DDL, and the family the shared installer installs."""

import sqlite3
from collections.abc import Mapping

from deploy_workflow.iq import install


def _table(
    name: str,
    ddl: str,
    refuse_duplicate: str,
    *,
    indexes: tuple[str, ...] = (),
    refuse_update: str = "1",
) -> tuple[str, ...]:
    # A replacing insert can delete a row without firing a delete trigger.
    # Guard the keys before SQLite applies its conflict policy.
    # Keep rowids positive so an unassigned NEW rowid cannot match a saved row.
    return (
        ddl.strip(),
        *indexes,
        refuse_duplicate.strip(),
        f"""
CREATE TRIGGER {name}_positive_rowid AFTER INSERT ON {name}
WHEN NEW.rowid <= 0
BEGIN
    SELECT RAISE(ABORT, 'invalid row id');
END;
""".strip(),
        f"""
CREATE TRIGGER {name}_guard_update BEFORE UPDATE ON {name}
WHEN {refuse_update}
BEGIN
    SELECT RAISE(ABORT, 'update refused');
END;
""".strip(),
        f"""
CREATE TRIGGER {name}_no_delete BEFORE DELETE ON {name}
BEGIN
    SELECT RAISE(ABORT, 'delete refused');
END;
""".strip(),
    )


_STATEMENTS = {
    "outbound_log": _table(
        "outbound_log",
        """
CREATE TABLE outbound_log (
    id INTEGER PRIMARY KEY NOT NULL,
    session_id TEXT NOT NULL CHECK (
        typeof(session_id) = 'text' AND length(session_id) = 32
        AND session_id NOT GLOB '*[^0-9a-f]*' AND instr(session_id, char(0)) = 0
    ),
    message_id INTEGER,
    call_key TEXT NOT NULL UNIQUE,
    tool TEXT NOT NULL CHECK (tool IN ('web_search', 'mcp', 'sec_fetch', 'unknown')),
    tool_name TEXT NOT NULL,
    server_id INTEGER,
    label TEXT NOT NULL CHECK (label IN ('public', 'private')),
    query TEXT NOT NULL,
    outcome TEXT NOT NULL CHECK (outcome IN (
        'allowed', 'private_session', 'free_text', 'bad_ask', 'unknown_tool',
        'leak:blocked_bloomberg_loan_id', 'leak:blocked_email_address',
        'leak:blocked_private_marker', 'leak:blocked_portal_host',
        'leak:blocked_private_name', 'leak:blocked_protected_prose'
    )),
    notice_kind TEXT NOT NULL CHECK (notice_kind IN (
        'web_search', 'mcp_list', 'mcp_call', 'sec_fetch', 'malformed', 'unknown_tool'
    )),
    shown TEXT NOT NULL,
    at TEXT NOT NULL
);
""",
        """
CREATE TRIGGER outbound_log_no_replacement BEFORE INSERT ON outbound_log
WHEN EXISTS (SELECT 1 FROM outbound_log WHERE id = NEW.id OR call_key = NEW.call_key)
BEGIN
    SELECT RAISE(ABORT, 'row already exists');
END;
""",
    ),
    "outbound_notice": _table(
        "outbound_notice",
        """
CREATE TABLE outbound_notice (
    id INTEGER PRIMARY KEY NOT NULL,
    outbound_log_id INTEGER NOT NULL UNIQUE,
    session_id TEXT NOT NULL CHECK (
        typeof(session_id) = 'text' AND length(session_id) = 32
        AND session_id NOT GLOB '*[^0-9a-f]*' AND instr(session_id, char(0)) = 0
    ),
    sentence TEXT NOT NULL,
    at TEXT NOT NULL
);
""",
        """
CREATE TRIGGER outbound_notice_no_replacement BEFORE INSERT ON outbound_notice
WHEN EXISTS (
    SELECT 1 FROM outbound_notice WHERE id = NEW.id OR outbound_log_id = NEW.outbound_log_id
)
BEGIN
    SELECT RAISE(ABORT, 'row already exists');
END;
""",
    ),
    "signal_carry": _table(
        "signal_carry",
        """
CREATE TABLE signal_carry (
    holder_kind TEXT NOT NULL CHECK (holder_kind IN (
        'session', 'message', 'memory', 'subagent', 'draft'
    )),
    holder_id TEXT NOT NULL,
    source_id INTEGER NOT NULL,
    source_kind TEXT NOT NULL,
    source_url TEXT NOT NULL,
    used_excerpt INTEGER NOT NULL CHECK (used_excerpt IN (0, 1)),
    ai_epoch INTEGER NOT NULL,
    excerpt_epoch INTEGER NOT NULL,
    store_id TEXT NOT NULL CHECK (
        length(store_id) = 16 AND store_id NOT GLOB '*[^0-9a-f]*'
        AND instr(store_id, char(0)) = 0 AND typeof(store_id) = 'text'
    ),
    at TEXT NOT NULL,
    CHECK (
        typeof(holder_id) = 'text' AND instr(holder_id, char(0)) = 0 AND CASE holder_kind
            WHEN 'session' THEN length(holder_id) = 32 AND holder_id NOT GLOB '*[^0-9a-f]*'
            ELSE holder_id = CAST(CAST(holder_id AS INTEGER) AS TEXT)
        END
    ),
    PRIMARY KEY (
        holder_kind, holder_id, store_id, source_id, source_kind, source_url,
        used_excerpt, ai_epoch, excerpt_epoch
    )
);
""",
        """
CREATE TRIGGER signal_carry_no_replacement BEFORE INSERT ON signal_carry
WHEN EXISTS (
    SELECT 1 FROM signal_carry
    WHERE rowid = NEW.rowid OR (
        holder_kind = NEW.holder_kind AND holder_id = NEW.holder_id AND store_id = NEW.store_id
        AND source_id = NEW.source_id AND source_kind = NEW.source_kind
        AND source_url = NEW.source_url AND used_excerpt = NEW.used_excerpt
        AND ai_epoch = NEW.ai_epoch AND excerpt_epoch = NEW.excerpt_epoch
    )
)
BEGIN
    SELECT RAISE(ABORT, 'row already exists');
END;
""",
    ),
    "signal_closed": _table(
        "signal_closed",
        """
CREATE TABLE signal_closed (
    session_id TEXT NOT NULL CHECK (
        typeof(session_id) = 'text' AND length(session_id) = 32
        AND session_id NOT GLOB '*[^0-9a-f]*' AND instr(session_id, char(0)) = 0
    ) UNIQUE,
    message_id INTEGER,
    at TEXT NOT NULL
);
""",
        """
CREATE TRIGGER signal_closed_no_replacement BEFORE INSERT ON signal_closed
WHEN EXISTS (SELECT 1 FROM signal_closed WHERE rowid = NEW.rowid OR session_id = NEW.session_id)
BEGIN
    SELECT RAISE(ABORT, 'row already exists');
END;
""",
    ),
    "memory_revs": _table(
        "memory_revs",
        """
CREATE TABLE memory_revs (
    memory_id INTEGER NOT NULL,
    rev INTEGER NOT NULL,
    owner_id INTEGER NOT NULL,
    label TEXT NOT NULL CHECK (label IN ('public', 'private')),
    text TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('active', 'removed')),
    written_in_session TEXT CHECK (
        written_in_session IS NULL OR (
            typeof(written_in_session) = 'text' AND length(written_in_session) = 32
            AND written_in_session NOT GLOB '*[^0-9a-f]*'
            AND instr(written_in_session, char(0)) = 0
        )
    ),
    created_at TEXT NOT NULL,
    changed_at TEXT NOT NULL,
    PRIMARY KEY (memory_id, rev)
);
""",
        """
CREATE TRIGGER memory_revs_no_replacement BEFORE INSERT ON memory_revs
WHEN EXISTS (
    SELECT 1 FROM memory_revs
    WHERE rowid = NEW.rowid OR (memory_id = NEW.memory_id AND rev = NEW.rev)
)
BEGIN
    SELECT RAISE(ABORT, 'row already exists');
END;
""",
    ),
    "sec_files": _table(
        "sec_files",
        """
CREATE TABLE sec_files (
    id INTEGER PRIMARY KEY NOT NULL,
    session_id TEXT NOT NULL CHECK (
        typeof(session_id) = 'text' AND length(session_id) = 32
        AND session_id NOT GLOB '*[^0-9a-f]*' AND instr(session_id, char(0)) = 0
    ),
    origin TEXT NOT NULL CHECK (
        CASE WHEN typeof(origin) = 'text' AND instr(origin, char(0)) = 0 AND json_valid(origin)
            THEN json_type(origin, '$.name') IS 'text'
            ELSE 0
        END
    )
);
""",
        """
CREATE TRIGGER sec_files_no_replacement BEFORE INSERT ON sec_files
BEGIN
    SELECT RAISE(ABORT, 'duplicate origin name') WHERE (
        SELECT count(*) FROM json_each(CASE WHEN json_valid(NEW.origin) THEN NEW.origin END)
        WHERE key = 'name'
    ) > 1;
    SELECT RAISE(ABORT, 'row already exists') WHERE EXISTS (
        SELECT 1 FROM sec_files
        WHERE id = NEW.id OR (
            session_id = NEW.session_id AND json_extract(origin, '$.name') =
                CASE WHEN json_valid(NEW.origin) THEN json_extract(NEW.origin, '$.name') END
        )
    );
END;
""",
        indexes=(
            (
                "CREATE UNIQUE INDEX sec_files_session_name "
                "ON sec_files (session_id, json_extract(origin, '$.name'));"
            ),
        ),
    ),
    "mcp_servers": _table(
        "mcp_servers",
        """
CREATE TABLE mcp_servers (
    id INTEGER PRIMARY KEY NOT NULL,
    name TEXT NOT NULL UNIQUE,
    url TEXT NOT NULL,
    host TEXT NOT NULL,
    label TEXT NOT NULL CHECK (label IN ('public', 'private')),
    state TEXT NOT NULL CHECK (state IN ('approved', 'removed')),
    rev INTEGER NOT NULL,
    approved_by INTEGER NOT NULL,
    approved_at TEXT NOT NULL,
    removed_by INTEGER,
    removed_at TEXT,
    removed_reason TEXT,
    CHECK (
        (state = 'approved' AND removed_by IS NULL AND removed_at IS NULL
            AND removed_reason IS NULL)
        OR (state = 'removed' AND removed_by IS NOT NULL AND removed_at IS NOT NULL
            AND removed_reason IS NOT NULL)
    )
);
""",
        """
CREATE TRIGGER mcp_servers_no_replacement BEFORE INSERT ON mcp_servers
BEGIN
    SELECT RAISE(ABORT, 'new server must be approved') WHERE NEW.state <> 'approved';
    SELECT RAISE(ABORT, 'row already exists')
    WHERE EXISTS (SELECT 1 FROM mcp_servers WHERE id = NEW.id OR name = NEW.name);
END;
""",
        # An UPDATE OR REPLACE must not be able to evict another server either.
        refuse_update="""
    NEW.id IS NOT OLD.id OR NEW.name IS NOT OLD.name OR NEW.url IS NOT OLD.url
    OR NEW.host IS NOT OLD.host OR NEW.label IS NOT OLD.label
    OR NEW.approved_by IS NOT OLD.approved_by OR NEW.approved_at IS NOT OLD.approved_at
    OR OLD.state IS NOT 'approved' OR NEW.state IS NOT 'removed'
    OR NEW.rev IS NOT (OLD.rev + 1)
    OR NEW.removed_by IS NULL OR NEW.removed_at IS NULL OR NEW.removed_reason IS NULL
        """.strip(),
    ),
    "drafts": _table(
        "drafts",
        """
CREATE TABLE drafts (
    id INTEGER PRIMARY KEY NOT NULL,
    session_id TEXT NOT NULL CHECK (
        typeof(session_id) = 'text' AND length(session_id) = 32
        AND session_id NOT GLOB '*[^0-9a-f]*' AND instr(session_id, char(0)) = 0
    ),
    name TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    stored_in TEXT NOT NULL CHECK (
        typeof(stored_in) = 'text' AND length(stored_in) = 32
        AND stored_in NOT GLOB '*[^0-9a-f]*' AND instr(stored_in, char(0)) = 0
    ),
    label TEXT NOT NULL CHECK (label IN ('public', 'private')),
    origin TEXT NOT NULL CHECK (origin IN ('model', 'sandbox')),
    replaces INTEGER,
    made_at TEXT NOT NULL
);
""",
        """
CREATE TRIGGER drafts_no_replacement BEFORE INSERT ON drafts
WHEN EXISTS (SELECT 1 FROM drafts WHERE id = NEW.id)
BEGIN
    SELECT RAISE(ABORT, 'row already exists');
END;
""",
    ),
}

TABLES: Mapping[str, str] = {
    name: "\n".join(statements) for name, statements in _STATEMENTS.items()
}


DDL: tuple[str, ...] = tuple(
    statement for statements in _STATEMENTS.values() for statement in statements
)
FAMILY: install.Family = install.Family(name="iq1b", version=1, ddl=DDL)


def create_all(db: sqlite3.Connection) -> None:
    """Run each schema statement in the caller's transaction; production installs `FAMILY`."""
    for statement in DDL:
        db.execute(statement)
