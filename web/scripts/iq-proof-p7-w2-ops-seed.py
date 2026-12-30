"""Serve the Wave 2 Admin Ops proof with nine disposable stores on loopback."""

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
from hashlib import sha256
from itertools import combinations
from pathlib import Path
from typing import NamedTuple

from deploy_workflow.accounts import invites, sessions, store
from deploy_workflow.accounts.screens import Store as ScreenStore
from deploy_workflow.accounts.watchlists import WatchlistStore
from deploy_workflow.credit_os import library_store
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import runtime
from deploy_workflow.signal import store as signal_store
from deploy_workflow.storage_core.external_authority import AUTHORITY_ENV
from deploy_workflow.storage_core.host_private import HOST_PRIVATE_FILE, open_host_private
from deploy_workflow.storage_core.shared_catalog import open_shared_catalog
from react_frontend import _is_inside, make_server, market

REVISION = "AR-W2-PROOF"
GENERATION = 7
EDITION_ID = "rev-p7-w2-edition-01"
_COUNTS = {"providerInvocations": 0, "hostNetworkAttempts": 0}


class Zones(NamedTuple):
    root: Path
    accounts: Path
    private: Path
    catalog: Path


def _loopback_only(event: str, args: tuple[object, ...]) -> None:
    """Refuse non-loopback network calls before they leave the fixture host."""
    if event in {"socket.bind", "socket.connect", "socket.sendmsg", "socket.sendto"}:
        address = args[1]
    elif event == "socket.getnameinfo":
        address = args[0]
    elif event in {"socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr"}:
        address = args
    else:
        return
    if isinstance(address, tuple) and address and address[0] in (None, "127.0.0.1", "::1"):
        return
    _COUNTS["hostNetworkAttempts"] += 1
    raise PermissionError("Non-loopback network operation in the Admin Ops proof")


def _refuse_provider(_request: runtime.ClientRequest) -> runtime.IqClient:
    _COUNTS["providerInvocations"] += 1
    raise RuntimeError("Provider invocation in the Admin Ops proof")


def _prepare(zones: Zones, authority_file: Path, tokens_file: Path) -> None:
    if authority_file.resolve() == tokens_file.resolve():
        raise ValueError("The authority and session files must be distinct")
    resolved = tuple(folder.resolve() for folder in zones)
    if any(a.is_relative_to(b) or b.is_relative_to(a) for a, b in combinations(resolved, 2)):
        raise ValueError("The proof needs disjoint store directories")
    for folder in zones:
        if folder.is_symlink() or (folder.exists() and not folder.is_dir()):
            raise ValueError("The proof needs real store directories")
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        if stat.S_IMODE(folder.stat().st_mode) != 0o700 or any(folder.iterdir()):
            raise ValueError("The proof needs empty 0700 store directories")
    if any(_is_inside(a, b) or _is_inside(b, a) for a, b in combinations(zones, 2)):
        raise ValueError("The proof store directories alias each other")
    for file in (authority_file, tokens_file):
        if file.exists(follow_symlinks=False) or any(_is_inside(file, folder) for folder in zones):
            raise ValueError("The proof files must be new and outside the store directories")


def _write_private_json(path: Path, value: object) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as output:
        os.fchmod(output.fileno(), 0o600)
        json.dump(value, output)


def _seed_pending_watchlist(accounts: Path, actor: int, at: str) -> None:
    sql = """INSERT INTO watchlists (id, owner, name, kind, items, shared, desk_default,
             preset, created_at, updated_at, pending_marker)
             VALUES ('proof-watchlist', ?, 'Proof watchlist', 'issuers', '[]', 0, 0, 0, ?, ?, ?)"""
    with closing(sqlite3.connect(accounts / "watchlists.db")) as db, db:
        db.execute(sql, (actor, at, at, "proof-pending-marker"))


def _seed_accounts(accounts: Path, now: datetime) -> dict[str, str]:
    tokens: dict[str, str] = {}
    with closing(store.open_db(accounts)) as db:
        WatchlistStore(accounts)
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
                ScreenStore(accounts).listing(account.id)
                _seed_pending_watchlist(accounts, account.id, now.isoformat())
    return tokens


def _seed_stores(zones: Zones, now: datetime) -> None:
    html = b"<!doctype html><title>P7 W2 Edition</title>"
    digest = sha256(html).hexdigest()
    editions = zones.private / "editions"
    editions.mkdir(mode=0o700)
    with (editions / f"{digest}.html").open("xb") as output:
        output.write(html)
    run_digest = sha256(b"p7-w2-proof-run").hexdigest()
    sql = """INSERT INTO deliv_revisions VALUES (?, 'p7-w2-issuer', 'p7-w2-proof-run', ?,
             1, 'public', '', 'published', 0, 1, NULL, '{}', ?, ?)"""
    with closing(open_host_private(zones.private, shared_root=zones.root)) as host, host:
        host.execute("INSERT INTO host_restore_state VALUES (1, ?, ?)", (GENERATION, REVISION))
        host.execute(sql, (EDITION_ID, run_digest, digest, now.isoformat()))
    (zones.private / "backups").mkdir(mode=0o700)
    open_shared_catalog(zones.catalog).close()
    signal_store.open_db(zones.root).close()
    library_store.open_db(Layout(zones.root).engine / "library", create=True).close()
    desk = market.Desk(zones.root)
    desk.configure(market.Options("", enabled=False))
    desk._connect().close()


def _host_pins(private: Path) -> list[tuple[object, ...]]:
    url = (private / HOST_PRIVATE_FILE).as_uri() + "?mode=ro"
    sql = "SELECT generation, authority_revision FROM host_restore_state"
    with closing(sqlite3.connect(url, uri=True)) as db:
        return db.execute(sql).fetchall()


def _serve(zones: Zones, authority_file: Path, tokens_file: Path) -> None:
    _prepare(zones, authority_file, tokens_file)
    now = datetime.now(UTC)
    _write_private_json(
        authority_file,
        {
            "authority_revision": REVISION,
            "restore_generation": GENERATION,
            "dated_at": now.isoformat(),
            "revoked_grants": [],
            "reconciliation_complete": True,
        },
    )
    os.environ[AUTHORITY_ENV] = str(authority_file)
    tokens = _seed_accounts(zones.accounts, now)
    _seed_stores(zones, now)
    initial_authority_bytes = authority_file.read_bytes()
    initial_host_pins = [(GENERATION, REVISION)]
    with make_server(
        zones.root,
        port=0,
        environ={},
        sign_in=True,
        accounts_dir=zones.accounts,
        host_private_dir=zones.private,
        shared_catalog_dir=zones.catalog,
        iq_client_factory=_refuse_provider,
    ) as server:
        if _host_pins(zones.private) != initial_host_pins:
            raise ValueError("Unexpected initial host restore pins")
        _write_private_json(tokens_file, tokens)
        ready = {
            "baseUrl": f"http://127.0.0.1:{server.server_address[1]}/",
            "authorityPath": str(authority_file),
            "authorityRevision": REVISION,
            "authoritySha256": sha256(initial_authority_bytes).hexdigest(),
            "editionId": EDITION_ID,
        }
        print(json.dumps(ready), flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    authority_unchanged = authority_file.read_bytes() == initial_authority_bytes
    pins_unchanged = _host_pins(zones.private) == initial_host_pins
    report = {
        **_COUNTS,
        "liveAuthorityUnchanged": authority_unchanged,
        "liveHostPinsUnchanged": pins_unchanged,
    }
    print(json.dumps(report), flush=True)
    if not (authority_unchanged and pins_unchanged) or any(_COUNTS.values()):
        raise RuntimeError("Admin Ops proof isolation check failed")


def main() -> None:
    """Start the real HTTP server without starting the scheduler or Signal feed loop."""
    parser = argparse.ArgumentParser(description=__doc__)
    store_flags = ("root", "accounts-dir", "host-private-dir", "shared-catalog-dir")
    for flag in (*store_flags, "authority-file", "tokens-file"):
        parser.add_argument(f"--{flag}", type=lambda value: Path(value).absolute(), required=True)
    args = parser.parse_args()
    os.umask(0o077)
    sys.addaudithook(_loopback_only)
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    zones = Zones(args.root, args.accounts_dir, args.host_private_dir, args.shared_catalog_dir)
    _serve(zones, args.authority_file, args.tokens_file)


if __name__ == "__main__":
    main()
