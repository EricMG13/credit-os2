"""Host-private permissions and the Snapshot revision lifecycle."""

import sqlite3
from dataclasses import replace
from datetime import UTC, datetime
from secrets import randbelow
from typing import NotRequired, TypedDict, Unpack

from deploy_workflow.storage_core.host_private import open_host_private as _open_host_private
from deploy_workflow.storage_core.publications import (
    CoverageOwnerDto,
    DealEntitlementDto,
    DelivRevisionDto,
    UserFeatureGrantDto,
)
from deploy_workflow.storage_core.publications import can_read_private as allows_read
from deploy_workflow.storage_core.publications import can_write_private as allows_write

open_host_private = _open_host_private
AUDIT_LOG_LIMIT = 200


class VersionConflict(ValueError):
    """The saved head has changed or the requested revision is already frozen."""


def get_entitlement(
    db: sqlite3.Connection,
    issuer_id: str,
    user_id: int,
) -> DealEntitlementDto | None:
    row = db.execute(
        """SELECT issuer_id, user_id, clearance, granted_by, updated_at
           FROM deal_entitlements WHERE issuer_id = ? AND user_id = ?""",
        (issuer_id, user_id),
    ).fetchone()
    return None if row is None else DealEntitlementDto(*row)


def canonical_issuer_id(issuer_id: str) -> str | None:
    """Normalize bare or single ``id:`` issuer identifiers; reject empty or double-prefixed."""
    canonical = issuer_id.strip().removeprefix("id:").strip()
    return None if not canonical or canonical.startswith("id:") else canonical


def get_entitlement_for_issuer(
    db: sqlite3.Connection, issuer_id: str, user_id: int
) -> DealEntitlementDto | None:
    """Resolve either spelling of an issuer grant, preferring the bare key."""
    canonical = canonical_issuer_id(issuer_id)
    if canonical is None:
        return None
    row = db.execute(
        """SELECT issuer_id, user_id, clearance, granted_by, updated_at FROM deal_entitlements
           WHERE issuer_id IN (?, ?) AND user_id = ?
           ORDER BY CASE WHEN issuer_id = ? THEN 0 ELSE 1 END
           LIMIT 1""",
        (canonical, f"id:{canonical}", user_id, canonical),
    ).fetchone()
    return None if row is None else DealEntitlementDto(canonical, *row[1:])


def grant_entitlement(db: sqlite3.Connection, grant: DealEntitlementDto) -> None:
    db.execute(
        """INSERT INTO deal_entitlements (issuer_id, user_id, clearance, granted_by, updated_at)
           VALUES (:issuer_id, :user_id, :clearance, :granted_by, :updated_at)
           ON CONFLICT (issuer_id, user_id) DO UPDATE SET clearance = excluded.clearance,
               granted_by = excluded.granted_by, updated_at = excluded.updated_at""",
        grant.to_dict(),
    )


def revoke_entitlement(db: sqlite3.Connection, issuer_id: str, user_id: int) -> None:
    db.execute(
        "DELETE FROM deal_entitlements WHERE issuer_id = ? AND user_id = ?", (issuer_id, user_id)
    )


def can_read_private(db: sqlite3.Connection, revision: DelivRevisionDto, actor_id: int) -> bool:
    canonical = canonical_issuer_id(revision.issuer_id)
    needs_grant = revision.mnpi_label == "private" and actor_id != revision.owner_id
    entitlement = (
        get_entitlement_for_issuer(db, canonical, actor_id)
        if needs_grant and canonical is not None
        else None
    )
    return allows_read(
        mnpi_label=revision.mnpi_label,
        issuer_id=canonical,
        owner_id=revision.owner_id,
        actor_id=actor_id,
        entitlement=entitlement,
    )


def can_write_private(db: sqlite3.Connection, revision: DelivRevisionDto, actor_id: int) -> bool:
    canonical = canonical_issuer_id(revision.issuer_id)
    needs_grant = actor_id != revision.owner_id
    entitlement = (
        get_entitlement_for_issuer(db, canonical, actor_id)
        if needs_grant and canonical is not None
        else None
    )
    return allows_write(
        mnpi_label=revision.mnpi_label,
        issuer_id=canonical,
        owner_id=revision.owner_id,
        actor_id=actor_id,
        entitlement=entitlement,
    )


def get_coverage_owner(db: sqlite3.Connection, issuer_id: str) -> CoverageOwnerDto | None:
    row = db.execute(
        """SELECT issuer_id, owner_user_id, assigned_by, updated_at FROM coverage_owners
           WHERE issuer_id = ?""",
        (issuer_id,),
    ).fetchone()
    return None if row is None else CoverageOwnerDto(*row)


def set_coverage_owner(db: sqlite3.Connection, owner: CoverageOwnerDto) -> None:
    db.execute(
        """INSERT INTO coverage_owners (issuer_id, owner_user_id, assigned_by, updated_at)
           VALUES (:issuer_id, :owner_user_id, :assigned_by, :updated_at)
           ON CONFLICT (issuer_id) DO UPDATE SET owner_user_id = excluded.owner_user_id,
               assigned_by = excluded.assigned_by, updated_at = excluded.updated_at""",
        owner.to_dict(),
    )


def clear_coverage_owner(db: sqlite3.Connection, issuer_id: str) -> None:
    db.execute("DELETE FROM coverage_owners WHERE issuer_id = ?", (issuer_id,))


def grant_feature(db: sqlite3.Connection, grant: UserFeatureGrantDto) -> None:
    db.execute(
        """INSERT INTO user_feature_grants (user_id, feature, enabled, granted_by, updated_at)
           VALUES (:user_id, :feature, :enabled, :granted_by, :updated_at)
           ON CONFLICT (user_id, feature) DO UPDATE SET enabled = excluded.enabled,
               granted_by = excluded.granted_by, updated_at = excluded.updated_at""",
        grant.to_dict(),
    )


def revoke_feature(db: sqlite3.Connection, user_id: int, feature: str) -> None:
    db.execute(
        "DELETE FROM user_feature_grants WHERE user_id = ? AND feature = ?", (user_id, feature)
    )


def has_feature(db: sqlite3.Connection, user_id: int, feature: str) -> bool:
    row = db.execute(
        "SELECT 1 FROM user_feature_grants WHERE user_id = ? AND feature = ? AND enabled = 1",
        (user_id, feature),
    ).fetchone()
    return row is not None


def list_feature_grants(db: sqlite3.Connection) -> list[dict[str, object]]:
    rows = db.execute(
        "SELECT user_id, feature, enabled FROM user_feature_grants ORDER BY user_id, feature"
    )
    return [
        {"user_id": user_id, "feature": feature, "enabled": bool(enabled)}
        for user_id, feature, enabled in rows
    ]


def list_coverage_owners(db: sqlite3.Connection) -> list[dict[str, object]]:
    rows = db.execute("SELECT issuer_id, owner_user_id FROM coverage_owners ORDER BY issuer_id")
    return [{"issuer_id": issuer_id, "owner_user_id": user_id} for issuer_id, user_id in rows]


def list_deal_entitlements(db: sqlite3.Connection) -> list[dict[str, object]]:
    rows = db.execute(
        "SELECT issuer_id, user_id, clearance FROM deal_entitlements ORDER BY issuer_id, user_id"
    )
    return [
        {"issuer_id": issuer_id, "user_id": user_id, "clearance": clearance}
        for issuer_id, user_id, clearance in rows
    ]


def list_adm_audit_log(
    db: sqlite3.Connection, *, limit: int = AUDIT_LOG_LIMIT
) -> list[dict[str, object]]:
    if limit < 0:
        raise ValueError("audit limit must be nonnegative")
    rows = db.execute(
        """SELECT id, actor_id, action, target, reason, created_at FROM adm_audit_log
           ORDER BY created_at DESC, id DESC LIMIT ?""",
        (limit,),
    )
    return [
        {
            "id": row_id,
            "source": "adm_audit_log",
            "actor_id": actor_id,
            "action": action,
            "target": target,
            "reason": reason,
            "created_at": created_at,
        }
        for row_id, actor_id, action, target, reason, created_at in rows
    ]


class _GovernanceAudit(TypedDict):
    actor_id: int | None
    action: str
    target: str
    before_json: NotRequired[str | None]
    after_json: NotRequired[str | None]
    reason: str
    created_at: str


def record_governance_audit(db: sqlite3.Connection, **entry: Unpack[_GovernanceAudit]) -> None:
    """Append an audit entry to the caller's governance transaction."""
    if not db.in_transaction:
        raise RuntimeError("governance audit requires a write transaction")
    db.execute(
        """INSERT INTO adm_audit_log
               (actor_id, action, target, before_json, after_json, reason, created_at)
           VALUES (:actor_id, :action, :target, :before_json, :after_json, :reason, :created_at)""",
        {"before_json": None, "after_json": None, **entry},
    )


def get_revision(db: sqlite3.Connection, revision_id: str) -> DelivRevisionDto | None:
    row = db.execute("SELECT * FROM deliv_revisions WHERE id = ?", (revision_id,)).fetchone()
    return None if row is None else DelivRevisionDto(*row)


def latest(db: sqlite3.Connection, run_digest: str) -> DelivRevisionDto | None:
    row = db.execute(
        """SELECT * FROM deliv_revisions WHERE run_digest = ?
           ORDER BY version DESC, id LIMIT 1""",
        (run_digest,),
    ).fetchone()
    return None if row is None else DelivRevisionDto(*row)


def _head(db: sqlite3.Connection, revision: DelivRevisionDto) -> DelivRevisionDto | None:
    # The schema's version sequence belongs to an issuer/run folder, even if its digest changes.
    row = db.execute(
        """SELECT * FROM deliv_revisions WHERE issuer_id = ? AND run_folder = ?
           ORDER BY version DESC LIMIT 1""",
        (revision.issuer_id, revision.run_folder),
    ).fetchone()
    return None if row is None else DelivRevisionDto(*row)


def current_draft(
    db: sqlite3.Connection,
    revision: DelivRevisionDto,
    base_version: int,
) -> None:
    if type(base_version) is not int or revision.version != base_version:
        raise VersionConflict("the base version does not match")
    if revision.state != "draft" or _head(db, revision) != revision:
        raise VersionConflict("the current draft has changed")


def save_draft(
    db: sqlite3.Connection,
    revision: DelivRevisionDto,
    *,
    base_version: int,
    analyst_state_json: str,
    run_digest: str | None = None,
) -> DelivRevisionDto:
    """Insert a new draft under the caller's BEGIN IMMEDIATE transaction."""
    if not db.in_transaction:
        raise RuntimeError("saving a Snapshot requires a write transaction")
    if revision.id is None:
        if type(base_version) is not int or base_version != 0 or _head(db, revision) is not None:
            raise VersionConflict("the run already has a revision")
    else:
        current_draft(db, revision, base_version)
    saved = replace(
        revision,
        id=str(randbelow(2**52) + 1),
        run_digest=revision.run_digest if run_digest is None else run_digest,
        state="draft",
        base_version=base_version,
        version=base_version + 1,
        analyst_state_json=analyst_state_json,
        supersedes_id=revision.id,
        html_sha256="",
        created_at=datetime.now(UTC).isoformat(),
    )
    for attempt in range(4):
        try:
            db.execute(
                """INSERT INTO deliv_revisions
                   (id, issuer_id, run_folder, run_digest, owner_id, mnpi_label, entitlement_scope,
                    state, base_version, version, supersedes_id, analyst_state_json, html_sha256,
                    created_at)
                   VALUES (:id, :issuer_id, :run_folder, :run_digest, :owner_id, :mnpi_label,
                           :entitlement_scope, :state, :base_version, :version, :supersedes_id,
                           :analyst_state_json, :html_sha256, :created_at)""",
                saved.to_dict(),
            )
        except sqlite3.IntegrityError as error:
            if attempt == 3 or error.sqlite_errorcode != sqlite3.SQLITE_CONSTRAINT_PRIMARYKEY:
                raise
            saved = replace(saved, id=str(randbelow(2**52) + 1))
        else:
            return saved
    raise RuntimeError("Snapshot revision allocation did not finish")


def publish(
    db: sqlite3.Connection, revision: DelivRevisionDto, *, base_version: int, html_sha256: str
) -> DelivRevisionDto:
    """Freeze the head under the caller's BEGIN IMMEDIATE transaction."""
    if not db.in_transaction:
        raise RuntimeError("publishing a Snapshot requires a write transaction")
    current_draft(db, revision, base_version)
    edition = replace(revision, state="published", html_sha256=html_sha256)
    db.execute(
        "UPDATE deliv_revisions SET state = 'published', html_sha256 = ? WHERE id = ?",
        (edition.html_sha256, edition.id),
    )
    return edition
