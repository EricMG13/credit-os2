"""Additive schema for version 1 of the IQ chat store."""

import hashlib

CHAT_VERSION = "1"

# Execute each statement separately so the installer can hold one transaction.
DDL: tuple[str, ...] = (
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
    # Failed messages can carry a runtime error type, which has no fixed vocabulary.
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
            WHEN 'failed' THEN cause IS NULL OR length(cause) > 0
            ELSE cause IS NULL
        END),
        hold_id INTEGER REFERENCES holds(id),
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
        UNIQUE (session_id, seq)
    )""",
    """CREATE UNIQUE INDEX one_running ON messages(session_id)
        WHERE state IN ('saved', 'sending', 'streaming')""",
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
    """CREATE TABLE holds (
        id INTEGER PRIMARY KEY,
        account_id INTEGER NOT NULL,
        message_id INTEGER NOT NULL UNIQUE REFERENCES messages(id),
        month TEXT NOT NULL,
        model TEXT NOT NULL,
        cap INTEGER NOT NULL CHECK (typeof(cap) = 'integer' AND cap >= 2),
        allowance INTEGER NOT NULL CHECK (typeof(allowance) = 'integer' AND allowance >= 1),
        context_tokens INTEGER NOT NULL,
        usd TEXT NOT NULL,
        settled_usd TEXT,
        first_settled_at TEXT,
        state TEXT NOT NULL CHECK (state IN ('held', 'settled', 'unknown', 'released')),
        forced INTEGER NOT NULL DEFAULT 0 CHECK (forced IN (0, 1))
    )""",
    """CREATE TABLE admin_settlements (
        hold_id INTEGER NOT NULL REFERENCES holds(id),
        percent TEXT NOT NULL,
        usd TEXT NOT NULL,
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
    """CREATE TABLE charges (
        session_id TEXT NOT NULL REFERENCES sessions(id),
        hold_id INTEGER REFERENCES holds(id),
        request_id TEXT NOT NULL,
        nano_aiu TEXT,
        usd TEXT,
        input_tokens INTEGER,
        output_tokens INTEGER,
        finish TEXT,
        reported_at TEXT NOT NULL,
        late INTEGER NOT NULL CHECK (late IN (0, 1)),
        month TEXT
    )""",
    """CREATE UNIQUE INDEX one_charge_per_request ON charges(session_id, request_id)""",
    """CREATE TABLE budgets (
        id INTEGER PRIMARY KEY,
        account_id INTEGER NOT NULL,
        month TEXT NOT NULL,
        limit_usd TEXT NOT NULL,
        model TEXT NOT NULL,
        actor_id INTEGER NOT NULL,
        at TEXT NOT NULL
    )""",
    """CREATE TABLE stops (
        id INTEGER PRIMARY KEY,
        account_id INTEGER NOT NULL,
        cause TEXT NOT NULL CHECK (cause IN ('monthly budget', 'charge above its hold')),
        month TEXT,
        opened_at TEXT NOT NULL,
        state TEXT NOT NULL CHECK (state IN ('open', 'cleared')),
        cleared_by INTEGER,
        cleared_at TEXT,
        reason TEXT,
        CHECK ((cause = 'monthly budget' AND month IS NOT NULL) OR
               (cause = 'charge above its hold' AND month IS NULL))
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

DDL_SHA256: str = hashlib.sha256("\n".join(DDL).encode()).hexdigest()
