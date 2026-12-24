"""Serve the synthetic P4-09 Admin proof with nine real SQLite stores."""

from __future__ import annotations

import argparse
import json
import os
import signal
import sqlite3
import sys
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from importlib import import_module
from itertools import combinations
from pathlib import Path
from types import FrameType

from deploy_workflow import update_library
from deploy_workflow.accounts import invites, screens, sessions, store
from deploy_workflow.accounts.watchlists import WatchlistStore
from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import chat, holds, install, step_holds_schema
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.model.budget import Budget
from deploy_workflow.signal import ai_ledger
from deploy_workflow.signal import store as signal_store
from deploy_workflow.storage_core.host_private import open_host_private
from deploy_workflow.storage_core.shared_catalog import open_shared_catalog
from proof import iq_scripted_runtime
from react_frontend import _is_inside, make_server, market

FOLDER = "P2"
ACTIVITY_RUN = "p4-admin-lite"
LITE = "lite_credit_assessment"
MODEL = holds.DEFAULT_MODEL


@dataclass(frozen=True)
class Turn:
    message: str
    hold: str
    step: str
    reserved: str
    observed: str | None


def _interrupt(_signum: int, _frame: FrameType | None) -> None:
    raise KeyboardInterrupt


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


def _accounts(folder: Path, now: datetime) -> tuple[dict[str, store.Account], dict[str, str]]:
    accounts, tokens = {}, {}
    names = {"admin": "Example Admin", "analyst": "Analyst A", "reader": "Example Reader"}
    with closing(store.open_db(folder)) as db:
        for role, name in names.items():
            account, _ = invites.create_account(
                db, name=name, email=f"{role}@example.org", profile_type=role, now=now
            )
            accounts[role] = account
            tokens[role] = sessions.mint_session(db, account.id, now=now)
    analyst = accounts["analyst"]
    WatchlistStore(folder).create(
        analyst, {"name": "Example issuers", "kind": "issuers", "items": []}, now=now
    )
    screens.Store(folder).create(
        analyst.id,
        admin=False,
        record={"name": "Example screen", "view": "grid", "columns": ["issuer"]},
        now=now,
    )
    return accounts, tokens


def _turn(db: sqlite3.Connection, analyst: int, now: datetime, turn: Turn) -> None:
    at, month = now.isoformat(), ai_ledger.month_of(now)
    session = chat.new_session(db, analyst, MODEL, context_bytes=0, label="public", now=now).id
    db.execute("UPDATE sessions SET generation = 1 WHERE id = ?", (session,))
    (message_id,) = db.execute(
        """INSERT INTO messages (session_id, seq, role, kind, body, state, generation,
                                 host_requests, usage_events, created_at)
           VALUES (?, 1, 'assistant', 'turn', '', ?, 1, 1, ?, ?) RETURNING id""",
        (session, turn.message, int(turn.observed is not None), at),
    ).fetchone()
    settled = turn.observed if turn.hold == "settled" else None
    first_settled_at = at if settled is not None else None
    (hold_id,) = db.execute(
        """INSERT INTO holds (account_id, message_id, month, model, cap, allowance,
                              context_tokens, usd, settled_usd, first_settled_at, state)
           VALUES (?, ?, ?, ?, 8, 2, 1050000, ?, ?, ?, ?) RETURNING id""",
        (analyst, message_id, month, MODEL, turn.reserved, settled, first_settled_at, turn.hold),
    ).fetchone()
    db.execute("UPDATE messages SET hold_id = ? WHERE id = ?", (hold_id, message_id))
    db.execute("INSERT INTO authorisations VALUES (?, 1, 0)", (hold_id,))
    if turn.observed is not None:
        db.execute(
            """INSERT INTO charges (session_id, hold_id, request_id, usd, reported_at, late, month)
               VALUES (?, ?, 'proof-request', ?, ?, 0, ?)""",
            (session, hold_id, turn.observed, at, month),
        )
    db.execute(
        """INSERT INTO step_holds (message_id, step_index, reserved_usd, observed_usd, state,
                                   created_at, updated_at)
           VALUES (?, 0, ?, ?, ?, ?, ?)""",
        (message_id, turn.reserved, turn.observed, turn.step, at, at),
    )


def _iq(folder: Path, admin: int, analyst: int, now: datetime) -> None:
    chats = ChatStore(folder)
    install.ensure(folder, step_holds_schema.FAMILY)
    with chats.write() as db:
        db.execute(
            """INSERT INTO budgets (account_id, month, limit_usd, model, actor_id, at)
               VALUES (?, ?, '25.00', ?, ?, ?)""",
            (analyst, ai_ledger.month_of(now), MODEL, admin, now.isoformat()),
        )
        for turn in (
            Turn("complete", "settled", "settled", "3.10", "3.10"),
            Turn("streaming", "held", "dispatched", "0.45", None),
            Turn("interrupted", "unknown", "unknown", "1.20", "0.22"),
        ):
            _turn(db, analyst, now, turn)


def _cpos(layout: Layout, analyst: int, now: datetime) -> None:
    at = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    layout.state.mkdir(parents=True, exist_ok=True)
    runs.save(
        layout,
        runs.Record(
            ACTIVITY_RUN,
            LITE,
            ACTIVITY_RUN,
            "failed",
            at,
            issuer_name="Example P",
            started_at=at,
            ended_at=at,
            account_id=analyst,
            cap="20",
        ),
    )
    budget = Budget(Decimal(20), layout.runs / ACTIVITY_RUN / "live")
    budget.reserve("call-1", Decimal("12.40"), config_id="sol-medium")
    budget.settle("call-1", Decimal("12.40"))


def _signal_store(root: Path, now: datetime) -> None:
    at, month = now.isoformat(), ai_ledger.month_of(now)
    with closing(signal_store.open_db(root)) as db, db:
        db.execute("INSERT INTO settings VALUES ('ai_cap_usd', '5.00', ?)", (at,))
        db.executemany(
            """INSERT INTO ai_usage (purpose, owner, config_id, month, reserved_usd, settled_usd,
                                     status, outcome, reserved_at, settled_at)
               VALUES ('stories', NULL, 'cfg1', ?, ?, ?, ?, ?, ?, ?)""",
            (
                (month, "2.00", "2.00", "settled", "ok", at, at),
                (month, "1.50", None, "unknown", "error", at, None),
            ),
        )


def _metrics(db: sqlite3.Connection, at: str) -> None:
    blank = json.dumps({"blank_proposal_cause": "missing_peer_cohort"})
    agreement = json.dumps({"human_model_agreement": "agrees"})
    db.executemany(
        """INSERT INTO adm_metrics_proj (event_kind, issuer_id, pathway, duration_ms, status,
               trust_evidence, trust_grounding, trust_readiness, payload_json, recorded_at)
           VALUES (?, 'XP', ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            ("run", LITE, 42000, "complete", "Working", "Strong", "Ready", "{}", at),
            ("run", LITE, None, "failed", None, None, None, blank, at),
            ("module", LITE, None, "failed", None, None, None, "{}", at),
            ("note_created", LITE, None, "complete", None, None, None, agreement, at),
        ),
    )


def _private(folder: Path, root: Path, admin: int, analyst: int, at: str) -> None:
    schedule = json.dumps([{"name": "Store health", "schedule": "Daily at 01:00 UTC"}])
    with closing(open_host_private(folder, shared_root=root)) as db, db:
        db.execute(
            "INSERT INTO adm_settings VALUES ('maintenance.schedule', ?, ?, ?)",
            (schedule, admin, at),
        )
        _metrics(db, at)
        db.execute(
            "INSERT INTO user_feature_grants VALUES (?, 'iq_research_notes', 1, ?, ?)",
            (analyst, admin, at),
        )
        db.execute("INSERT INTO coverage_owners VALUES ('XP', ?, ?, ?)", (analyst, admin, at))
        db.execute(
            "INSERT INTO deal_entitlements VALUES ('XP', ?, 'private_read', ?, ?)",
            (analyst, admin, at),
        )
        db.executemany(
            """INSERT INTO adm_audit_log (actor_id, action, target, after_json, reason, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                (admin, "set_feature_grant", "XP", '{"enabled":true}', "Proof access", at),
                (admin, "maintenance_job", "Store health", '{"status":"ok"}', "Stores checked", at),
            ),
        )


def _catalog(folder: Path, at: str) -> None:
    with closing(open_shared_catalog(folder)) as db, db:
        db.execute(
            "INSERT INTO issuers (issuer_id, canonical_name, updated_at) VALUES ('xp', ?, ?)",
            ("Example P", at),
        )
        db.execute(
            """INSERT INTO instrument_figi_map
                   (figi, issuer_id, asset_class, seniority_bucket, currency, updated_at)
               VALUES ('BBG000TEST01', 'xp', 'bond', 'senior_unsecured', 'USD', ?)""",
            (at,),
        )
        candidates = (
            ("Example P verified bond", "BBG000TEST01", "exact_figi"),
            ("Example P unbound bond", "BBG000UNBND2", "exact_figi"),
            ("Example P similar name", None, "name_candidate"),
        )
        db.executemany(
            """INSERT INTO issuer_identity_candidates
                   (raw_name, normalized_name, candidate_issuer_id, figi, match_kind, state,
                    updated_at)
               VALUES (?, ?, 'xp', ?, ?, 'pending', ?)""",
            ((name, name.lower(), figi, kind, at) for name, figi, kind in candidates),
        )


def _prepare_folders(folders: tuple[Path, ...]) -> None:
    if any(a.is_relative_to(b) or b.is_relative_to(a) for a, b in combinations(folders, 2)):
        raise ValueError("The proof needs four disjoint directories.")
    for folder in folders:
        if folder.exists() and (not folder.is_dir() or any(folder.iterdir())):
            raise ValueError("The proof requires empty directories.")
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if any(_is_inside(a, b) or _is_inside(b, a) for a, b in combinations(folders, 2)):
        raise ValueError("The proof directories alias each other.")


def _publish_run(layout: Layout) -> None:
    fixtures = import_module("tests.library_fixtures")
    fixtures.make_run(
        layout.engine,
        FOLDER,
        issuer_id="XP",
        issuer_name="Example P",
        as_of="2025-09-30",
    )
    published = update_library.update_library(layout.engine)
    if published.excluded or [row["id"] for row in published.runs] != [FOLDER]:
        raise ValueError(f"Admin proof library publication failed: {published.excluded}")


def _serve(args: argparse.Namespace) -> None:
    root: Path = args.root.resolve()
    accounts: Path = args.accounts_dir.resolve()
    private: Path = args.host_private_dir.resolve()
    catalog: Path = args.shared_catalog_dir.resolve()
    _prepare_folders((root, accounts, private, catalog))
    (private / "backups").mkdir(mode=0o700, exist_ok=True)
    now = datetime.now(UTC)
    _publish_run(Layout(root))
    users, tokens = _accounts(accounts, now)
    admin, analyst = users["admin"].id, users["analyst"].id
    _private(private, root, admin, analyst, now.isoformat())
    _catalog(catalog, now.isoformat())
    _signal_store(root, now)
    market.Desk(root).configure(market.Options("", enabled=False))

    factory = iq_scripted_runtime.factory(lambda _text: iq_scripted_runtime.Script([]))
    with make_server(
        root,
        web=args.web,
        port=args.port,
        environ={},
        sign_in=True,
        accounts_dir=accounts,
        host_private_dir=private,
        shared_catalog_dir=catalog,
        iq_client_factory=factory,
    ) as server:
        # Seed the active and interrupted turns after the host's startup reconciliation.
        _iq(accounts, admin, analyst, now)
        _cpos(server.scheduler.layout, analyst, now)
        endpoint = f"http://127.0.0.1:{server.server_address[1]}/"
        print(json.dumps({"endpoint": endpoint, "tokens": tokens, "folder": FOLDER}), flush=True)
        # Serve HTTP only. The scheduler and Signal feed loops are idle during this proof.
        server.serve_forever()


def main() -> None:
    """Validate throwaway paths and serve the Admin proof over loopback."""
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("--root", "--accounts-dir", "--host-private-dir", "--shared-catalog-dir"):
        parser.add_argument(flag, type=Path, required=True)
    parser.add_argument("--web", type=Path)
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("--port must be from 0 to 65535")
    for key in tuple(os.environ):
        if key.endswith("_API_KEY") or key in {"COPILOT_GITHUB_TOKEN", "COPILOT_USE_GH_LOGIN"}:
            del os.environ[key]
    sys.addaudithook(_loopback_only)
    signal.signal(signal.SIGTERM, _interrupt)
    try:
        _serve(args)
    except KeyboardInterrupt:
        return


if __name__ == "__main__":
    main()
