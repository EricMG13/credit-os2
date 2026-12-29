"""Start the real application on loopback with disposable Phase 5 proof data."""

from __future__ import annotations

import argparse
import json
import os
import signal
import sqlite3
import sys
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from types import FrameType

from deploy_workflow import update_library
from deploy_workflow.accounts import entitlements, invites, sessions, store
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import connectors, install
from deploy_workflow.iq.connector_observations import ConnectorObservation, record_observation
from deploy_workflow.iq.store import FILE as IQ_FILE
from deploy_workflow.storage_core import identity
from deploy_workflow.storage_core.external_authority import AUTHORITY_ENV
from deploy_workflow.storage_core.host_private import HOST_PRIVATE_FILE, open_host_private
from deploy_workflow.storage_core.publications import UserFeatureGrantDto
from deploy_workflow.storage_core.shared_catalog import SHARED_CATALOG_FILE, open_shared_catalog
from proof import iq_scripted_runtime
from react_frontend import make_server

CONNECTOR = "internal_library"
RESTRICTED = "private_library"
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
    issuer = "private-proof" if private else None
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
        "fields": [FIELD],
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
        value_text="42",
        display_text="42 bp",
        unit=FIELD["unit"],
        scale=FIELD["scale"],
        currency=FIELD["currency"],
        definition=FIELD["definition"],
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


def _serve(workspace: Path, token_file: Path) -> None:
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
        for key in (CONNECTOR, RESTRICTED):
            _connector(db, admin, key, now)

    factory = iq_scripted_runtime.factory(lambda _text: iq_scripted_runtime.Script([]))
    with make_server(
        root,
        web=Path(__file__).resolve().parents[1] / "dist",
        environ={},
        sign_in=True,
        accounts_dir=accounts,
        host_private_dir=host,
        shared_catalog_dir=catalog,
        iq_client_factory=factory,
    ) as server:
        fd = os.open(token_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(tokens, stream)
        metadata = {
            "endpoint": f"http://127.0.0.1:{server.server_address[1]}/",
            "connector_id": CONNECTOR,
            "restricted_connector_id": RESTRICTED,
            "restricted_obs_id": RESTRICTED_OBS,
            "unknown_obs_id": "does-not-exist",
        }
        print(json.dumps(metadata), flush=True)
        server.serve_forever()


def main() -> None:
    """Serve the proof or collect a read-only snapshot of a running fixture."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", required=True, type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--token-file", type=Path)
    mode.add_argument("--snapshot", action="store_true")
    args = parser.parse_args()
    workspace: Path = args.workspace.resolve(strict=True)
    sys.addaudithook(_loopback_only)
    if args.snapshot:
        _snapshot(workspace)
        return
    token_file: Path = args.token_file.absolute()
    output = os.environ.get("CREDIT_OS_IQ_PROOF_OUT")
    if token_file.parent.resolve() != workspace or (
        output and token_file.resolve().is_relative_to(Path(output).resolve())
    ):
        parser.error("--token-file must be in the temporary workspace outside proof output")
    if any(workspace.iterdir()):
        parser.error("The seed workspace must be empty")
    signal.signal(signal.SIGTERM, _interrupt)
    try:
        _serve(workspace, token_file)
    except KeyboardInterrupt:
        return


if __name__ == "__main__":
    main()
