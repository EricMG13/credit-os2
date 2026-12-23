"""Settings, monthly budgets and exact spend accounting for IQ."""

from __future__ import annotations

import decimal
import json
import logging
import math
import re
import sqlite3
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from decimal import Decimal
from fractions import Fraction
from functools import reduce
from itertools import chain, groupby
from typing import Any, Final, Literal, TypedDict, Unpack

from deploy_workflow.accounts.store import utc_text
from deploy_workflow.iq import chat, holds
from deploy_workflow.iq.workbench_schema import has_table
from deploy_workflow.model import copilot
from deploy_workflow.model.budget import BudgetError
from deploy_workflow.model.copilot_adapter import _TOOL_FINISH
from deploy_workflow.model.pricing import money_text
from deploy_workflow.model.turn import dump_json, load_json

BUDGET = "monthly budget"
ABOVE_HOLD = "charge above its hold"
TOO_LONG = "too long for its model"
_MAX_SQLITE_INTEGER = (1 << 63) - 1
# Technical bound so money_text(limit) stays small while admitting large exact-math test budgets.
_MAX_BUDGET_ADJUSTED = 200
_MAX_SETTLEMENT_PLACES = 200
_MONTH_RE = re.compile(r"[0-9]{4}-(?:0[1-9]|1[0-2])")
_UNKEYED_UNATTRIBUTED = "chat_unkeyed_unattributed"
_LOG = logging.getLogger(__name__)

Recorded = Literal["charge", "counted", "replay", "late", "reopened", "unattributed"]


@dataclass(frozen=True)
class Usage:
    request_id: str | None
    usd: Decimal | None = field(repr=False)
    nano_aiu: int | None = field(repr=False)
    input_tokens: int | None
    output_tokens: int | None
    finish: str | None


def _reported_nano(data: Mapping[str, Any]) -> object:
    usage = data.get("copilotUsage")
    return usage.get("totalNanoAiu") if isinstance(usage, Mapping) else None


def _valid_request_id(value: object) -> str | None:
    return value if isinstance(value, str) and value.strip() and "\x00" not in value else None


def _usage(data: Mapping[str, Any], raw_nano: object) -> Usage:
    # Bound exact integers before the shared parser converts them to digit strings.
    if isinstance(raw_nano, int) and not 0 <= raw_nano < 10**copilot._MAX_NANO_DIGITS:
        raw_nano = None
    usd = copilot._billed_usd(
        {
            "copilotUsage": {"totalNanoAiu": raw_nano},
            "aiCreditsStatus": data.get("aiCreditsStatus", "complete"),
        }
    )
    nano = int(raw_nano) if usd is not None and isinstance(raw_nano, int | Decimal) else None
    finish = data.get("finishReason")
    request_id = _valid_request_id(data.get("apiCallId")) or _valid_request_id(
        data.get("providerCallId")
    )
    return Usage(
        request_id,
        usd,
        nano,
        _token_count(data.get("inputTokens")),
        _token_count(data.get("outputTokens")),
        finish if isinstance(finish, str) else None,
    )


def _token_count(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def usage_of(data: Mapping[str, Any]) -> Usage:
    """Read an exact usage mapping, ignoring the experimental cost field."""
    return _usage(data, _reported_nano(data))


def usage_of_event(event: Any) -> Usage:
    """Normalize the live SDK event without trusting a precision-losing float."""
    raw_data = copilot.event_record(event).get("data")
    data: Mapping[str, Any] = raw_data if isinstance(raw_data, Mapping) else {}
    raw_nano = _reported_nano(data)
    if isinstance(raw_nano, float):
        # Only the charge needs the JSON round-trip. Other numeric fields may be non-finite.
        if 0 <= raw_nano < 2**53 and raw_nano.is_integer():
            raw_nano = load_json(dump_json(raw_nano))
        else:
            raw_nano = None
    return _usage(data, raw_nano)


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
class UnknownHold:
    """An unknown hold as the Admin sees it: a percent, never an amount (R-11)."""

    hold_id: int
    account_id: int
    at: str
    seen_percent: str


@dataclass(frozen=True)
class Sent:
    analyst: chat.Message
    answer: chat.Message
    hold: Hold


@dataclass(frozen=True)
class Refused:
    analyst: chat.Message
    answer: chat.Message
    status: Literal[402, 413]
    cause: str


@dataclass(frozen=True)
class Summary:
    prompt: chat.Message
    answer: chat.Message
    hold: Hold


@dataclass(frozen=True)
class NoSummary:
    reason: Literal["no_copy", "too_long"]


@dataclass(frozen=True)
class SummaryRefused:
    cause: str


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


@dataclass(frozen=True)
class BudgetState:
    percent: int | None
    state: Literal["OK", "Warning", "Stopped"]
    cause: str | None
    since: str | None
    remedy: Literal["clear", "raise"] | None


_WARNING_PERCENT = 80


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


def _add_money(left: Decimal, right: Decimal) -> Decimal:
    left_exponent = left.as_tuple().exponent
    right_exponent = right.as_tuple().exponent
    if not isinstance(left_exponent, int) or not isinstance(right_exponent, int):
        raise BudgetError("money sum not exact")
    # Cover both operands' decimal places and one possible carry digit.
    highest_place = max(left.adjusted(), right.adjusted())
    lowest_place = min(left_exponent, right_exponent)
    context = decimal.Context(
        prec=highest_place - lowest_place + 2,
        Emin=decimal.MIN_EMIN,
        Emax=decimal.MAX_EMAX,
        traps=[decimal.InvalidOperation, decimal.Overflow, decimal.Inexact, decimal.Rounded],
    )
    return context.add(left, right)


def _sum_money(amounts: Iterable[Decimal]) -> Decimal:
    return reduce(_add_money, amounts, Decimal(0))


def _check_month(month: str) -> str:
    if not isinstance(month, str) or _MONTH_RE.fullmatch(month) is None:
        raise ValueError("The month must be YYYY-MM with calendar month 01-12.")
    return month


def _check_ids(*values: int, message: str) -> None:
    for number in values:
        if isinstance(number, bool) or not isinstance(number, int):
            raise TypeError(message)
        if not 1 <= number <= _MAX_SQLITE_INTEGER:
            raise ValueError(message)


def _max_admin_floors(rows: Iterable[sqlite3.Row]) -> dict[int, Decimal]:
    """Return the largest Admin settlement figure per hold_id, compared exactly (D1558)."""
    floors: dict[int, Decimal] = {}
    for row in rows:
        hold_id = int(row["hold_id"])
        amount = Decimal(row["usd"])
        current = floors.get(hold_id)
        if current is None or amount > current:
            floors[hold_id] = amount
    return floors


def _hundredths_seen(charged: Decimal, hold_usd: str | Decimal) -> int:
    """Round the share of a hold seen in non-late readable charges up to 0.01 percent."""
    return math.ceil((Fraction(charged) / Fraction(hold_usd)) * 10000)


def _hold_ratio(
    first: sqlite3.Row, rest: Iterable[sqlite3.Row], floors: Mapping[int, Decimal]
) -> Fraction:
    settled_raw = first["settled_usd"]
    if settled_raw is not None:
        settled = Decimal(settled_raw)
    else:
        settled = floors.get(int(first["id"]), Decimal(0))
    early: list[Decimal] = []
    late: list[Decimal] = []
    for row in chain((first,), rest):
        charge_usd = row["charge_usd"]
        if charge_usd is not None:
            (late if row["late"] else early).append(Decimal(charge_usd))
    total = _add_money(max(settled, _sum_money(early)), _sum_money(late))
    return Fraction(total) / Fraction(first["usd"])


def _hold_amounts(
    db: sqlite3.Connection, account_id: int, month: str, *, include_step_reserves: bool = False
) -> Iterator[Decimal]:
    rows = db.execute(
        """SELECT h.id, h.message_id, h.state, h.usd, h.settled_usd, c.usd AS charge_usd,
                  (SELECT count(*) FROM main.sqlite_master
                   WHERE type = 'table' AND name IN ('step_holds', 'step_admin_settlements')
                  ) = 2 AS has_step_tables
           FROM holds AS h
           LEFT JOIN charges AS c ON c.hold_id = h.id
               AND h.state IN ('held', 'unknown') AND c.late = 0 AND c.usd IS NOT NULL
           WHERE h.account_id = ? AND h.month = ? AND h.state <> 'released'
           ORDER BY h.id""",
        (account_id, month),
    ).fetchall()
    has_unsettled = any(row["settled_usd"] is None for row in rows)
    floors: dict[int, Decimal] = {}
    if has_unsettled:
        floors = _max_admin_floors(
            db.execute(
                """SELECT a.hold_id, a.usd
                   FROM admin_settlements AS a
                   JOIN holds AS h ON h.id = a.hold_id
                   WHERE h.account_id = ? AND h.month = ?
                       AND h.state <> 'released' AND h.settled_usd IS NULL""",
                (account_id, month),
            )
        )
    for _, group in groupby(rows, key=lambda row: row["id"]):
        first = next(group)
        settled = first["settled_usd"]
        if settled is not None:
            yield Decimal(settled)
            continue
        priced = [usd for row in chain((first,), group) if (usd := row["charge_usd"]) is not None]
        charged = _sum_money(map(Decimal, priced))
        # The Admin's largest figure for the hold is its floor (X-17(f); owner D1558).
        floor = floors.get(int(first["id"]), Decimal(0))
        step_total = Decimal(0)
        if first["has_step_tables"] and (
            (state := first["state"]) == "unknown" or (include_step_reserves and state == "held")
        ):
            admission = (charged, len(priced) if state == "unknown" else None)
            step_total = _step_settlement_total(
                db, int(first["message_id"]), admission=admission if include_step_reserves else None
            )
        yield max(Decimal(first["usd"]), charged, floor, step_total)


def _charge_amount(db: sqlite3.Connection, hold_id: int, *, late: bool) -> Decimal:
    rows = db.execute(
        "SELECT usd FROM charges WHERE hold_id = ? AND late = ? AND usd IS NOT NULL",
        (hold_id, late),
    )
    return _sum_money(Decimal(row[0]) for row in rows)


def _step_settlement_total(
    db: sqlite3.Connection, message_id: int, *, admission: tuple[Decimal, int | None] | None = None
) -> Decimal:
    """Sum step receipts and Admin floors, with a parent-ledger floor at admission."""
    if not (has_table(db, "step_holds") and has_table(db, "step_admin_settlements")):
        return Decimal(0)
    rows = db.execute(
        """SELECT s.id, s.state, s.reserved_usd, s.observed_usd, a.settlement_usd_exact
           FROM step_holds AS s
           LEFT JOIN step_admin_settlements AS a ON a.step_hold_id = s.id
           WHERE s.message_id = ? AND s.state <> 'released' ORDER BY s.id""",
        (message_id,),
    )
    total = Decimal(0)
    gap_floor, n_charges = admission or (Decimal(0), None)
    unobserved: list[Decimal] = []
    for _, receipts in groupby(rows, key=lambda row: row["id"]):
        first = next(receipts)
        amount = Decimal(first["observed_usd"] or "0")
        if admission is not None and (state := first["state"]) != "settled":
            reserve = Decimal(first["reserved_usd"])
            observed, amount = amount, max(amount, reserve)
            if state == "dispatched":
                gap_floor = _add_money(gap_floor, _add_money(amount, observed.copy_negate()))
            elif state == "unknown" and first["observed_usd"] is None:
                unobserved.append(reserve)
        exact = (
            Decimal(row["settlement_usd_exact"])
            for row in chain((first,), receipts)
            if row["settlement_usd_exact"] is not None
        )
        total = _add_money(total, max(amount, max(exact, default=Decimal(0))))
    if n_charges is not None and (uncovered := len(unobserved) - n_charges) > 0:
        gap_floor = _add_money(gap_floor, _sum_money(sorted(unobserved)[:uncovered]))
    return max(total, gap_floor)


def _admin_floor(db: sqlite3.Connection, hold_id: int) -> Decimal | None:
    """The largest Admin settlement figure of a hold, compared exactly (D1558)."""
    rows = db.execute("SELECT usd FROM admin_settlements WHERE hold_id = ?", (hold_id,))
    return max((Decimal(row[0]) for row in rows), default=None)


def _hold(row: sqlite3.Row) -> Hold:
    settled = row["settled_usd"]
    first_at = row["first_settled_at"]
    return Hold(
        id=row["id"],
        account_id=row["account_id"],
        message_id=row["message_id"],
        month=row["month"],
        model=row["model"],
        cap=row["cap"],
        allowance=row["allowance"],
        context_tokens=row["context_tokens"],
        usd=Decimal(row["usd"]),
        settled_usd=Decimal(settled) if settled is not None else None,
        first_settled_at=datetime.fromisoformat(first_at) if first_at is not None else None,
        state=row["state"],
        forced=bool(row["forced"]),
    )


def _all_requests_priced(db: sqlite3.Connection, turn: sqlite3.Row) -> bool:
    if turn["unkeyed_usage"] or turn["last_finish"] in _TOOL_FINISH:
        return False
    events = turn["usage_events"]
    charge_count, priced_count = db.execute(
        "SELECT count(*), count(usd) FROM charges WHERE hold_id = ?", (turn["id"],)
    ).fetchone()
    if charge_count != events or priced_count != events:
        return False

    # Retries can add several events to one request. Every interval must contain usage.
    previous = -1
    count = 0
    for number, before in db.execute(
        "SELECT n, usage_before FROM authorisations WHERE hold_id = ? ORDER BY n",
        (turn["id"],),
    ):
        count += 1
        if number != count or before <= previous:
            return False
        previous = before
    # PD-1a-40: a settlement is only "after a send", so at least one request must be sent.
    return count > 0 and count == turn["host_requests"] and previous < events


def _has_recorded_usage(db: sqlite3.Connection, turn: sqlite3.Row) -> bool:
    if turn["usage_events"] > 0:
        return True
    row = db.execute("SELECT 1 FROM charges WHERE hold_id = ? LIMIT 1", (turn["id"],)).fetchone()
    return row is not None


def _finish_steps(db: sqlite3.Connection, message_id: int, state: str, at: str) -> None:
    if has_table(db, "step_holds"):
        db.execute(
            """UPDATE step_holds SET state = ?, updated_at = ?
               WHERE message_id = ? AND state IN ('reserved', 'dispatched', 'unknown')""",
            (state, at, message_id),
        )


def _settle_hold(
    db: sqlite3.Connection, turn: sqlite3.Row, at: str, *, forced: bool
) -> sqlite3.Row:
    amount = None
    if turn["host_requests"] == 0 and not _has_recorded_usage(db, turn):
        state = "released"
    elif forced or not _all_requests_priced(db, turn):
        state = "unknown"
    else:
        state = "settled"
        amount = money_text(_charge_amount(db, turn["id"], late=False))

    updated: sqlite3.Row = db.execute(
        """UPDATE holds
           SET state = ?, settled_usd = ?, first_settled_at = coalesce(first_settled_at, ?),
               forced = ?
           WHERE id = ? RETURNING *""",
        (state, amount, at if amount is not None else None, forced, turn["id"]),
    ).fetchone()
    _finish_steps(db, turn["message_id"], state, at)
    return updated


def _check_settlement(hold_id: int, percent: Decimal, actor_id: int, reason: str) -> None:
    if not isinstance(percent, Decimal):
        raise TypeError("The percent must be a Decimal.")
    _check_ids(hold_id, actor_id, message="The hold and actor ids must be integers.")
    if not isinstance(reason, str) or not reason.strip() or "\x00" in reason:
        raise ValueError("A reason is required to settle a hold.")
    if not percent.is_finite() or percent <= 0:
        raise ValueError("The percent must be above zero.")
    exponent = percent.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -2:
        raise ValueError("The percent takes at most two decimal places.")
    # A technical bound, not a business limit: it keeps stored money text short.
    if percent.adjusted() > 5:
        raise ValueError("The percent is too large.")


def _check_step_settlement(step_hold_id: int, usd: Decimal, actor_id: int, reason: str) -> None:
    _check_ids(step_hold_id, actor_id, message="The step hold and actor ids must be integers.")
    if not isinstance(usd, Decimal):
        raise TypeError("The settlement must be a Decimal.")
    if not usd.is_finite() or usd < 0:
        raise ValueError("The settlement must be finite and non-negative.")
    exponent = usd.as_tuple().exponent
    # Bound the fixed-point expansion before formatting, without rounding the settlement.
    if isinstance(exponent, int) and exponent < -_MAX_SETTLEMENT_PLACES:
        raise ValueError("The settlement has too many decimal places.")
    if not isinstance(reason, str) or not reason.strip() or "\x00" in reason or len(reason) > 500:
        raise ValueError("A settlement reason of 1 to 500 characters is required.")


def _percent_text(hundredths: int) -> str:
    return f"{hundredths // 100}.{hundredths % 100:02d}"


_CENTS = Decimal("0.01")


def _exact_share(usd: Decimal, percent: Decimal) -> Decimal:
    """Return usd x percent / 100 with no rounding."""
    digits = len(usd.as_tuple().digits) + len(percent.as_tuple().digits)
    # Padding to two places can need more digits than the product has (a percent of 9E+5).
    context = decimal.Context(
        prec=max(digits, usd.adjusted() + percent.adjusted() + 2),
        Emin=decimal.MIN_EMIN,
        Emax=decimal.MAX_EMAX,
        traps=[decimal.InvalidOperation, decimal.Overflow, decimal.Inexact, decimal.Rounded],
    )
    exact = context.normalize(context.scaleb(context.multiply(usd, percent), -2))
    # Written with as many places as it needs and never fewer than two.
    exponent = exact.as_tuple().exponent
    if isinstance(exponent, int) and exponent > -2:
        return context.quantize(exact, _CENTS)
    return exact


def _usage_target(db: sqlite3.Connection, session_id: str, generation: int) -> sqlite3.Row | None:
    row: sqlite3.Row | None = db.execute(
        """SELECT h.id, h.account_id, h.month, h.usd, h.state AS hold_state, h.first_settled_at,
                  m.id AS message_id, m.state AS message_state, m.session_id
           FROM sessions AS s JOIN messages AS m
               ON m.session_id = s.id AND m.generation = s.generation
           JOIN holds AS h ON h.id = m.hold_id AND h.message_id = m.id
           WHERE s.id = ? AND s.generation = ? AND m.state <> 'saved'""",
        (session_id, generation),
    ).fetchone()
    return row


def _record_step_usage(
    db: sqlite3.Connection, target: sqlite3.Row, amount: Decimal | None, at: str
) -> None:
    if not has_table(db, "step_holds"):
        return
    # An unreadable event can reopen a settlement, or a late event can expose a released hold.
    previous = target["hold_state"]
    reopened = previous in ("settled", "released")
    step = db.execute(
        """SELECT id, state, observed_usd FROM step_holds
           WHERE message_id = ? AND (state IN ('reserved', 'dispatched', 'unknown') OR state = ?)
           ORDER BY step_index DESC LIMIT 1""",
        (target["message_id"], previous if reopened else None),
    ).fetchone()
    if step is None:
        return
    observed = step["observed_usd"]
    if amount is not None:
        observed = money_text(_add_money(Decimal(observed or "0"), amount))
    db.execute(
        "UPDATE step_holds SET state = ?, observed_usd = ?, updated_at = ? WHERE id = ?",
        ("unknown" if reopened else step["state"], observed, at, step["id"]),
    )


def _sqlite_token_count(count: int | None) -> int | None:
    return count if count is not None and 0 <= count <= _MAX_SQLITE_INTEGER else None


def _insert_charge(
    db: sqlite3.Connection,
    session_id: str,
    usage: Usage,
    at: str,
    posting: tuple[int, bool, str | None] | None = None,
) -> None:
    hold_id, late, month = posting if posting is not None else (None, False, None)
    nano = usage.nano_aiu
    db.execute(
        """INSERT INTO charges (session_id, hold_id, request_id, nano_aiu, usd, input_tokens,
                                output_tokens, finish, reported_at, late, month)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            session_id,
            hold_id,
            usage.request_id,
            str(nano) if nano is not None and nano >= 0 else None,
            money_text(usage.usd) if usage.usd is not None else None,
            _sqlite_token_count(usage.input_tokens),
            _sqlite_token_count(usage.output_tokens),
            usage.finish,
            at,
            late,
            month,
        ),
    )


def _unkeyed_unattributed(db: sqlite3.Connection) -> int:
    row = db.execute("SELECT value FROM meta WHERE key = ?", (_UNKEYED_UNATTRIBUTED,)).fetchone()
    return int(row[0]) if row is not None else 0


def _record_unattributed(db: sqlite3.Connection, session_id: str, usage: Usage, at: str) -> None:
    if usage.request_id:
        _insert_charge(db, session_id, usage, at)
    else:
        # Keep a durable count without making up an identifier or a charge.
        chat.session(db, session_id)
        db.execute(
            """INSERT INTO meta (key, value) VALUES (?, ?)
               ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
            (_UNKEYED_UNATTRIBUTED, str(_unkeyed_unattributed(db) + 1)),
        )
    _LOG.warning("IQ usage unattributed for session %s", session_id)


def _count_message_usage(db: sqlite3.Connection, target: sqlite3.Row, usage: Usage) -> None:
    unkeyed = not usage.request_id
    if target["message_state"] in chat.RUNNING:
        db.execute(
            """UPDATE messages SET usage_events = usage_events + 1,
                      unkeyed_usage = unkeyed_usage + ?, last_finish = ?
               WHERE id = ?""",
            (unkeyed, usage.finish, target["message_id"]),
        )
    elif unkeyed:
        db.execute(
            """UPDATE messages SET usage_events = usage_events + 1,
                      unkeyed_usage = unkeyed_usage + 1 WHERE id = ?""",
            (target["message_id"],),
        )


def _open_stop(
    db: sqlite3.Connection,
    account_id: int,
    cause: str,
    month: str | None,
    at: str,
) -> None:
    db.execute(
        """INSERT INTO stops (account_id, cause, month, opened_at, state)
           SELECT :account, :cause, :month, :at, 'open'
           WHERE NOT EXISTS (
               SELECT 1 FROM stops
               WHERE account_id = :account AND cause = :cause AND month IS :month
                   AND state = 'open'
           )""",
        {"account": account_id, "cause": cause, "month": month, "at": at},
    )


def _insert_hold(
    db: sqlite3.Connection,
    current: chat.Session,
    message_id: int,
    settings: Settings,
    sizing: tuple[str, int, Decimal],
) -> Hold:
    at, context_tokens, amount = sizing
    month = at[:7]
    usd = money_text(amount)
    (hold_id,) = db.execute(
        """INSERT INTO holds (account_id, message_id, month, model, cap, allowance,
                              context_tokens, usd, state)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'held') RETURNING id""",
        (
            current.owner_id,
            message_id,
            month,
            current.model,
            settings.cap,
            settings.allowance,
            context_tokens,
            usd,
        ),
    ).fetchone()
    db.execute("UPDATE messages SET hold_id = ? WHERE id = ?", (hold_id, message_id))
    if has_table(db, "step_holds"):
        db.execute(
            """INSERT INTO step_holds
                   (message_id, step_index, reserved_usd, observed_usd, state,
                    created_at, updated_at)
               VALUES (?, 1, ?, NULL, 'reserved', ?, ?)""",
            (message_id, usd, at, at),
        )
    return Hold(
        id=hold_id,
        account_id=current.owner_id,
        message_id=message_id,
        month=month,
        model=current.model,
        cap=settings.cap,
        allowance=settings.allowance,
        context_tokens=context_tokens,
        usd=amount,
        settled_usd=None,
        first_settled_at=None,
        state="held",
        forced=False,
    )


_ALLOWED_SEND_FLAGS: Final = frozenset({"private_figure_warning"})


def _checked_flags(flags: Sequence[str]) -> tuple[str, ...]:
    if isinstance(flags, (str, bytes, bytearray, memoryview)) or not isinstance(flags, Sequence):
        raise TypeError("Message flags must be a sequence of strings.")
    if len(flags) > 16:
        raise ValueError("Too many message flags.")
    checked = tuple(flags)
    if any(type(flag) is not str for flag in checked):
        raise TypeError("Each message flag must be a string.")
    if any(flag not in _ALLOWED_SEND_FLAGS for flag in checked):
        raise ValueError("Unsupported message flag.")
    return tuple(dict.fromkeys(checked))


def _turn_bytes(text: str, prepared_bytes: int | None) -> int:
    if prepared_bytes is None:
        return len(text.encode("utf-8"))
    if isinstance(prepared_bytes, bool) or not isinstance(prepared_bytes, int):
        raise TypeError("The prepared byte count must be an integer.")
    if prepared_bytes < 0:
        raise ValueError("The prepared byte count must be non-negative.")
    return prepared_bytes


class _SummaryInput(TypedDict, total=False):
    prepared_bytes: int | None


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
        _check_ids(actor_id, message="The actor id must be an integer.")
        db.execute(
            "INSERT INTO iq_settings (cap, allowance, actor_id, at) VALUES (?, ?, ?, ?)",
            (cap, allowance, actor_id, utc_text(now)),
        )
        return Settings(cap, allowance)

    def budget(
        self, db: sqlite3.Connection, account_id: int, month: str
    ) -> tuple[Decimal, str] | None:
        _check_month(month)
        row = db.execute(
            """SELECT limit_usd, model FROM budgets WHERE account_id = ? AND month <= ?
               ORDER BY id DESC LIMIT 1""",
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
        _check_ids(account_id, actor_id, message="The account and actor ids must be integers.")
        if not isinstance(limit, Decimal):
            raise TypeError("The budget must be a Decimal.")
        exponent = limit.as_tuple().exponent
        if not isinstance(exponent, int) or exponent < -2 or limit <= 0:
            raise ValueError("The budget must be positive with at most two decimal places.")
        if limit.adjusted() > _MAX_BUDGET_ADJUSTED:
            raise ValueError("The budget is too large.")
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
        return self._month_total(db, account_id, month, include_step_reserves=False)

    def _committed_month_total(
        self, db: sqlite3.Connection, account_id: int, month: str
    ) -> Decimal:
        """Include unresolved step reservations when admitting new requests."""
        return self._month_total(db, account_id, month, include_step_reserves=True)

    @staticmethod
    def _month_total(
        db: sqlite3.Connection, account_id: int, month: str, *, include_step_reserves: bool
    ) -> Decimal:
        _check_month(month)
        late = db.execute(
            """SELECT c.usd FROM charges AS c JOIN holds AS h ON h.id = c.hold_id
               WHERE h.account_id = ? AND h.state <> 'released' AND c.late = 1 AND c.month = ?""",
            (account_id, month),
        )
        late_amounts = (Decimal(row[0]) for row in late)
        regular = _hold_amounts(db, account_id, month, include_step_reserves=include_step_reserves)
        return _sum_money(chain(regular, late_amounts))

    def cumulative(self, db: sqlite3.Connection, hold_id: int) -> Decimal:
        """Read the hold's charge total, including its late postings."""
        row = db.execute(
            "SELECT settled_usd, message_id, state FROM holds WHERE id = ?", (hold_id,)
        ).fetchone()
        if row is None:
            raise chat.Missing("Hold not found.")
        # A settled hold's own figure governs; an unknown one keeps its settlement floor.
        if row["settled_usd"] is not None:
            settled = Decimal(row["settled_usd"])
        else:
            admin = _admin_floor(db, hold_id)
            settled = admin or Decimal(0)
            if row["state"] == "unknown":
                settled = max(settled, _step_settlement_total(db, row["message_id"]))
        early = _charge_amount(db, hold_id, late=False)
        return _add_money(max(settled, early), _charge_amount(db, hold_id, late=True))

    def unattributed(self, db: sqlite3.Connection) -> int:
        """Count usage that could not be assigned to a hold."""
        (keyed,) = db.execute("SELECT count(*) FROM charges WHERE hold_id IS NULL").fetchone()
        return int(keyed) + _unkeyed_unattributed(db)

    def record_usage(
        self,
        db: sqlite3.Connection,
        session_id: str,
        usage: Usage,
        *,
        generation: int,
        now: datetime,
    ) -> Recorded:
        """Record one usage event inside the caller's write transaction."""
        if (
            usage.request_id
            and db.execute(
                "SELECT 1 FROM charges WHERE session_id = ? AND request_id = ?",
                (session_id, usage.request_id),
            ).fetchone()
        ):
            return "replay"
        if usage.usd is not None and not isinstance(usage.usd, Decimal):
            raise TypeError("The charge must be a Decimal.")
        at = utc_text(now)
        with chat._savepoint(db):
            target = _usage_target(db, session_id, generation)
            if target is None:
                _record_unattributed(db, session_id, usage, at)
                return "unattributed"
            return self._record_attributed(db, target, usage, at)

    def _record_attributed(
        self, db: sqlite3.Connection, target: sqlite3.Row, usage: Usage, at: str
    ) -> Recorded:
        keyed = bool(usage.request_id)
        priced = keyed and usage.usd is not None
        late = priced and target["first_settled_at"] is not None
        reopen = target["hold_state"] == "settled" and not priced
        restore = target["hold_state"] == "released"
        _count_message_usage(db, target, usage)
        if not (keyed or reopen or restore):
            return "counted" if target["message_state"] in chat.RUNNING else "charge"

        # One event can change one month: the hold's month or the late posting's month.
        month = at[:7] if late else target["month"]
        before = self.month_total(db, target["account_id"], month)
        if keyed:
            posting = (target["id"], late, month if priced else None)
            _insert_charge(db, target["session_id"], usage, at, posting)
        if reopen or restore:
            db.execute(
                "UPDATE holds SET state = 'unknown', settled_usd = NULL WHERE id = ?",
                (target["id"],),
            )
        if (priced and not late) or reopen or restore:
            _record_step_usage(db, target, usage.usd if priced else None, at)
        self._check_charge(db, target, at, (month, before))
        if reopen:
            return "reopened"
        return "late" if late else "charge"

    def _check_charge(
        self,
        db: sqlite3.Connection,
        target: sqlite3.Row,
        at: str,
        previous: tuple[str, Decimal | None],
    ) -> None:
        account_id = target["account_id"]
        if self.cumulative(db, target["id"]) > Decimal(target["usd"]):
            _open_stop(db, account_id, ABOVE_HOLD, None, at)

        # A terminal transition checks the hold's month even if its total did not rise.
        month, before = previous
        budget = self.budget(db, account_id, month)
        if budget is not None:
            after = self.month_total(db, account_id, month)
            if after >= budget[0] and (before is None or after > before):
                _open_stop(db, account_id, BUDGET, month, at)

    def unknown_holds(self, db: sqlite3.Connection) -> tuple[UnknownHold, ...]:
        """List unknown holds with the percent of each hold its readable charges show."""
        rows = db.execute(
            """SELECT h.id, h.account_id, h.usd, m.created_at, c.usd AS charge_usd
               FROM holds AS h
               JOIN messages AS m ON m.id = h.message_id
               LEFT JOIN charges AS c ON c.hold_id = h.id
                   AND c.late = 0 AND c.usd IS NOT NULL
               WHERE h.state = 'unknown'
               ORDER BY h.id"""
        )
        result: list[UnknownHold] = []
        for _, group in groupby(rows, key=lambda row: row["id"]):
            first = next(group)
            amounts = (row["charge_usd"] for row in chain((first,), group))
            charged = _sum_money(Decimal(amount) for amount in amounts if amount is not None)
            hundredths = _hundredths_seen(charged, first["usd"])
            result.append(
                UnknownHold(
                    first["id"],
                    first["account_id"],
                    first["created_at"],
                    _percent_text(hundredths),
                )
            )
        return tuple(result)

    def _seen_hundredths(self, db: sqlite3.Connection, hold_id: int) -> int:
        """Round the share of the hold seen in non-late readable charges up to 0.01 percent."""
        (usd,) = db.execute("SELECT usd FROM holds WHERE id = ?", (hold_id,)).fetchone()
        return _hundredths_seen(_charge_amount(db, hold_id, late=False), usd)

    def admin_settle(  # noqa: PLR0913 - signature fixed by plan Task 19
        self,
        db: sqlite3.Connection,
        hold_id: int,
        percent: Decimal,
        *,
        actor_id: int,
        reason: str,
        now: datetime,
    ) -> Hold:
        """Settle an unknown hold at a percent of the hold, inside the caller's transaction.

        Each call appends an audit row to ``admin_settlements`` with this call's percent and
        computed amount, while ``holds.settled_usd`` intentionally retains the maximum across all
        Admin settlements for the hold (D1558).
        """
        _check_settlement(hold_id, percent, actor_id, reason)
        with chat._savepoint(db):
            row = db.execute("SELECT * FROM holds WHERE id = ?", (hold_id,)).fetchone()
            if row is None:
                raise chat.Missing("Hold not found.")
            if row["state"] != "unknown":
                raise ValueError("Only an unknown hold can be settled by the Admin.")
            if Fraction(percent) * 100 < self._seen_hundredths(db, hold_id):
                raise ValueError("The percent is below the charges seen.")
            at = utc_text(now)
            amount = _exact_share(Decimal(row["usd"]), percent)
            # The hold keeps its largest Admin figure as its floor, settled or not (D1558).
            earlier = _admin_floor(db, hold_id)
            step_total = _step_settlement_total(db, row["message_id"])
            floor = max(amount, earlier or Decimal(0), step_total)
            db.execute(
                """INSERT INTO admin_settlements (hold_id, percent, usd, actor_id, reason, at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (hold_id, money_text(percent), money_text(amount), actor_id, reason, at),
            )
            _finish_steps(db, row["message_id"], "settled", at)
            return self._settle_admin_parent(db, hold_id, floor, at)

    def admin_settle_step(  # noqa: PLR0913 - signature fixed by the AE-2 contract
        self,
        db: sqlite3.Connection,
        step_hold_id: int,
        usd: Decimal,
        *,
        actor_id: int,
        reason: str,
        now: datetime,
    ) -> Hold:
        """Append an exact USD decision and settle the parent once every step is resolved."""
        _check_step_settlement(step_hold_id, usd, actor_id, reason)
        at = utc_text(now)
        with chat._savepoint(db):
            if not (has_table(db, "step_holds") and has_table(db, "step_admin_settlements")):
                raise chat.Missing("Step hold not found.")
            step = db.execute("SELECT * FROM step_holds WHERE id = ?", (step_hold_id,)).fetchone()
            if step is None:
                raise chat.Missing("Step hold not found.")
            parent = db.execute(
                "SELECT * FROM holds WHERE message_id = ?", (step["message_id"],)
            ).fetchone()
            if parent is None:
                raise chat.Missing("Hold not found.")
            if step["state"] != "unknown" or parent["state"] != "unknown":
                raise ValueError("Only an unknown step hold can be settled by the Admin.")
            if usd > Decimal(step["reserved_usd"]):
                raise ValueError("The settlement exceeds the step reservation.")
            if step["observed_usd"] is not None and usd < Decimal(step["observed_usd"]):
                raise ValueError("The settlement is below the charges seen.")
            month_before = self.month_total(db, parent["account_id"], parent["month"])
            db.execute(
                """INSERT INTO step_admin_settlements
                       (step_hold_id, settlement_usd_exact, actor_id, reason, settled_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (step_hold_id, money_text(usd.copy_abs()), actor_id, reason, at),
            )
            db.execute(
                "UPDATE step_holds SET state = 'settled', updated_at = ? WHERE id = ?",
                (at, step_hold_id),
            )
            return self._settle_resolved_steps(db, parent, at, month_before)

    def _settle_resolved_steps(
        self, db: sqlite3.Connection, parent: sqlite3.Row, at: str, month_before: Decimal
    ) -> Hold:
        message_id, hold_id = parent["message_id"], parent["id"]
        unresolved = db.execute(
            """SELECT 1 FROM step_holds WHERE message_id = ?
               AND state IN ('reserved', 'dispatched', 'unknown') LIMIT 1""",
            (message_id,),
        ).fetchone()
        if unresolved is not None:
            self._check_charge(db, parent, at, (parent["month"], month_before))
            return _hold(parent)
        amount = max(
            _step_settlement_total(db, message_id),
            _admin_floor(db, hold_id) or Decimal(0),
            _charge_amount(db, hold_id, late=False),
        )
        return self._settle_admin_parent(db, hold_id, amount, at)

    def _settle_admin_parent(
        self, db: sqlite3.Connection, hold_id: int, amount: Decimal, at: str
    ) -> Hold:
        updated: sqlite3.Row = db.execute(
            """UPDATE holds SET state = 'settled', settled_usd = ?,
                   first_settled_at = coalesce(first_settled_at, ?)
               WHERE id = ? RETURNING *""",
            (money_text(amount), at, hold_id),
        ).fetchone()
        # A settlement checks its month afresh, as an ordinary one does (X-18(a)).
        self._check_charge(db, updated, at, (updated["month"], None))
        return _hold(updated)

    def open_stops(self, db: sqlite3.Connection, account_id: int | None = None) -> tuple[Stop, ...]:
        rows = db.execute(
            """SELECT * FROM stops WHERE state = 'open' AND (? IS NULL OR account_id = ?)
               ORDER BY id""",
            (account_id, account_id),
        )
        return tuple(_stop(row) for row in rows)

    def blocking(self, db: sqlite3.Connection, account_id: int, month: str) -> Stop | None:
        _check_month(month)
        row = db.execute(
            """SELECT * FROM stops WHERE account_id = ? AND state = 'open'
               AND (cause = ? OR (cause = ? AND month = ?))
               ORDER BY month IS NOT NULL, id LIMIT 1""",
            (account_id, ABOVE_HOLD, BUDGET, month),
        ).fetchone()
        return None if row is None else _stop(row)

    def clear_stop(
        self, db: sqlite3.Connection, stop_id: int, *, actor_id: int, reason: str, now: datetime
    ) -> Stop:
        """Clear one open stop, keeping its row with who, why and when."""
        _check_ids(stop_id, actor_id, message="The stop and actor ids must be integers.")
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("A reason is required to clear a stop.")
        if "\x00" in reason:
            raise ValueError("The reason may not contain a NUL character.")
        with chat._savepoint(db):
            row = db.execute(
                """UPDATE stops SET state = 'cleared', cleared_by = ?, cleared_at = ?, reason = ?
                   WHERE id = ? AND state = 'open' RETURNING *""",
                (actor_id, utc_text(now), reason, stop_id),
            ).fetchone()
            if row is None:
                raise ValueError("No open stop with that id.")
            return _stop(row)

    def state(self, db: sqlite3.Connection, account_id: int, *, now: datetime) -> BudgetState:
        """Show the month's budget state for one analyst (PD-1a-39, PD-1a-31)."""
        month = month_of(now)
        budget = self.budget(db, account_id, month)
        total = Decimal(0)
        percent: int | None = None
        if budget is not None:
            total = self.month_total(db, account_id, month)
            percent = int(Fraction(total) * 100 // Fraction(budget[0]))
        stop = self.blocking(db, account_id, month)
        if stop is not None:
            return BudgetState(percent, "Stopped", stop.cause, stop.opened_at, "clear")
        if budget is None:
            return BudgetState(None, "Stopped", BUDGET, None, "raise")
        settings = self.settings(db)
        try:
            one_hold = holds.hold(budget[1], settings.cap, settings.allowance, call=self._call)
        except holds.ModelUnavailable:
            # Keep the already-computed percent even when the budget's model is no longer held.
            return BudgetState(percent, "Stopped", BUDGET, None, "raise")
        if _add_money(total, one_hold) > budget[0]:
            return BudgetState(percent, "Stopped", BUDGET, None, "raise")
        if percent is not None and percent >= _WARNING_PERCENT:
            return BudgetState(percent, "Warning", None, None, None)
        return BudgetState(percent, "OK", None, None, None)

    def highest_ratio(self, db: sqlite3.Connection) -> str | None:
        """Return the largest cumulative charge over its hold, rounded up to two decimals."""
        rows = db.execute(
            """SELECT h.id, h.usd, h.settled_usd, c.late, c.usd AS charge_usd
               FROM holds AS h
               LEFT JOIN charges AS c ON c.hold_id = h.id AND c.usd IS NOT NULL
               WHERE h.state IN ('settled', 'unknown')
               ORDER BY h.id"""
        ).fetchall()
        if not rows:
            return None
        has_unsettled = any(row["settled_usd"] is None for row in rows)
        floors: dict[int, Decimal] = {}
        if has_unsettled:
            floors = _max_admin_floors(
                db.execute(
                    """SELECT a.hold_id, a.usd
                       FROM admin_settlements AS a
                       JOIN holds AS h ON h.id = a.hold_id
                       WHERE h.state IN ('settled', 'unknown') AND h.settled_usd IS NULL"""
                )
            )
        peak: Fraction | None = None
        for _, group in groupby(rows, key=lambda row: row["id"]):
            items = list(group)
            ratio = _hold_ratio(items[0], items[1:], floors)
            if peak is None or ratio > peak:
                peak = ratio
        if peak is None:
            return None
        return _percent_text(math.ceil(peak * 100))

    def _budget_refusal(
        self, db: sqlite3.Connection, account_id: int, month: str, amount: Decimal
    ) -> str | None:
        stop = self.blocking(db, account_id, month)
        if stop is not None:
            return stop.cause
        budget = self.budget(db, account_id, month)
        if budget is None:
            return BUDGET
        total = self._committed_month_total(db, account_id, month)
        return BUDGET if _add_money(total, amount) > budget[0] else None

    def hold_amount(self, db: sqlite3.Connection, model: str) -> Decimal:
        """Return one hold's worst-case USD amount for ``model`` at current settings."""
        settings = self.settings(db)
        return holds.hold(model, settings.cap, settings.allowance, call=self._call)

    def send(  # noqa: PLR0913 - signature fixed by plan Task 14
        self,
        db: sqlite3.Connection,
        s: chat.Session,
        *,
        rev: int,
        text: str,
        pins: Sequence[chat.Pin],
        private_pick: bool,
        accept_private: bool,
        seat_tokens: int | None,
        flags: Sequence[str] = (),
        now: datetime,
        prepared_bytes: int | None = None,
    ) -> Sent | Refused:
        """Reserve a turn inside the caller's BEGIN IMMEDIATE transaction."""
        chat.check_turn(db, s, rev=rev)
        if not isinstance(private_pick, bool) or not isinstance(accept_private, bool):
            raise TypeError("The private pick and acceptance flags must be booleans.")
        turn_bytes = _turn_bytes(text, prepared_bytes)
        checked_pins = chat._checked_pins(pins)
        checked_flags = _checked_flags(flags)
        # The label and context can change without a revision change.
        current = chat.session(db, s.id)
        # Any pin label other than "public" is treated as private (D1197, D1198).
        private = private_pick or any(pin.label != "public" for pin in checked_pins)
        raise_private = private and current.label == "public"
        if raise_private and not accept_private:
            raise LabelWouldRise("Reading this would turn the chat private.")

        settings = self.settings(db)
        amount = holds.hold(current.model, settings.cap, settings.allowance, call=self._call)
        context_tokens = holds.ceiling(seat_tokens)
        context_bytes = current.context_bytes + turn_bytes
        if not holds.fits(current.model, context_bytes, context_tokens):
            analyst, answer = chat.refuse_turn(db, current, text=text, cause=TOO_LONG, now=now)
            return Refused(analyst, answer, 413, TOO_LONG)

        at = utc_text(now)
        month = at[:7]
        cause = self._budget_refusal(db, current.owner_id, month, amount)
        if cause is not None:
            analyst, answer = chat.refuse_turn(db, current, text=text, cause=cause, now=now)
            return Refused(analyst, answer, 402, cause)

        with chat._savepoint(db):
            analyst, answer = chat.add_turn(
                db,
                current,
                text=text,
                pins=checked_pins,
                raise_private=raise_private,
                now=now,
                context_bytes_delta=turn_bytes,
            )
            if checked_flags:
                db.execute(
                    "UPDATE messages SET flags = ? WHERE id = ?",
                    (json.dumps(list(checked_flags)), analyst.id),
                )
                analyst = replace(analyst, flags=checked_flags)
            hold = _insert_hold(db, current, answer.id, settings, (at, context_tokens, amount))
            return Sent(analyst, replace(answer, hold_id=hold.id), hold)

    def reserve_summary(
        self,
        db: sqlite3.Connection,
        s: chat.Session,
        *,
        rev: int,
        seat_tokens: int | None,
        now: datetime,
        **summary_input: Unpack[_SummaryInput],
    ) -> Summary | NoSummary | SummaryRefused:
        """Reserve a continuation summary inside the caller's BEGIN IMMEDIATE transaction."""
        turn_bytes = _turn_bytes(chat.SUMMARY_PROMPT, summary_input.pop("prepared_bytes", None))
        if summary_input:
            raise TypeError("Unexpected summary input.")
        current = chat.session(db, s.id)
        if rev != current.rev:
            raise chat.RevConflict(current.rev)
        running = db.execute(
            "SELECT 1 FROM messages WHERE session_id = ? AND state IN (?, ?, ?)",
            (s.id, *chat.RUNNING),
        ).fetchone()
        if running is not None:
            raise chat.Running("An answer is running.")
        if not current.sdk_session_id:
            return NoSummary("no_copy")

        context_tokens = holds.ceiling(seat_tokens)
        context_bytes = current.context_bytes + turn_bytes
        if not holds.fits(current.model, context_bytes, context_tokens):
            return NoSummary("too_long")

        settings = self.settings(db)
        amount = holds.hold(current.model, settings.cap, settings.allowance, call=self._call)
        at = utc_text(now)
        month = at[:7]
        cause = self._budget_refusal(db, current.owner_id, month, amount)
        if cause is not None:
            return SummaryRefused(cause)

        with chat._savepoint(db):
            prompt, answer = chat.add_turn(
                db,
                current,
                text=chat.SUMMARY_PROMPT,
                pins=(),
                raise_private=False,
                kind="summary",
                now=now,
                context_bytes_delta=turn_bytes,
            )
            hold = _insert_hold(db, current, answer.id, settings, (at, context_tokens, amount))
            return Summary(prompt, replace(answer, hold_id=hold.id), hold)

    def finish(  # noqa: PLR0913 - signature fixed by plan Task 17
        self,
        db: sqlite3.Connection,
        message_id: int,
        state: str,
        *,
        cause: str | None = None,
        forced_unknown: bool = False,
        now: datetime,
    ) -> Hold:
        """End an answer and settle its hold inside the caller's write transaction."""
        if state not in chat._ANSWER_ENDS:
            raise ValueError("A finished answer requires a terminal state.")
        with chat._savepoint(db):
            turn = db.execute(
                """SELECT h.*, m.state AS message_state, m.host_requests,
                          m.usage_events, m.unkeyed_usage, m.last_finish
                   FROM holds AS h JOIN messages AS m
                       ON m.hold_id = h.id AND m.id = h.message_id
                   WHERE m.id = ?""",
                (message_id,),
            ).fetchone()
            if turn is None:
                raise chat.Missing("Hold not found.")
            if turn["state"] != "held":
                return _hold(turn)

            # Recovery writes the terminal event before asking us to settle the hold.
            if turn["message_state"] != state:
                chat.set_state(db, message_id, state, cause=cause, now=now)
            at = utc_text(now)
            forced = turn["host_requests"] > 0 and (
                forced_unknown or state == "interrupted" or bool(turn["forced"])
            )
            month_before = self.month_total(db, turn["account_id"], turn["month"])
            updated = _settle_hold(db, turn, at, forced=forced)
            # Only a settlement checks the month afresh; unknown usage alone opens no stop.
            before = None if updated["state"] == "settled" else month_before
            self._check_charge(db, updated, at, (updated["month"], before))
            return _hold(updated)

    def stop(
        self, db: sqlite3.Connection, session_id: str, *, now: datetime
    ) -> chat.Message | None:
        """Request Stop inside the caller's write transaction."""
        return chat.request_stop(db, session_id)
