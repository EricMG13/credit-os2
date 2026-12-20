"""Serve a throwaway signed-in IQ 1b proof fixture over loopback."""

from __future__ import annotations

import argparse
import json
import os
import signal
import threading
from contextlib import closing, suppress
from datetime import UTC, datetime
from pathlib import Path
from types import FrameType

from deploy_workflow.accounts import invites, sessions, store
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import chat, drafts, holds, install, memory, outbound
from deploy_workflow.iq import store as iq_store
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.run_start import service
from proof import iq_scripted_runtime, iq_seed
from react_frontend import _is_inside, make_server


def _interrupt(_signum: int, _frame: FrameType | None) -> None:
    raise KeyboardInterrupt


def _mint_admin(accounts_dir: Path, now: datetime) -> tuple[int, str]:
    with closing(store.open_db(accounts_dir)) as db:
        account, _ = invites.create_account(
            db, name="Example Admin", email="admin@example.org", profile_type="admin", now=now
        )
        token = sessions.mint_session(db, account.id, now=now)
    return account.id, token


def _seed_1b(accounts_dir: Path, admin_id: int, now: datetime) -> str:
    with ChatStore(accounts_dir).write() as db:
        created = chat.new_session(
            db, admin_id, holds.DEFAULT_MODEL, context_bytes=0, label="public", now=now
        )
    writer = memory.PageWriter(admin_id)
    policy = outbound.Policy(outbound.Guard(), None)
    allowed_q = outbound.Query(
        "web_search", "web_search", "Example P leverage guidance", None, None
    )
    refused_q = outbound.unknown_query("outside_tool", {})
    blobs = accounts_dir / "draft_blobs"
    priv = "Internal desk threshold note on Example P."
    t1, t2 = outbound.Turn(created.id, None, "q-1"), outbound.Turn(created.id, None, "q-2")
    d1 = drafts.NewDraft("credit-memo.md", b"MODEL_DRAFT_SECRET_BYTES", "model")
    d2 = drafts.NewDraft("leverage-table.csv", b"SANDBOX_DRAFT_SECRET_BYTES", "sandbox")
    with install.connect(accounts_dir / iq_store.FILE) as db:
        memory.add(db, writer, "Example P covenants tighten above 4.5x net leverage.", now=now)
        memory.add(db, writer, priv, now=now, label="private")
        outbound.authorise(db, t1, allowed_q, now=now, policy=policy)
        with suppress(outbound.OutboundRefused):
            # Expected: outbound.authorise commits the refused row before raising.
            outbound.authorise(db, t2, refused_q, now=now, policy=policy)
        place = drafts.Place(db, lambda sid: blobs / sid, outbound.Turn(created.id, None, "d-1"))
        drafts.write(place, d1, now=now)
        drafts.write(place, d2, now=now)
    return created.id


def _serve(root: Path, accounts: Path, web: Path | None, port: int, admin: tuple[int, str]) -> None:
    admin_id, token = admin
    for prefix in ("OPENAI", "ANTHROPIC", "OPENROUTER"):
        os.environ.pop(f"{prefix}_API_KEY", None)
    for suffix in ("USE_GH_LOGIN", "GITHUB_TOKEN"):
        os.environ.pop(f"COPILOT_{suffix}", None)
    factory = iq_scripted_runtime.factory(lambda _text: iq_scripted_runtime.Script([]))
    with make_server(
        root,
        web=web,
        port=port,
        environ={},
        sign_in=True,
        accounts_dir=accounts,
        iq_client_factory=factory,
    ) as server:
        session_id = _seed_1b(accounts, admin_id, datetime.now(UTC))
        endpoint = f"http://127.0.0.1:{server.server_address[1]}/"
        worker = threading.Thread(target=server.serve_forever)
        worker.start()
        try:
            data = {"endpoint": endpoint, "token": token, "sessionId": session_id}
            print(json.dumps(data), flush=True)
            service._loop(server.scheduler)
        finally:
            server.shutdown()
            worker.join()


def main() -> None:
    """Start the loopback IQ 1b proof server and emit connection details."""
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("--root", "--accounts-dir"):
        parser.add_argument(flag, type=Path, required=True)
    parser.add_argument("--web", type=Path)
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args()
    root, accounts = args.root.resolve(), args.accounts_dir.resolve()
    for folder in (root, accounts):
        if folder.exists() and (not folder.is_dir() or any(folder.iterdir())):
            parser.error("IQ 1b proof requires an empty run root and account folder")
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not 0 <= args.port <= 65535 or _is_inside(accounts, root) or _is_inside(root, accounts):
        parser.error("invalid port or overlapping root/accounts directories")
    signal.signal(signal.SIGTERM, _interrupt)
    try:
        iq_seed.publish(Layout(root), "base")
        _serve(root, accounts, args.web, args.port, _mint_admin(accounts, datetime.now(UTC)))
    except KeyboardInterrupt:
        return


if __name__ == "__main__":
    main()
