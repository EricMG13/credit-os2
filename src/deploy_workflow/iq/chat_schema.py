"""Additive schema for version 1 of the IQ chat store."""

import hashlib

CHAT_VERSION = "2"

# GLOB can stop at a NUL in text, so check for it separately.
_MONEY_TEXT = """typeof({column}) = 'text' AND instr({column}, char(0)) = 0
               AND {column} GLOB '[0-9]*' AND {column} NOT GLOB '*[^0-9.]*'
               AND {column} NOT GLOB '*.*.*' AND {column} NOT GLOB '*.'"""
_MONTH = """typeof(month) = 'text' AND instr(month, char(0)) = 0
            AND month GLOB '[0-9][0-9][0-9][0-9]-[01][0-9]'"""

# Execute each statement separately so the installer can hold one transaction.
V1_DDL: tuple[str, ...] = (
    """CREATE TABLE iq_settings (
        cap INTEGER NOT NULL CHECK (typeof(cap) = 'integer' AND cap >= 2),
        allowance INTEGER NOT NULL CHECK (typeof(allowance) = 'integer' AND allowance >= 1),
        actor_id INTEGER NOT NULL,
        at TEXT NOT NULL
    )""",
    """CREATE TABLE sessions (
        id TEXT NOT NULL PRIMARY KEY,
        owner_id INTEGER NOT NULL,
        idea_id INTEGER,
        label TEXT NOT NULL CHECK (label IN ('public', 'private')),
        sdk_session_id TEXT,
        model TEXT NOT NULL,
        state TEXT NOT NULL CHECK (state IN ('open', 'archived')),
        rev INTEGER NOT NULL,
        generation INTEGER NOT NULL,
        context_bytes INTEGER NOT NULL,
        source_id TEXT REFERENCES sessions(id),
        created_at TEXT NOT NULL
    )""",
    """CREATE TABLE messages (
        id INTEGER PRIMARY KEY,
        session_id TEXT NOT NULL REFERENCES sessions(id),
        seq INTEGER NOT NULL,
        role TEXT NOT NULL CHECK (role IN ('analyst', 'assistant', 'host')),
        kind TEXT NOT NULL CHECK (kind IN ('turn', 'summary', 'opening')),
        body TEXT NOT NULL,
        state TEXT NOT NULL CHECK (state IN (
            'saved', 'sending', 'streaming', 'complete', 'stopped',
            'capped', 'interrupted', 'failed', 'refused'
        )),
        cause TEXT CHECK (CASE state
            WHEN 'refused' THEN cause IS NOT NULL AND cause IN (
                'monthly budget', 'charge above its hold', 'too long for its model'
            )
            WHEN 'stopped' THEN cause IS NULL OR cause IN (
                'cap', 'a tool call from an earlier answer', 'too long for its model',
                'reading this would turn the chat private'
            )
            WHEN 'capped' THEN cause IS NULL OR cause = 'cap'
            WHEN 'failed' THEN cause IS NOT NULL AND (
                cause IN ('not sent', 'continue in a new chat') OR (
                    typeof(cause) = 'text' AND instr(cause, char(0)) = 0
                    AND length(cause) BETWEEN 1 AND 64 AND cause GLOB '[A-Za-z]*'
                    AND cause NOT GLOB '*[^A-Za-z0-9_]*'
                )
            )
            ELSE cause IS NULL
        END),
        hold_id INTEGER CHECK (state <> 'refused' OR hold_id IS NULL),
        host_requests INTEGER NOT NULL DEFAULT 0,
        usage_events INTEGER NOT NULL DEFAULT 0,
        unkeyed_usage INTEGER NOT NULL DEFAULT 0,
        last_finish TEXT,
        stop_requested INTEGER NOT NULL DEFAULT 0 CHECK (stop_requested IN (0, 1)),
        generation INTEGER,
        pins TEXT NOT NULL DEFAULT '[]',
        cites TEXT NOT NULL DEFAULT '[]',
        flags TEXT NOT NULL DEFAULT '[]',
        created_at TEXT NOT NULL,
        UNIQUE (session_id, seq),
        FOREIGN KEY (hold_id, id) REFERENCES holds(id, message_id)
    )""",
    """CREATE UNIQUE INDEX one_running ON messages(session_id)
        WHERE state IN ('saved', 'sending', 'streaming')""",
    """CREATE UNIQUE INDEX one_generation ON messages(session_id, generation)
        WHERE generation IS NOT NULL""",
    """CREATE TABLE events (
        session_id TEXT NOT NULL REFERENCES sessions(id),
        seq INTEGER NOT NULL,
        message_id INTEGER REFERENCES messages(id),
        kind TEXT NOT NULL CHECK (kind IN ('delta', 'state', 'notice')),
        body TEXT NOT NULL,
        at TEXT NOT NULL,
        PRIMARY KEY (session_id, seq)
    )""",
    """CREATE TABLE files (
        id INTEGER PRIMARY KEY,
        session_id TEXT NOT NULL REFERENCES sessions(id),
        name TEXT NOT NULL,
        sha256 TEXT NOT NULL,
        size INTEGER NOT NULL,
        mark TEXT NOT NULL CHECK (mark IN ('public', 'private')),
        replaces INTEGER REFERENCES files(id),
        state TEXT NOT NULL CHECK (state IN ('attached', 'replaced'))
    )""",
    f"""CREATE TABLE holds (
        id INTEGER PRIMARY KEY,
        account_id INTEGER NOT NULL,
        message_id INTEGER NOT NULL UNIQUE REFERENCES messages(id),
        month TEXT NOT NULL CHECK ({_MONTH}),
        model TEXT NOT NULL,
        cap INTEGER NOT NULL CHECK (typeof(cap) = 'integer' AND cap >= 2),
        allowance INTEGER NOT NULL CHECK (typeof(allowance) = 'integer' AND allowance >= 1),
        context_tokens INTEGER NOT NULL,
        usd TEXT NOT NULL CHECK ({_MONEY_TEXT.format(column="usd")}),
        settled_usd TEXT CHECK (
            settled_usd IS NULL OR ({_MONEY_TEXT.format(column="settled_usd")})
        ),
        first_settled_at TEXT,
        state TEXT NOT NULL CHECK (state IN ('held', 'settled', 'unknown', 'released')),
        forced INTEGER NOT NULL DEFAULT 0 CHECK (forced IN (0, 1)),
        CHECK ((state = 'settled') = (settled_usd IS NOT NULL)),
        CHECK (state <> 'settled' OR first_settled_at IS NOT NULL),
        CHECK (state NOT IN ('held', 'released') OR first_settled_at IS NULL),
        UNIQUE (id, message_id)
    )""",
    f"""CREATE TABLE admin_settlements (
        hold_id INTEGER NOT NULL REFERENCES holds(id),
        percent TEXT NOT NULL CHECK (
            {_MONEY_TEXT.format(column="percent")} AND percent GLOB '*[1-9]*'
        ),
        usd TEXT NOT NULL CHECK ({_MONEY_TEXT.format(column="usd")}),
        actor_id INTEGER NOT NULL,
        reason TEXT NOT NULL,
        at TEXT NOT NULL
    )""",
    """CREATE TABLE authorisations (
        hold_id INTEGER NOT NULL REFERENCES holds(id),
        n INTEGER NOT NULL,
        usage_before INTEGER NOT NULL,
        PRIMARY KEY (hold_id, n)
    )""",
    f"""CREATE TABLE charges (
        session_id TEXT NOT NULL REFERENCES sessions(id),
        hold_id INTEGER REFERENCES holds(id),
        request_id TEXT NOT NULL CHECK (length(request_id) > 0),
        nano_aiu TEXT CHECK (nano_aiu IS NULL OR (
            typeof(nano_aiu) = 'text' AND instr(nano_aiu, char(0)) = 0
            AND nano_aiu GLOB '[0-9]*' AND nano_aiu NOT GLOB '*[^0-9]*'
        )),
        usd TEXT CHECK (usd IS NULL OR ({_MONEY_TEXT.format(column="usd")})),
        input_tokens INTEGER,
        output_tokens INTEGER,
        finish TEXT,
        reported_at TEXT NOT NULL,
        late INTEGER NOT NULL CHECK (late IN (0, 1)),
        month TEXT CHECK (month IS NULL OR ({_MONTH})),
        CHECK (hold_id IS NOT NULL OR (month IS NULL AND late = 0)),
        CHECK (late = 0 OR (usd IS NOT NULL AND month IS NOT NULL)),
        UNIQUE (hold_id, request_id)
    )""",
    """CREATE UNIQUE INDEX one_charge_per_request ON charges(session_id, request_id)""",
    f"""CREATE TABLE budgets (
        id INTEGER PRIMARY KEY,
        account_id INTEGER NOT NULL,
        month TEXT NOT NULL CHECK ({_MONTH}),
        limit_usd TEXT NOT NULL CHECK (
            {_MONEY_TEXT.format(column="limit_usd")} AND limit_usd GLOB '*[1-9]*'
        ),
        model TEXT NOT NULL,
        actor_id INTEGER NOT NULL,
        at TEXT NOT NULL
    )""",
    f"""CREATE TABLE stops (
        id INTEGER PRIMARY KEY,
        account_id INTEGER NOT NULL,
        cause TEXT NOT NULL CHECK (cause IN ('monthly budget', 'charge above its hold')),
        month TEXT CHECK (month IS NULL OR ({_MONTH})),
        opened_at TEXT NOT NULL,
        state TEXT NOT NULL CHECK (state IN ('open', 'cleared')),
        cleared_by INTEGER,
        cleared_at TEXT,
        reason TEXT,
        CHECK ((cause = 'monthly budget' AND month IS NOT NULL) OR
               (cause = 'charge above its hold' AND month IS NULL)),
        CHECK (CASE state
            WHEN 'open' THEN cleared_by IS NULL AND cleared_at IS NULL AND reason IS NULL
            WHEN 'cleared' THEN cleared_by IS NOT NULL AND cleared_at IS NOT NULL
                AND reason IS NOT NULL AND length(trim(reason)) > 0
        END)
    )""",
    """CREATE UNIQUE INDEX one_open_stop ON stops(account_id, cause, ifnull(month, ''))
        WHERE state = 'open'""",
    """CREATE TABLE admin_reads (
        admin_id INTEGER NOT NULL,
        session_id TEXT NOT NULL REFERENCES sessions(id),
        reason TEXT NOT NULL,
        at TEXT NOT NULL
    )""",
)

REFUSED_CAUSE = "selection or starter refused"
_MESSAGES = V1_DDL[2].replace(
    "'charge above its hold', 'too long for its model'",
    f"'charge above its hold', 'too long for its model', '{REFUSED_CAUSE}'",
)
# The messages and holds foreign keys form a cycle. This only expands a CHECK,
# so keep every row and referencing index in place and reload the parsed schema.
_SQL = _MESSAGES.replace("'", "''")
MIGRATE = (
    "PRAGMA writable_schema = ON",
    f"UPDATE sqlite_schema SET sql = '{_SQL}' WHERE name = 'messages'",
    "PRAGMA writable_schema = RESET",
)
DDL = (*V1_DDL[:2], _MESSAGES, *V1_DDL[3:])
DDL_SHA256: str = hashlib.sha256("\n".join(DDL).encode()).hexdigest()
