"""Queue schema family (`iq1bqueue`) for IQ slice 1b."""

from typing import Final

from deploy_workflow.iq import install

DDL: tuple[str, ...] = (
    """CREATE TABLE queued_messages (
    id INTEGER PRIMARY KEY NOT NULL,
    session_id TEXT NOT NULL REFERENCES sessions(id) CHECK (
        typeof(session_id) = 'text' AND length(session_id) = 32
        AND session_id NOT GLOB '*[^0-9a-f]*' AND instr(session_id, char(0)) = 0
    ),
    owner_id INTEGER NOT NULL CHECK (typeof(owner_id) = 'integer' AND owner_id > 0),
    position INTEGER NOT NULL CHECK (typeof(position) = 'integer' AND position > 0),
    body TEXT NOT NULL CHECK (
        typeof(body) = 'text' AND length(body) BETWEEN 1 AND 32000
        AND instr(body, char(0)) = 0
    ),
    topic_ids TEXT NOT NULL CHECK (
        typeof(topic_ids) = 'text' AND instr(topic_ids, char(0)) = 0
        AND json_valid(topic_ids) AND json_type(topic_ids) = 'array'
    ),
    accept_private INTEGER NOT NULL CHECK (
        typeof(accept_private) = 'integer' AND accept_private IN (0, 1)
    ),
    state TEXT NOT NULL CHECK (state IN ('queued', 'dispatched', 'refused', 'cancelled')),
    message_id INTEGER REFERENCES messages(id) CHECK (
        message_id IS NULL OR (typeof(message_id) = 'integer' AND message_id > 0)
    ),
    error_code TEXT CHECK (
        (state = 'refused' AND typeof(error_code) = 'text'
            AND length(error_code) BETWEEN 1 AND 64 AND instr(error_code, char(0)) = 0)
        OR (state <> 'refused' AND error_code IS NULL)
    ),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (session_id, position),
    CHECK (
        (state = 'queued' AND message_id IS NULL)
        OR (state = 'dispatched' AND message_id IS NOT NULL)
        OR (state = 'cancelled' AND message_id IS NULL)
        OR state = 'refused'
    )
);""",
    (
        "CREATE INDEX queued_messages_by_session_state"
        " ON queued_messages(session_id, state, position);"
    ),
    (
        "CREATE UNIQUE INDEX queued_messages_by_message"
        " ON queued_messages(message_id) WHERE message_id IS NOT NULL;"
    ),
    """CREATE TRIGGER queued_messages_no_replacement BEFORE INSERT ON queued_messages
BEGIN
    SELECT RAISE(ABORT, 'new queued message must be queued') WHERE NEW.state <> 'queued';
    SELECT RAISE(ABORT, 'session owner mismatch')
    WHERE NOT EXISTS (
        SELECT 1 FROM sessions WHERE id = NEW.session_id AND owner_id = NEW.owner_id
    );
    SELECT RAISE(ABORT, 'row already exists')
    WHERE EXISTS (
        SELECT 1 FROM queued_messages
        WHERE id = NEW.id OR (session_id = NEW.session_id AND position = NEW.position)
    );
END;""",
    """CREATE TRIGGER queued_messages_positive_rowid AFTER INSERT ON queued_messages
WHEN NEW.rowid <= 0
BEGIN
    SELECT RAISE(ABORT, 'invalid row id');
END;""",
    """CREATE TRIGGER queued_messages_guard_update BEFORE UPDATE ON queued_messages
WHEN NOT (
    OLD.id IS NEW.id
    AND OLD.session_id IS NEW.session_id
    AND OLD.owner_id IS NEW.owner_id
    AND OLD.position IS NEW.position
    AND OLD.body IS NEW.body
    AND OLD.topic_ids IS NEW.topic_ids
    AND OLD.accept_private IS NEW.accept_private
    AND OLD.created_at IS NEW.created_at
    AND OLD.state = 'queued'
    AND NEW.state IN ('dispatched', 'refused', 'cancelled')
    AND (
        NEW.message_id IS NULL
        OR (
            EXISTS (
                SELECT 1 FROM messages
                WHERE id = NEW.message_id AND session_id = NEW.session_id
            )
            AND NOT EXISTS (
                SELECT 1 FROM queued_messages
                WHERE message_id = NEW.message_id AND id <> NEW.id
            )
        )
    )
)
BEGIN
    SELECT RAISE(ABORT, 'update refused');
END;""",
    """CREATE TRIGGER queued_messages_no_delete BEFORE DELETE ON queued_messages
BEGIN
    SELECT RAISE(ABORT, 'delete refused');
END;""",
)
_QUEUE = (
    DDL[0]
    .replace(
        "    UNIQUE (session_id, position),",
        "    purged_at TEXT,\n    binding TEXT,\n    UNIQUE (session_id, position),",
    )
    .replace(
        "length(body) BETWEEN 1 AND 32000",
        "(length(body) BETWEEN 1 AND 32000 OR (body = '' AND purged_at IS NOT NULL))",
    )
)
_GUARD = (
    DDL[5]
    .replace(
        "    AND OLD.body IS NEW.body\n    AND OLD.topic_ids IS NEW.topic_ids\n",
        "",
    )
    .replace(
        "    AND OLD.state = 'queued'\n    AND NEW.state IN ('dispatched', 'refused', 'cancelled')",
        """    AND (
        (OLD.state = 'queued' AND NEW.state IN ('dispatched', 'refused', 'cancelled')
         AND OLD.body IS NEW.body AND OLD.topic_ids IS NEW.topic_ids
         AND OLD.binding IS NEW.binding AND OLD.purged_at IS NEW.purged_at)
        OR (OLD.state IN ('queued', 'dispatched') AND NEW.state = 'refused'
            AND OLD.message_id IS NEW.message_id AND OLD.purged_at IS NULL
            AND NEW.purged_at IS NOT NULL AND NEW.body = '' AND NEW.topic_ids = '[]'
            AND NEW.binding IS NULL AND (OLD.state = 'queued' OR EXISTS (
                SELECT 1 FROM messages WHERE id = OLD.message_id AND state = 'refused'
            )))
    )""",
    )
)
_V2 = (_QUEUE, *DDL[1:5], _GUARD, DDL[6])
_REFUSAL_GUARD = _GUARD.replace(
    "id = OLD.message_id AND state = 'refused'",
    "id = OLD.message_id AND state = 'failed' AND cause = 'selection_refused'",
)
_V3 = (_QUEUE, *DDL[1:5], _REFUSAL_GUARD, DDL[6])
_V4_GUARD = _REFUSAL_GUARD.replace(
    "        OR (OLD.state IN",
    """        OR (OLD.state = 'queued' AND NEW.state = 'queued'
            AND OLD.message_id IS NULL AND NEW.message_id IS NULL
            AND OLD.error_code IS NULL AND NEW.error_code IS NULL
            AND OLD.topic_ids IS NEW.topic_ids AND OLD.binding IS NEW.binding
            AND OLD.purged_at IS NULL AND NEW.purged_at IS NULL AND NEW.body <> '')
        OR (OLD.state IN""",
)
_REPLACE_GUARD = ("DROP TRIGGER queued_messages_guard_update", _V4_GUARD)
_V1_REWRITE_SQL: Final = (
    "UPDATE sqlite_schema SET sql = 'CREATE TABLE queued_messages (\n"
    "    id INTEGER PRIMARY KEY NOT NULL,\n"
    "    session_id TEXT NOT NULL REFERENCES sessions(id) CHECK (\n"
    "        typeof(session_id) = ''text'' AND length(session_id) = 32\n"
    "        AND session_id NOT GLOB ''*[^0-9a-f]*'' AND instr(session_id, char(0)) = 0\n"
    "    ),\n"
    "    owner_id INTEGER NOT NULL CHECK (typeof(owner_id) = ''integer'' AND owner_id > 0),\n"
    "    position INTEGER NOT NULL CHECK (typeof(position) = ''integer'' AND position > 0),\n"
    "    body TEXT NOT NULL CHECK (\n"
    "        typeof(body) = ''text'' AND (length(body) BETWEEN 1 AND 32000"
    " OR (body = '''' AND purged_at IS NOT NULL))\n"
    "        AND instr(body, char(0)) = 0\n"
    "    ),\n"
    "    topic_ids TEXT NOT NULL CHECK (\n"
    "        typeof(topic_ids) = ''text'' AND instr(topic_ids, char(0)) = 0\n"
    "        AND json_valid(topic_ids) AND json_type(topic_ids) = ''array''\n"
    "    ),\n"
    "    accept_private INTEGER NOT NULL CHECK (\n"
    "        typeof(accept_private) = ''integer'' AND accept_private IN (0, 1)\n"
    "    ),\n"
    "    state TEXT NOT NULL CHECK (state IN (''queued'', ''dispatched'', ''refused'',"
    " ''cancelled'')),\n"
    "    message_id INTEGER REFERENCES messages(id) CHECK (\n"
    "        message_id IS NULL OR (typeof(message_id) = ''integer'' AND message_id > 0)\n"
    "    ),\n"
    "    error_code TEXT CHECK (\n"
    "        (state = ''refused'' AND typeof(error_code) = ''text''\n"
    "            AND length(error_code) BETWEEN 1 AND 64 AND instr(error_code, char(0)) = 0)\n"
    "        OR (state <> ''refused'' AND error_code IS NULL)\n"
    "    ),\n"
    "    created_at TEXT NOT NULL,\n"
    "    updated_at TEXT NOT NULL,\n"
    "    purged_at TEXT,\n"
    "    binding TEXT,\n"
    "    UNIQUE (session_id, position),\n"
    "    CHECK (\n"
    "        (state = ''queued'' AND message_id IS NULL)\n"
    "        OR (state = ''dispatched'' AND message_id IS NOT NULL)\n"
    "        OR (state = ''cancelled'' AND message_id IS NULL)\n"
    "        OR state = ''refused''\n"
    "    )\n"
    ")' WHERE name = 'queued_messages'"
)
FAMILY: Final[install.Family] = install.Family(name="iq1bqueue", version=1, ddl=DDL)
ACTIVE_FAMILY: Final[install.Family] = install.Family(
    name="iq1bqueue",
    version=4,
    ddl=(_QUEUE, *DDL[1:5], _V4_GUARD, DDL[6]),
    migrations=(
        install.Migration(
            1,
            DDL,
            (
                "PRAGMA writable_schema = ON",
                _V1_REWRITE_SQL,
                "PRAGMA writable_schema = RESET",
                *_REPLACE_GUARD,
            ),
        ),
        install.Migration(2, _V2, _REPLACE_GUARD),
        install.Migration(3, _V3, _REPLACE_GUARD),
    ),
)
