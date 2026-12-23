"""Account endpoints, run activity and the authenticated Admin spend API."""

from __future__ import annotations

import json
import logging
import sqlite3
from collections.abc import Iterable, Iterator
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from itertools import chain, groupby
from pathlib import Path
from typing import TYPE_CHECKING, Any, Never
from urllib.parse import SplitResult

from deploy_vii.live.schema import too_deep
from deploy_workflow import http_base
from deploy_workflow.accounts import store as account_store
from deploy_workflow.accounts.cost_visibility import without_costs
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.spend import Spend, _add_money, _admin_floor, _charge_amount
from deploy_workflow.iq.workbench_schema import has_table
from deploy_workflow.model.budget import (
    BudgetError,
    exact_subtract,
    exact_sum,
    read_reservation_snapshot,
)
from deploy_workflow.model.pricing import money_text
from deploy_workflow.run_start import service
from deploy_workflow.signal import ai_ledger
from deploy_workflow.signal import store as signal_store
from deploy_workflow.storage_core.caps import RULED_CAPS_USD
from deploy_workflow.storage_core.host_private import open_host_private
from deploy_workflow.storage_core.protocols import StoreError

from . import run_activity

if TYPE_CHECKING:
    from . import _SignalReplies

_RUN_ACTIVITY_JS = "window.RUN_ACTIVITY="
_ACTIVITY_SUFFIXES = frozenset({";window.onRunActivity&&window.onRunActivity();", ";", ""})
_SAFE_ACTIVITY_REASONS = frozenset({run_activity._CAPPED, *run_activity._STOPS.values()})
SPEND_PATH = "/admin/api/spend"
CAP_PREFIX = "/admin/api/caps/"
_LOG = logging.getLogger(__name__)


def _reject_json_constant(constant: str) -> Never:
    raise ValueError(f"invalid JSON constant {constant}")


def _sanitize_activity_row(row: Any) -> dict[str, Any] | None:
    """The row without cost keys and cap reasons; ``None`` for a row that is not an object, which
    fails closed (the caller drops it) because nothing in it can be checked."""
    if not isinstance(row, dict):
        logging.getLogger("react_frontend").warning("non-object activity row dropped fail-closed")
        return None
    clean = without_costs(row)
    reason = clean.get("reason")
    if isinstance(reason, str) and reason not in _SAFE_ACTIVITY_REASONS:
        clean["reason"] = service.visible_cost_error(reason)
    return clean


def _sanitized_rows(rows: Any) -> list[dict[str, Any]]:
    """The rows, cleaned; anything but a list gives none, and non-object rows are dropped."""
    if not isinstance(rows, list):
        logging.getLogger("react_frontend").warning("non-list activity rows dropped fail-closed")
        return []
    return [row for row in map(_sanitize_activity_row, rows) if row is not None]


def _strip_activity_js_payload(raw: bytes) -> bytes | None:
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as error:
        logging.getLogger("react_frontend").warning("activity.js decode failed: %s", error)
        return None
    if not text.startswith(_RUN_ACTIVITY_JS) or too_deep(text):
        return None
    try:
        payload, end = json.JSONDecoder(parse_constant=_reject_json_constant).raw_decode(
            text, len(_RUN_ACTIVITY_JS)
        )
    except (ValueError, RecursionError) as error:
        logging.getLogger("react_frontend").warning("activity.js JSON parse failed: %s", error)
        return None
    suffix = text[end:]
    if not isinstance(payload, dict) or suffix.rstrip() not in _ACTIVITY_SUFFIXES:
        return None
    clean = without_costs(payload)
    if isinstance(payload.get("held"), str):
        clean["held"] = payload["held"]
    if "runs" in clean:
        rows = clean["runs"]
        if not isinstance(rows, list):
            logging.getLogger("react_frontend").warning(
                "non-list activity.js runs emptied fail-closed"
            )
            rows = []
        clean["runs"] = [row for row in map(_sanitize_activity_row, rows) if row is not None]
    try:
        encoded = json.dumps(clean, ensure_ascii=True, allow_nan=False).replace("<", "\\u003c")
    except (ValueError, RecursionError) as error:
        logging.getLogger("react_frontend").warning("activity.js JSON encode failed: %s", error)
        return None
    return f"{_RUN_ACTIVITY_JS}{encoded}{suffix}".encode()


def _sanitized_activity_js(reply: http_base.Reply) -> http_base.Reply:
    """Serve /activity.js with cost keys stripped, failing closed on non-standard payloads."""
    body = _strip_activity_js_payload(reply.body) if isinstance(reply.body, bytes) else None
    if body is None:
        logging.getLogger("react_frontend").warning(
            "non-standard activity.js sanitized fail-closed"
        )
        body = b'window.RUN_ACTIVITY={"runs":[]};\n'
    return http_base.Reply(reply.status, body, reply.headers)


def _activity_reply(layout: Layout, run_id: str | None, show_costs: bool) -> http_base.Reply:
    """One run by its ID, or the runs in progress; replies strip cost figures and cap reasons."""
    if not run_id:
        listed = run_activity.listing(layout)
        if show_costs:
            return listed
        if not isinstance(listed.body, dict):
            logging.getLogger("react_frontend").warning(
                "non-object activity listing emptied fail-closed"
            )
            return http_base.Reply(listed.status, {"runs": [], "ended": []}, listed.headers)
        body = {
            **listed.body,
            "runs": _sanitized_rows(listed.body.get("runs", [])),
            "ended": _sanitized_rows(listed.body.get("ended", [])),
        }
        return http_base.Reply(listed.status, body, listed.headers)
    one = run_activity.reply(layout, run_id)
    if show_costs:
        return one
    return http_base.Reply(one.status, _sanitize_activity_row(one.body) or {}, one.headers)


def _auth_me(
    accounts: Path | None,
    url: SplitResult,
    account: account_store.Account | None,
    *,
    local: bool = False,
) -> None:
    """Where sign-in is on, answer ``GET /auth/me``: the signed-in account, or none."""
    _auth_me_get(accounts, url, account, local=local)


def _auth_me_get(
    accounts: Path | None,
    url: SplitResult,
    account: account_store.Account | None,
    *,
    local: bool,
) -> None:
    if accounts is None or url.path != "/auth/me":
        return
    headers = {} if local else {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}
    if not local and (url.query or url.fragment):
        raise http_base.Reply(400, {"error": "invalid account request"}, headers)
    shown: dict[str, Any] | None = None
    if account is not None:
        shown = {
            "id": account.id,
            "display_name": account.display_name,
            "profile_type": account.profile_type,
        }
        if local:
            shown["local"] = True
    raise http_base.Reply(200, {"account": shown}, headers)


def _only_get(accounts: Path | None, path: str) -> None:
    """``/auth/me`` answers GET only (reached with a session; the gate refused the rest)."""
    if accounts is not None and path == "/auth/me":
        raise http_base.Reply(405, {"error": "method not allowed"}, {"Allow": "GET"})


def _run_access(
    accounts: Path | None, account: account_store.Account | None
) -> dict[str, Any] | None:
    """The per-request runner role and display name, only when account sign-in is enabled."""
    if accounts is None:
        return None
    can_prepare = account is not None and account.profile_type in service.PREPARERS
    name = account_store.effective_analyst_name(account) if can_prepare and account else None
    return {"can_prepare": can_prepare, "analyst_name": name}


def _require_admin(handler: _SignalReplies) -> account_store.Account:
    account = handler.account
    if account is None or account.profile_type != "admin":
        raise http_base.refuse(403, "forbidden")
    return account


@dataclass(frozen=True)
class _SpendAmounts:
    settled: Decimal = Decimal(0)
    held: Decimal = Decimal(0)
    unknown: Decimal = Decimal(0)


def _split_amounts(rows: Iterable[tuple[str, Decimal]]) -> _SpendAmounts:
    buckets: dict[str, list[Decimal]] = {"settled": [], "held": [], "unknown": []}
    for state, amount in rows:
        buckets[state].append(amount)
    return _SpendAmounts(
        exact_sum(buckets["settled"]), exact_sum(buckets["held"]), exact_sum(buckets["unknown"])
    )


def _run_amounts(layout: Layout, month: str) -> Iterator[tuple[str, Decimal]]:
    records, unreadable = run_activity._load_readable_cached(layout)
    if unreadable:
        raise BudgetError("a CP-OS run record is unreadable")
    root = layout.runs.resolve()
    for record in records:
        if not isinstance(record.started_at, str) or not isinstance(record.claimed_at, str):
            raise BudgetError("invalid CP-OS run timestamp")
        # CP-OS journals have no per-call UTC time. Attribute the run to its starting month.
        if (record.started_at or record.claimed_at)[:7] != month:
            continue
        directory = root / record.id
        if directory.parent != root or directory.resolve() != directory:
            raise BudgetError("invalid CP-OS run directory")
        live = directory / "live"
        if live.exists() and not live.is_dir():
            raise BudgetError("invalid CP-OS execution directory")
        for row in read_reservation_snapshot(live):
            if row.status in ("settled", "overrun") and row.settled_usd is not None:
                yield "settled", row.settled_usd
            elif row.status == "unknown":
                yield "unknown", row.usd
            elif row.status is None:
                yield "held", row.usd


def _step_settlement_total(db: sqlite3.Connection, message_id: int) -> Decimal:
    """Sum the observed amount or highest exact Admin settlement per unreleased step."""
    if not (has_table(db, "step_holds") and has_table(db, "step_admin_settlements")):
        return Decimal(0)
    rows = db.execute(
        """SELECT s.id, s.observed_usd, a.settlement_usd_exact
           FROM step_holds AS s
           LEFT JOIN step_admin_settlements AS a ON a.step_hold_id = s.id
           WHERE s.message_id = ? AND s.state <> 'released' ORDER BY s.id""",
        (message_id,),
    )
    total = Decimal(0)
    for _, receipts in groupby(rows, key=lambda row: row[0]):
        first = next(receipts)
        observed = Decimal(first[1] or "0")
        settlements = (
            Decimal(settled) for _, _, settled in chain((first,), receipts) if settled is not None
        )
        total = _add_money(total, max(observed, max(settlements, default=Decimal(0))))
    return total


def _iq_amounts(db: sqlite3.Connection, month: str) -> _SpendAmounts:
    # Each unsettled parent includes its early charges and settlement floors in one exposure.
    # Attributed late charges are posted separately in their recorded month.
    rows = db.execute(
        """SELECT state, COALESCE(settled_usd, usd),
                  CASE WHEN state IN ('held', 'unknown') AND settled_usd IS NULL THEN id END,
                  message_id
           FROM holds
           WHERE month = ? AND state <> 'released'
           UNION ALL
           SELECT 'settled', c.usd, NULL, NULL FROM charges AS c JOIN holds AS h ON h.id = c.hold_id
           WHERE c.month = ? AND c.late = 1 AND h.state <> 'released'""",
        (month, month),
    )
    amounts: list[tuple[str, Decimal]] = []
    for state, usd, unsettled_id, message_id in rows:
        amount = Decimal(usd)
        if unsettled_id is not None:
            early = _charge_amount(db, unsettled_id, late=False)
            floor = _admin_floor(db, unsettled_id) or Decimal(0)
            if state == "unknown":
                floor = max(floor, _step_settlement_total(db, message_id))
            amount = max(amount, early, floor)
        amounts.append((state, amount))
    return _split_amounts(amounts)


def _iq_budget_remaining(db: sqlite3.Connection, month: str) -> Decimal | None:
    spend = Spend()
    account_ids = db.execute("SELECT DISTINCT account_id FROM budgets WHERE month <= ?", (month,))
    remaining = [
        exact_subtract(budget[0], spend.month_total(db, account_id, month))
        for (account_id,) in account_ids
        if (budget := spend.budget(db, account_id, month)) is not None
    ]
    return exact_sum(remaining) if remaining else None


def _iq_month(chats: ChatStore, month: str) -> tuple[_SpendAmounts, Decimal | None]:
    with chats.read() as db:
        return _iq_amounts(db, month), _iq_budget_remaining(db, month)


def _signal_month(root: Path | None, month: str) -> tuple[_SpendAmounts, Decimal | None]:
    if root is None:
        return _SpendAmounts(), None
    with closing(signal_store.open_db(root, read_only=True)) as db, db:
        db.execute("BEGIN")
        amounts = ai_ledger.month_breakdown(db, month)
        cap = ai_ledger.cap(db)
    spent = _SpendAmounts(amounts.settled_usd, amounts.held_usd, amounts.unknown_usd)
    used = exact_sum((spent.settled, spent.held, spent.unknown))
    return spent, None if cap is None else exact_subtract(cap, used)


def spend_request(
    handler: _SignalReplies, chats: ChatStore | None, signal_root: Path | None
) -> http_base.Reply:
    _require_admin(handler)
    if chats is None:
        raise http_base.refuse(503, "spend_unavailable")
    month = ai_ledger.month_of(datetime.now(UTC))
    try:
        cpos = _split_amounts(_run_amounts(handler._layout, month))
        iq, iq_remaining = _iq_month(chats, month)
        signal, signal_remaining = _signal_month(signal_root, month)
        return http_base.Reply(
            200,
            {
                "settled_usd": money_text(exact_sum((cpos.settled, iq.settled, signal.settled))),
                "held_usd": money_text(exact_sum((cpos.held, iq.held, signal.held))),
                "unknown_exposure_usd": money_text(
                    exact_sum((cpos.unknown, iq.unknown, signal.unknown))
                ),
                "iq_budget_remaining_usd": (
                    None if iq_remaining is None else money_text(iq_remaining)
                ),
                "signal_budget_remaining_usd": (
                    None if signal_remaining is None else money_text(signal_remaining)
                ),
            },
        )
    except (
        BudgetError,
        InvalidOperation,
        OSError,
        sqlite3.Error,
        signal_store.StoreError,
    ) as error:
        _LOG.warning("Admin spend unavailable (%s)", type(error).__name__)
        raise http_base.refuse(503, "spend_unavailable") from None


def _bounded_cap(value: object, ceiling: int) -> Decimal:
    if not isinstance(value, (str, int, Decimal)) or isinstance(value, bool):
        raise TypeError("cap must be a USD amount")
    cap = Decimal(str(value))
    if not cap.is_finite() or not 1 <= cap <= ceiling:
        raise ValueError("cap outside ruled bounds")
    return cap


def _cap_body(handler: _SignalReplies, ceiling: int) -> tuple[Decimal, str]:
    try:
        data = json.loads(
            handler.sized_body(8192).decode("utf-8"),
            parse_float=Decimal,
            parse_constant=_reject_json_constant,
        )
        if not isinstance(data, dict) or not isinstance(reason := data.get("reason"), str):
            raise TypeError("the edit must have a text reason")
        if not reason.strip() or "\x00" in reason:
            raise ValueError("a valid reason is required")
        return _bounded_cap(data.get("cap_usd"), ceiling), reason
    except (ValueError, TypeError, InvalidOperation, RecursionError):
        raise http_base.refuse(400, "invalid_cap_edit") from None


def _write_cap(
    db: sqlite3.Connection, pathway: str, cap: Decimal, reason: str, actor_id: int
) -> None:
    key = f"cap_usd.{pathway}"
    after = json.dumps(str(cap))
    with db:
        db.execute("BEGIN IMMEDIATE")
        now = datetime.now(UTC).isoformat()
        row = db.execute("SELECT value_json FROM adm_settings WHERE key = ?", (key,)).fetchone()
        ceiling = RULED_CAPS_USD[pathway]
        prior = ceiling if row is None else json.loads(row[0], parse_float=Decimal)
        before = json.dumps(str(_bounded_cap(prior, ceiling)))
        db.execute(
            """INSERT INTO adm_settings (key, value_json, updated_by, updated_at)
               VALUES (?, ?, ?, ?)
               ON CONFLICT (key) DO UPDATE SET value_json = excluded.value_json,
                   updated_by = excluded.updated_by, updated_at = excluded.updated_at""",
            (key, after, actor_id, now),
        )
        db.execute(
            """INSERT INTO adm_audit_log (actor_id, action, target, before_json, after_json,
                                         reason, created_at)
               VALUES (?, 'set_cap', ?, ?, ?, ?, ?)""",
            (actor_id, key, before, after, reason, now),
        )


def cap_request(handler: _SignalReplies, url: SplitResult, *, read_only: bool) -> http_base.Reply:
    account = _require_admin(handler)
    if read_only:
        raise http_base.refuse(405, "read-only retained preview")
    pathway = url.path.removeprefix(CAP_PREFIX)
    ceiling = RULED_CAPS_USD.get(pathway)
    if ceiling is None:
        raise http_base.refuse(404, "unknown_pathway")
    private = handler._service.scheduler.settings.host_private_dir
    if private is None:
        raise http_base.refuse(503, "cap_settings_unavailable")
    cap, reason = _cap_body(handler, ceiling)
    try:
        with closing(open_host_private(private, shared_root=handler._layout.root)) as db:
            _write_cap(db, pathway, cap, reason, account.id)
    except (OSError, sqlite3.Error, StoreError, ValueError, TypeError, InvalidOperation) as error:
        _LOG.warning("Admin cap settings unavailable (%s)", type(error).__name__)
        raise http_base.refuse(503, "cap_settings_unavailable") from None
    return http_base.Reply(200, {"updated": True})
