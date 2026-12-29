"""Start the real application on loopback with disposable Phase 5 proof data."""

from __future__ import annotations

import argparse
import json
import os
import signal
import sqlite3
import stat
import sys
from contextlib import closing
from datetime import UTC, datetime
from itertools import count
from pathlib import Path
from types import FrameType
from typing import Never

from deploy_workflow import update_library
from deploy_workflow.accounts import entitlements, invites, sessions, store
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import connectors, install
from deploy_workflow.iq.connector_observations import ConnectorObservation, record_observation
from deploy_workflow.iq.runtime import ClientRequest
from deploy_workflow.iq.store import FILE as IQ_FILE
from deploy_workflow.storage_core import identity
from deploy_workflow.storage_core.external_authority import AUTHORITY_ENV
from deploy_workflow.storage_core.host_private import HOST_PRIVATE_FILE, open_host_private
from deploy_workflow.storage_core.publications import DealEntitlementDto, UserFeatureGrantDto
from deploy_workflow.storage_core.shared_catalog import SHARED_CATALOG_FILE, open_shared_catalog
from react_frontend import make_server

CONNECTOR = "internal_library"
RESTRICTED = "private_library"
RESTRICTED_ISSUER = "private-proof"
PUBLIC_OBS = "reported-spread"
RESTRICTED_OBS = "private-spread"
FIELD = {
    "field_id": "spread",
    "label": "Reported spread",
    "unit": "bp",
    "scale": "1",
    "currency": "USD",
    "period_kind": "day",
    "definition": "Closing option-adjusted spread",
    "limitations": "Fixture series, end-of-day only.",
    "value_kind": "decimal",
    "schema_sha256": "a" * 64,
}


def _loopback_only(event: str, args: tuple[object, ...]) -> None:
    """Block the fixture host from resolving or connecting to network services."""
    if event in {"socket.connect", "socket.sendto"}:
        address = args[1]
        if not isinstance(address, tuple) or address[0] not in {"127.0.0.1", "::1"}:
            raise PermissionError("Non-loopback socket operation in the Admin proof")
    elif event in {"socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr"} and (
        args[0] not in (None, "127.0.0.1", "::1")
    ):
        raise PermissionError(f"Blocked non-loopback lookup: {event}")


def _interrupt(_signum: int, _frame: FrameType | None) -> None:
    raise KeyboardInterrupt


def _accounts(folder: Path, now: datetime) -> tuple[store.Account, store.Account, dict[str, str]]:
    tokens = {}
    with closing(store.open_db(folder)) as db:
        admin, _ = invites.create_account(
            db, name="Admin A", email="admin-a@example.test", profile_type="admin", now=now
        )
        other, _ = invites.create_account(
            db, name="Admin B", email="admin-b@example.test", profile_type="admin", now=now
        )
        analyst, _ = invites.create_account(
            db, name="Proof Analyst", email="analyst@example.test", profile_type="analyst", now=now
        )
        for role, account in (("admin_a", admin), ("admin_b", other), ("analyst", analyst)):
            tokens[role] = sessions.mint_session(db, account.id, now=now)
    return admin, analyst, tokens


def _connector(db: sqlite3.Connection, admin: store.Account, key: str, now: datetime) -> None:
    private = key == RESTRICTED
    issuer = RESTRICTED_ISSUER if private else None
    field = {**FIELD, "definition": "Restricted proof spread definition"} if private else FIELD
    definition = {
        "version": 1,
        "display_name": "Private Proof Library" if private else "Internal Research Library",
        "operator_name": "Proof Source Operator",
        "operator_contact": "connector-operator@example.test",
        "credential_binding_name": "P5_PROOF_BINDING",
        "source_class": "internal_documents",
        "approved_endpoints": [],
        "schema_sha256": FIELD["schema_sha256"],
        "audience": {
            "scope": "private_issuer" if private else "all_analysts",
            "account_ids": [admin.id] if private else [],
            "issuer_ids": [issuer] if private else [],
        },
        "supported_dimensions": ["issuer", "period"],
        "max_age_seconds": 3600,
        "cutoff_policy": "as_of_date",
        "rights": {
            "display": True,
            "model_processing": True,
            "retention": True,
            "quote": True,
            "export": True,
            "onward_distribution": False,
        },
        "fields": [field],
    }
    check = {"account_id": admin.id, "issuer_id": issuer, "right": "display", "permitted": True}
    connectors.register_connector(
        db,
        actor=admin,
        connector_id=key,
        now=now,
        expected_rev=0,
        operation_id="seed-register",
        definition=definition,
    )
    connectors.validate_connector(
        db,
        actor=admin,
        connector_id=key,
        now=now,
        expected_rev=1,
        operation_id="seed-validate",
        checks=(check, check | {"account_id": None, "permitted": False}),
    )
    connectors.approve_connector(
        db, actor=admin, connector_id=key, now=now, expected_rev=2, operation_id="seed-approve"
    )
    amount = "999999937" if private else "42"
    observation = ConnectorObservation(
        connector_id=key,
        descriptor_version=1,
        observation_id=RESTRICTED_OBS if private else PUBLIC_OBS,
        field_id=FIELD["field_id"],
        issuer_id=issuer or "xp",
        raw_issuer=issuer or "xp",
        perimeter="consolidated",
        period=now.date().isoformat(),
        source_locator="fixture:spread",
        value_text=amount,
        display_text=f"{amount} bp",
        unit=FIELD["unit"],
        scale=FIELD["scale"],
        currency=FIELD["currency"],
        definition=field["definition"],
        limitations=FIELD["limitations"],
        observation_time=now,
        publication_time=now,
        release_vintage=None,
        ingestion_time=now,
    )
    record_observation(db, actor=admin, observation=observation, now=now)


def _snapshot(workspace: Path) -> None:
    """Read the logical contents of the four stores without taking a writer connection."""
    stores = (
        workspace / "host" / HOST_PRIVATE_FILE,
        workspace / "catalog" / SHARED_CATALOG_FILE,
        workspace / "accounts" / IQ_FILE,
        workspace / "accounts" / "accounts.db",
    )
    snapshot = {}
    for path in stores:
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            snapshot[path.name] = install.table_digests(db)
    (workspace / "snapshot.json").write_text(json.dumps(snapshot, sort_keys=True), encoding="utf-8")


def _serve(workspace: Path) -> None:
    mode = os.fstat(3).st_mode
    if not (stat.S_ISFIFO(mode) or stat.S_ISSOCK(mode)):
        raise RuntimeError("Phase 5 seed requires a session pipe on fd 3")
    root, accounts, host, catalog = (
        workspace / name for name in ("root", "accounts", "host", "catalog")
    )
    root.mkdir()
    engine = Layout(root).engine
    engine.mkdir(parents=True)
    update_library.update_library(engine)
    now = datetime.now(UTC)
    stamp = now.isoformat()
    authority = workspace / "authority.json"
    authority.write_text(
        json.dumps(
            {
                "authority_revision": "proof",
                "restore_generation": 0,
                "dated_at": stamp,
                "revoked_grants": [],
            }
        ),
        encoding="utf-8",
    )
    os.environ[AUTHORITY_ENV] = str(authority)
    admin, analyst, tokens = _accounts(accounts, now)
    with closing(open_shared_catalog(catalog)) as db, db:
        identity.record_identity_candidate(
            db,
            raw_name="Example P verified bond",
            match_kind="exact_figi",
            now_iso=stamp,
            figi="BBG000TEST01",
            candidate_issuer_id="xp",
            canonical_name="Example P",
        )
    with closing(open_host_private(host, shared_root=root)) as db:
        with db:
            grant = UserFeatureGrantDto(analyst.id, "iq_research_notes", True, admin.id, stamp)
            entitlements.grant_feature(db, grant)
            entitlements.grant_entitlement(
                db, DealEntitlementDto(RESTRICTED_ISSUER, admin.id, "private_read", admin.id, stamp)
            )
        for key in (CONNECTOR, RESTRICTED):
            _connector(db, admin, key, now)

    provider_attempts = count()

    def reject_provider(_request: ClientRequest) -> Never:
        next(provider_attempts)
        raise RuntimeError("IQ provider invocation in the offline data sources proof")

    with make_server(
        root,
        web=Path(__file__).resolve().parents[1] / "dist",
        environ={},
        sign_in=True,
        accounts_dir=accounts,
        host_private_dir=host,
        shared_catalog_dir=catalog,
        iq_client_factory=reject_provider,
    ) as server:
        server.daemon_threads = False  # Join request threads before taking the final count.
        # The parent reserves fd 3 for session tokens. Stdout carries public fixture metadata.
        with os.fdopen(3, "w", encoding="utf-8") as stream:
            stream.write(json.dumps(tokens) + "\n")
        metadata = {
            "endpoint": f"http://127.0.0.1:{server.server_address[1]}/",
            "connector_id": CONNECTOR,
            "restricted_connector_id": RESTRICTED,
            "restricted_obs_id": RESTRICTED_OBS,
            "unknown_obs_id": "does-not-exist",
            "observation_time": stamp,
        }
        print(json.dumps(metadata), flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass  # The parent sends SIGTERM to shut down and check the invocation counter.
    invocations = next(provider_attempts)
    (workspace / "provider-invocations.json").write_text(json.dumps(invocations), encoding="utf-8")
    if invocations:
        raise RuntimeError(f"Unexpected IQ provider invocations: {invocations}")


def main() -> None:
    """Serve the proof or collect a read-only snapshot of a running fixture."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", required=True, type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--serve", action="store_true")
    mode.add_argument("--snapshot", action="store_true")
    args = parser.parse_args()
    workspace: Path = args.workspace.resolve(strict=True)
    sys.addaudithook(_loopback_only)
    if args.snapshot:
        _snapshot(workspace)
        return
    if any(workspace.iterdir()):
        parser.error("The seed workspace must be empty")
    signal.signal(signal.SIGTERM, _interrupt)
    _serve(workspace)


if __name__ == "__main__":
    main()
