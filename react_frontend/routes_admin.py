"""Account endpoints, run activity and the authenticated Admin spend API."""

from __future__ import annotations

import json
import logging
import re
import sqlite3
from collections.abc import Iterable, Iterator, Mapping
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from itertools import chain, groupby
from pathlib import Path
from typing import TYPE_CHECKING, Any, Never
from urllib.parse import SplitResult

from deploy_vii.live.schema import too_deep
from deploy_workflow import http_base
from deploy_workflow.accounts import entitlements, sessions
from deploy_workflow.accounts import store as account_store
from deploy_workflow.accounts.cost_visibility import without_costs
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import chat, install
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.spend import (
    Spend,
    _add_money,
    _admin_floor,
    _charge_amount,
    _check_step_settlement,
)
from deploy_workflow.iq.store import FILE as IQ_FILE
from deploy_workflow.iq.workbench_schema import has_table
from deploy_workflow.model.budget import (
    BudgetError,
    exact_subtract,
    exact_sum,
    read_reservation_snapshot,
)
from deploy_workflow.model.pricing import PricingError, money_text
from deploy_workflow.run_start import service
from deploy_workflow.signal import ai_ledger
from deploy_workflow.signal import store as signal_store
from deploy_workflow.storage_core.caps import RULED_CAPS_USD, new_run_caps_map
from deploy_workflow.storage_core.host_private import HOST_PRIVATE_FILE, open_host_private
from deploy_workflow.storage_core.protocols import StoreError

from . import auth_gate, routes_admin_ops, run_activity
from .coverage_engine.authz import Principal

if TYPE_CHECKING:
    from . import _SignalReplies

_RUN_ACTIVITY_JS = "window.RUN_ACTIVITY="
_ACTIVITY_SUFFIXES = frozenset({";window.onRunActivity&&window.onRunActivity();", ";", ""})
_SAFE_ACTIVITY_REASONS = frozenset({run_activity._CAPPED, *run_activity._STOPS.values()})
SPEND_PATH = "/admin/api/spend"
CAP_PREFIX = "/admin/api/caps/"
_LOG = logging.getLogger(__name__)
_STEP_ID = re.compile(r"[1-9][0-9]{0,18}")
_USD = re.compile(r"-?[0-9]+(?:\.[0-9]+)?")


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
    host_private_dir: Path | None = None,
) -> None:
    """Where sign-in is on, answer ``GET /auth/me``: the signed-in account, or none."""
    _auth_me_get(accounts, url, account, local=local, host_private_dir=host_private_dir)


def _auth_me_get(
    accounts: Path | None,
    url: SplitResult,
    account: account_store.Account | None,
    *,
    local: bool,
    host_private_dir: Path | None = None,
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
        if account.profile_type != "admin" and host_private_dir is not None:
            try:
                if (host_private_dir / HOST_PRIVATE_FILE).is_file():
                    with closing(open_host_private(host_private_dir, read_only=True)) as db:
                        iq_access = entitlements.has_feature(db, account.id, "iq_research_notes")
                    if iq_access:
                        shown["capabilities"] = {"iq_access": True}
            except (StoreError, sqlite3.Error, OSError) as error:
                _LOG.warning("IQ access lookup failed (%s)", type(error).__name__)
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
    local = handler.auth_routes is None or handler.local_user_id is not None
    return routes_admin_ops._require_admin(
        Principal(
            handler.account,
            "local_user" if local else "account",
            background=getattr(handler, "background", False),
        )
    )


@contextmanager
def _live_admin_mutation(
    handler: _SignalReplies,
    principal: Principal,
) -> Iterator[Principal]:
    """Serialize connector mutations with changes to the Admin session or role."""
    actor = routes_admin_ops._require_admin(principal)
    cookie_name = auth_gate.session_cookie_name(handler)
    cookies = handler.headers.get_all("Cookie") or []
    token = auth_gate.session_token(cookies, name=cookie_name)
    if handler.accounts is None or token is None:
        raise http_base.refuse(401, "sign in first")
    try:
        with (
            closing(account_store.open_db(handler.accounts, create=False)) as db,
            account_store.write_transaction(db),
        ):
            fresh = sessions.session_account(db, token, now=datetime.now(UTC))
            if fresh is None or fresh.id != actor.id or fresh.disabled is not False:
                raise http_base.refuse(401, "sign in first")
            live = Principal(fresh, principal.mode, background=principal.background)
            routes_admin_ops._require_admin(live)
            yield live
    except (account_store.StoreError, sqlite3.Error, OSError) as error:
        _LOG.warning("Admin connector session unavailable (%s)", type(error).__name__)
        raise http_base.refuse(503, "unavailable") from None


def _host_private_dir(handler: _SignalReplies, explicit: Path | None) -> Path | None:
    if explicit is not None:
        return explicit
    routed = getattr(getattr(handler, "_routes", None), "host_private_dir", None)
    if isinstance(routed, Path):
        return routed
    return handler._service.scheduler.settings.host_private_dir


@dataclass(frozen=True)
class _SpendAmounts:
    settled: Decimal = Decimal(0)
    held: Decimal = Decimal(0)
    unknown: Decimal = Decimal(0)

    def wire(self) -> dict[str, str]:
        return {
            "settled_usd": money_text(self.settled),
            "held_usd": money_text(self.held),
            "unknown_exposure_usd": money_text(self.unknown),
        }


_AttributedSpend = tuple[int | None, str, Decimal]
_ByAccount = dict[int, list[tuple[str, Decimal]]]


def _split_amounts(rows: Iterable[tuple[str, Decimal]]) -> _SpendAmounts:
    buckets: dict[str, list[Decimal]] = {"settled": [], "held": [], "unknown": []}
    for state, amount in rows:
        buckets[state].append(amount)
    return _SpendAmounts(
        exact_sum(buckets["settled"]), exact_sum(buckets["held"]), exact_sum(buckets["unknown"])
    )


def _attributed_rows(
    rows: Iterable[_AttributedSpend], by_account: _ByAccount | None
) -> Iterator[tuple[str, Decimal]]:
    for account_id, state, amount in rows:
        if by_account is not None and account_id is not None:
            by_account.setdefault(account_id, []).append((state, amount))
        yield state, amount


def _run_amounts(layout: Layout, month: str) -> Iterator[_AttributedSpend]:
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
                yield record.account_id, "settled", row.settled_usd
            elif row.status == "unknown":
                yield record.account_id, "unknown", row.usd
            elif row.status is None:
                yield record.account_id, "held", row.usd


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


def _iq_rows(db: sqlite3.Connection, month: str) -> Iterator[_AttributedSpend]:
    # Each unsettled parent includes its early charges and settlement floors in one exposure.
    # Attributed late charges are posted separately in their recorded month.
    rows = db.execute(
        """SELECT state, COALESCE(settled_usd, usd),
                  CASE WHEN state IN ('held', 'unknown') AND settled_usd IS NULL THEN id END,
                  message_id, account_id
           FROM holds
           WHERE month = ? AND state <> 'released'
           UNION ALL
           SELECT 'settled', c.usd, NULL, NULL, h.account_id
           FROM charges AS c JOIN holds AS h ON h.id = c.hold_id
           WHERE c.month = ? AND c.late = 1 AND h.state <> 'released'""",
        (month, month),
    )
    for state, usd, unsettled_id, message_id, account_id in rows:
        amount = Decimal(usd)
        if unsettled_id is not None:
            early = _charge_amount(db, unsettled_id, late=False)
            floor = _admin_floor(db, unsettled_id) or Decimal(0)
            if state == "unknown":
                floor = max(floor, _step_settlement_total(db, message_id))
            amount = max(amount, early, floor)
        yield account_id, state, amount


def _iq_amounts(
    db: sqlite3.Connection, month: str, by_account: _ByAccount | None = None
) -> _SpendAmounts:
    return _split_amounts(_attributed_rows(_iq_rows(db, month), by_account))


def _unknown_iq_holds(db: sqlite3.Connection) -> list[dict[str, str]]:
    if not (has_table(db, "step_holds") and has_table(db, "step_admin_settlements")):
        return []
    rows = db.execute(
        """SELECT s.id, s.reserved_usd, s.observed_usd
           FROM step_holds AS s JOIN holds AS h ON h.message_id = s.message_id
           WHERE s.state = 'unknown' AND h.state = 'unknown' ORDER BY s.id"""
    )
    return [
        {
            "hold_id": str(step),
            "reserved_usd": money_text(Decimal(reserved)),
            "observed_usd": money_text(Decimal(observed or "0")),
        }
        for step, reserved, observed in rows
    ]


def _iq_budget_remaining(db: sqlite3.Connection, month: str) -> Decimal | None:
    spend = Spend()
    account_ids = db.execute("SELECT DISTINCT account_id FROM budgets WHERE month <= ?", (month,))
    remaining = [
        exact_subtract(budget[0], spend.month_total(db, account_id, month))
        for (account_id,) in account_ids
        if (budget := spend.budget(db, account_id, month)) is not None
    ]
    return exact_sum(remaining) if remaining else None


def _iq_month(
    chats: ChatStore | None, month: str, by_account: _ByAccount, accounts: Path | None
) -> tuple[_SpendAmounts, Decimal | None, list[dict[str, str]]]:
    if chats is None:
        if accounts is not None and (path := accounts / IQ_FILE).exists(follow_symlinks=False):
            with install.connect(path, "ro") as db:
                if has_table(db, "holds"):
                    raise BudgetError("The configured IQ spend ledger is unavailable.")
        return _SpendAmounts(), None, []
    with chats.read() as db:
        amounts = _iq_amounts(db, month, by_account)
        return amounts, _iq_budget_remaining(db, month), _unknown_iq_holds(db)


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


def _analyst_spend(
    by_account: _ByAccount, directory: Path | None, actor: account_store.Account
) -> list[dict[str, str]]:
    # Legacy CP-OS runs without an account and Signal's host-wide ledger are service-only.
    if not by_account:
        return []
    accounts = [actor]
    if directory is not None:
        with closing(account_store.open_db(directory, create=False)) as db:
            accounts = account_store.list_accounts(db)
    names = {
        account.id: account_store.effective_analyst_name(account) or account.display_name.strip()
        for account in accounts
    }
    return [
        {
            "analyst_id": str(account_id),
            "analyst_name": names.get(account_id) or f"Account {account_id}",
            **_split_amounts(rows).wire(),
        }
        for account_id, rows in sorted(by_account.items())
    ]


def spend_request(
    handler: _SignalReplies,
    chats: ChatStore | None,
    signal_root: Path | None,
    *,
    host_private_dir: Path | None = None,
) -> http_base.Reply:
    actor = _require_admin(handler)
    month = ai_ledger.month_of(datetime.now(UTC))
    by_account: _ByAccount = {}
    try:
        cpos = _split_amounts(_attributed_rows(_run_amounts(handler._layout, month), by_account))
        iq, iq_remaining, unknown_holds = _iq_month(chats, month, by_account, handler.accounts)
        signal, signal_remaining = _signal_month(signal_root, month)
        caps = new_run_caps_map(
            host_private_dir=_host_private_dir(handler, host_private_dir),
            shared_root=handler._layout.root,
        )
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
                "by_service": {"cpos": cpos.wire(), "iq": iq.wire(), "signal": signal.wire()},
                "by_analyst": _analyst_spend(by_account, handler.accounts, actor),
                "pathway_caps": [
                    {
                        "pathway": pathway,
                        "cap_usd": money_text(cap),
                        "ruled_ceiling_usd": str(RULED_CAPS_USD[pathway]),
                    }
                    for pathway, cap in caps.items()
                ],
                "unknown_iq_holds": unknown_holds,
            },
            {"Cache-Control": "no-store"},
        )
    except (
        BudgetError,
        InvalidOperation,
        OSError,
        PricingError,
        sqlite3.Error,
        StoreError,
        account_store.StoreError,
        signal_store.StoreError,
    ) as error:
        _LOG.warning("Admin spend unavailable (%s)", type(error).__name__)
        raise http_base.refuse(503, "spend_unavailable") from None


def _step_settlement_input(
    step_hold_id: str, payload: Mapping[str, object], actor: int, now: str | None
) -> tuple[int, Decimal, str, datetime]:
    raw, reason = payload.get("usd"), payload.get("reason")
    if (
        not _STEP_ID.fullmatch(step_hold_id)
        or not isinstance(raw, str)
        or not _USD.fullmatch(raw)
        or not isinstance(reason, str)
    ):
        raise ValueError("Invalid settlement input.")
    step, usd = int(step_hold_id), Decimal(raw)
    at = datetime.now(UTC) if now is None else datetime.fromisoformat(now)
    if at.utcoffset() is None:
        raise ValueError("A settlement timestamp requires a timezone.")
    _check_step_settlement(step, usd, actor, reason)
    return step, usd, reason.strip(), at.astimezone(UTC)


def handle_admin_step_hold_settle_post(
    principal: Principal,
    *,
    iq_db_path: Path | None,
    step_hold_id: str,
    payload: Mapping[str, object],
    now: str | None = None,
) -> tuple[int, dict[str, object]]:
    try:
        uid = routes_admin_ops._require_admin(principal).id
        try:
            step, usd, reason, at = _step_settlement_input(step_hold_id, payload, uid, now)
        except (ValueError, InvalidOperation, OverflowError):
            raise http_base.refuse(400, "invalid_step_settlement") from None
        if iq_db_path is None or not iq_db_path.is_file():
            raise http_base.refuse(501, "iq_step_settlement_unavailable")
        with install.connect(iq_db_path.absolute()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if not (has_table(db, "step_holds") and has_table(db, "step_admin_settlements")):
                raise http_base.refuse(501, "iq_step_settlement_unavailable")
            Spend().admin_settle_step(db, step, usd.copy_abs(), actor_id=uid, reason=reason, now=at)
    except http_base.Reply as denied:
        return denied.status, denied.body
    except chat.Missing:
        return 404, {"error": "step_hold_not_found"}
    except account_store.StoreError as error:
        _LOG.warning("IQ step settlement unavailable (%s)", type(error).__name__)
        return 501, {"error": "iq_step_settlement_unavailable"}
    except (sqlite3.IntegrityError, ValueError):
        return 409, {"error": "step_settlement_conflict"}
    except (OSError, sqlite3.Error) as error:
        _LOG.warning("IQ step settlement unavailable (%s)", type(error).__name__)
        return 503, {"error": "iq_step_settlement_unavailable"}
    return 200, {"settled": True, "step_hold_id": step_hold_id, "usd": money_text(usd.copy_abs())}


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


def cap_request(
    handler: _SignalReplies,
    url: SplitResult,
    *,
    read_only: bool,
    host_private_dir: Path | None = None,
) -> http_base.Reply:
    account = _require_admin(handler)
    if read_only:
        raise http_base.refuse(405, "read-only retained preview")
    pathway = url.path.removeprefix(CAP_PREFIX)
    ceiling = RULED_CAPS_USD.get(pathway)
    if ceiling is None:
        raise http_base.refuse(404, "unknown_pathway")
    private = _host_private_dir(handler, host_private_dir)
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
