"""Additive IQ workbench schema and session titles."""

from __future__ import annotations

import sqlite3
import unicodedata
from datetime import datetime
from typing import Final, Literal

from deploy_workflow.accounts.store import utc_text
from deploy_workflow.iq import install

LEGACY_SYSTEM_BYTES: Final = 142
MAX_TITLE_LEN: Final = 120
_AUTO_TITLE_LEN: Final = 80
_DISALLOWED = frozenset({"Cc", "Cf", "Cs", "Zl", "Zp"})

DDL: tuple[str, ...] = (
    """CREATE TABLE session_titles (
    session_id TEXT PRIMARY KEY NOT NULL REFERENCES sessions(id) CHECK (
        typeof(session_id) = 'text' AND length(session_id) = 32
        AND session_id NOT GLOB '*[^0-9a-f]*' AND instr(session_id, char(0)) = 0
    ),
    title TEXT NOT NULL CHECK (
        typeof(title) = 'text' AND length(trim(title)) BETWEEN 1 AND 120
        AND instr(title, char(0)) = 0
    ),
    source TEXT NOT NULL CHECK (source IN ('auto', 'user')),
    updated_at TEXT NOT NULL CHECK (typeof(updated_at) = 'text' AND length(updated_at) > 0)
) WITHOUT ROWID;""",
    """CREATE TRIGGER session_titles_guard_update BEFORE UPDATE ON session_titles
WHEN OLD.session_id IS NOT NEW.session_id OR (OLD.source = 'user' AND NEW.source = 'auto')
BEGIN
    SELECT RAISE(ABORT, 'title update refused');
END;""",
    """CREATE TRIGGER session_titles_no_downgrade BEFORE INSERT ON session_titles
WHEN NEW.source = 'auto'
    AND (SELECT source FROM session_titles WHERE session_id = NEW.session_id) = 'user'
BEGIN
    SELECT RAISE(ABORT, 'title downgrade refused');
END;""",
    """CREATE TRIGGER session_titles_no_delete BEFORE DELETE ON session_titles
BEGIN SELECT RAISE(ABORT, 'delete refused'); END;""",
    """CREATE TABLE session_context_state (
    session_id TEXT PRIMARY KEY NOT NULL REFERENCES sessions(id) CHECK (
        typeof(session_id) = 'text' AND length(session_id) = 32
        AND session_id NOT GLOB '*[^0-9a-f]*' AND instr(session_id, char(0)) = 0
    ),
    system_sha256 TEXT NOT NULL CHECK (
        typeof(system_sha256) = 'text' AND length(system_sha256) = 64
        AND system_sha256 NOT GLOB '*[^0-9a-f]*' AND instr(system_sha256, char(0)) = 0
    ),
    recorded_base_bytes INTEGER NOT NULL CHECK (
        typeof(recorded_base_bytes) = 'integer' AND recorded_base_bytes >= 0
    ),
    continuation_framing_bytes INTEGER NOT NULL CHECK (
        typeof(continuation_framing_bytes) = 'integer' AND continuation_framing_bytes >= 0
    ),
    updated_at TEXT NOT NULL CHECK (typeof(updated_at) = 'text' AND length(updated_at) > 0)
);""",
    """CREATE TRIGGER session_context_state_guard_update BEFORE UPDATE ON session_context_state
WHEN OLD.session_id IS NOT NEW.session_id
BEGIN SELECT RAISE(ABORT, 'update refused'); END;""",
    """CREATE TRIGGER session_context_state_no_delete BEFORE DELETE ON session_context_state
BEGIN SELECT RAISE(ABORT, 'delete refused'); END;""",
    """CREATE TABLE turn_inputs (
    message_id INTEGER PRIMARY KEY NOT NULL REFERENCES messages(id) CHECK (
        typeof(message_id) = 'integer' AND message_id > 0
    ),
    skill_ids TEXT NOT NULL CHECK (
        typeof(skill_ids) = 'text' AND instr(skill_ids, char(0)) = 0
        AND json_valid(skill_ids) AND json_type(skill_ids) = 'array'
    ),
    chain_step_ref TEXT CHECK (
        chain_step_ref IS NULL OR (
            typeof(chain_step_ref) = 'text' AND length(chain_step_ref) BETWEEN 1 AND 120
            AND instr(chain_step_ref, char(0)) = 0
        )
    ),
    memory_revs TEXT NOT NULL CHECK (
        typeof(memory_revs) = 'text' AND instr(memory_revs, char(0)) = 0
        AND json_valid(memory_revs) AND json_type(memory_revs) = 'array'
    ),
    model_prompt TEXT NOT NULL CHECK (
        typeof(model_prompt) = 'text' AND length(model_prompt) >= 1
        AND instr(model_prompt, char(0)) = 0
    ),
    input_bytes INTEGER NOT NULL CHECK (typeof(input_bytes) = 'integer' AND input_bytes >= 0),
    system_delta_bytes INTEGER NOT NULL CHECK (
        typeof(system_delta_bytes) = 'integer' AND system_delta_bytes >= 0
    ),
    created_at TEXT NOT NULL CHECK (typeof(created_at) = 'text' AND length(created_at) > 0)
);""",
    """CREATE TRIGGER turn_inputs_no_replacement BEFORE INSERT ON turn_inputs
BEGIN
    SELECT RAISE(ABORT, 'assistant message required') WHERE NOT EXISTS (
        SELECT 1 FROM messages WHERE id = NEW.message_id AND role = 'assistant'
    );
    SELECT RAISE(ABORT, 'row already exists')
    WHERE EXISTS (SELECT 1 FROM turn_inputs WHERE message_id = NEW.message_id);
END;""",
    """CREATE TRIGGER turn_inputs_no_update BEFORE UPDATE ON turn_inputs
BEGIN SELECT RAISE(ABORT, 'update refused'); END;""",
    """CREATE TRIGGER turn_inputs_no_delete BEFORE DELETE ON turn_inputs
BEGIN SELECT RAISE(ABORT, 'delete refused'); END;""",
    """CREATE TABLE tool_events (
    id INTEGER PRIMARY KEY NOT NULL,
    session_id TEXT NOT NULL REFERENCES sessions(id) CHECK (
        typeof(session_id) = 'text' AND length(session_id) = 32
        AND session_id NOT GLOB '*[^0-9a-f]*' AND instr(session_id, char(0)) = 0
    ),
    message_id INTEGER NOT NULL REFERENCES messages(id) CHECK (
        typeof(message_id) = 'integer' AND message_id > 0
    ),
    seq_key TEXT NOT NULL CHECK (
        typeof(seq_key) = 'text' AND length(seq_key) BETWEEN 1 AND 64
        AND instr(seq_key, char(0)) = 0 AND seq_key NOT GLOB '*[^0-9A-Za-z._:-]*'
    ),
    tool_name TEXT NOT NULL CHECK (
        typeof(tool_name) = 'text' AND length(tool_name) BETWEEN 1 AND 64
        AND instr(tool_name, char(0)) = 0 AND tool_name NOT GLOB '*[^0-9A-Za-z._:-]*'
    ),
    phase TEXT NOT NULL CHECK (phase IN ('start', 'end')),
    outcome TEXT CHECK (
        (phase = 'start' AND outcome IS NULL)
        OR (
            phase = 'end' AND outcome IS NOT NULL
            AND outcome IN ('ok', 'failed', 'refused', 'capped', 'interrupted')
        )
    ),
    at TEXT NOT NULL CHECK (typeof(at) = 'text' AND length(at) > 0),
    UNIQUE (session_id, seq_key, phase)
);""",
    "CREATE INDEX tool_events_by_session ON tool_events(session_id, id);",
    "CREATE INDEX tool_events_by_message ON tool_events(message_id, id);",
    """CREATE TRIGGER tool_events_no_replacement BEFORE INSERT ON tool_events
BEGIN
    SELECT RAISE(ABORT, 'message session mismatch') WHERE NOT EXISTS (
        SELECT 1 FROM messages
        WHERE id = NEW.message_id AND session_id = NEW.session_id AND role = 'assistant'
    );
    SELECT RAISE(ABORT, 'row already exists') WHERE EXISTS (
        SELECT 1 FROM tool_events WHERE id = NEW.id
            OR (session_id = NEW.session_id AND seq_key = NEW.seq_key AND phase = NEW.phase)
    );
END;""",
    """CREATE TRIGGER tool_events_positive_rowid AFTER INSERT ON tool_events
WHEN NEW.rowid <= 0
BEGIN
    SELECT RAISE(ABORT, 'invalid row id');
END;""",
    # Check ordering once SQLite has assigned an implicit row ID.
    """CREATE TRIGGER tool_events_pair_end AFTER INSERT ON tool_events WHEN NEW.phase = 'end'
BEGIN
    SELECT RAISE(ABORT, 'missing matching start') WHERE NOT EXISTS (
        SELECT 1 FROM tool_events WHERE session_id = NEW.session_id AND seq_key = NEW.seq_key
            AND phase = 'start' AND message_id = NEW.message_id AND tool_name = NEW.tool_name
            AND id < NEW.id
    );
END;""",
    """CREATE TRIGGER tool_events_no_update BEFORE UPDATE ON tool_events
BEGIN SELECT RAISE(ABORT, 'update refused'); END;""",
    """CREATE TRIGGER tool_events_no_delete BEFORE DELETE ON tool_events
BEGIN SELECT RAISE(ABORT, 'delete refused'); END;""",
    """CREATE TABLE queue_pause (
    session_id TEXT PRIMARY KEY NOT NULL REFERENCES sessions(id) CHECK (
        typeof(session_id) = 'text' AND length(session_id) = 32
        AND session_id NOT GLOB '*[^0-9a-f]*' AND instr(session_id, char(0)) = 0
    ),
    paused INTEGER NOT NULL CHECK (typeof(paused) = 'integer' AND paused IN (0, 1)),
    cause TEXT CHECK (
        cause IS NULL OR (paused = 1 AND
            typeof(cause) = 'text' AND length(cause) BETWEEN 1 AND 64
            AND instr(cause, char(0)) = 0
        )
    ),
    updated_at TEXT NOT NULL CHECK (typeof(updated_at) = 'text' AND length(updated_at) > 0)
);""",
    """CREATE TRIGGER queue_pause_guard_update BEFORE UPDATE ON queue_pause
WHEN OLD.session_id IS NOT NEW.session_id
BEGIN SELECT RAISE(ABORT, 'update refused'); END;""",
    """CREATE TRIGGER queue_pause_no_delete BEFORE DELETE ON queue_pause
BEGIN SELECT RAISE(ABORT, 'delete refused'); END;""",
)
_TURN_FIELDS = "purged_at TEXT"
_TURN_GUARD = DDL[9].replace(
    "\nBEGIN",
    """
WHEN NOT (
    OLD.purged_at IS NULL AND NEW.purged_at IS NOT NULL
    AND NEW.model_prompt = '[purged]' AND NEW.memory_revs = '[]'
    AND OLD.message_id IS NEW.message_id AND OLD.skill_ids IS NEW.skill_ids
    AND OLD.chain_step_ref IS NEW.chain_step_ref AND OLD.created_at IS NEW.created_at
    AND OLD.input_bytes IS NEW.input_bytes
    AND OLD.system_delta_bytes IS NEW.system_delta_bytes
    AND EXISTS (SELECT 1 FROM messages WHERE id = OLD.message_id
                AND role = 'assistant' AND state = 'refused')
)
BEGIN""",
)
_REFUSAL_GUARD = _TURN_GUARD.replace(
    "AND state = 'refused'", "AND state = 'failed' AND cause = 'selection_refused'"
)
_TURN_TABLE = DDL[7].replace("\n);", f"\n, {_TURN_FIELDS});")
_DISPATCH_GUARD = _REFUSAL_GUARD.replace(
    "\nBEGIN",
    """
AND NOT (
    OLD.purged_at IS NULL AND NEW.purged_at IS NULL
    AND OLD.memory_revs <> '[]' AND NEW.memory_revs = '[]'
    AND OLD.message_id IS NEW.message_id AND OLD.skill_ids IS NEW.skill_ids
    AND OLD.chain_step_ref IS NEW.chain_step_ref AND OLD.created_at IS NEW.created_at
    AND OLD.system_delta_bytes IS NEW.system_delta_bytes
    AND NEW.input_bytes = length(CAST(NEW.model_prompt AS BLOB))
    AND EXISTS (
        SELECT 1 FROM messages m JOIN messages a
          ON a.session_id = m.session_id AND a.seq = m.seq - 1 AND a.role = 'analyst'
        WHERE m.id = OLD.message_id AND m.role = 'assistant' AND m.state = 'saved'
          AND (NEW.model_prompt = a.body OR
               substr(OLD.model_prompt, -length(NEW.model_prompt) - 2)
                   = char(10, 10) || NEW.model_prompt)
    )
)
BEGIN""",
)
_V4 = (*DDL[:7], _TURN_TABLE, DDL[8], _DISPATCH_GUARD, *DDL[10:])
_HISTORY_FIELD = (
    "inherited_history INTEGER CHECK (inherited_history IS NULL OR inherited_history IN (0, 1))"
)
_HISTORY_GUARD = _DISPATCH_GUARD.replace(
    "    OLD.purged_at", "    OLD.inherited_history IS NEW.inherited_history\n    AND OLD.purged_at"
).replace(
    "\nBEGIN",
    """
AND NOT (
    OLD.inherited_history IS NULL AND (NEW.inherited_history IS 0 OR NEW.inherited_history IS 1)
    AND OLD.purged_at IS NULL AND NEW.purged_at IS NULL
    AND OLD.message_id IS NEW.message_id AND OLD.skill_ids IS NEW.skill_ids
    AND OLD.chain_step_ref IS NEW.chain_step_ref AND OLD.created_at IS NEW.created_at
    AND OLD.system_delta_bytes IS NEW.system_delta_bytes AND OLD.input_bytes IS NEW.input_bytes
    AND OLD.model_prompt IS NEW.model_prompt AND OLD.memory_revs IS NEW.memory_revs
    AND EXISTS (SELECT 1 FROM messages WHERE id = OLD.message_id
                AND role = 'assistant' AND state = 'sending')
)
BEGIN""",
)
_INSTALL_HISTORY = (
    f"ALTER TABLE turn_inputs ADD COLUMN {_HISTORY_FIELD}",
    "DROP TRIGGER turn_inputs_no_update",
    _HISTORY_GUARD,
)
_V5 = (
    *DDL[:7],
    _TURN_TABLE.removesuffix(");") + f", {_HISTORY_FIELD});",
    DDL[8],
    _HISTORY_GUARD,
    *DDL[10:],
)
_NOTE_TABLES = (
    """CREATE TABLE note_bindings (
        note_id INTEGER PRIMARY KEY REFERENCES ideas(id),
        session_id TEXT NOT NULL UNIQUE REFERENCES sessions(id),
        owner_id INTEGER NOT NULL,
        created_at TEXT NOT NULL
    )""",
    """CREATE TABLE note_operations (
        actor_id INTEGER NOT NULL,
        operation_id TEXT NOT NULL,
        kind TEXT NOT NULL CHECK (kind IN ('start_bound', 'keep_new', 'keep_append')),
        request_digest TEXT NOT NULL,
        note_id INTEGER NOT NULL REFERENCES ideas(id),
        session_id TEXT,
        result_rev INTEGER NOT NULL,
        response_json TEXT NOT NULL,
        created_at TEXT NOT NULL,
        PRIMARY KEY (actor_id, operation_id)
    )""",
    """CREATE TABLE note_entries (
        id INTEGER PRIMARY KEY,
        note_id INTEGER NOT NULL REFERENCES ideas(id),
        version_id INTEGER NOT NULL REFERENCES thesis_versions(id),
        author_id INTEGER NOT NULL,
        source_session_id TEXT REFERENCES sessions(id),
        source_message_id INTEGER REFERENCES messages(id),
        source_label TEXT NOT NULL CHECK (source_label IN ('public', 'private')),
        verification_state TEXT NOT NULL CHECK (verification_state = 'unchecked'),
        body TEXT NOT NULL,
        created_at TEXT NOT NULL
    )""",
)
_TYPED_RESULT_TABLES = (
    """CREATE TABLE typed_results (
        id TEXT PRIMARY KEY NOT NULL CHECK (
            length(id) = 32 AND id NOT GLOB '*[^0-9a-f]*' AND instr(id, char(0)) = 0
        ),
        session_id TEXT NOT NULL REFERENCES sessions(id),
        message_id INTEGER REFERENCES messages(id),
        chain_id TEXT,
        step_id TEXT,
        schema_version INTEGER NOT NULL DEFAULT 1,
        result_version INTEGER NOT NULL DEFAULT 1,
        kind TEXT NOT NULL CHECK (kind IN ('step_output', 'comparison', 'analysis', 'legacy_text')),
        payload_json TEXT NOT NULL CHECK (json_valid(payload_json)),
        source_pins_json TEXT NOT NULL CHECK (
            json_valid(source_pins_json) AND json_type(source_pins_json) = 'array'
        ),
        review_state TEXT NOT NULL CHECK (review_state IN ('current', 'needs_review')),
        review_reason TEXT,
        requires_fresh_decision INTEGER NOT NULL DEFAULT 0
            CHECK (requires_fresh_decision IN (0, 1)),
        label TEXT NOT NULL CHECK (label IN ('public', 'private')),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )""",
    """CREATE TABLE result_source_edges (
        id INTEGER PRIMARY KEY,
        result_id TEXT NOT NULL REFERENCES typed_results(id),
        node_key TEXT NOT NULL,
        node_kind TEXT NOT NULL CHECK (node_kind IN ('step', 'cell', 'claim', 'scenario', 'note')),
        node_id TEXT NOT NULL,
        depends_on_kind TEXT NOT NULL
            CHECK (depends_on_kind IN
                ('run', 'document', 'file', 'step', 'cell', 'claim', 'result')),
        depends_on_key TEXT NOT NULL,
        pinned_version TEXT,
        observed_version TEXT,
        review_state TEXT NOT NULL CHECK (review_state IN ('current', 'needs_review')),
        review_reason TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )""",
    "CREATE INDEX typed_results_by_session ON typed_results(session_id, message_id)",
    "CREATE INDEX typed_results_by_chain ON typed_results(chain_id, step_id)",
    (
        "CREATE INDEX result_source_edges_by_dep "
        "ON result_source_edges(depends_on_kind, depends_on_key)"
    ),
    "CREATE INDEX result_source_edges_by_result ON result_source_edges(result_id, node_key)",
)
_V6 = (*_V5, *_NOTE_TABLES)
_V7 = (*_V6, *_TYPED_RESULT_TABLES)
_NOTE_RESULT_TABLE = """CREATE TABLE note_entry_results (
    entry_id INTEGER PRIMARY KEY REFERENCES note_entries(id),
    result_id TEXT NOT NULL REFERENCES typed_results(id),
    result_version INTEGER NOT NULL CHECK (result_version > 0),
    kind TEXT NOT NULL CHECK (kind IN ('comparison', 'step_output', 'analysis')),
    structured_json TEXT NOT NULL CHECK (json_valid(structured_json)),
    source_pins_json TEXT NOT NULL CHECK (
        json_valid(source_pins_json) AND json_type(source_pins_json) = 'array'
    ),
    claim_binding_json TEXT NOT NULL CHECK (json_valid(claim_binding_json)),
    created_at TEXT NOT NULL
)"""
_ADD_V8_TABLES = (*_NOTE_TABLES, *_TYPED_RESULT_TABLES, _NOTE_RESULT_TABLE)
_UPGRADE_TO_V8 = (*_INSTALL_HISTORY, *_ADD_V8_TABLES)
FAMILY: Final[install.Family] = install.Family(
    name="iq2workbench",
    version=8,
    ddl=(*_V7, _NOTE_RESULT_TABLE),
    migrations=(
        install.Migration(
            1, DDL, (f"ALTER TABLE turn_inputs ADD COLUMN {_TURN_FIELDS}", *_UPGRADE_TO_V8)
        ),
        install.Migration(
            2,
            (*DDL[:7], _TURN_TABLE, DDL[8], _TURN_GUARD, *DDL[10:]),
            _UPGRADE_TO_V8,
        ),
        install.Migration(
            3,
            (*DDL[:7], _TURN_TABLE, DDL[8], _REFUSAL_GUARD, *DDL[10:]),
            _UPGRADE_TO_V8,
        ),
        install.Migration(4, _V4, _UPGRADE_TO_V8),
        install.Migration(5, _V5, _ADD_V8_TABLES),
        install.Migration(6, _V6, (*_TYPED_RESULT_TABLES, _NOTE_RESULT_TABLE)),
        install.Migration(7, _V7, (_NOTE_RESULT_TABLE,)),
    ),
)


def has_table(db: sqlite3.Connection, name: str) -> bool:
    """Check the live schema without requiring families beyond ChatStore."""
    row = db.execute(
        "SELECT 1 FROM main.sqlite_master WHERE type = 'table' AND name = ?", (name,)
    ).fetchone()
    return row is not None


def has_workbench_tables(db: sqlite3.Connection) -> bool:
    """The installer commits the workbench tables together."""
    return has_table(db, "session_titles")


def has_typed_result_tables(db: sqlite3.Connection) -> bool:
    """Both v7 tables are installed in the same transaction."""
    return has_table(db, "typed_results")


def has_note_entry_result_table(db: sqlite3.Connection) -> bool:
    """Check whether kept entries can hold structured result snapshots."""
    return has_table(db, "note_entry_results")


def validate_title(value: object) -> str | None:
    """Accept trimmed, single-line title text without hidden Unicode controls."""
    if not isinstance(value, str) or any(unicodedata.category(ch) in _DISALLOWED for ch in value):
        return None
    title = value.strip()
    return title if 1 <= len(title) <= MAX_TITLE_LEN else None


def derive_auto_title(text: str) -> str | None:
    """Use a short, single-line excerpt of the analyst's first question."""
    clean = "".join(
        ch for ch in text if ch.isspace() or unicodedata.category(ch) not in _DISALLOWED
    )
    return " ".join(clean.split())[:_AUTO_TITLE_LEN].rstrip() or None


def get_title(db: sqlite3.Connection, session_id: str) -> str | None:
    """Look up the title, including for callers with only the chat schema."""
    if not has_workbench_tables(db):
        return None
    row = db.execute(
        "SELECT title FROM session_titles WHERE session_id = ?", (session_id,)
    ).fetchone()
    if row is None:
        return None
    title: str = row[0]
    return title


def set_title(
    db: sqlite3.Connection,
    session_id: str,
    title: str,
    *,
    source: Literal["auto", "user"],
    now: datetime,
) -> str:
    """Save a valid title, preserving any existing title during auto-generation."""
    clean = validate_title(title)
    if clean is None:
        raise ValueError("Invalid session title.")
    values = (session_id, clean, source, utc_text(now))
    if source == "auto":
        db.execute(
            "INSERT INTO session_titles SELECT ?, ?, ?, ? "
            "WHERE NOT EXISTS (SELECT 1 FROM session_titles WHERE session_id = ?)",
            (*values, session_id),
        )
    else:
        db.execute(
            "INSERT INTO session_titles (session_id, title, source, updated_at) "
            "VALUES (?, ?, ?, ?) "
            "ON CONFLICT(session_id) DO UPDATE SET title = excluded.title, source = 'user', "
            "updated_at = excluded.updated_at",
            values,
        )
    return clean
