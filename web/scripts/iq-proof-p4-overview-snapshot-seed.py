"""Serve a sealed synthetic Overview and Snapshot run for the P4-08 Chrome proof."""

from __future__ import annotations

import argparse
import json
import os
import re
import signal
import sys
import zlib
from contextlib import closing, suppress
from datetime import UTC, datetime
from importlib import import_module
from itertools import combinations
from pathlib import Path
from types import FrameType
from typing import cast

from deploy_workflow import handoff_contract, library_index, method_specs, update_library
from deploy_workflow.accounts import entitlements, invites, sessions, store
from deploy_workflow.credit_os import library_store
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import inputs, install
from deploy_workflow.iq import store as iq_store
from deploy_workflow.storage_core.host_private import open_host_private
from deploy_workflow.storage_core.publications import (
    CoverageOwnerDto,
    DelivRevisionDto,
    UserFeatureGrantDto,
)
from deploy_workflow.valuation_engine import dtos
from react_frontend import _is_inside, make_server
from tests import library_fixtures as fixtures

OWNER_NAME = "Example Owner"
PEOPLE = {"admin": "Example Admin", "owner": OWNER_NAME, "other": "Other Analyst"}


def _interrupt(_signum: int, _frame: FrameType | None) -> None:
    raise KeyboardInterrupt


def _analysis_inputs() -> dict[str, object]:
    # AE-1 inputs at the library projection boundary. The application derives readiness and calls.
    evidence = dtos.EvidenceAxisDto("marketed", "Preliminary", 4, 4, 0, 4, solvency_core_ok=True)
    grounding = dtos.GroundingAxisDto(
        "Strong", 16, 15, 0, 0, 0, expected_absences=2, insufficient_info_disclosures=2
    )
    blockers = (
        ("executed-credit-agreement", "Executed credit agreement pending", "CP-4"),
        ("final-pricing", "Final pricing pending", "CP-3"),
    )
    tranches = (
        ("1L Loan", "1.666667", "43.333333", "Indicative (Talk)", 5),
        ("Sr Unsecured Bond", "20", "45", "Indicative (n=4, Talk)", 4),
    )
    return {
        "trust_inputs": {
            "evidence": evidence.to_dict(),
            "module_groundings": [grounding.to_dict()],
            "readiness_blockers": [
                dtos.ReadinessBlocker(key, item, "conditional", module, "Gaps").to_dict()
                for key, item, module in blockers
            ],
        },
        "valuation_inputs": {
            "credit_score": {
                "status": "Provisional",
                "composite_score": "3.00",
                "scored_count": 9,
                "total_factors": 17,
                "liquidity_scored": True,
                "maturity_scored": True,
            },
            "valuations": [
                {
                    "instrument_id": instrument,
                    "valuation_band": "Fair",
                    "wide_band": "Cheap",
                    "spread_diff_bps": tight,
                    "wide_diff_bps": wide,
                    "indicative_badge": badge,
                    "peer_issuer_count": peers,
                }
                for instrument, tight, wide, badge, peers in tranches
            ],
        },
    }


def _patch_run(db_dir: Path, folder: str, seal: str) -> inputs.RunRef:
    with closing(library_store.open_db(db_dir)) as db, store.write_transaction(db):
        row = library_store.get_run_row(db, folder)
        payload = library_store.get_run_payload(db, folder)
        if row is None or payload is None or row["delivery_sha256"] != seal:
            raise ValueError("The sealed proof run did not reach library.db")
        summary = json.loads(row["run_summary_json"])
        record = payload["run"]
        if record["publicationVerified"] is not True:
            raise ValueError("The library did not verify the proof run")
        run = inputs.RunRef(
            folder=folder,
            issuer_id=row["issuer_id"],
            name=row["recorded_name"],
            as_of=row["as_of"],
            published_at=row["published_at"],
            digest=seal,
            case_kind=row["case_kind"],
            label=inputs.label_for(row["case_kind"], checked=True),
        )
        issuer = inputs.issuer_of(folder, [run])
        if issuer.key != row["issuer_key"] or issuer.key != summary["issuerKey"]:
            raise ValueError("The Library and IQ issuer identities differ")
        # The scoped report reads analysis from the compressed record, alongside the summary.
        analysis = _analysis_inputs()
        for target in (summary, record):
            target.update(analysis)
            target.get("actionTreatment", {}).pop("CP-3", None)
        db.execute(
            "UPDATE runs SET run_summary_json = ? WHERE folder = ?", (json.dumps(summary), folder)
        )
        db.execute(
            "UPDATE run_payloads SET payload_zlib = ? WHERE folder = ?",
            (zlib.compress(json.dumps(payload).encode("utf-8")), folder),
        )
    return run


def _reseal(run: Path, prefix: str, changes: dict[str, object]) -> str:
    (old,) = run.glob(f"{prefix}-*.json")
    record = library_index.json_object(old.read_bytes(), old.name)
    raw = json.dumps({**record, **changes}).encode()
    digest = fixtures.sha(raw)
    old.unlink()
    fixtures.put(run / f"{prefix}-{digest}.json", raw)
    return digest


def _pin_requests(run: Path, handoffs: dict[str, str]) -> dict[str, object]:
    """Pin each synthetic handoff to the request and instructions the Library verifies."""
    _, workflow, identity = library_index.workflow_run(run)
    pins = {}
    instructions = {}
    for module, answer in handoffs.items():
        method = method_specs.method_text(module, identity["pathway"], reduced=True)
        sent = f"{method_specs.METHOD_MARK}{method}\n"
        request_inputs = {"run": identity, "module_id": module, "instructions": sent}
        prefix = f"requests/{module}/{handoff_contract.request_fingerprint(request_inputs)}/1"
        path = f"{prefix}.response.md"
        pins[module] = {"path": path, "sha256": fixtures.put(run / path, answer.encode())}
        request = {**request_inputs, "attempt": 1, "feedback": []}
        fixtures.put(run / f"{prefix}.request.json", json.dumps(request).encode())
        relative = f"instructions/{module}.md"
        digest = fixtures.put(run / relative, sent.encode())
        instructions[module] = {"path": relative, "sha256": digest}
    workflow["instructions"] = instructions
    workflow_sha = fixtures.put(run / "workflow.json", json.dumps(workflow).encode())
    return {
        "delivery_manifest_sha256": _reseal(run, "delivery", {"handoffs": pins}),
        "modules": {module: pin["path"] for module, pin in pins.items()},
        "workflow_sha256": workflow_sha,
    }


def _publish_run(root: Path) -> inputs.RunRef:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))
    cases = import_module("credit_snapshot_case")
    engine = Layout(root).engine
    built = cases.build_case(engine, cases.CASES["full"])
    folder = cast(Path, built.folder)
    _reseal(folder, "completed", _pin_requests(folder, cast(dict[str, str], built.handoff_text)))
    publication = update_library.update_library(engine)
    if publication.excluded:
        raise ValueError(f"Proof fixture publication excluded: {publication.excluded}")
    seal: object = library_index.report_completion(folder).get("delivery_sha256")
    if not isinstance(seal, str) or re.fullmatch(r"[0-9a-f]{64}", seal) is None:
        raise ValueError("The proof run has no delivery seal")
    return _patch_run(engine / "library", folder.name, seal)


def _mint_accounts(accounts: Path, now: datetime) -> tuple[dict[str, int], dict[str, str]]:
    ids: dict[str, int] = {}
    tokens: dict[str, str] = {}
    with closing(store.open_db(accounts)) as db:
        for role, name in PEOPLE.items():
            account, _ = invites.create_account(
                db,
                name=name,
                email=f"{role}@example.org",
                profile_type="admin" if role == "admin" else "analyst",
                now=now,
            )
            ids[role] = account.id
            tokens[role] = sessions.mint_session(db, account.id, now=now)
    return ids, tokens


def _seed_iq(accounts: Path, run: inputs.RunRef, owner_id: int, now: datetime) -> None:
    iq_store.Store(accounts)
    issuer = inputs.issuer_of(run.folder, [run])
    with install.connect(accounts / iq_store.FILE) as db, store.write_transaction(db):
        db.execute("INSERT INTO topics (key, rev, kind) VALUES (?, 1, 'issuer')", (issuer.key,))
        db.execute(
            """INSERT INTO inputs (topic_id, kind, author_id, text, grade, run_id, run_as_of,
                                   run_digest, run_case_kind, label, state, committed_at, rev)
               SELECT id, 'recommendation', ?, ?, 'Modest OW', ?, ?, ?, ?,
                      'public', 'published', ?, 1
               FROM topics WHERE key = ?""",
            (
                owner_id,
                "The balance sheet supports the desk's Modest OW view.",
                run.folder,
                run.as_of,
                run.digest,
                run.case_kind,
                store.utc_text(now),
                issuer.key,
            ),
        )


def _seed_host(
    host: Path, root: Path, run: inputs.RunRef, ids: dict[str, int], now: datetime
) -> str:
    issuer_id = run.issuer_id
    if not issuer_id:
        raise ValueError("The proof run lacks an issuer ID")
    stamp = store.utc_text(now)
    owner, admin = ids["owner"], ids["admin"]
    draft = DelivRevisionDto(
        id=None,
        issuer_id=issuer_id,
        run_folder=run.folder,
        run_digest=run.digest,
        owner_id=owner,
        mnpi_label="private",
        entitlement_scope="deal",
        state="draft",
        base_version=0,
        version=1,
        supersedes_id=None,
        analyst_state_json=json.dumps({"analystName": OWNER_NAME}),
        html_sha256="",
        created_at=stamp,
    )
    with closing(open_host_private(host, shared_root=root)) as db, store.write_transaction(db):
        entitlements.set_coverage_owner(db, CoverageOwnerDto(issuer_id, owner, admin, stamp))
        entitlements.grant_feature(
            db, UserFeatureGrantDto(owner, "deliverables_publish", True, admin, stamp)
        )
        saved = entitlements.save_draft(
            db, draft, base_version=0, analyst_state_json=draft.analyst_state_json
        )
    if saved.id is None:
        raise ValueError("The proof draft was not assigned a revision ID")
    return saved.id


def _validate_dirs(parser: argparse.ArgumentParser, folders: tuple[Path, ...]) -> None:
    for folder in folders:
        if folder.exists() and (not folder.is_dir() or any(folder.iterdir())):
            parser.error("The proof requires four empty directories")
    pairs = list(combinations(folders, 2))
    if any(a.is_relative_to(b) or b.is_relative_to(a) for a, b in pairs):
        parser.error("The proof directories must not overlap")
    for folder in folders:
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if any(_is_inside(a, b) or _is_inside(b, a) for a, b in pairs):
        parser.error("The proof directories must not overlap")


def main() -> None:
    """Seed the throwaway stores and announce the signed-in loopback server."""
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("--root", "--accounts-dir", "--host-private-dir", "--shared-catalog-dir"):
        parser.add_argument(flag, type=Path, required=True)
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--web", type=Path)
    args = parser.parse_args()
    root = args.root.resolve()
    accounts = args.accounts_dir.resolve()
    host = args.host_private_dir.resolve()
    catalog = args.shared_catalog_dir.resolve()
    if not 0 <= args.port <= 65535:
        parser.error("--port must be from 0 to 65535")
    _validate_dirs(parser, (root, accounts, host, catalog))
    signal.signal(signal.SIGTERM, _interrupt)
    for key in tuple(os.environ):
        if key.endswith("_API_KEY") or key in {"COPILOT_USE_GH_LOGIN", "COPILOT_GITHUB_TOKEN"}:
            os.environ.pop(key)
    now = datetime.now(UTC)
    run = _publish_run(root)
    ids, tokens = _mint_accounts(accounts, now)
    _seed_iq(accounts, run, ids["owner"], now)
    revision_id = _seed_host(host, root, run, ids, now)
    with make_server(
        root,
        web=args.web,
        port=args.port,
        environ={},
        sign_in=True,
        accounts_dir=accounts,
        host_private_dir=host,
        shared_catalog_dir=catalog,
    ) as server:
        data = {
            "endpoint": f"http://127.0.0.1:{server.server_address[1]}/",
            "tokens": tokens,
            "folder": run.folder,
            "revisionId": revision_id,
            "runDigest": run.digest,
        }
        print(json.dumps(data), flush=True)
        # HTTP only. No scheduler or Signal polling loop is needed for this journey.
        server.serve_forever()


if __name__ == "__main__":
    with suppress(KeyboardInterrupt):
        main()
