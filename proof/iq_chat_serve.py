"""Serve a throwaway signed-in IQ chat fixture with the scripted runtime."""

from __future__ import annotations

import argparse
import json
import logging
import os
import signal
import sys
import threading
from collections.abc import Callable, Mapping, Sequence
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from itertools import count
from pathlib import Path
from types import FrameType
from typing import TextIO

from deploy_workflow.accounts import invites, sessions, store
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import chat, holds
from deploy_workflow.iq import runtime as iq_runtime
from deploy_workflow.iq import store as iq_store
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.runtime import ClientFactory, ClientRequest, IqClient
from deploy_workflow.iq.spend import Sent, Spend, Usage
from deploy_workflow.model.copilot_adapter import ClientOptions
from proof import iq_scripted_runtime as scripted
from proof import iq_seed
from react_frontend import _is_inside, make_server

_LOG = logging.getLogger(__name__)
_MARKER = ".iq-chat-proof-root"
_ACCOUNTS_MARKER = ".iq-proof-accounts"
_TEST_PRICE = Decimal("1.00")
_NANO_PER_USD = 100_000_000_000
_MAX_HOLD_SEED = Decimal("16.00")
_JOURNEYS = ("1a-1", "1a-2", "1a-5", "1a-10", "1a-7")
_ACCOUNTS = (
    ("admin", "Example", "Admin", "admin"),
    ("admin2", "Second", "Admin", "admin"),
    ("a", "Analyst", "A", "analyst"),
)
_CLEAR_ENV_KEYS = (
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "OPENROUTER_API_KEY",
    "COPILOT_USE_GH_LOGIN",
    "COPILOT_GITHUB_TOKEN",
)


@dataclass(frozen=True)
class _ServeConfig:
    root: Path
    accounts_dir: Path
    web: Path | None
    port: int
    journey: str
    tokens: dict[str, str]


def _test_price(config: str) -> Decimal:
    del config
    return _TEST_PRICE


def _scripted_check_live(
    config_id: str,
    environ: Mapping[str, str],
    home: Path,
    *,
    ruling: Path = iq_runtime.IQ_RULING,
    rulings_root: Path | None = None,
) -> ClientOptions:
    del config_id, ruling, rulings_root
    return ClientOptions("scripted", "scripted", str(home), dict(environ))


def _empty(path: Path) -> bool:
    if path.is_symlink():
        return False
    return not path.exists() or (path.is_dir() and not any(path.iterdir()))


def _interrupt(_signum: int, _frame: FrameType | None) -> None:
    raise KeyboardInterrupt


def _mint_accounts(accounts_dir: Path) -> tuple[dict[str, str], int]:
    now = datetime.now(UTC)
    tokens: dict[str, str] = {}
    admin_id: int | None = None
    with closing(store.open_db(accounts_dir)) as db:
        for label, first, last, role in _ACCOUNTS:
            account, _ = invites.create_account(
                db, name=f"{first} {last}", email=f"{label}@example.org", profile_type=role, now=now
            )
            tokens[label] = sessions.mint_session(db, account.id, now=now)
            if label == "admin":
                admin_id = account.id
    if admin_id is None:
        raise RuntimeError("Primary IQ chat proof admin account was not created.")
    return tokens, admin_id


def _seed_spending(accounts_dir: Path, admin_id: int, journey: str) -> None:
    now = datetime.now(UTC)
    limit = Decimal("100.00")
    remaining = Decimal("90.00") if journey == "1a-2" else Decimal(0)
    iq_store.Store(accounts_dir)
    spend = Spend(call=_test_price)
    with ChatStore(accounts_dir).write() as db:
        spend.set_budget(db, admin_id, limit, holds.DEFAULT_MODEL, actor_id=admin_id, now=now)
        idx = 0
        while remaining > Decimal(0):
            chunk = min(remaining, _MAX_HOLD_SEED)
            sess = chat.new_session(db, admin_id, holds.DEFAULT_MODEL, context_bytes=100, now=now)
            sent = spend.send(
                db,
                sess,
                rev=sess.rev,
                text="prior",
                pins=(),
                private_pick=False,
                accept_private=False,
                seat_tokens=None,
                now=now,
            )
            if not isinstance(sent, Sent):
                raise RuntimeError("Unable to seed prior IQ chat spending.")
            gen = chat.acquire_generation(db, sent.answer.id)
            if gen is None or not chat.begin_send(db, sent.answer.id, gen, holds.CAP, now=now):
                raise RuntimeError("Unable to authorise seeded IQ chat turn.")
            usage = Usage(f"seed-{idx}", chunk, int(chunk * _NANO_PER_USD), 10, 10, "stop")
            spend.record_usage(db, sess.id, usage, generation=gen, now=now)
            spend.finish(db, sent.answer.id, "complete", now=now)
            remaining -= chunk
            idx += 1


def _script_selector() -> Callable[[str], scripted.Script]:
    request_ids = count(1)
    lock = threading.Lock()
    presets: dict[str, tuple[list[scripted.Step], int]] = {
        "What is a covenant?": (
            [
                scripted.Delta("A covenant is a promise "),
                scripted.Delta("in a credit agreement "),
                scripted.Delta("that sets borrower terms."),
            ],
            100_000_000_000,
        ),
        "over the hold": ([scripted.Delta("This answer exceeded the hold.")], 1_750_000_000_000),
        "slow": (
            [scripted.Delta("Partial "), scripted.Barrier("slow"), scripted.Delta("answer.")],
            100_000_000_000,
        ),
    }

    def select(text: str) -> scripted.Script:
        if text == "":
            return scripted.Script([])
        with lock:
            req_id = f"r-{next(request_ids)}"
        steps, nano = presets.get(text, ([scripted.Delta("Scripted answer.")], 100_000_000_000))
        return scripted.Script([*steps, scripted.Charge(req_id, nano), scripted.Idle()])

    return select


def _tracked_factory(
    scripts: Callable[[str], scripted.Script],
) -> tuple[ClientFactory, Callable[[str], None]]:
    inner = scripted.factory(scripts)
    lock = threading.Lock()
    clients: list[scripted.ScriptedClient] = []
    released: set[str] = set()

    def make(request: ClientRequest) -> IqClient:
        client = inner(request)
        with lock:
            if isinstance(client, scripted.ScriptedClient):
                clients.append(client)
                for name in released:
                    client.release(name)
        return client

    def release(name: str) -> None:
        with lock:
            released.add(name)
            targets = tuple(clients)
        for client in targets:
            client.release(name)

    return make, release


def _watch_stdin(stdin: TextIO, release: Callable[[str], None]) -> None:
    try:
        while line := stdin.readline():
            parts = line.strip().split(None, 1)
            if len(parts) == 2 and parts[0] == "release":
                release(parts[1])
    except (OSError, ValueError) as error:
        # Stdin may close or be unreadable in capture harnesses; log category only and exit cleanly.
        _LOG.warning("IQ chat proof stdin reader stopped (%s).", type(error).__name__)


def _prepare(root: Path, accounts: Path, journey: str) -> dict[str, str]:
    (root / _MARKER).touch(mode=0o600, exist_ok=False)
    iq_seed.publish(Layout(root), "base")
    tokens, admin_id = _mint_accounts(accounts)
    _seed_spending(accounts, admin_id, journey)
    return tokens


def _serve(config: _ServeConfig, stdin: TextIO) -> None:
    for key in _CLEAR_ENV_KEYS:
        os.environ.pop(key, None)
    factory, release = _tracked_factory(_script_selector())
    previous_call = holds.worst_case_call
    original_check_live = iq_runtime.check_live
    holds.worst_case_call = _test_price
    iq_runtime.check_live = _scripted_check_live
    try:
        with make_server(
            config.root,
            web=config.web,
            port=config.port,
            environ={},
            sign_in=True,
            accounts_dir=config.accounts_dir,
            iq_client_factory=factory,
        ) as server:
            host, bound_port = server.server_address[0], server.server_address[1]
            if host != "127.0.0.1":
                raise RuntimeError(f"Refusing non-loopback IQ proof address {host!r}.")
            worker = threading.Thread(target=server.serve_forever)
            worker.start()
            threading.Thread(target=_watch_stdin, args=(stdin, release), daemon=True).start()
            try:
                announcement = {
                    "endpoint": f"http://127.0.0.1:{bound_port}/",
                    "tokens": config.tokens,
                    "testPrice": str(_TEST_PRICE),
                    "journey": config.journey,
                }
                print(json.dumps(announcement), flush=True)
                worker.join()
            finally:
                server.shutdown()
                worker.join()
    finally:
        iq_runtime.check_live = original_check_live
        holds.worst_case_call = previous_call


def _validate_paths(parser: argparse.ArgumentParser, args: argparse.Namespace) -> tuple[Path, Path]:
    if args.root.is_symlink() or args.accounts_dir.is_symlink():
        parser.error("IQ proof folders may not be symlinks")
    root, accounts = args.root.resolve(), args.accounts_dir.resolve()
    if not _empty(root) or not _empty(accounts):
        parser.error("IQ proof requires an empty run root and account folder")
    if not 0 <= args.port <= 65535:
        parser.error("--port must be from 0 to 65535")
    if accounts.is_relative_to(root) or root.is_relative_to(accounts):
        parser.error("the proof run root and account folder must be separate")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    accounts.mkdir(mode=0o700, parents=True, exist_ok=True)
    if _is_inside(accounts, root) or _is_inside(root, accounts):
        parser.error("the proof run root and account folder must be separate")
    if os.name == "posix":
        accounts.chmod(0o700)
    try:
        (accounts / _ACCOUNTS_MARKER).touch(mode=0o600, exist_ok=False)
    except FileExistsError:
        parser.error("the IQ proof account folder is already claimed")
    return root, accounts


def main(argv: Sequence[str] | None = None, *, stdin: TextIO | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--accounts-dir", type=Path, required=True)
    parser.add_argument("--web", type=Path)
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--journey", choices=_JOURNEYS, required=True)
    args = parser.parse_args(argv)

    root, accounts = _validate_paths(parser, args)
    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGTERM, _interrupt)
    try:
        tokens = _prepare(root, accounts, args.journey)
        config = _ServeConfig(root, accounts, args.web, args.port, args.journey, tokens)
        _serve(config, sys.stdin if stdin is None else stdin)
    except KeyboardInterrupt:
        return


if __name__ == "__main__":
    main()
