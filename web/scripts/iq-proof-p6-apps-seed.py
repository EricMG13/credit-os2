"""Start the real application on loopback with disposable Phase 6 proof data."""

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
from deploy_workflow.storage_core.external_authority import AUTHORITY_ENV
from deploy_workflow.storage_core.host_private import HOST_PRIVATE_FILE, open_host_private
from deploy_workflow.storage_core.publications import DealEntitlementDto, UserFeatureGrantDto
from deploy_workflow.storage_core.shared_catalog import SHARED_CATALOG_FILE
from react_frontend import make_server

CONNECTOR = "internal_library"
RESTRICTED = "private_library"
RESTRICTED_ISSUER = "private-proof"
RESTRICTED_CANARY = "999999937"
PUBLIC_OBSERVATIONS = (("issuer_a", "125"), ("issuer_b", "140"), ("issuer_c", "160"))
FIELD = {
    "field_id": "oas_bps",
    "label": "OAS (bps)",
    "unit": "bp",
    "scale": "1",
    "currency": "USD",
    "period_kind": "day",
    "definition": "Option-adjusted spread",
    "limitations": "Fixture series, end-of-day only.",
    "value_kind": "decimal",
    "schema_sha256": "a" * 64,
}
PRIVATE_FIELD = FIELD | {
    "field_id": "private_spread",
    "label": "Private spread",
    "definition": "Restricted proof spread definition",
}


def _loopback_only(event: str, args: tuple[object, ...]) -> None:
    """Block the fixture host from resolving or connecting to network services."""
    if event in {"socket.bind", "socket.connect", "socket.sendto"}:
        address = args[1]
        if not isinstance(address, tuple) or address[0] not in {"127.0.0.1", "::1"}:
            raise PermissionError("Non-loopback socket operation in the Apps proof")
    elif event in {"socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr"} and (
        args[0] not in (None, "127.0.0.1", "::1")
    ):
        raise PermissionError(f"Blocked non-loopback lookup: {event}")


def _interrupt(_signum: int, _frame: FrameType | None) -> None:
    raise KeyboardInterrupt


def _accounts(folder: Path, now: datetime) -> tuple[dict[str, store.Account], dict[str, str]]:
    people = {}
    tokens = {}
    roles = (("admin", "Proof Admin"), ("analyst_a", "Analyst A"), ("analyst_b", "Analyst B"))
    with closing(store.open_db(folder)) as db:
        for role, name in roles:
            account, _ = invites.create_account(
                db,
                name=name,
                email=f"{role.replace('_', '-')}@example.test",
                profile_type="admin" if role == "admin" else "analyst",
                now=now,
            )
            people[role] = account
            tokens[role] = sessions.mint_session(db, account.id, now=now)
    return people, tokens


def _observation(
    key: str, field: dict[str, str], issuer: str, amount: str, now: datetime
) -> ConnectorObservation:
    return ConnectorObservation(
        connector_id=key,
        descriptor_version=1,
        observation_id=f"{issuer}-{field['field_id']}",
        field_id=field["field_id"],
        issuer_id=issuer,
        raw_issuer=issuer,
        perimeter="consolidated",
        period=now.date().isoformat(),
        source_locator="fixture:spread",
        value_text=amount,
        display_text=f"{amount} bp",
        unit=field["unit"],
        scale=field["scale"],
        currency=field["currency"],
        definition=field["definition"],
        limitations=field["limitations"],
        observation_time=now,
        publication_time=now,
        release_vintage=None,
        ingestion_time=now,
    )


def _connector(db: sqlite3.Connection, admin: store.Account, key: str, now: datetime) -> None:
    private = key == RESTRICTED
    issuer = RESTRICTED_ISSUER if private else None
    field = PRIVATE_FIELD if private else FIELD
    definition = {
        "version": 1,
        "display_name": "Private Proof Library" if private else "Internal Research Library",
        "operator_name": "Proof Source Operator",
        "operator_contact": "connector-operator@example.test",
        "credential_binding_name": "P6_PROOF_BINDING",
        "source_class": "internal_documents",
        "approved_endpoints": [],
        "schema_sha256": field["schema_sha256"],
        "audience": {
            "scope": "private_issuer" if private else "all_analysts",
            "account_ids": [admin.id] if private else [],
            "issuer_ids": [RESTRICTED_ISSUER] if private else [],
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
    rows = ((RESTRICTED_ISSUER, RESTRICTED_CANARY),) if private else PUBLIC_OBSERVATIONS
    for issuer_id, amount in rows:
        item = _observation(key, field, issuer_id, amount, now)
        record_observation(db, actor=admin, observation=item, now=now)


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


def _seed_host(host: Path, root: Path, accounts: dict[str, store.Account], now: datetime) -> None:
    admin = accounts["admin"]
    stamp = now.isoformat()
    with closing(open_host_private(host, shared_root=root)) as db:
        with db:
            for role in ("analyst_a", "analyst_b"):
                grant = UserFeatureGrantDto(
                    accounts[role].id, "iq_research_notes", True, admin.id, stamp
                )
                entitlements.grant_feature(db, grant)
            entitlements.grant_entitlement(
                db, DealEntitlementDto(RESTRICTED_ISSUER, admin.id, "private_read", admin.id, stamp)
            )
        for key in (CONNECTOR, RESTRICTED):
            _connector(db, admin, key, now)


def _seed(
    workspace: Path, root: Path, accounts: Path, host: Path, now: datetime
) -> tuple[dict[str, store.Account], dict[str, str]]:
    root.mkdir()
    engine = Layout(root).engine
    engine.mkdir(parents=True)
    update_library.update_library(engine)
    authority = workspace / "authority.json"
    authority.write_text(
        json.dumps(
            {
                "authority_revision": "proof",
                "restore_generation": 0,
                "dated_at": now.isoformat(),
                "revoked_grants": [],
            }
        ),
        encoding="utf-8",
    )
    os.environ[AUTHORITY_ENV] = str(authority)
    people, tokens = _accounts(accounts, now)
    _seed_host(host, root, people, now)
    return people, tokens


def _serve(workspace: Path) -> None:
    mode = os.fstat(3).st_mode
    if not (stat.S_ISFIFO(mode) or stat.S_ISSOCK(mode)):
        raise RuntimeError("Phase 6 seed requires a session pipe on fd 3")
    root, accounts, host, catalog = (
        workspace / name for name in ("root", "accounts", "host", "catalog")
    )
    now = datetime.now(UTC)
    provider_attempts = count()

    def reject_provider(_request: ClientRequest) -> Never:
        next(provider_attempts)
        raise RuntimeError("IQ provider invocation in the offline Apps proof")

    try:
        signal.signal(signal.SIGTERM, _interrupt)
        people, tokens = _seed(workspace, root, accounts, host, now)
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
            server.daemon_threads = False  # Join requests before reading the counter.
            # Stdout carries public fixture metadata. Only the parent pipe carries session tokens.
            with os.fdopen(3, "w", encoding="utf-8") as stream:
                stream.write(json.dumps(tokens) + "\n")
            metadata = {
                "endpoint": f"http://127.0.0.1:{server.server_address[1]}/",
                "admin_id": people["admin"].id,
                "analyst_a_id": people["analyst_a"].id,
                "analyst_b_id": people["analyst_b"].id,
                "connector_id": CONNECTOR,
                "restricted_connector_id": RESTRICTED,
                "restricted_canary": RESTRICTED_CANARY,
                "period": now.date().isoformat(),
                "cutoff_date": now.isoformat(),
            }
            print(json.dumps(metadata), flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        pass  # The parent sends SIGTERM to shut down and check the invocation counter.
    finally:
        invocations = next(provider_attempts)
        (workspace / "provider-invocations.json").write_text(
            json.dumps(invocations), encoding="utf-8"
        )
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
    _serve(workspace)


if __name__ == "__main__":
    main()
