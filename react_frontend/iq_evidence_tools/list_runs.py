"""List the IQ runs visible under current scheduler admission and issuer entitlements."""

import json
import logging
import os
import sqlite3
from collections.abc import Iterator, Mapping
from contextlib import closing, contextmanager
from typing import Any

from deploy_workflow.credit_os import library_store
from deploy_workflow.iq import inputs, runner
from deploy_workflow.iq.chat import Label, Labelled
from deploy_workflow.storage_core.external_authority import (
    AUTHORITY_ENV,
    issuer_grant_key,
    read_authority,
)
from deploy_workflow.storage_core.host_private import open_host_private
from deploy_workflow.storage_core.protocols import StoreError

from ..admission import run_owner_lookup
from .registry import EvidenceToolDeps

_LOG = logging.getLogger(__name__)
READ_ERRORS = (OSError, sqlite3.Error, StoreError, library_store.LibraryStoreError)
UNAVAILABLE = "Evidence is unavailable."


def issuer_key(row: Mapping[str, Any]) -> str:
    return str(row["issuer_id"] or row["issuer_key"])


def revoked_issuers(deps: EvidenceToolDeps, ctx: runner.ToolContext) -> frozenset[str]:
    """Return normalized issuer keys revoked for the caller under external authority."""
    if AUTHORITY_ENV not in os.environ:
        return frozenset()
    auth = read_authority(outside=deps.authority_outside or (deps.layout.root,))
    return frozenset(auth.revoked_issuers(ctx.account_id))


def run_label(row: Mapping[str, Any], meta: Mapping[str, str]) -> Label:
    marker = meta.get("case_kind_checked_by")
    return inputs.label_for(
        row["case_kind"], checked=bool(marker) and marker == meta.get("publisher_code_digest")
    )


@contextmanager
def private_reader(
    deps: EvidenceToolDeps, ctx: runner.ToolContext
) -> Iterator[sqlite3.Connection | None]:
    db = None
    if deps.host_private_dir is not None and ctx.label == "private" and ctx.account_id > 0:
        try:
            db = open_host_private(
                deps.host_private_dir, shared_root=deps.layout.root, read_only=True
            )
        except READ_ERRORS as error:
            _LOG.warning("IQ private evidence unavailable (%s).", type(error).__name__)
    if db is None:
        yield None
    else:
        with closing(db):
            yield db


def private_allowed(db: sqlite3.Connection, actor_id: int, issuer: str) -> bool:
    grant = db.execute(
        "SELECT 1 FROM deal_entitlements WHERE issuer_id = ? AND user_id = ? "
        "AND clearance IN ('private_read', 'private_write', 'owner')",
        (issuer, actor_id),
    ).fetchone()
    return grant is not None


def _list_runs(deps: EvidenceToolDeps, ctx: runner.ToolContext) -> Labelled:
    revoked = revoked_issuers(deps, ctx)
    admitted = deps.admitted_filter(deps.layout)
    if admitted.state_blocked:
        return Labelled(UNAVAILABLE, "public")
    with closing(deps.open_library_ro(deps.layout)) as db, private_reader(deps, ctx) as private:
        db.execute("BEGIN")
        meta = library_store.read_meta(db)
        rows = library_store.list_runs(
            db,
            exclude_folders=admitted.unfinished,
            exclude_unreadable_stems=admitted.unreadable_stems,
        )
        owner_of = run_owner_lookup(deps.layout) if private is not None else None
        visible = []
        label: Label = "public"
        for row in rows:
            key = issuer_key(row)
            if issuer_grant_key(key) in revoked:
                continue
            if run_label(row, meta) == "private":
                if private is None or not (
                    (owner_of is not None and owner_of(row["folder"]) == ctx.account_id)
                    or private_allowed(private, ctx.account_id, key)
                ):
                    continue
                label = "private"
            visible.append(
                {
                    "issuer_id": key,
                    "run_folder": row["folder"],
                    "as_of": row["as_of"],
                    "run_digest": row["manifest_sha256"],
                }
            )
            if len(visible) == 50:
                break
    return Labelled(json.dumps({"runs": visible}), label)


def build_tool(deps: EvidenceToolDeps) -> runner.Tool:
    def run(_args: Mapping[str, Any], ctx: runner.ToolContext) -> Labelled:
        try:
            return _list_runs(deps, ctx)
        except READ_ERRORS as error:
            _LOG.warning("IQ run listing unavailable (%s).", type(error).__name__)
            return Labelled(UNAVAILABLE, "public")

    return runner.Tool(
        "list_runs",
        "List admitted IQ runs.",
        {"type": "object", "properties": {}, "additionalProperties": False},
        True,
        run,
    )
