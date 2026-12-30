"""Serve the Wave 1 Admin ops proof on loopback with disposable SQLite stores."""

from __future__ import annotations

import argparse
import json
import os
import signal
import stat
import sys
from contextlib import closing
from datetime import UTC, datetime
from hashlib import sha256
from importlib import import_module
from itertools import combinations
from pathlib import Path
from types import FrameType

from deploy_workflow import credit_snapshot_html, update_library
from deploy_workflow.accounts import invites, screens, sessions, store
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import claims_policy, edition_export_html, runtime, thesis
from deploy_workflow.iq.edition_rights import ComponentRights, EditionContent
from deploy_workflow.iq.publication_service import Edition
from deploy_workflow.signal import store as signal_store
from deploy_workflow.storage_core.publications import ResearchNoteDto
from react_frontend import _is_inside, deliverables, make_server, market

FOLDER = "P7-ops"
AUTHOR = "Example Analyst"
THESIS = "The desk will revisit liquidity after final pricing."
EDITION_TEXT = "Maturities fall in 2028."
_COUNTS = {"providerInvocations": 0, "hostNetworkAttempts": 0}


def _interrupt(_signum: int, _frame: FrameType | None) -> None:
    raise KeyboardInterrupt


def _loopback_only(event: str, args: tuple[object, ...]) -> None:
    """Refuse non-loopback network calls before they leave the fixture host."""
    if event in {"socket.bind", "socket.connect", "socket.sendto"}:
        address = args[1]
        if isinstance(address, tuple) and address[0] in ("127.0.0.1", "::1"):
            return
    elif event in {"socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr"}:
        if args[0] in (None, "127.0.0.1", "::1"):
            return
    else:
        return
    _COUNTS["hostNetworkAttempts"] += 1
    raise PermissionError("Non-loopback network operation in the Admin proof")


def _refuse_provider(_request: runtime.ClientRequest) -> runtime.IqClient:
    _COUNTS["providerInvocations"] += 1
    raise RuntimeError("Provider invocation in the Admin proof")


def _prepare(folders: tuple[Path, ...]) -> None:
    if any(a.is_relative_to(b) or b.is_relative_to(a) for a, b in combinations(folders, 2)):
        raise ValueError("The proof needs disjoint store directories")
    for folder in folders:
        if folder.exists() and (not folder.is_dir() or any(folder.iterdir())):
            raise ValueError("The proof requires empty store directories")
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if any(_is_inside(a, b) or _is_inside(b, a) for a, b in combinations(folders, 2)):
        raise ValueError("The proof store directories alias each other")


def _accounts(directory: Path, now: datetime) -> dict[str, str]:
    tokens: dict[str, str] = {}
    with closing(store.open_db(directory)) as db:
        for role in ("admin", "analyst", "reader"):
            account, _ = invites.create_account(
                db,
                name=f"Example {role.title()}",
                email=f"{role}@example.org",
                profile_type=role,
                now=now,
            )
            tokens[role] = sessions.mint_session(db, account.id, now=now)
            if role == "analyst":
                screens.Store(directory).create(
                    account.id,
                    admin=False,
                    record={"name": "Example screen", "view": "grid", "columns": ["issuer"]},
                    now=now,
                )
    return tokens


def _snapshot(layout: Layout, target: Path, at: str) -> None:
    fixtures = import_module("tests.library_fixtures")
    fixtures.make_run(
        layout.engine,
        FOLDER,
        issuer_id="XP",
        issuer_name="Example P",
        as_of="2025-09-30",
        report_page=False,
    )
    published = update_library.update_library(layout.engine)
    if published.excluded or [row["id"] for row in published.runs] != [FOLDER]:
        raise ValueError("The proof run did not reach library.db")
    run = deliverables.load_snapshot_run(layout, FOLDER, None, include_references=False)
    publication = credit_snapshot_html.SnapshotPublication(1, AUTHOR, at, {"thesis": THESIS})
    with target.open("xb") as output:
        output.write(deliverables.portable_snapshot_bytes(run, publication=publication))


def _edition(target: Path, at: str) -> None:
    note = ResearchNoteDto(
        idea_id=1,
        note_kind="note",
        mnpi_label="public",
        owner_id=1,
        status="published",
        supersedes_id=None,
        cos_default=False,
        web_lock_reason=None,
        snapshot_revision_id=None,
        snapshot_html_sha256=None,
        created_at=at,
        updated_at=at,
    )
    edition = Edition(
        note,
        thesis.Idea(1, 1, "Credit outlook", (), "published", 1, at, at),
        thesis.ThesisVersion(1, 1, 1, EDITION_TEXT, (), at),
    )
    content = EditionContent(
        text=EDITION_TEXT, claims=[], entries=[], authorLabel=AUTHOR, pins=[], omittedOperations=[]
    )
    rights = ComponentRights(
        display=True, process=True, quote=True, redistribute=True, export=True, components=[]
    )
    trace = {
        "published_at": at,
        "eligible_rows_only": False,
        "policy_digest": claims_policy.SHIPPED_V2.policy_digest,
        "content_digest": sha256(EDITION_TEXT.encode()).hexdigest(),
    }
    with target.open("x", encoding="utf-8") as output:
        output.write(edition_export_html.render(edition, content, trace, rights).html)


def _serve(args: argparse.Namespace) -> None:
    mode = os.fstat(3).st_mode
    if not (stat.S_ISFIFO(mode) or stat.S_ISSOCK(mode)):
        raise RuntimeError("The Admin ops seed requires a session pipe on fd 3")
    root, accounts, private, catalog = (
        Path(folder).resolve()
        for folder in (args.root, args.accounts_dir, args.host_private_dir, args.shared_catalog_dir)
    )
    _prepare((root, accounts, private, catalog))
    now = datetime.now(UTC)
    snapshot_html: Path = args.snapshot_html.absolute()
    edition_html = snapshot_html.with_name("edition.html")
    _snapshot(Layout(root), snapshot_html, now.isoformat())
    _edition(edition_html, now.isoformat())
    tokens = _accounts(accounts, now)
    signal_store.open_db(root).close()
    market.Desk(root).configure(market.Options("", enabled=False))

    # Startup opens the remaining stores with their normal schema and migration code.
    with make_server(
        root,
        port=0,
        environ={},
        sign_in=True,
        accounts_dir=accounts,
        host_private_dir=private,
        shared_catalog_dir=catalog,
        iq_client_factory=_refuse_provider,
    ) as server:
        with os.fdopen(3, "w", encoding="utf-8") as stream:
            stream.write(json.dumps(tokens) + "\n")
        ready = {
            "endpoint": f"http://127.0.0.1:{server.server_address[1]}/",
            "folder": FOLDER,
            "snapshot_html": str(snapshot_html),
            "edition_html": str(edition_html),
        }
        print(json.dumps(ready), flush=True)
        server.serve_forever()


def main() -> None:
    """Serve only HTTP. Do not start the scheduler or Signal feed loop."""
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in (
        "--root",
        "--accounts-dir",
        "--host-private-dir",
        "--shared-catalog-dir",
        "--snapshot-html",
    ):
        parser.add_argument(flag, type=Path, required=True)
    args = parser.parse_args()
    sys.addaudithook(_loopback_only)
    signal.signal(signal.SIGTERM, _interrupt)
    signal.signal(signal.SIGINT, _interrupt)
    try:
        _serve(args)
    except KeyboardInterrupt:
        print(json.dumps(_COUNTS), flush=True)


if __name__ == "__main__":
    main()
