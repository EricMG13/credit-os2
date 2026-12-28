"""Serve a disposable, signed-in Research Notes proof fixture on loopback."""

from __future__ import annotations

import argparse
import json
import os
import signal
from contextlib import closing, suppress
from datetime import UTC, datetime
from itertools import combinations
from pathlib import Path
from types import FrameType
from typing import NamedTuple

from deploy_workflow.accounts import invites, sessions, store
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import chat, files, holds, install, notes
from deploy_workflow.iq import store as iq_store
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.storage_core.host_private import open_host_private
from proof import iq_scripted_runtime, iq_seed
from react_frontend import _is_inside, make_server, routes_notes


class _Folders(NamedTuple):
    root: Path
    accounts: Path
    private: Path
    catalog: Path


def _interrupt(_signum: int, _frame: FrameType | None) -> None:
    raise KeyboardInterrupt


def _mint_accounts(accounts: Path) -> tuple[store.Account, dict[str, str]]:
    now = datetime.now(UTC)
    with closing(store.open_db(accounts)) as db:
        admin, _ = invites.create_account(
            db, name="Example Admin", email="admin@example.org", profile_type="admin", now=now
        )
        other, _ = invites.create_account(
            db, name="Analyst B", email="other@example.org", profile_type="analyst", now=now
        )
        return admin, {
            "admin": sessions.mint_session(db, admin.id, now=now),
            "other": sessions.mint_session(db, other.id, now=now),
        }


def _seed_notes(folders: _Folders, admin: store.Account) -> dict[str, int]:
    fixtures = (
        ("draftNoteId", "PrimaryCo Liquidity Review", "Leverage at 4.2x; targets ~3.5x by 2028."),
        ("pubNoteId", "Published Sector View", "Covenant headroom remains adequate at 3.8x."),
        ("privateNoteId", "Private Liquidity Review", "The desk is reviewing liquidity."),
    )
    ids: dict[str, int] = {}
    with (
        install.connect(folders.accounts / iq_store.FILE) as iq,
        closing(open_host_private(folders.private, shared_root=folders.root)) as host,
    ):
        for key, title, text in fixtures:
            label = "private" if key == "privateNoteId" else "public"
            status, edition = routes_notes.handle_notes_create_post(
                admin,
                stores=routes_notes.NoteStores(iq, host),
                payload={"title": title, "text": text, "mnpi_label": label, "issuer_id": "xp"},
            )
            note_id = edition["id"]
            if status != 201 or type(note_id) is not int:
                raise RuntimeError("The proof note was not created.")
            ids[key] = note_id
        # Seed published history while leaving the shipped publication policy untouched.
        with store.write_transaction(iq):
            stamp = store.utc_text(datetime.now(UTC))
            for key in ("pubNoteId", "privateNoteId"):
                notes._set_status(iq, ids[key], "published", stamp)
    return ids


def _seed_sessions(accounts: Path, owner: int, private_note: int) -> dict[str, str]:
    chats = ChatStore(accounts)
    now = datetime.now(UTC)
    with chats.write() as db:
        public = chat.new_session(db, owner, holds.DEFAULT_MODEL, context_bytes=0, now=now)
        locked = chat.new_session(
            db, owner, holds.DEFAULT_MODEL, context_bytes=0, label="private", now=now
        )
        db.execute("UPDATE sessions SET idea_id = ? WHERE id = ?", (private_note, locked.id))
    # Persist a real attachment and its classifier result through the domain writer.
    files.attach(
        chats,
        accounts,
        locked.id,
        rev=locked.rev,
        name="desk-note.txt",
        data=b"CONFIDENTIAL MNPI\nSynthetic desk material for the Research Notes proof.",
        mark="private",
        replaces=None,
        accept_private=False,
        now=now,
    )
    return {"publicSessionId": public.id, "lockedSessionId": locked.id}


def _serve(folders: _Folders, web: Path | None, port: int) -> None:
    admin, tokens = _mint_accounts(folders.accounts)
    scripted_factory = iq_scripted_runtime.factory(lambda _text: iq_scripted_runtime.Script([]))
    with make_server(
        folders.root,
        web=web,
        port=port,
        environ={},
        sign_in=True,
        accounts_dir=folders.accounts,
        host_private_dir=folders.private,
        shared_catalog_dir=folders.catalog,
        iq_client_factory=scripted_factory,
    ) as server:
        ids = _seed_notes(folders, admin)
        data = {
            "endpoint": f"http://127.0.0.1:{server.server_address[1]}/",
            "tokens": tokens,
            **ids,
            **_seed_sessions(folders.accounts, admin.id, ids["privateNoteId"]),
        }
        print(json.dumps(data), flush=True)
        server.serve_forever()


def main() -> None:
    """Create the proof fixture and announce the loopback server to its browser driver."""
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("--root", "--accounts-dir", "--host-private-dir", "--shared-catalog-dir"):
        parser.add_argument(flag, type=Path, required=True)
    parser.add_argument("--web", type=Path)
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args()
    folders = _Folders(
        args.root.resolve(),
        args.accounts_dir.resolve(),
        args.host_private_dir.resolve(),
        args.shared_catalog_dir.resolve(),
    )
    if not 0 <= args.port <= 65535:
        parser.error("--port must be from 0 to 65535")
    if any(a.is_relative_to(b) or b.is_relative_to(a) for a, b in combinations(folders, 2)):
        parser.error("Proof directories must be separate and non-overlapping")
    for folder in folders:
        if folder.exists() and (not folder.is_dir() or any(folder.iterdir())):
            parser.error("Proof directories must be empty")
    for folder in folders:
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if any(_is_inside(a, b) or _is_inside(b, a) for a, b in combinations(folders, 2)):
        parser.error("Proof directories resolve to overlapping locations")
    for key in tuple(os.environ):
        if key.endswith("_API_KEY") or key in {"COPILOT_USE_GH_LOGIN", "COPILOT_GITHUB_TOKEN"}:
            os.environ.pop(key, None)
    signal.signal(signal.SIGTERM, _interrupt)
    with suppress(KeyboardInterrupt):
        iq_seed.publish(Layout(folders.root), "base")
        _serve(folders, args.web, args.port)


if __name__ == "__main__":
    main()
