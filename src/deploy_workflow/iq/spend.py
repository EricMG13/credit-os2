"""Settings, monthly budgets and exact spend accounting for IQ."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from itertools import chain, groupby

from deploy_workflow.accounts.store import utc_text
from deploy_workflow.iq import holds
from deploy_workflow.model.budget import exact_sum
from deploy_workflow.model.pricing import money_text

BUDGET = "monthly budget"
ABOVE_HOLD = "charge above its hold"
TOO_LONG = "too long for its model"
_MAX_SQLITE_INTEGER = (1 << 63) - 1


class BudgetTooLow(ValueError):
    """The budget does not cover one hold at the settings in force."""


class LabelWouldRise(ValueError):
    """The request needs the analyst's consent to make the session private."""


@dataclass(frozen=True)
class Settings:
    cap: int
    allowance: int


@dataclass(frozen=True)
class Hold:
    id: int
    account_id: int
    message_id: int
    month: str
    model: str
    cap: int
    allowance: int
    context_tokens: int
    usd: Decimal
    settled_usd: Decimal | None
    first_settled_at: datetime | None
    state: str
    forced: bool


@dataclass(frozen=True)
class Stop:
    id: int
    account_id: int
    cause: str
    month: str | None
    opened_at: str
    state: str
    cleared_by: int | None
    reason: str | None


def month_of(now: datetime) -> str:
    """Return the UTC calendar month in YYYY-MM form."""
    return utc_text(now)[:7]


def _stop(row: sqlite3.Row) -> Stop:
    return Stop(
        id=row["id"],
        account_id=row["account_id"],
        cause=row["cause"],
        month=row["month"],
        opened_at=row["opened_at"],
        state=row["state"],
        cleared_by=row["cleared_by"],
        reason=row["reason"],
    )


def _hold_amounts(db: sqlite3.Connection, account_id: int, month: str) -> Iterator[Decimal]:
    rows = db.execute(
        """SELECT h.id, h.usd, h.settled_usd, c.usd AS charge_usd
           FROM holds AS h
           LEFT JOIN charges AS c ON c.hold_id = h.id
               AND h.state IN ('held', 'unknown') AND c.late = 0 AND c.usd IS NOT NULL
           WHERE h.account_id = ? AND h.month = ? AND h.state <> 'released'
           ORDER BY h.id""",
        (account_id, month),
    )
    for _, group in groupby(rows, key=lambda row: row["id"]):
        first = next(group)
        settled = first["settled_usd"]
        if settled is not None:
            yield Decimal(settled)
            continue
        amounts = (row["charge_usd"] for row in chain((first,), group))
        charged = exact_sum(Decimal(amount) for amount in amounts if amount is not None)
        yield max(Decimal(first["usd"]), charged)


class Spend:
    """Read and write spend records within the caller's chat-store transaction."""

    def __init__(self, *, call: Callable[[str], Decimal] = holds.worst_case_call) -> None:
        self._call = call

    def settings(self, db: sqlite3.Connection) -> Settings:
        latest = db.execute(
            "SELECT cap, allowance FROM iq_settings ORDER BY rowid DESC LIMIT 1"
        ).fetchone()
        if latest is None:
            return Settings(holds.CAP, holds.ALLOWANCE)
        return Settings(latest["cap"], latest["allowance"])

    def set_settings(
        self, db: sqlite3.Connection, cap: int, allowance: int, *, actor_id: int, now: datetime
    ) -> Settings:
        if (
            isinstance(cap, bool)
            or not isinstance(cap, int)
            or not 2 <= cap <= _MAX_SQLITE_INTEGER
            or isinstance(allowance, bool)
            or not isinstance(allowance, int)
            or not 1 <= allowance <= _MAX_SQLITE_INTEGER
        ):
            raise ValueError("The cap and allowance must be integers in the supported range.")
        db.execute(
            "INSERT INTO iq_settings (cap, allowance, actor_id, at) VALUES (?, ?, ?, ?)",
            (cap, allowance, actor_id, utc_text(now)),
        )
        return Settings(cap, allowance)

    def budget(
        self, db: sqlite3.Connection, account_id: int, month: str
    ) -> tuple[Decimal, str] | None:
        row = db.execute(
            """SELECT limit_usd, model FROM budgets WHERE account_id = ? AND month <= ?
               ORDER BY month DESC, id DESC LIMIT 1""",
            (account_id, month),
        ).fetchone()
        if row is None:
            return None
        return Decimal(row["limit_usd"]), row["model"]

    def set_budget(  # noqa: PLR0913 - signature fixed by plan Task 13
        self,
        db: sqlite3.Connection,
        account_id: int,
        limit: Decimal,
        model: str,
        *,
        actor_id: int,
        now: datetime,
    ) -> None:
        if not isinstance(limit, Decimal):
            raise TypeError("The budget must be a Decimal.")
        exponent = limit.as_tuple().exponent
        if not isinstance(exponent, int) or exponent < -2 or limit <= 0:
            raise ValueError("The budget must be positive with at most two decimal places.")
        settings = self.settings(db)
        if limit < holds.hold(model, settings.cap, settings.allowance, call=self._call):
            raise BudgetTooLow("The budget is below one hold.")
        at = utc_text(now)
        db.execute(
            """INSERT INTO budgets (account_id, month, limit_usd, model, actor_id, at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (account_id, at[:7], money_text(limit), model, actor_id, at),
        )

    def month_total(self, db: sqlite3.Connection, account_id: int, month: str) -> Decimal:
        """Count each hold against its own month and late postings on arrival."""
        late = db.execute(
            """SELECT c.usd FROM charges AS c JOIN holds AS h ON h.id = c.hold_id
               WHERE h.account_id = ? AND h.state <> 'released' AND c.late = 1 AND c.month = ?""",
            (account_id, month),
        )
        late_amounts = (Decimal(row[0]) for row in late)
        return exact_sum(chain(_hold_amounts(db, account_id, month), late_amounts))

    def open_stops(self, db: sqlite3.Connection, account_id: int | None = None) -> tuple[Stop, ...]:
        rows = db.execute(
            """SELECT * FROM stops WHERE state = 'open' AND (? IS NULL OR account_id = ?)
               ORDER BY id""",
            (account_id, account_id),
        )
        return tuple(_stop(row) for row in rows)

    def blocking(self, db: sqlite3.Connection, account_id: int, month: str) -> Stop | None:
        row = db.execute(
            """SELECT * FROM stops WHERE account_id = ? AND state = 'open'
               AND (cause = ? OR (cause = ? AND month = ?))
               ORDER BY month IS NOT NULL, id LIMIT 1""",
            (account_id, ABOVE_HOLD, BUDGET, month),
        ).fetchone()
        return None if row is None else _stop(row)
