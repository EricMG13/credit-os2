"""Additive IQ schema for per-step holds and exact USD settlements."""

from typing import Final

from deploy_workflow.iq import install

# GLOB can stop at a NUL in text, so check for it separately.
_MONEY_TEXT = """typeof({column}) = 'text' AND instr({column}, char(0)) = 0
               AND {column} GLOB '[0-9]*' AND {column} NOT GLOB '*[^0-9.]*'
               AND {column} NOT GLOB '*.*.*' AND {column} NOT GLOB '*.'"""

DDL: tuple[str, ...] = (
    f"""CREATE TABLE step_holds (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        message_id INTEGER NOT NULL REFERENCES holds(message_id),
        step_index INTEGER NOT NULL CHECK (typeof(step_index) = 'integer' AND step_index >= 0),
        reserved_usd TEXT NOT NULL CHECK ({_MONEY_TEXT.format(column="reserved_usd")}),
        observed_usd TEXT CHECK (
            observed_usd IS NULL OR ({_MONEY_TEXT.format(column="observed_usd")})
        ),
        state TEXT NOT NULL CHECK (
            state IN ('reserved', 'dispatched', 'settled', 'released', 'unknown')
        ),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        UNIQUE (message_id, step_index)
    )""",
    f"""CREATE TABLE step_admin_settlements (
        id INTEGER PRIMARY KEY AUTOINCREMENT CHECK (id >= 1),
        step_hold_id INTEGER NOT NULL REFERENCES step_holds(id),
        settlement_usd_exact TEXT NOT NULL CHECK (
            {_MONEY_TEXT.format(column="settlement_usd_exact")}
        ),
        actor_id INTEGER NOT NULL,
        reason TEXT NOT NULL CHECK (length(trim(reason)) BETWEEN 1 AND 500),
        settled_at TEXT NOT NULL
    )""",
    """CREATE TRIGGER step_admin_settlements_no_update BEFORE UPDATE ON step_admin_settlements
    BEGIN SELECT RAISE(ABORT, 'step settlements are append-only'); END""",
    """CREATE TRIGGER step_admin_settlements_no_delete BEFORE DELETE ON step_admin_settlements
    BEGIN SELECT RAISE(ABORT, 'step settlements are append-only'); END""",
    # REPLACE's implicit delete does not fire delete triggers by default.
    """CREATE TRIGGER step_admin_settlements_no_replace BEFORE INSERT ON step_admin_settlements
    WHEN EXISTS (SELECT 1 FROM step_admin_settlements WHERE id = NEW.id)
    BEGIN SELECT RAISE(ABORT, 'step settlements are append-only'); END""",
)
FAMILY: Final[install.Family] = install.Family(name="iq2stepholds", version=1, ddl=DDL)
