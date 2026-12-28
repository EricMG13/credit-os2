"""Serve a disposable 40E fixture and announce session cookies on a private pipe."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import sys
from collections.abc import Callable
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

from deploy_workflow import credit_snapshot, library_index, update_library
from deploy_workflow.accounts import entitlements, invites, sessions, store
from deploy_workflow.credit_os import library_store
from deploy_workflow.handoff_contract import SIGNAL_AUTHORITY_NOTE
from deploy_workflow.inbox.layout import Layout, ensure_layout
from deploy_workflow.iq import (
    claims,
    doc_versions,
    install,
    publication_authority,
    release,
    theme_claims,
    theme_evidence,
    thesis,
)
from deploy_workflow.iq import store as iq_store
from deploy_workflow.signal import store as signal_store
from deploy_workflow.storage_core.external_authority import AUTHORITY_ENV
from deploy_workflow.storage_core.host_private import open_host_private
from deploy_workflow.storage_core.publications import (
    DealEntitlementDto,
    DelivRevisionDto,
    UserFeatureGrantDto,
)
from react_frontend import admission, deliverables, make_server, routes_notes
from tests.library_fixtures import make_run, rewrite_completion, rewrite_manifest, without_report
from tests.test_iq_40a_publication_authority import ProofKey
from tests.test_pdf_text import _make_pdf, _text_stream

FOLDER, ISSUER = "P40E", "acme"
FILES = ("tranche-a-preliminary.pdf", "tranche-a-executed.pdf")
CLAIM, AUTHOR = "tranche-a-basis", "Proof Author"
PEOPLE = {
    "author": AUTHOR,
    "reader": "Proof Reader",
    "outside": "Outside Reader",
    "admin": "Proof Administrator",
}


def _seal_run(root: Path) -> tuple[Path, str]:
    layout = ensure_layout(root)
    run = make_run(layout.engine, FOLDER, issuer_id=ISSUER, issuer_name="Acme Proof")
    authority: dict[str, object] = {
        "schema": "signal_authority/1",
        "signal_store_id": None,
        "items": [],
    }
    seal = {"signal_authority_schema": "signal_authority/1", "signal_authority": authority}
    for response in run.glob("requests/*/*/*.response.md"):
        sidecar = response.name.removesuffix(".response.md") + SIGNAL_AUTHORITY_NOTE
        response.with_name(sidecar).write_text(json.dumps(authority), encoding="utf-8")
    rewrite_manifest(run, lambda manifest: manifest.update(seal))
    receipt = without_report(run) / "delivery.json"
    raw = json.dumps(json.loads(receipt.read_bytes()) | seal).encode()
    receipt.write_bytes(raw)
    workflow_path = run / "workflow.json"
    workflow = json.loads(workflow_path.read_bytes())
    (run / "inputs").mkdir(exist_ok=True)
    workflow["sources"] = {}
    for name, terms in zip(FILES, ("Preliminary: 340 bps.", "Executed: 385 bps."), strict=True):
        pdf = _make_pdf([_text_stream(terms)])
        pdf_sha = sha256(pdf).hexdigest()
        path = f"inputs/{pdf_sha}"
        (run / path).write_bytes(pdf)
        workflow["sources"][name] = {"path": path, "sha256": pdf_sha}
    workflow_raw = json.dumps(workflow).encode()
    workflow_path.write_bytes(workflow_raw)
    hashes = {"delivery_sha256": sha256(raw).hexdigest()}
    hashes["workflow_sha256"] = sha256(workflow_raw).hexdigest()
    rewrite_completion(run, lambda record: record.update(hashes))
    library = update_library.update_library(layout.engine)
    assert not library.excluded, "Library excluded the proof run"
    digest: str = library_index.report_completion(run)["delivery_manifest_sha256"]
    assert release.run_sources(run, digest) == ()
    return run, digest


def _mint(accounts: Path, now: datetime) -> tuple[dict[str, store.Account], dict[str, str]]:
    actors: dict[str, store.Account] = {}
    cookies: dict[str, str] = {}
    with closing(store.open_db(accounts)) as db:
        for role, name in PEOPLE.items():
            profile = "admin" if role in ("author", "admin") else "analyst"
            email = f"{role}@example.test"
            actor, _ = invites.create_account(
                db, name=name, email=email, profile_type=profile, now=now
            )
            actors[role] = actor
            cookies[role] = sessions.mint_session(db, actor.id, now=now)
    return actors, cookies


def _enable(
    host: sqlite3.Connection, actors: dict[str, store.Account], sha: str, now: datetime
) -> publication_authority.PublicationConfig:
    stamp = store.utc_text(now)
    author, reader, admin = (actors[role].id for role in ("author", "reader", "admin"))
    with store.write_transaction(host):
        sql = """INSERT INTO adm_settings (key, value_json, updated_by, updated_at)
                 VALUES ('iq_note_writes_enabled', 'true', ?, ?)"""
        host.execute(sql, (admin, stamp))
        research_grant = UserFeatureGrantDto(author, "iq_research_notes", True, admin, stamp)
        entitlements.grant_feature(host, research_grant)
        for actor in (author, reader, actors["outside"].id, admin):
            grant = UserFeatureGrantDto(actor, "iq_workspace_preview", True, admin, stamp)
            entitlements.grant_feature(host, grant)
        for actor in (author, reader, admin):
            deal = DealEntitlementDto(ISSUER, actor, "private_read", admin, stamp)
            entitlements.grant_entitlement(host, deal)
    make_key: Callable[[], ProofKey] = ProofKey
    key = make_key()
    base: publication_authority.PublicationConfig = key.config
    config = replace(base, build_sha=sha)
    sign: Callable[..., object] = key.envelope
    activation = sign([author], [author, reader], build_sha=sha)
    publication_authority.record_activation(
        host, activation, actor_id=admin, config=config, now=now
    )
    return config


def _snapshot(private: Path, host: sqlite3.Connection, run: Path, author: int) -> tuple[int, str]:
    state = json.dumps({"analystName": AUTHOR, "thesis": "Maturities remain staggered."})
    # Snapshot revisions bind delivery.json. Document versions bind its source manifest.
    delivery: str = library_index.report_completion(run)["delivery_sha256"]
    identity = (None, ISSUER, FOLDER, delivery, author)
    stamp = store.utc_text(datetime.now(UTC))
    draft = DelivRevisionDto(*identity, "public", "issuer", "draft", 0, 1, None, state, "", stamp)
    snapshot = credit_snapshot.load_run(run, ())
    with store.write_transaction(host):
        saved = entitlements.save_draft(host, draft, base_version=0, analyst_state_json=state)
        html = deliverables.portable_snapshot_bytes(
            snapshot, publication=deliverables.snapshot_publication(saved)
        )
        digest_html = sha256(html).hexdigest()
        deliverables.archive_snapshot_edition(private, digest_html, html)
        edition = entitlements.publish(host, saved, base_version=1, html_sha256=digest_html)
    (private.parent / "credit-snapshot.html").write_bytes(html)
    assert edition.id is not None
    return int(edition.id), digest_html


def _documents(
    layout: Layout, digest: str, stores: doc_versions.Stores, admin: int, now: datetime
) -> list[str]:
    with closing(library_store.open_db(layout.engine / "library", read_only=True)) as db:
        sql = """SELECT document_name, sha256 FROM evidence_documents
                 WHERE run_folder = ? AND source = 'Uploaded'"""
        hashes = {str(name): str(value).lower() for name, value in db.execute(sql, (FOLDER,))}
    assert set(hashes) == set(FILES), "Expected both Uploaded source rows"
    evidence = admission.publication_evidence(layout, None, (layout.root,))
    ids = []
    for index, (name, stage) in enumerate(zip(FILES, ("preliminary", "executed"), strict=True)):
        at = f"2026-11-0{index + 1}T12:00:00+00:00"
        scope = (stage, "TRANCHE-A", stage, at, FOLDER, digest)
        data = doc_versions.VersionInput(
            *scope, hashes[name], name, f"TRANCHE-A {stage} terms", admin, now
        )
        version = doc_versions.register_version(stores, evidence, data)
        assert version["evidence_url"] == f"/report/{FOLDER}#evidence/sources/-/file-{index}"
        ids.append(str(version["doc_id"]))
    return ids


def _prepare_draft(workspace: Path, note_id: int) -> None:
    """Attach fixture evidence to the saved draft created by the browser."""
    root = workspace / "root"
    delivery = library_index.report_completion(Layout(root).runs / FOLDER)["delivery_sha256"]
    with (
        closing(open_host_private(workspace / "host-private", shared_root=root)) as host,
        install.connect(workspace / "accounts" / iq_store.FILE) as iq,
        store.write_transaction(iq),
    ):
        snapshot = entitlements.latest(host, delivery)
        assert snapshot is not None and snapshot.state == "published"
        edition = routes_notes._read_edition(iq, note_id)
        assert edition.note.mnpi_label == snapshot.mnpi_label == "public"
        version = edition.version
        assert version.text and not version.issuers
        sql = """UPDATE research_notes SET snapshot_revision_id = ?, snapshot_html_sha256 = ?
                 WHERE idea_id = ? AND owner_id = ? AND status = 'draft'"""
        linked = iq.execute(sql, (snapshot.id, snapshot.html_sha256, note_id, snapshot.owner_id))
        assert linked.rowcount == 1
        issuers = (snapshot.issuer_id,)
        topics = json.dumps(routes_notes._topic_ids(iq, issuers))
        iq.execute("UPDATE ideas SET topic_ids=?, rev=rev+1 WHERE id=?", (topics, note_id))
        idea = thesis.idea(iq, note_id)
        version_id = routes_notes._append_version(iq, idea, version.text, issuers)
        claim = claims.Accepted(CLAIM, "The preliminary basis is provisional.", snapshot.owner_id)
        row = theme_evidence.ThemeClaim(claim, f"id:{ISSUER}", "credit_view", None, None)
        theme_claims.save(iq, version_id, (row,))
        assert theme_claims.read(iq, version_id) == (row,)
    # Spread capture considers only stories within the saved note version's window.
    _signal(root)


def _signal(root: Path) -> None:
    at = store.utc_text(datetime.now(UTC))
    with closing(signal_store.open_db(root)) as db, db:
        source = """INSERT INTO sources (id, name, kind, url, state, proposed_by, created_at,
                   ai_permitted, shared_excerpt_permitted, ai_epoch, excerpt_epoch)
               VALUES (1, 'Fixture wire', 'news', 'https://proof.invalid/feed', 'approved',
                       'proof', ?, 1, 1, 1, 1)"""
        db.execute(source, (at,))
        issuer = """INSERT INTO issuers (id, name, aliases, library_key, created_by, created_at)
                    VALUES (1, 'Acme Proof', '[]', 'id:acme', 'proof', ?)"""
        db.execute(issuer, (at,))
        sql = """INSERT INTO stories (id, source_id, title, link, link_key, title_key,
                    published_at, fetched_at, summary, fetch_eligible)
                 VALUES (?, 1, ?, ?, ?, ?, ?, ?, ?, 1)"""
        for index, after in enumerate(("385", "400", "365.00"), 1):
            key = str(index)
            link = f"https://proof.invalid/{key}"
            story = (index, f"Spread story {key}", link, key, key, at, at, f"340 -> {after} bps")
            db.execute(sql, story)
            db.execute("INSERT INTO issuer_stories VALUES (1, ?)", (index,))


def _serve(workspace: Path, sha: str, *, held: bool) -> None:
    root, accounts, private, catalog = (
        workspace / name for name in ("root", "accounts", "host-private", "catalog")
    )
    for directory in (root, accounts, private, catalog):
        directory.mkdir(mode=0o700)
    now = datetime.now(UTC)
    authority = workspace / "authority.json"
    record = {
        "authority_revision": "40e",
        "restore_generation": 0,
        "dated_at": now.isoformat(),
        "revoked_grants": [],
    }
    authority.write_text(json.dumps(record), encoding="utf-8")
    os.environ[AUTHORITY_ENV] = str(authority)
    actors, cookies = _mint(accounts, now)
    run, digest = _seal_run(root)
    with closing(open_host_private(private, shared_root=root)) as host:
        config = _enable(host, actors, sha, now)
        link = _snapshot(private, host, run, actors["author"].id)
    with make_server(
        root,
        accounts_dir=accounts,
        host_private_dir=private,
        shared_catalog_dir=catalog,
        sign_in=True,
        environ={},
        publication_config=None if held else config,
    ) as server:
        with (
            closing(open_host_private(private, shared_root=root)) as host,
            install.connect(accounts / iq_store.FILE) as iq,
        ):
            doc_ids = _documents(Layout(root), digest, (iq, host), actors["admin"].id, now)
        announcement = {
            "endpoint": f"http://127.0.0.1:{server.server_address[1]}/",
            "tokens": cookies,
            "actorIds": {role: actor.id for role, actor in actors.items()},
            "docIds": doc_ids,
            "snapshotRevision": link[0],
            "snapshotDigest": link[1],
        }
        print(json.dumps(announcement), flush=True)
        server.serve_forever()


def main() -> None:
    """Accept only a fresh directory and a full candidate SHA."""
    args = sys.argv[1:]
    if len(args) == 3 and args[0] == "--prepare-draft":
        _prepare_draft(Path(args[1]).resolve(strict=True), int(args[2]))
        return
    if len(args) not in (2, 3) or (len(args) == 3 and args[2] != "--held"):
        raise SystemExit("usage: iq-proof-p4-w3-40e-seed.py WORKSPACE SHA [--held]")
    workspace, sha = Path(args[0]).resolve(strict=True), args[1]
    if not workspace.is_dir() or any(workspace.iterdir()):
        raise SystemExit("Use an empty disposable proof workspace")
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise SystemExit("The candidate SHA must be a full lowercase commit SHA")
    _serve(workspace, sha, held=len(args) == 3)


if __name__ == "__main__":
    main()
