"""Serve a throwaway signed-in IQ fixture over loopback."""

from __future__ import annotations

import argparse
import json
import os
import signal
import sqlite3
import threading
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from types import FrameType

from deploy_workflow.accounts import sessions, store
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.run_start import service
from proof import iq_seed
from react_frontend import _is_inside, make_server

_MARKER = ".iq-proof-root"
_ACCOUNTS = (
    ("a", "Analyst", "A", "analyst"),
    ("b", "Analyst", "B", "analyst"),
    ("reader", "Example", "Reader", "reader"),
    ("admin", "Example", "Admin", "admin"),
)


def _empty(path: Path) -> bool:
    return not path.exists() or (path.is_dir() and not any(path.iterdir()))


def _mint(accounts_dir: Path) -> dict[str, str]:
    now = datetime.now(UTC)
    tokens = {}
    with closing(store.open_db(accounts_dir)) as db:
        for label, first, last, role in _ACCOUNTS:
            account = store.register_reader(
                db,
                tenant_id="iq-proof",
                object_id=label,
                name=f"{first} {last}",
                email=f"{label}@example.org",
                given_name=first,
                family_name=last,
                now=now,
            )
            store.set_profile_type(db, account.id, role)
            tokens[label] = sessions.mint_session(db, account.id, now=now)
    return tokens


def _refused_store(accounts_dir: Path) -> None:
    path = accounts_dir / "iq.db"
    path.touch(mode=0o600, exist_ok=False)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE foreign_store (id INTEGER PRIMARY KEY)")


def _interrupt(_signum: int, _frame: FrameType | None) -> None:
    raise KeyboardInterrupt


def _prepare(
    root: Path, accounts_dir: Path, scenario: str, *, refused_store: bool
) -> dict[str, object]:
    layout = Layout(root)
    runs = [item.row["folder"] for item in iq_seed.runs(scenario)]
    (root / _MARKER).touch(mode=0o600, exist_ok=False)
    iq_seed.publish(layout, scenario)
    tokens = _mint(accounts_dir)
    if refused_store:
        _refused_store(accounts_dir)
    return {"tokens": tokens, "runs": runs}


def _serve(
    root: Path, accounts_dir: Path, web: Path | None, port: int, announcement: dict[str, object]
) -> None:
    for key in (
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "OPENROUTER_API_KEY",
        "COPILOT_USE_GH_LOGIN",
    ):
        os.environ.pop(key, None)
    # The synthetic launcher installs its own dummy token. Remove any inherited token here.
    os.environ.pop("COPILOT_GITHUB_TOKEN", None)
    with make_server(
        root, web=web, port=port, environ={}, sign_in=True, accounts_dir=accounts_dir
    ) as server:
        endpoint = f"http://127.0.0.1:{server.server_address[1]}/"
        worker = threading.Thread(target=server.serve_forever)
        worker.start()
        try:
            print(json.dumps({"endpoint": endpoint, **announcement}), flush=True)
            service._loop(server.scheduler)
        finally:
            server.shutdown()
            worker.join()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--accounts-dir", type=Path)
    parser.add_argument("--web", type=Path)
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--refused-store", action="store_true")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--scenario")
    mode.add_argument("--republish")
    args = parser.parse_args()

    root = args.root.resolve()
    if args.republish is not None:
        marker = root / _MARKER
        if not marker.is_file() or marker.is_symlink():
            parser.error("--republish requires an IQ proof root")
        iq_seed.publish(Layout(root), args.republish)
        return

    if args.accounts_dir is None:
        parser.error("--accounts-dir is required when serving")
    accounts = args.accounts_dir.resolve()
    if not _empty(root) or not _empty(accounts):
        parser.error("IQ proof requires an empty run root and account folder")
    if not 0 <= args.port <= 65535:
        parser.error("--port must be from 0 to 65535")

    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    accounts.mkdir(mode=0o700, parents=True, exist_ok=True)
    if _is_inside(accounts, root) or _is_inside(root, accounts):
        parser.error("the proof run root and account folder must be separate")
    try:
        (accounts / ".iq-proof-accounts").touch(mode=0o600, exist_ok=False)
    except FileExistsError:
        parser.error("the IQ proof account folder is already claimed")

    signal.signal(signal.SIGTERM, _interrupt)
    try:
        announcement = _prepare(root, accounts, args.scenario, refused_store=args.refused_store)
        _serve(root, accounts, args.web, args.port, announcement)
    except KeyboardInterrupt:
        return


if __name__ == "__main__":
    main()
