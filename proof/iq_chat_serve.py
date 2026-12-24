"""Serve a throwaway signed-in IQ chat fixture with the scripted runtime."""

from __future__ import annotations

import argparse
import copy
import json
import logging
import os
import signal
import sqlite3
import sys
import threading
from collections.abc import Callable, Mapping, Sequence
from contextlib import closing
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from itertools import count
from pathlib import Path
from types import FrameType
from typing import Any, TextIO
from xml.sax.saxutils import escape
from zipfile import ZipFile

from deploy_workflow.accounts import invites, sessions, store
from deploy_workflow.accounts.watchlists import WatchlistStore
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import (
    chains,
    chat,
    files,
    holds,
    install,
    memory,
    skill_prompts,
    thesis,
    turn_prepare,
    workflows_schema,
)
from deploy_workflow.iq import chains_plan as cp
from deploy_workflow.iq import runtime as iq_runtime
from deploy_workflow.iq import store as iq_store
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.runtime import ClientFactory, ClientRequest, IqClient
from deploy_workflow.iq.spend import Sent, Spend, Usage
from deploy_workflow.model import pricing
from deploy_workflow.model.copilot_adapter import ClientOptions
from deploy_workflow.signal import issuers as signal_issuers
from deploy_workflow.signal import store as signal_store
from proof import iq_scripted_runtime as scripted
from proof import iq_seed
from react_frontend import (
    _is_inside,
    admission,
    iq_chat,
    iq_chat_v2,
    iq_tools,
    iq_tools_s2,
    make_server,
    market,
)

_LOG = logging.getLogger(__name__)
_MARKER = ".iq-chat-proof-root"
_ACCOUNTS_MARKER = ".iq-proof-accounts"
_TEST_PRICE = Decimal("1.00")
_NANO_PER_USD = 100_000_000_000
_MAX_HOLD_SEED = Decimal("16.00")
_CONTINUE_SLACK_BYTES = 120 + turn_prepare.continuation_framing_bytes()
_JOURNEYS = (
    "1a-1",
    "1a-2",
    "1a-5",
    "1a-10",
    "1a-7",
    "1a-16",
    "continue",
    "continue-empty",
    "attach",
    "2-7",
    "workbench",
)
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
    base_bytes: int = 0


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


@dataclass(frozen=True)
class _SeedTurn:
    prompt: str
    usages: tuple[Usage, ...]
    reply_text: str = ""
    now: datetime = field(default_factory=lambda: datetime.now(UTC))


def _base_bytes(root: Path, accounts: Path) -> int:
    deps = iq_tools.ToolDeps(
        Layout(root),
        accounts,
        WatchlistStore(accounts),
        iq_store.Store(accounts),
        ChatStore(accounts),
        accounts,
    )
    s2 = iq_tools_s2.Slice2ToolDeps(deps.layout, deps.chats, iq_chat._now)
    tools = (
        *iq_tools.tools(deps),
        *iq_tools_s2.tools(s2),
        *iq_chat_v2.build_p4_extra_tools(
            layout=deps.layout,
            open_library_ro=admission.open_library_ro,
            admitted_filter=admission.admitted_filter,
            shared_catalog_dir=None,
            host_private_dir=None,
            iq_db_path=accounts / iq_store.FILE,
        ),
    )
    defs = [
        {"name": tool.name, "description": tool.description, "parameters": tool.parameters}
        for tool in tools
    ]
    tools_json = json.dumps(defs, sort_keys=True, separators=(",", ":"))
    return len(iq_chat.SYSTEM.encode("utf-8")) + len(tools_json.encode("utf-8"))


def _seed_turn(db: sqlite3.Connection, spend: Spend, sess: chat.Session, turn: _SeedTurn) -> None:
    sent = spend.send(
        db,
        sess,
        rev=sess.rev,
        text=turn.prompt,
        pins=(),
        private_pick=False,
        accept_private=False,
        seat_tokens=None,
        now=turn.now,
    )
    if not isinstance(sent, Sent):
        raise TypeError("Unable to seed prior IQ chat turn.")
    gen = chat.acquire_generation(db, sent.answer.id)
    if gen is None or not chat.begin_send(db, sent.answer.id, gen, holds.CAP, now=turn.now):
        raise RuntimeError("Unable to authorise seeded IQ chat turn.")
    if turn.reply_text:
        chat.append_text(db, sent.answer.id, turn.reply_text, now=turn.now)
    for usage in turn.usages:
        spend.record_usage(db, sess.id, usage, generation=gen, now=turn.now)
    spend.finish(db, sent.answer.id, "complete", now=turn.now)


def _seed_prior_spend(db: sqlite3.Connection, spend: Spend, admin_id: int, now: datetime) -> None:
    remaining = Decimal("90.00")
    idx = 0
    while remaining > Decimal(0):
        chunk = min(remaining, _MAX_HOLD_SEED)
        sess = chat.new_session(db, admin_id, holds.DEFAULT_MODEL, context_bytes=100, now=now)
        usage = Usage(f"seed-{idx}", chunk, int(chunk * _NANO_PER_USD), 10, 10, "stop")
        _seed_turn(db, spend, sess, _SeedTurn("prior", (usage,), now=now))
        remaining -= chunk
        idx += 1


def _write_rv_xlsx(path: Path) -> None:
    cols = (
        "Company",
        "Borrower Name",
        "Industry",
        "Sector",
        "Bloomberg ID",
        "FIGI",
        "Ranking",
        "Ratings",
        "Maturity",
        "Bid",
    )
    rows = (
        cols,
        (
            "Example P",
            "Example P",
            "Software",
            "Technology",
            "SYNBBG0001",
            "SYNFIGI00001",
            "1L Sr. Secd",
            "B2 / B",
            "2030-06-15",
            "99.25",
        ),
        (
            "Example Q",
            "Example Q",
            "Telecoms",
            "Communications",
            "SYNBBG0002",
            "SYNFIGI00002",
            "1L Sr. Secd",
            "B1 / B+",
            "2031-06-15",
            "98.50",
        ),
    )
    row_xml = []
    for r_idx, row in enumerate(rows, 1):
        cells = "".join(
            f'<c r="{chr(64 + c_idx)}{r_idx}" t="inlineStr"><is><t>{escape(val)}</t></is></c>'
            for c_idx, val in enumerate(row, 1)
        )
        row_xml.append(f'<row r="{r_idx}">{cells}</row>')
    sheet = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f"<sheetData>{''.join(row_xml)}</sheetData></worksheet>"
    )
    wb = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="Loans" sheetId="1" r:id="rId1"/></sheets></workbook>'
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
        'relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>'
    )
    with ZipFile(path, "w") as zf:
        zf.writestr("xl/workbook.xml", wb)
        zf.writestr("xl/_rels/workbook.xml.rels", rels)
        zf.writestr("xl/worksheets/sheet1.xml", sheet)


def _seed_2_7(root: Path, accounts: Path, admin_id: int, base_bytes: int, now: datetime) -> None:
    with closing(signal_store.open_db(root)) as sdb:
        exp = signal_issuers.Form("Example P", ("ExP Holdings",), library_key="id:xp")
        signal_issuers.add_issuer(sdb, exp, "Example Admin")
        signal_issuers.add_issuer(
            sdb, signal_issuers.Form("Example Z", ("ExZ Corp",)), "Example Admin"
        )
    with closing(store.open_db(accounts, create=False)) as adb:
        admin_acct = store.account_by_id(adb, admin_id)
    if admin_acct is None:
        raise RuntimeError("Primary IQ chat proof admin account missing.")
    wl_form = {"name": "Core Credit", "kind": "issuers", "items": ["Example P"], "shared": False}
    WatchlistStore(accounts).create(admin_acct, wl_form, now=now)
    rv_path = root / "_engine" / "proof-rv.xlsx"
    _write_rv_xlsx(rv_path)
    with closing(market.Desk(root)) as desk:
        desk.configure(market.Options(str(rv_path), enabled=True))
        desk.refresh_due()

    install.ensure(accounts, thesis.FAMILY)
    install.ensure(accounts, workflows_schema.FAMILY)
    chat_store = ChatStore(accounts)
    model = holds.DEFAULT_MODEL
    with chat_store.write() as db:
        priv = chat.new_session(
            db, admin_id, model, context_bytes=base_bytes, now=now - timedelta(seconds=2)
        )
        chat.archive(db, priv.id)
        idea = thesis.create_idea(
            db, owner_id=admin_id, title="Example P 1L", topic_ids=(1,), now=now
        )
        idea, tv1 = thesis.add_version(
            db, idea.id, rev=idea.rev, actor_id=admin_id, text="V1.", issuers=("id:xp",), now=now
        )
        thesis.add_version(
            db, idea.id, rev=idea.rev, actor_id=admin_id, text="V2.", issuers=("id:xp",), now=now
        )
        ch_sess = chat.new_session(
            db, admin_id, model, context_bytes=base_bytes, now=now - timedelta(seconds=1)
        )
        spec = cp.ChainSpec(
            ("tear-sheet",), ("id:xp",), "auto", _TEST_PRICE, Decimal("100.00"), tv1.id
        )
        plan = cp.plan_chain(spec)
        chains.start_chain(db, session_id=ch_sess.id, owner_id=admin_id, plan=plan, now=now)
    files.attach(
        chat_store,
        accounts,
        priv.id,
        rev=priv.rev,
        name="secret-m.txt",
        data=b"Leverage target: 42.75x\n",
        mark="private",
        replaces=None,
        accept_private=True,
        now=now,
    )


def _seed_spending(
    root: Path, accounts_dir: Path, admin_id: int, journey: str, base_bytes: int = 0
) -> None:
    now = datetime.now(UTC)
    limit = Decimal("100.00")
    iq_store.Store(accounts_dir)
    spend = Spend(call=_test_price)
    with ChatStore(accounts_dir).write() as db:
        spend.set_budget(db, admin_id, limit, holds.DEFAULT_MODEL, actor_id=admin_id, now=now)
        if journey == "1a-2":
            _seed_prior_spend(db, spend, admin_id, now)
        elif journey == "1a-16":
            sess = chat.new_session(db, admin_id, holds.DEFAULT_MODEL, context_bytes=100, now=now)
            usages = (
                Usage("seed-unk-1", Decimal("1.00"), _NANO_PER_USD, 10, 10, "stop"),
                Usage("seed-unk-2", None, None, 10, 10, "stop"),
            )
            _seed_turn(db, spend, sess, _SeedTurn("Unknown hold seed", usages, now=now))
        elif journey == "continue-empty":
            sess = chat.new_session(
                db, admin_id, holds.DEFAULT_MODEL, context_bytes=base_bytes, now=now
            )
            chat.archive(db, sess.id)
        elif journey == "attach":
            sess = chat.new_session(
                db, admin_id, holds.DEFAULT_MODEL, context_bytes=base_bytes, now=now
            )
            usage = Usage("seed-attach-0", Decimal("1.00"), _NANO_PER_USD, 10, 10, "stop")
            turn = _SeedTurn(
                "What is a covenant?",
                (usage,),
                reply_text="A covenant sets borrower terms.",
                now=now,
            )
            _seed_turn(db, spend, sess, turn)
    if journey in ("2-7", "workbench"):
        _seed_2_7(root, accounts_dir, admin_id, base_bytes, now)


def _catalogue_for(journey: str, base_bytes: int) -> list[dict[str, Any]]:
    catalogue = copy.deepcopy(scripted.DEFAULT_CATALOGUE)
    if journey == "workbench":
        limit_bytes = base_bytes + 8192
    elif journey in ("continue", "continue-empty"):
        limit_bytes = base_bytes + len(chat.SUMMARY_PROMPT.encode("utf-8")) + _CONTINUE_SLACK_BYTES
    else:
        return catalogue
    luna = next(row for row in catalogue if row["id"] == "gpt-6-luna")
    luna["capabilities"]["limits"]["max_prompt_tokens"] = pricing.handoff_input_bound(
        holds.DEFAULT_MODEL, limit_bytes
    )
    return catalogue


def _workbench_presets() -> dict[str, list[scripted.Step]]:
    return {
        "/set-up-issuer id:xp": [
            scripted.TurnStart("t1"),
            scripted.Call("c1", "run_findings", {"folder": "P2"}),
            scripted.Barrier("wb-between-tools"),
            scripted.Call("c2", "run_figures", {"folder": "P2"}),
            scripted.Delta(
                "## Bottom line\n\n"
                "- Net leverage stands at 4.2x\n- Liquidity covers 2027 maturities\n\n"
                "| Metric | FY2024 | FY2025 | LTM Q3 | Delta |\n"
                "| --- | ---: | ---: | ---: | ---: |\n"
                "| Senior secured term loan principal outstanding, excluding delayed draw "
                "commitments and unfunded amounts | $1,250m | 1,250 | 1,250 | 0 |\n"
                "| Net leverage excluding operating leases | 4.6x | 4.4x | 4.2x | -0.4x |\n\n"
                "```text\nnet_leverage = 4.2x\n```\n\n<b>x</b>"
            ),
        ],
        "Slow workbench turn": [
            scripted.Delta("Working on "),
            scripted.Barrier("wb-slow"),
            scripted.Delta("workbench analysis."),
        ],
        "Check maturities next": [scripted.Delta("Maturities wall peaks in 2029.")],
        "Second slow turn": [
            scripted.Delta("Partial "),
            scripted.Barrier("wb-stop"),
            scripted.Delta("never finished."),
        ],
        "Resume after stop": [scripted.Delta("Queued follow-up resumed cleanly.")],
        "/frame-question id:xp": [scripted.Delta("Ordinary retry kept the issuer and skill.")],
    }


def _workbench_memory_answer(text: str) -> str:
    if "Internal desk note" in text:
        return "PRIVATE_MEMORY_LEAKED"
    if "Prefer net leverage ex-leases" not in text:
        return "MEMORY_MISSING"
    if "Include cash interest coverage" in text:
        return "Updated memory active."
    return "Public memory active."


def _script_selector(journey: str = "") -> Callable[[str], scripted.Script]:
    request_ids = count(1)
    lock = threading.Lock()
    presets: dict[str, tuple[list[scripted.Step], int]] = {
        "What is a covenant?": (
            [
                scripted.Delta("A covenant is a promise "),
                scripted.Delta("in a credit agreement "),
                scripted.Delta("that sets borrower terms."),
            ],
            _NANO_PER_USD,
        ),
        "Summarize Example P": (
            [
                scripted.TurnStart("t1"),
                scripted.Call("c1", "run_findings", {"folder": "P2"}),
                scripted.Delta("Example P findings reviewed."),
            ],
            _NANO_PER_USD,
        ),
        "Summarize Example Q": (
            [
                scripted.TurnStart("t1"),
                scripted.Call("c1", "run_findings", {"folder": "Q1"}),
                scripted.Delta("Example Q findings reviewed."),
            ],
            _NANO_PER_USD,
        ),
        "First": ([scripted.Delta("First answer.")], _NANO_PER_USD),
        "over the hold": ([scripted.Delta("This answer exceeded the hold.")], 1_750_000_000_000),
        "slow": (
            [scripted.Delta("Partial "), scripted.Barrier("slow"), scripted.Delta("answer.")],
            _NANO_PER_USD,
        ),
        "/tear-sheet id:xp": (
            [
                scripted.TurnStart("t1"),
                scripted.Call("c1", "run_findings", {"folder": "P2"}),
                scripted.Delta("Credit view: $1,250m term loan due 2030."),
            ],
            _NANO_PER_USD,
        ),
        "/whats-changed id:xp": (
            [
                scripted.TurnStart("t1"),
                scripted.Call("c1", "run_findings", {"folder": "P2"}),
                scripted.Delta("Example P prior-period changes reviewed."),
            ],
            _NANO_PER_USD,
        ),
        "/earnings-refresh id:xp": (
            [scripted.Delta("Example P earnings refreshed.")],
            _NANO_PER_USD,
        ),
        "/doubt-check id:xp": (
            [scripted.Delta("Example P evidence gaps checked.")],
            _NANO_PER_USD,
        ),
        "/liquidity id:xp": (
            [scripted.TurnStart("t1"), scripted.Fail("scripted_error")],
            _NANO_PER_USD,
        ),
        "/liquidity id:xq": (
            [scripted.Delta("Example Q liquidity reviewed.")],
            _NANO_PER_USD,
        ),
        "Check 42.75": (
            [scripted.Delta("Checked 42.75 leverage reference.")],
            _NANO_PER_USD,
        ),
    }
    interrupt_once: set[str] = set()
    if journey == "workbench":
        presets.update({key: (steps, _NANO_PER_USD) for key, steps in _workbench_presets().items()})
        interrupt_once.update(("/frame-question id:xp", "/whats-changed id:xp"))

    def select(text: str) -> scripted.Script:
        if text == "":
            return scripted.Script([])
        plain = memory.without_block(text)
        key = skill_prompts.header_key(plain) or plain
        with lock:
            req_id = f"r-{next(request_ids)}"
            if key in interrupt_once:
                interrupt_once.remove(key)
                return scripted.Script([scripted.Dies()])
        if text == chat.SUMMARY_PROMPT:
            return scripted.Script(
                [
                    scripted.TurnStart("t1"),
                    scripted.Delta("Key findings: covenants hold."),
                    scripted.Charge(req_id, _NANO_PER_USD),
                    scripted.Idle(),
                ]
            )
        steps, nano = presets.get(key, ([scripted.Delta("Scripted answer.")], _NANO_PER_USD))
        if journey == "workbench" and key == "Verify loaded memory":
            steps = [scripted.Delta(_workbench_memory_answer(text))]
        return scripted.Script([*steps, scripted.Charge(req_id, nano), scripted.Idle()])

    return select


def _tracked_factory(
    scripts: Callable[[str], scripted.Script],
    catalogue: list[dict[str, Any]],
) -> tuple[ClientFactory, Callable[[str], None]]:
    inner = scripted.factory(scripts, catalogue=catalogue)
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


def _prepare(root: Path, accounts: Path, journey: str) -> tuple[dict[str, str], int]:
    (root / _MARKER).touch(mode=0o600, exist_ok=False)
    iq_seed.publish(Layout(root), "base")
    tokens, admin_id = _mint_accounts(accounts)
    base_bytes = (
        _base_bytes(root, accounts)
        if journey in ("continue", "continue-empty", "attach", "2-7", "workbench")
        else 0
    )
    _seed_spending(root, accounts, admin_id, journey, base_bytes)
    return tokens, base_bytes


def _serve(config: _ServeConfig, stdin: TextIO) -> None:
    for key in _CLEAR_ENV_KEYS:
        os.environ.pop(key, None)
    catalogue = _catalogue_for(config.journey, config.base_bytes)
    factory, release = _tracked_factory(_script_selector(config.journey), catalogue)
    previous_call = holds.worst_case_call
    original_check_live = iq_runtime.check_live
    original_errors = iq_runtime.REPORTED_ERRORS
    holds.worst_case_call = _test_price
    iq_runtime.check_live = _scripted_check_live
    if config.journey in ("2-7", "workbench"):
        vars(iq_runtime)["REPORTED_ERRORS"] = frozenset({"scripted_error"})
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
        vars(iq_runtime)["REPORTED_ERRORS"] = original_errors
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
        tokens, base_bytes = _prepare(root, accounts, args.journey)
        config = _ServeConfig(root, accounts, args.web, args.port, args.journey, tokens, base_bytes)
        _serve(config, sys.stdin if stdin is None else stdin)
    except KeyboardInterrupt:
        return


if __name__ == "__main__":
    main()
