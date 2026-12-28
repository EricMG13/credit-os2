"""The verification store: the table, its unit-test creator and the three functions (PD-16).

The table is the contract; `record`, `withdraw` and `records` use it. `VERIFICATIONS` defines
the shared installer family (`iq/install.py`), while production start-up adoption awaits 4-1c-4b;
`create_tables` is for unit tests. No `sqlite3.Error` is caught here, and no refusal carries a
reason or a digest.
"""

import re
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal, cast

from deploy_workflow.accounts.store import Account, utc_text, write_transaction
from deploy_workflow.iq import install
from deploy_workflow.iq.method_skills import (
    Pair,
    Reproduction,
    Verification,
    Withdrawal,
    evidence,
)

Code = Literal["skill", "pair", "account", "reason", "approver_is_author"]
_SKILL = re.compile(r"[a-z0-9][a-z0-9-]*/[a-z0-9][a-z0-9-]*")
_SHA256 = re.compile(r"[a-f0-9]{64}")
_SQLITE_MAX = 2**63 - 1
_SQLITE_MIN = -(2**63)
_BLANK = " \t\n\r"  # the set the table's own CHECK trims
_SELECT = (
    "SELECT skill, n, skill_digest, method_digest, skill_author, key_sha256, key_author,"
    " reproduced_skill_digest, reproduced_method_digest, reproduced_key_sha256, output_sha256,"
    " passed, reproduced_at, approved_by, approved_at, reason,"
    " withdrawn_by, withdrawn_at, withdrawn_reason FROM skill_verifications"
)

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
VERIFICATIONS: install.Family = install.Family(name="verifications", version=1, ddl=DDL)


def create_tables(db: sqlite3.Connection) -> None:
    """Run each statement of `DDL`, unchanged and in order, in the caller's transaction."""
    for statement in DDL:
        db.execute(statement)


class Forbidden(PermissionError):
    """The actor is not an enabled Admin."""


class Refused(ValueError):
    def __init__(self, code: Code) -> None:
        self.code = code
        super().__init__(code)


class Missing(LookupError):
    """No record (skill, n)."""


class AlreadyWithdrawn(ValueError):
    def __init__(self, skill: str, n: int) -> None:
        self.skill = skill
        self.n = n
        super().__init__(f"{skill} verification {n}: already withdrawn")


@dataclass(frozen=True)
class Approval:
    skill: str
    pair: Pair = field(repr=False)
    skill_author: int
    key_sha256: str = field(repr=False)
    key_author: int
    reproduction: Reproduction = field(repr=False)
    reason: str = field(repr=False)


@dataclass(frozen=True)
class WithdrawalRequest:
    skill: str
    n: int
    reason: str = field(repr=False)


def _positive_sqlite_int(value: object) -> bool:
    return type(value) is int and 0 < value <= _SQLITE_MAX


def _require_admin(account: Account) -> int:
    """Return the Admin's id, read once: the caller checks and stores this one value."""
    # Copied in pattern from iq.mcp_servers._require_admin, a private name.
    if not isinstance(account, Account):
        raise Forbidden("forbidden")
    admin_id = account.id
    if (
        type(account.profile_type) is not str
        or account.profile_type != "admin"
        or account.disabled is not False
        or not _positive_sqlite_int(admin_id)
    ):
        raise Forbidden("forbidden")
    return admin_id


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _account_id(value: object) -> bool:
    # Copied in pattern from method_skills._account_id: both must agree (PD-16 e).
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _skill_id(value: object) -> bool:
    return type(value) is str and _SKILL.fullmatch(value) is not None


def _sha256(value: object) -> bool:
    return type(value) is str and _SHA256.fullmatch(value) is not None


def _reason(value: object) -> str:
    """A reason is text, storable as UTF-8, without NUL and not blank in the table's sense."""
    if type(value) is not str or "\x00" in value or not value.strip(_BLANK):
        raise Refused("reason")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise Refused("reason") from None
    return value


def _check_types(approval: object) -> Approval:
    if (
        not isinstance(approval, Approval)
        or not isinstance(approval.pair, Pair)
        or not isinstance(approval.reproduction, Reproduction)
        or not isinstance(approval.reproduction.pair, Pair)
    ):
        raise TypeError("invalid approval")
    return approval


def _check_fields(admin_id: int, approval: Approval) -> None:
    """Refuse in PD-16 e's order, before any statement."""
    if not _skill_id(approval.skill):
        raise Refused("skill")
    pair = approval.pair
    if not _sha256(pair.skill) or not (pair.method is None or _sha256(pair.method)):
        raise Refused("pair")
    for author in (approval.skill_author, approval.key_author):
        if _is_int(author) and not (
            int.__le__(_SQLITE_MIN, author) and int.__le__(author, _SQLITE_MAX)
        ):
            raise Refused("account")
    _reason(approval.reason)
    for author in (approval.skill_author, approval.key_author):
        if _account_id(author) and int.__eq__(author, admin_id) is True:
            raise Refused("approver_is_author")


def _is_str_subclass(value: object) -> bool:
    return isinstance(value, str) and type(value) is not str


def _is_int_subclass(value: object) -> bool:
    return isinstance(value, int) and type(value) not in (int, bool)


def _check_exact_fields(approval: Approval) -> None:
    """Reject int/str subclasses across Approval, Pair and Reproduction before evidence()."""
    repro = approval.reproduction
    str_fields: tuple[object, ...] = (
        approval.skill,
        approval.pair.skill,
        approval.pair.method,
        approval.key_sha256,
        approval.reason,
        repro.pair.skill,
        repro.pair.method,
        repro.key_sha256,
        repro.output_sha256,
        repro.at,
    )
    authors = (approval.skill_author, approval.key_author)
    if any(_is_str_subclass(value) for value in str_fields) or any(
        _is_int_subclass(author) for author in authors
    ):
        raise TypeError("invalid approval")


def _write_at(db: sqlite3.Connection, now: datetime) -> str:
    if type(now) is not datetime or now.utcoffset() is None:
        raise ValueError("time must be an aware datetime")
    if db.in_transaction:
        raise ValueError("a transaction is already open")
    try:
        return utc_text(now)
    except OverflowError:  # a zone offset carries the instant past year 1 or 9999
        raise ValueError("time out of range") from None


def _verification(row: tuple[object, ...]) -> Verification:
    (skill, n, skill_digest, method_digest, skill_author, key_sha256, key_author) = row[:7]
    (repro_skill, repro_method, repro_key, output, passed, repro_at) = row[7:13]
    (by, at, reason, withdrawn_by, withdrawn_at, withdrawn_reason) = row[13:]
    withdrawn = None
    if withdrawn_by is not None:
        withdrawn = Withdrawal(
            cast(int, withdrawn_by), cast(str, withdrawn_at), cast(str, withdrawn_reason)
        )
    return Verification(
        cast(str, skill),
        cast(int, n),
        Pair(cast(str, skill_digest), cast("str | None", method_digest)),
        cast(int, skill_author),
        cast(str, key_sha256),
        cast(int, key_author),
        Reproduction(
            Pair(cast(str, repro_skill), cast("str | None", repro_method)),
            cast(str, repro_key),
            cast(str, output),
            passed == 1,
            cast(str, repro_at),
        ),
        cast(int, by),
        cast(str, at),
        cast(str, reason),
        withdrawn,
    )


def _insert(db: sqlite3.Connection, v: Verification) -> None:
    reproduction = v.reproduction
    db.execute(
        "INSERT INTO skill_verifications (skill, n, skill_digest, method_digest, skill_author,"
        " key_sha256, key_author, reproduced_skill_digest, reproduced_method_digest,"
        " reproduced_key_sha256, output_sha256, passed, reproduced_at, approved_by, approved_at,"
        " reason) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            v.skill, v.n, v.pair.skill, v.pair.method, v.skill_author, v.key_sha256, v.key_author,
            reproduction.pair.skill, reproduction.pair.method, reproduction.key_sha256,
            reproduction.output_sha256, 1 if reproduction.passed else 0, reproduction.at,
            v.by, v.at, v.reason,
        ),
    )  # fmt: skip


def record(
    db: sqlite3.Connection, admin: Account, approval: Approval, *, now: datetime
) -> Verification:
    """Store one approval as its skill's next number, once its evidence passes."""
    admin_id = _require_admin(admin)
    approval = _check_types(approval)
    _check_fields(admin_id, approval)
    _check_exact_fields(approval)
    at = _write_at(db, now)
    with write_transaction(db):
        top = db.execute(
            "SELECT MAX(n) FROM skill_verifications WHERE skill = ?", (approval.skill,)
        ).fetchone()[0]
        made = Verification(
            approval.skill,
            (top or 0) + 1,
            approval.pair,
            approval.skill_author,
            approval.key_sha256,
            approval.key_author,
            approval.reproduction,
            admin_id,
            at,
            approval.reason,
        )
        evidence(made)
        _insert(db, made)
    return made


def withdraw(
    db: sqlite3.Connection, admin: Account, change: WithdrawalRequest, *, now: datetime
) -> Verification:
    """Withdraw record (skill, n) once, keeping the row and the first withdrawal."""
    admin_id = _require_admin(admin)
    if not isinstance(change, WithdrawalRequest):
        raise TypeError("invalid withdrawal")
    reason = _reason(change.reason)
    at = _write_at(db, now)
    if not _skill_id(change.skill) or not _positive_sqlite_int(change.n):
        raise Missing("not_found")
    with write_transaction(db):
        row = db.execute(
            f"{_SELECT} WHERE skill = ? AND n = ?", (change.skill, change.n)
        ).fetchone()
        if row is None:
            raise Missing("not_found")
        if row[16] is not None:
            raise AlreadyWithdrawn(change.skill, change.n)
        updated = db.execute(
            "UPDATE skill_verifications SET withdrawn_by = ?, withdrawn_at = ?,"
            " withdrawn_reason = ? WHERE skill = ? AND n = ?",
            (admin_id, at, reason, change.skill, change.n),
        )
        if updated.rowcount != 1:
            raise RuntimeError("Expected exactly one withdrawn verification row.")
    return _verification((*row[:16], admin_id, at, reason))


def records(db: sqlite3.Connection, skill: str | None = None) -> tuple[Verification, ...]:
    """Every record, withdrawn ones included, ordered by skill then number."""
    if skill is not None and not _skill_id(skill):
        return ()
    where, params = ("", ()) if skill is None else (" WHERE skill = ?", (skill,))
    rows = db.execute(f"{_SELECT}{where} ORDER BY skill, n", params).fetchall()
    return tuple(_verification(row) for row in rows)
