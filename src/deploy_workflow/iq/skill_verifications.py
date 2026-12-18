"""The verification table: DDL and its unit-test creator (PD-16 a to c, D1521).

The table is the contract. Part 2 adds the three functions that use it. No production path
makes the table until 4-1c-4 adopts it into the shared installer (`iq/install.py`);
`create_tables` is for unit tests.
"""

import sqlite3

# The table is the contract (PD-16 a to c). WITHOUT ROWID, the key as the only uniqueness
# constraint and no DEFAULT are part of it, and so are the three BEFORE guards that raise
# RAISE(ABORT): a replacing write could otherwise remove a row past them. Frozen once installed.
DDL: tuple[str, ...] = (
    """CREATE TABLE skill_verifications (
    skill TEXT NOT NULL,
    n INTEGER NOT NULL,
    skill_digest TEXT NOT NULL,
    method_digest TEXT,
    skill_author INTEGER NOT NULL,
    key_sha256 TEXT NOT NULL,
    key_author INTEGER NOT NULL,
    reproduced_skill_digest TEXT NOT NULL,
    reproduced_method_digest TEXT,
    reproduced_key_sha256 TEXT NOT NULL,
    output_sha256 TEXT NOT NULL,
    passed INTEGER NOT NULL,
    reproduced_at TEXT NOT NULL,
    approved_by INTEGER NOT NULL,
    approved_at TEXT NOT NULL,
    reason TEXT NOT NULL,
    withdrawn_by INTEGER,
    withdrawn_at TEXT,
    withdrawn_reason TEXT,
    PRIMARY KEY (skill, n),
    CHECK (typeof(skill) = 'text' AND instr(skill, char(0)) = 0
        AND skill GLOB '[a-z0-9]*/[a-z0-9]*'
        AND skill NOT GLOB '*[^a-z0-9/-]*' AND skill NOT GLOB '*/*/*'),
    CHECK (typeof(n) = 'integer' AND n >= 1),
    CHECK (typeof(skill_author) = 'integer' AND skill_author >= 1),
    CHECK (typeof(key_author) = 'integer' AND key_author >= 1),
    CHECK (typeof(approved_by) = 'integer' AND approved_by >= 1),
    CHECK (approved_by <> skill_author AND approved_by <> key_author),
    CHECK (typeof(skill_digest) = 'text' AND length(skill_digest) = 64
        AND instr(skill_digest, char(0)) = 0
        AND skill_digest NOT GLOB '*[^0-9a-f]*'),
    CHECK (typeof(key_sha256) = 'text' AND length(key_sha256) = 64
        AND instr(key_sha256, char(0)) = 0
        AND key_sha256 NOT GLOB '*[^0-9a-f]*'),
    CHECK (typeof(reproduced_skill_digest) = 'text' AND length(reproduced_skill_digest) = 64
        AND instr(reproduced_skill_digest, char(0)) = 0
        AND reproduced_skill_digest NOT GLOB '*[^0-9a-f]*'),
    CHECK (typeof(reproduced_key_sha256) = 'text' AND length(reproduced_key_sha256) = 64
        AND instr(reproduced_key_sha256, char(0)) = 0
        AND reproduced_key_sha256 NOT GLOB '*[^0-9a-f]*'),
    CHECK (typeof(output_sha256) = 'text' AND length(output_sha256) = 64
        AND instr(output_sha256, char(0)) = 0
        AND output_sha256 NOT GLOB '*[^0-9a-f]*'),
    CHECK (method_digest IS NULL OR (typeof(method_digest) = 'text'
        AND length(method_digest) = 64 AND instr(method_digest, char(0)) = 0
        AND method_digest NOT GLOB '*[^0-9a-f]*')),
    CHECK (reproduced_method_digest IS NULL OR (typeof(reproduced_method_digest) = 'text'
        AND length(reproduced_method_digest) = 64
        AND instr(reproduced_method_digest, char(0)) = 0
        AND reproduced_method_digest NOT GLOB '*[^0-9a-f]*')),
    CHECK (typeof(passed) = 'integer' AND passed IN (0, 1)),
    CHECK (typeof(reason) = 'text' AND length(trim(reason, ' ' || char(9, 10, 13))) > 0),
    CHECK (typeof(reproduced_at) = 'text' AND typeof(approved_at) = 'text'),
    CHECK ((withdrawn_by IS NULL AND withdrawn_at IS NULL AND withdrawn_reason IS NULL)
        OR (typeof(withdrawn_by) = 'integer' AND withdrawn_by >= 1
            AND typeof(withdrawn_at) = 'text' AND typeof(withdrawn_reason) = 'text'
            AND length(trim(withdrawn_reason, ' ' || char(9, 10, 13))) > 0))
) WITHOUT ROWID""",
    """CREATE TRIGGER skill_verifications_guard_insert BEFORE INSERT ON skill_verifications
WHEN NEW.n IS NOT COALESCE(
        (SELECT MAX(n) FROM skill_verifications WHERE skill = NEW.skill), 0) + 1
    OR NEW.withdrawn_by IS NOT NULL OR NEW.withdrawn_at IS NOT NULL
    OR NEW.withdrawn_reason IS NOT NULL
BEGIN
    SELECT RAISE(ABORT, 'insert refused');
END""",
    """CREATE TRIGGER skill_verifications_guard_update BEFORE UPDATE ON skill_verifications
WHEN OLD.withdrawn_by IS NOT NULL OR OLD.withdrawn_at IS NOT NULL
    OR OLD.withdrawn_reason IS NOT NULL
    OR NEW.withdrawn_by IS NULL OR NEW.withdrawn_at IS NULL OR NEW.withdrawn_reason IS NULL
    OR NEW.skill IS NOT OLD.skill OR NEW.n IS NOT OLD.n
    OR NEW.skill_digest IS NOT OLD.skill_digest OR NEW.method_digest IS NOT OLD.method_digest
    OR NEW.skill_author IS NOT OLD.skill_author OR NEW.key_sha256 IS NOT OLD.key_sha256
    OR NEW.key_author IS NOT OLD.key_author
    OR NEW.reproduced_skill_digest IS NOT OLD.reproduced_skill_digest
    OR NEW.reproduced_method_digest IS NOT OLD.reproduced_method_digest
    OR NEW.reproduced_key_sha256 IS NOT OLD.reproduced_key_sha256
    OR NEW.output_sha256 IS NOT OLD.output_sha256 OR NEW.passed IS NOT OLD.passed
    OR NEW.reproduced_at IS NOT OLD.reproduced_at OR NEW.approved_by IS NOT OLD.approved_by
    OR NEW.approved_at IS NOT OLD.approved_at OR NEW.reason IS NOT OLD.reason
BEGIN
    SELECT RAISE(ABORT, 'update refused');
END""",
    """CREATE TRIGGER skill_verifications_guard_delete BEFORE DELETE ON skill_verifications
BEGIN
    SELECT RAISE(ABORT, 'delete refused');
END""",
)


def create_tables(db: sqlite3.Connection) -> None:
    """Run each statement of `DDL`, unchanged and in order, in the caller's transaction."""
    for statement in DDL:
        db.execute(statement)
