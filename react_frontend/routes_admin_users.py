"""Account-mode Admin handlers for sessions and user governance."""

import json
import sqlite3
from collections.abc import Mapping
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, NotRequired, TypedDict, Unpack, cast, get_args

from deploy_workflow.accounts import entitlements, sessions, store
from deploy_workflow.iq import app_roster, app_store, app_templates, claims_policy, install
from deploy_workflow.iq.workbench_schema import has_table
from deploy_workflow.storage_core.host_private import HOST_PRIVATE_FILE
from deploy_workflow.storage_core.publications import (
    Clearance,
    CoverageOwnerDto,
    DealEntitlementDto,
    FeatureGrantKey,
    UserFeatureGrantDto,
)

from .coverage_engine.authz import Principal

if TYPE_CHECKING:
    from deploy_workflow.storage_core.external_authority import Authority

type Response = tuple[int, dict[str, object]]

_MAX_USER_ID = (1 << 53) - 1  # JavaScript's largest safe integer


def _admin(principal: Principal) -> store.Account | None:
    account = principal.account
    if (
        principal.mode == "account"
        and not principal.background
        and account is not None
        and account.profile_type == "admin"
        and not account.disabled
        and account.identity_key != store.LOCAL_IDENTITY_KEY
    ):
        return account
    return None


def _open_accounts(path: Path) -> sqlite3.Connection:
    if path.name != "accounts.db":
        raise ValueError("expected the account database path")
    return store.open_db(path.absolute().parent, create=False)


def _open_private(
    path: Path, *, shared_root: Path | None = None, read_only: bool = False
) -> sqlite3.Connection:
    if path.name != HOST_PRIVATE_FILE:
        raise ValueError("expected the host-private database path")
    return entitlements.open_host_private(
        path.absolute().parent, shared_root=shared_root, read_only=read_only
    )


def _user_id(value: object) -> int:
    if type(value) is not int or not 1 <= value <= _MAX_USER_ID:
        raise ValueError("invalid user ID")
    return value


def _text(value: object) -> str:
    if not isinstance(value, str) or not value.strip() or "\x00" in value:
        raise ValueError("a non-blank string is required")
    value.encode("utf-8")
    return value.strip()


def _enabled(value: object) -> bool:
    if not isinstance(value, bool):
        raise TypeError("enabled must be a boolean")
    return value


def _optional_user_id(value: object) -> int | None:
    return None if value is None else _user_id(value)


def _clearance(value: object) -> Clearance | None:
    # Public data needs no entitlement. A generic private grant only gives read access.
    if value is None or value in ("public", "revoked"):
        return None
    if value == "private":
        return "private_read"
    if isinstance(value, str) and value in get_args(Clearance):
        return cast(Clearance, value)
    raise ValueError("invalid deal clearance")


def _audit_json(**state: str | int | bool | None) -> str:
    return json.dumps(state, sort_keys=True, separators=(",", ":"))


def handle_auth_sessions_get(
    principal: Principal, *, accounts_db_path: Path, hmac_key: bytes
) -> Response:
    if _admin(principal) is None:
        return 403, {"error": "forbidden"}
    with closing(_open_accounts(accounts_db_path)) as db:
        return 200, {"sessions": sessions.list_active_sessions(db, hmac_key=hmac_key)}


def handle_auth_sessions_revoke_post(
    principal: Principal,
    *,
    accounts_db_path: Path,
    payload: Mapping[str, object],
    hmac_key: bytes,
) -> Response:
    if _admin(principal) is None:
        return 403, {"error": "forbidden"}
    opaque_id = payload.get("session_id")
    if not isinstance(opaque_id, str) or sessions.OPAQUE_SESSION_ID.fullmatch(opaque_id) is None:
        return 400, {"error": "invalid session ID"}
    with closing(_open_accounts(accounts_db_path)) as db:
        removed = sessions.revoke_session_by_opaque_id(db, opaque_id, hmac_key=hmac_key)
    if not removed:
        return 404, {"error": "session not found"}
    return 200, {"ok": True}


def handle_feature_grants_get(principal: Principal, *, host_private_db_path: Path) -> Response:
    if _admin(principal) is None:
        return 403, {"error": "forbidden"}
    with closing(_open_private(host_private_db_path, read_only=True)) as db:
        return 200, {"grants": entitlements.list_feature_grants(db)}


def handle_feature_grants_post(
    principal: Principal, *, host_private_db_path: Path, payload: Mapping[str, object]
) -> Response:
    actor = _admin(principal)
    if actor is None:
        return 403, {"error": "forbidden"}
    try:
        user_id = _user_id(payload.get("user_id"))
        feature = _text(payload.get("feature"))
        if feature not in get_args(FeatureGrantKey):
            raise ValueError("unknown feature")
        enabled = _enabled(payload.get("enabled"))
        reason = _text(payload.get("reason"))
        before = _enabled(payload["before"]) if "before" in payload else None
    except (TypeError, ValueError):
        return 400, {"error": "invalid feature grant"}
    with closing(_open_private(host_private_db_path)) as db, store.write_transaction(db):
        current = entitlements.has_feature(db, user_id, feature)
        if before is not None and before != current:
            return 409, {"error": "grant changed"}
        now = datetime.now(UTC).isoformat()
        grant = UserFeatureGrantDto(user_id, feature, enabled, actor.id, now)
        entitlements.grant_feature(db, grant)
        entitlements.record_governance_audit(
            db,
            actor_id=actor.id,
            action="enable_feature" if enabled else "disable_feature",
            target=f"{user_id}/{feature}",
            before_json=_audit_json(user_id=user_id, feature=feature, enabled=current),
            after_json=_audit_json(user_id=user_id, feature=feature, enabled=enabled),
            reason=reason,
            created_at=now,
        )
    return 200, {"ok": True}


def handle_coverage_owners_get(principal: Principal, *, host_private_db_path: Path) -> Response:
    if _admin(principal) is None:
        return 403, {"error": "forbidden"}
    with closing(_open_private(host_private_db_path, read_only=True)) as db:
        return 200, {"coverage_owners": entitlements.list_coverage_owners(db)}


def handle_coverage_owners_post(
    principal: Principal, *, host_private_db_path: Path, payload: Mapping[str, object]
) -> Response:
    actor = _admin(principal)
    if actor is None:
        return 403, {"error": "forbidden"}
    try:
        issuer = _text(_text(payload.get("issuer_id")).removeprefix("id:"))
        user_id = _optional_user_id(payload["owner_user_id"])
        reason = _text(payload.get("reason"))
        before = _optional_user_id(payload.get("before"))
    except (KeyError, ValueError):
        return 400, {"error": "invalid coverage owner"}
    with closing(_open_private(host_private_db_path)) as db, store.write_transaction(db):
        owner = entitlements.get_coverage_owner(db, issuer)
        current = None if owner is None else owner.owner_user_id
        if "before" in payload and before != current:
            return 409, {"error": "coverage owner changed"}
        now = datetime.now(UTC).isoformat()
        if user_id is None:
            entitlements.clear_coverage_owner(db, issuer)
        else:
            entitlements.set_coverage_owner(db, CoverageOwnerDto(issuer, user_id, actor.id, now))
        entitlements.record_governance_audit(
            db,
            actor_id=actor.id,
            action="clear_coverage_owner" if user_id is None else "set_coverage_owner",
            target=issuer,
            before_json=_audit_json(issuer_id=issuer, owner_user_id=current),
            after_json=_audit_json(issuer_id=issuer, owner_user_id=user_id),
            reason=reason,
            created_at=now,
        )
    return 200, {"ok": True}


def handle_deal_entitlements_get(principal: Principal, *, host_private_db_path: Path) -> Response:
    if _admin(principal) is None:
        return 403, {"error": "forbidden"}
    with closing(_open_private(host_private_db_path, read_only=True)) as db:
        return 200, {"deal_entitlements": entitlements.list_deal_entitlements(db)}


def handle_deal_entitlements_post(
    principal: Principal, *, host_private_db_path: Path, payload: Mapping[str, object]
) -> Response:
    actor = _admin(principal)
    if actor is None:
        return 403, {"error": "forbidden"}
    try:
        raw_issuer = _text(payload.get("issuer_id"))
        issuer = entitlements.canonical_issuer_id(raw_issuer)
        if issuer is None:
            raise ValueError("invalid issuer_id")
        user_id = _user_id(payload.get("user_id"))
        clearance = _clearance(payload["clearance"])
        reason = _text(payload.get("reason"))
        before = _clearance(payload.get("before"))
    except (KeyError, ValueError):
        return 400, {"error": "invalid deal entitlement"}
    with closing(_open_private(host_private_db_path)) as db, store.write_transaction(db):
        legacy_issuer = f"id:{issuer}"
        bare_ent = entitlements.get_entitlement(db, issuer, user_id)
        legacy_ent = entitlements.get_entitlement(db, legacy_issuer, user_id)
        entitlement = bare_ent if bare_ent is not None else legacy_ent
        current = None if entitlement is None else entitlement.clearance
        if "before" in payload and before != current:
            return 409, {"error": "deal entitlement changed"}
        before_fields: dict[str, str | int | None] = {
            "issuer_id": issuer,
            "user_id": user_id,
            "clearance": current,
        }
        if bare_ent is not None and legacy_ent is not None:
            before_fields["retired_legacy_clearance"] = legacy_ent.clearance
        now = datetime.now(UTC).isoformat()
        entitlements.revoke_entitlement(db, legacy_issuer, user_id)
        if clearance is None:
            entitlements.revoke_entitlement(db, issuer, user_id)
        else:
            grant = DealEntitlementDto(issuer, user_id, clearance, actor.id, now)
            entitlements.grant_entitlement(db, grant)
        entitlements.record_governance_audit(
            db,
            actor_id=actor.id,
            action="revoke_deal_entitlement" if clearance is None else "grant_deal_entitlement",
            target=f"{issuer}/{user_id}",
            before_json=_audit_json(**before_fields),
            after_json=_audit_json(issuer_id=issuer, user_id=user_id, clearance=clearance),
            reason=reason,
            created_at=now,
        )
    return 200, {"ok": True}


def handle_desk_roster_get(
    principal: Principal, *, host_private_db_path: Path, shared_root: Path, authority: "Authority"
) -> Response:
    actor = _admin(principal)
    if actor is None:
        return 403, {"error": "forbidden"}
    try:
        with closing(
            _open_private(host_private_db_path, shared_root=shared_root, read_only=True)
        ) as db:
            return 200, app_roster.get_desk_roster(
                db, actor=actor, authority=authority, now=authority.now
            )
    except app_store.AppError as error:
        return error.status, {"error": error.code}


class _DeskPost(TypedDict):
    payload: Mapping[str, object]
    accounts_dir: NotRequired[Path | None]


def handle_desk_roster_post(
    principal: Principal,
    *,
    host_private_db_path: Path,
    shared_root: Path,
    authority: "Authority",
    **options: Unpack[_DeskPost],
) -> Response:
    actor = _admin(principal)
    if actor is None:
        return 403, {"error": "forbidden"}
    payload = options["payload"]
    fields = {
        "desk_id": str,
        "account_id": int,
        "action": str,
        "expected_roster_rev": int,
        "reason": str,
    }
    if payload.keys() != fields.keys() or any(type(payload[k]) is not t for k, t in fields.items()):
        return 400, {"error": "invalid_request"}
    request = cast(
        "app_roster._RosterUpdate",
        {**payload, "actor": actor, "authority": authority, "now": authority.now},
    )
    try:
        with closing(_open_private(host_private_db_path, shared_root=shared_root)) as db:
            return 200, app_roster.update_desk_roster(db, **request)
    except app_store.AppError as error:
        return error.status, {"error": error.code}


def handle_desk_defaults_get(
    principal: Principal, *, host_private_db_path: Path, shared_root: Path, authority: "Authority"
) -> Response:
    actor = _admin(principal)
    if actor is None:
        return 403, {"error": "forbidden"}
    try:
        with closing(
            _open_private(host_private_db_path, shared_root=shared_root, read_only=True)
        ) as db:
            return 200, app_roster.list_desk_defaults(
                db, actor=actor, authority=authority, now=authority.now
            )
    except app_store.AppError as error:
        return error.status, {"error": error.code}


def handle_desk_defaults_post(
    principal: Principal,
    *,
    host_private_db_path: Path,
    shared_root: Path,
    authority: "Authority",
    **options: Unpack[_DeskPost],
) -> Response:
    actor = _admin(principal)
    if actor is None:
        return 403, {"error": "forbidden"}
    sharing_enabled = claims_policy.SHIPPED_V2.approved
    payload = options["payload"]
    if payload.get("status") == "active" and sharing_enabled is not True:
        return 409, {"error": "sharing_held_pending_d04a"}
    fields = {"desk_id": str, "app_id": str, "approved_version": int, "status": str, "reason": str}
    if payload.keys() != fields.keys() or any(type(payload[k]) is not t for k, t in fields.items()):
        return 400, {"error": "invalid_request"}
    request = cast(
        "app_roster._DefaultUpdate",
        {**payload, "actor": actor, "authority": authority, "now": authority.now},
    )
    try:
        with closing(_open_private(host_private_db_path, shared_root=shared_root)) as db:
            return 200, app_roster.set_desk_default(
                db,
                sharing_enabled=sharing_enabled,
                accounts_dir=options.get("accounts_dir"),
                **request,
            )
    except app_store.AppError as error:
        return error.status, {"error": error.code}


class _TemplateWithdrawal(TypedDict):
    template_id: str
    payload: Mapping[str, object]


def handle_template_withdrawal_post(
    principal: Principal,
    *,
    host_private_db_path: Path,
    shared_root: Path,
    authority: "Authority",
    **request: Unpack[_TemplateWithdrawal],
) -> Response:
    actor = _admin(principal)
    if actor is None:
        return 403, {"error": "forbidden"}
    payload = request["payload"]
    withdrawn, reason = payload.get("withdrawn"), payload.get("reason")
    if payload.keys() != {"withdrawn", "reason"} or type(withdrawn) is not bool:
        return 400, {"error": "invalid_request"}
    if not isinstance(reason, str):
        return 400, {"error": "invalid_request"}
    if not reason.strip():
        return 422, {"error": "invalid_request"}
    try:
        with closing(_open_private(host_private_db_path, shared_root=shared_root)) as db:
            return 200, app_templates.set_template_withdrawal(
                db,
                request["template_id"],
                withdrawn=withdrawn,
                reason=reason,
                actor=actor,
                authority=authority,
                now=authority.now,
            )
    except app_store.AppError as error:
        return error.status, {"error": error.code}


def _iq_audit_entries(path: Path | None) -> list[dict[str, object]]:
    if path is None:
        return []
    if path.name != "iq.db":
        raise ValueError("expected the IQ database path")
    try:
        path.stat()
    except FileNotFoundError:
        return []
    with install.connect(path.absolute(), mode="ro", preserve_wal=True) as db, db:
        db.execute("BEGIN")
        if not has_table(db, "admin_reads"):
            return []
        rows = db.execute(
            "SELECT rowid, admin_id, session_id, reason, at FROM admin_reads "
            "ORDER BY rowid DESC LIMIT ?",
            (entitlements.AUDIT_LOG_LIMIT,),
        )
        return [
            {
                "id": row_id,
                "source": "d1019",
                "actor_id": actor_id,
                "action": "admin_read",
                "target": session_id,
                "reason": reason,
                "created_at": at,
            }
            for row_id, actor_id, session_id, reason, at in rows
        ]


def handle_audit_log_get(
    principal: Principal, *, host_private_db_path: Path, iq_db_path: Path | None = None
) -> Response:
    """Merge audit entries, with no IQ connection when the host has disabled it."""
    if _admin(principal) is None:
        return 403, {"error": "forbidden"}
    with closing(_open_private(host_private_db_path, read_only=True)) as db:
        entries = entitlements.list_adm_audit_log(db)
    entries.extend(_iq_audit_entries(iq_db_path))
    entries.sort(
        key=lambda entry: datetime.fromisoformat(str(entry["created_at"])).astimezone(UTC),
        reverse=True,
    )
    return 200, {"entries": entries}
