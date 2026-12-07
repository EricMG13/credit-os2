"""Signal multi-horizon briefings: CRUD, sharing policy, ScopeProvider and run authorization."""

from __future__ import annotations

import json
import logging
import re
import sqlite3
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime
from hashlib import sha256
from typing import Any, Literal, Protocol

from deploy_workflow.accounts.store import MAX_DISPLAY_NAME, PROFILE_TYPES, Account
from deploy_workflow.intel.email_parsers import MARKETS
from deploy_workflow.signal import ai_ledger, store

log = logging.getLogger(__name__)
type _Db = sqlite3.Connection
type _Dict = dict[str, Any]
MODES, VISIBILITIES = frozenset({"pulse", "focused"}), frozenset({"private", "shared"})
PUBLIC_SCOPES = frozenset({"desk_all", "market", "public_issuer"})
PRIVATE_SCOPES = frozenset({"private_watchlist", "private_fund"})
SCOPE_KINDS = PUBLIC_SCOPES | PRIVATE_SCOPES | frozenset({"shared_watchlist", "shared_portfolio"})
WINDOW_PRESETS = frozenset({"1W", "1M", "3M", "6M", "YTD", "1Y", "custom"})
MARKETS_SET = frozenset(MARKETS)
_ACCOUNT_ROLES = {"reader": "reader", "analyst": "writer", "admin": "owner"}
WITHHELD_BRIEFING = "Withheld: a source used in this briefing is no longer available or permitted."
_ATTRIBUTION_PREFIX = "briefing-attribution:"
# The SQL literal must match _ATTRIBUTION_PREFIX.
_BRIEFING_ROWS = (
    "SELECT b.*, p.value AS owner_display_name FROM briefings b"
    " LEFT JOIN meta p ON p.key = 'briefing-attribution:' || b.owner"
)
_RUN_ROWS = (
    "SELECT r.*, p.value AS caller_display_name FROM briefing_runs r"
    " LEFT JOIN meta p ON p.key = 'briefing-attribution:' || r.triggered_by"
)
_B_SQL = _BRIEFING_ROWS + " WHERE b.id = ?"
_RUN_ID = re.compile(r"[0-9A-Za-z._-]{1,80}")


class BriefingError(ValueError):
    status = 400


class SharePolicyError(BriefingError):
    pass


class Forbidden(BriefingError):
    status = 403


class Missing(BriefingError):
    status = 404


class ScopeResolutionError(BriefingError):
    status = 503


@dataclass(frozen=True)
class ScopePrincipal:
    name: str
    role: str
    account: Account | None = None
    mode: Literal["account", "local_user", "preview"] = "account"

    @property
    def key(self) -> str:
        if self.account is None:
            raise Forbidden("Account is disabled or not permitted.")
        return account_key(self.account)


def account_key(account: Account) -> str:
    """A tenant-scoped identity in a namespace longer than any validated display name."""
    identity = json.dumps((account.tenant_id, account.object_id), separators=(",", ":"))
    return "account:" + sha256(identity.encode("utf-8")).hexdigest()


def recorded_attribution(db: _Db, key: str) -> str | None:
    return store.get_meta(db, _ATTRIBUTION_PREFIX + key)


class ScopeProvider(Protocol):
    def can_read(self, principal: ScopePrincipal, scope_kind: str, scope_ref: str) -> bool: ...
    def resolve_issuers(
        self, principal: ScopePrincipal, scope_kind: str, scope_ref: str
    ) -> tuple[str, ...] | None: ...


type _P = ScopePrincipal
type _Sp = ScopeProvider | None


def parse_private_fund_ref(scope_ref: str) -> tuple[str, str] | None:
    if not scope_ref:
        return None
    rf, sep, key = scope_ref.partition(":")
    if not sep:
        key = "custom"
    if (
        not rf
        or not key
        or rf in (".", "..")
        or _RUN_ID.fullmatch(rf) is None
        or "/" in key
        or "\\" in key
        or key in (".", "..")
    ):
        return None
    return rf, key


def principal_active(p: _P) -> bool:
    account = p.account
    return (
        p.mode in ("account", "local_user")
        and bool(p.name)
        and account is not None
        and not account.disabled
        and account.profile_type in PROFILE_TYPES
        and p.name == account.display_name
        and p.role == _ACCOUNT_ROLES.get(account.profile_type)
    )


def valid_public_ref(kind: str, ref: str) -> bool:
    if kind == "desk_all":
        return ref == ""
    return ref in MARKETS_SET if kind == "market" else bool(ref.strip())


def _can_read(sp: _Sp, p: _P, kind: str, ref: str) -> bool:
    if not principal_active(p) or kind not in SCOPE_KINDS:
        return False
    return (
        sp.can_read(p, kind, ref) if sp else kind in PUBLIC_SCOPES and valid_public_ref(kind, ref)
    )


def _text(val: object, limit: int, label: str, *, req: bool = False) -> str:
    if not isinstance(val, str):
        raise BriefingError(f"{label} must be text.")
    try:
        return "" if not req and not val.strip() else store.plain_text(val, limit, label)
    except store.StoreError as err:
        raise BriefingError(str(err)) from None


def _opt_date(val: object, label: str) -> str | None:
    if val is None:
        return None
    if not isinstance(val, str) or re.fullmatch(r"\d{4}-\d{2}-\d{2}", val) is None:
        raise BriefingError(f"{label} must be YYYY-MM-DD.")
    try:
        return date.fromisoformat(val).isoformat()
    except ValueError:
        raise BriefingError(f"{label} is not a valid calendar date.") from None


def _opt(form: Mapping[str, Any], key: str, ok: frozenset[str], default: str = "") -> str:
    val = form.get(key, default) if default else form.get(key)
    if not isinstance(val, str) or val not in ok:
        raise BriefingError(f"invalid {key}.")
    return val


def _parse_form(form: Mapping[str, Any]) -> tuple[Any, ...]:
    name = _text(form.get("name"), 80, "name", req=True)
    ref = _text(form.get("scope_ref", ""), 200, "scope_ref")
    mode, vis = _opt(form, "mode", MODES), _opt(form, "visibility", VISIBILITIES, "private")
    kind = _opt(form, "scope_kind", SCOPE_KINDS)
    preset = _opt(form, "window_preset", WINDOW_PRESETS, "1M")
    bad_pf = kind == "private_fund" and parse_private_fund_ref(ref) is None
    if (kind == "desk_all") == bool(ref) or (kind == "market" and ref not in MARKETS_SET) or bad_pf:
        raise BriefingError("invalid scope_ref for scope_kind.")
    d_from = _opt_date(form.get("date_from"), "date_from")
    d_to = _opt_date(form.get("date_to"), "date_to")
    if preset == "custom":
        if d_from is None or d_to is None:
            raise BriefingError("custom window_preset requires both date_from and date_to.")
        if d_from > d_to:
            raise BriefingError("date_from must not be after date_to.")
    elif d_from is not None or d_to is not None:
        raise BriefingError("date_from and date_to are only valid with window_preset='custom'.")
    topic = _text(form.get("topic_query", ""), 200, "topic_query")
    mkts = form.get("markets", ())
    if not isinstance(mkts, (list, tuple)) or any(
        not isinstance(m, str) or m not in MARKETS_SET for m in mkts
    ):
        raise BriefingError("markets must be valid market names.")
    if type(allow_web := form.get("allow_web_search", False)) is not bool:
        raise BriefingError("allow_web_search must be a boolean.")
    if vis == "shared" and kind in PRIVATE_SCOPES:
        raise SharePolicyError("Private watchlist or private fund briefings cannot be shared.")
    mkts_j = json.dumps(list(dict.fromkeys(mkts)))
    return (name, mode, vis, kind, ref, preset, d_from, d_to, topic, mkts_j, int(allow_web))


def _remember_principal(db: _Db, p: _P) -> None:
    db.execute(
        "INSERT INTO meta(key, value) VALUES(?, ?)"
        " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (_ATTRIBUTION_PREFIX + p.key, p.name),
    )


def _attribution(key: str, saved_name: str | None, viewer: _P) -> str:
    if key == viewer.key:
        return viewer.name
    if saved_name is not None:
        return saved_name
    return key if len(key) <= MAX_DISPLAY_NAME else "Unavailable account"


def _b_dict(r: sqlite3.Row, viewer: _P) -> _Dict:
    d: _Dict = dict(zip(r.keys(), r, strict=True))
    d["id"] = str(d["id"])
    d["owned_by_viewer"] = d["owner"] == viewer.key
    d["owner"] = _attribution(d["owner"], d.pop("owner_display_name"), viewer)
    d["markets"], d["allow_web_search"] = json.loads(d["markets"]), bool(d["allow_web_search"])
    return d


def _r_dict(r: sqlite3.Row, viewer: _P, *, withheld: bool) -> _Dict:
    if withheld:
        res: Any = {"withheld": True, "notice": WITHHELD_BRIEFING}
    else:
        raw = r["result_json"]
        res = None if raw is None else json.loads(raw)
        if isinstance(res, dict):
            for citation in res.get("citations", ()):
                citation.pop("display_only_url", None)
    d: _Dict = {k: str(r[k]) for k in ("id", "briefing_id", "triggered_by", "status", "created_at")}
    d["triggered_by"] = _attribution(d["triggered_by"], r["caller_display_name"], viewer)
    d.update(withheld=withheld, result=res)
    d["error_code"], d["finished_at"] = r["error_code"], r["finished_at"]
    return d


def _withheld_runs(db: _Db, run_ids: Sequence[int]) -> set[int]:
    if not run_ids:
        return set()
    sql = (
        "SELECT briefing_run_id, signal_store_id, source_id, source_url, used_excerpt,"
        " ai_epoch, excerpt_epoch FROM briefing_run_vendor_refs"
        " WHERE briefing_run_id IN (SELECT value FROM json_each(?)) ORDER BY source_id"
    )
    by_run: dict[int, list[store.VendorRef]] = {}
    for r in db.execute(sql, (json.dumps(list(run_ids)),)).fetchall():
        ref = store.VendorRef(r[1], r[2], r[3], bool(r[4]), r[5], r[6])
        by_run.setdefault(int(r[0]), []).append(ref)
    return {rid for rid, refs in by_run.items() if not store.vendor_refs_valid(db, refs)}


def _visible(db: _Db, p: _P, bid: int, sp: _Sp) -> sqlite3.Row:
    row: sqlite3.Row | None = db.execute(_B_SQL, (bid,)).fetchone()
    ok = row is not None and (row["owner"] == p.key or row["visibility"] == "shared")
    if not ok or row is None or not _can_read(sp, p, row["scope_kind"], row["scope_ref"]):
        raise Missing("Briefing not found.")
    return row


def _check(p: _P) -> None:
    if not principal_active(p):
        raise Forbidden("Account is disabled or not permitted.")


@contextmanager
def _read_transaction(db: _Db) -> Iterator[None]:
    if db.in_transaction:
        yield
        return
    db.execute("BEGIN")
    try:
        yield
    finally:
        if db.in_transaction:
            db.execute("ROLLBACK")


def list_briefings(db: _Db, principal: _P, scope_provider: _Sp = None) -> list[_Dict]:
    _check(principal)
    sql = _BRIEFING_ROWS + " WHERE b.owner = ? OR b.visibility = 'shared' ORDER BY b.id DESC"
    with _read_transaction(db):
        rows = db.execute(sql, (principal.key,)).fetchall()
    visible: list[_Dict] = []
    for row in rows:
        try:
            can_read = _can_read(scope_provider, principal, row["scope_kind"], row["scope_ref"])
        except ScopeResolutionError:
            log.warning("Briefing %s omitted: scope unavailable", row["id"])
            continue
        if can_read:
            visible.append(_b_dict(row, principal))
    return visible


def get_briefing(db: _Db, principal: _P, briefing_id: int, scope_provider: _Sp = None) -> _Dict:
    _check(principal)
    sql = _RUN_ROWS + " WHERE r.briefing_id = ? ORDER BY r.id DESC LIMIT ?"
    with _read_transaction(db):
        row = _visible(db, principal, briefing_id, scope_provider)
        runs = db.execute(sql, (briefing_id, 20)).fetchall()
        wh = _withheld_runs(db, [int(r["id"]) for r in runs])
    return {
        **_b_dict(row, principal),
        "runs": [_r_dict(r, principal, withheld=int(r["id"]) in wh) for r in runs],
    }


def create_briefing(
    db: _Db, principal: _P, form: Mapping[str, Any], scope_provider: _Sp = None
) -> _Dict:
    _check(principal)
    cols = _parse_form(form)
    if not _can_read(scope_provider, principal, cols[3], cols[4]):
        raise Missing("Briefing scope not found.")
    stamp = store._utc_text(datetime.now(UTC))
    sql = (
        "INSERT INTO briefings(owner, name, mode, visibility, scope_kind, scope_ref,"
        " window_preset, date_from, date_to, topic_query, markets, allow_web_search,"
        " created_at, updated_at) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
    )
    with store._write_transaction(db):
        _remember_principal(db, principal)
        cur = db.execute(sql, (principal.key, *cols, stamp, stamp))
        row: sqlite3.Row | None = db.execute(_B_SQL, (cur.lastrowid,)).fetchone()
        if row is None:
            raise store.StoreError("inserted briefing missing")
        return _b_dict(row, principal)


def set_sharing(
    db: _Db, principal: _P, briefing_id: int, *, shared: bool, scope_provider: _Sp = None
) -> _Dict:
    _check(principal)
    if type(shared) is not bool:
        raise BriefingError("shared must be a boolean.")
    stamp, acct = store._utc_text(datetime.now(UTC)), principal.account
    adm = principal.role == "owner" and (acct is None or acct.profile_type == "admin")
    with store._write_transaction(db):
        row: sqlite3.Row | None = db.execute(_B_SQL, (briefing_id,)).fetchone()
        if row is None:
            raise Missing("Briefing not found.")
        owns = row["owner"] == principal.key
        if row["visibility"] == "private" and not owns:
            raise Missing("Briefing not found.")
        if not _can_read(scope_provider, principal, row["scope_kind"], row["scope_ref"]):
            raise Missing("Briefing scope not found.")
        if owns and shared and row["scope_kind"] in PRIVATE_SCOPES:
            raise SharePolicyError("Private watchlist or private fund cannot be shared.")
        if not owns and (not adm or shared or row["scope_kind"] not in PUBLIC_SCOPES):
            raise Forbidden("Only the briefing owner can change sharing.")
        vis = "shared" if shared else "private"
        q = "UPDATE briefings SET visibility=?,updated_at=? WHERE id=?"
        db.execute(q, (vis, stamp, briefing_id))
        return {**_b_dict(row, principal), "visibility": vis, "updated_at": stamp}


def queue_run(
    db: _Db, principal: _P, briefing_id: int, now: datetime, scope_provider: _Sp = None
) -> _Dict:
    _check(principal)
    q = (
        "INSERT INTO briefing_runs(briefing_id,triggered_by,status,created_at)"
        " VALUES(?,?,'queued',?)"
    )
    sel = _RUN_ROWS + " WHERE r.id = ?"
    with store._write_transaction(db):
        _visible(db, principal, briefing_id, scope_provider)
        queued = db.execute(
            "SELECT COUNT(*) FROM briefing_runs WHERE status = 'queued' AND triggered_by = ?",
            (principal.key,),
        ).fetchone()[0]
        if queued >= ai_ledger.BRIEFINGS_PER_DAY:
            raise BriefingError("Too many queued briefing runs for this account.")
        _remember_principal(db, principal)
        cur = db.execute(q, (briefing_id, principal.key, store._utc_text(now)))
        row: sqlite3.Row | None = db.execute(sel, (cur.lastrowid,)).fetchone()
        if row is None:
            raise store.StoreError("inserted briefing run missing")
        return _r_dict(row, principal, withheld=False)


def authorize_queued_run(
    db: _Db,
    run_id: int,
    caller_principal: _P,
    scope_provider: _Sp = None,
    *,
    now: datetime | None = None,
) -> bool:
    stamp = store._utc_text(now or datetime.now(UTC))
    sql = (
        "SELECT r.id, r.triggered_by, r.status, b.owner, b.visibility, b.scope_kind, b.scope_ref"
        " FROM briefing_runs r LEFT JOIN briefings b ON b.id = r.briefing_id WHERE r.id = ?"
    )
    upd = (
        "UPDATE briefing_runs SET status = 'cancelled_auth_revoked', finished_at = ?,"
        " error_code = 'AUTH_REVOKED' WHERE id = ? AND status IN ('queued', 'claimed')"
    )
    with store._write_transaction(db):
        row = db.execute(sql, (run_id,)).fetchone()
        if row is not None and row["status"] in ("queued", "claimed"):
            if (
                principal_active(caller_principal)
                and caller_principal.key == row["triggered_by"]
                and row["owner"] is not None
                and (row["owner"] == row["triggered_by"] or row["visibility"] == "shared")
                and _can_read(scope_provider, caller_principal, row["scope_kind"], row["scope_ref"])
            ):
                return True
            db.execute(upd, (stamp, run_id))
        return False
