"""Admin projection and maintenance contracts using real SQLite stores."""

import json
import os
import re
import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock

import pytest

from deploy_workflow import http_base
from deploy_workflow.accounts.store import LOCAL_IDENTITY_KEY, Account
from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import chat, install, step_holds_schema
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.store import Store
from deploy_workflow.model.budget import Budget
from deploy_workflow.signal import ai_ledger, store as signal_store
from deploy_workflow.storage_core.analytics_proj import record_metric_event
from deploy_workflow.storage_core.host_private import open_host_private
from deploy_workflow.storage_core.shared_catalog import open_shared_catalog
from react_frontend import routes_admin as admin
from react_frontend import routes_admin_ops as ops
from react_frontend.coverage_engine.authz import Principal

NOW = datetime(2026, 12, 23, tzinfo=UTC)
ADMIN = Account(1, "test-admin", "Ada Lewis", "", "Ada", "Lewis", "admin", NOW, False)
PRINCIPAL = Principal(ADMIN, "account")
MODEL = "copilot-luna-xhigh"
LITE = "lite_credit_assessment"
AMOUNT = "0.12345678901234567890123456789"


@pytest.fixture
def iq(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, ChatStore, str]:
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    folder = tmp_path / "iq"
    folder.mkdir(mode=0o700)
    Store(folder)
    chats = ChatStore(folder)
    install.ensure(folder, step_holds_schema.FAMILY)
    at = NOW.isoformat()
    with chats.write() as db:
        session = chat.new_session(db, ADMIN.id, MODEL, context_bytes=0, now=NOW)
        (message,) = db.execute(
            """INSERT INTO messages (session_id, seq, role, kind, body, state, created_at)
               VALUES (?, 1, 'assistant', 'turn', '', 'interrupted', ?) RETURNING id""",
            (session.id, at),
        ).fetchone()
        db.execute(
            """INSERT INTO holds (account_id, message_id, month, model, cap, allowance,
                                  context_tokens, usd, state)
               VALUES (?, ?, '2026-12', ?, 8, 2, 1050000, '0.80', 'unknown')""",
            (ADMIN.id, message, MODEL),
        )
        (step,) = db.execute(
            """INSERT INTO step_holds
                   (message_id, step_index, reserved_usd, observed_usd, state,
                    created_at, updated_at)
               VALUES (?, 1, '0.80', '0.12', 'unknown', ?, ?) RETURNING id""",
            (message, at, at),
        ).fetchone()
    return folder / "iq.db", chats, str(step)


def _handler(root: Path) -> Mock:
    handler = Mock(account=ADMIN, auth_routes=object(), local_user_id=None, accounts=None)
    handler.background = False
    handler._layout = Layout(root)
    handler._routes = None
    handler._service.scheduler.settings.host_private_dir = None
    return handler


def test_spend_breakdowns_use_real_ledgers_and_resolved_caps(
    iq: tuple[Path, ChatStore, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, chats, step = iq
    root, private = tmp_path / "shared", tmp_path / "private"
    handler = _handler(root)
    handler._routes = Mock(host_private_dir=private)
    layout = handler._layout
    runs.save(layout, runs.Record("r1", LITE, "r1", "finished", NOW.isoformat(), account_id=1))
    budget = Budget(Decimal(20), layout.runs / "r1" / "live")
    budget.reserve("call", Decimal(2), config_id=MODEL)
    budget.settle("call", Decimal("1.23"))
    with closing(signal_store.open_db(root)) as db:
        ai_ledger.set_cap(db, Decimal(5), NOW)
        hold = ai_ledger.reserve(db, "stories", MODEL, Decimal("0.45"), NOW, ruled_cap=Decimal(5))
        ai_ledger.settle(db, hold, None, "sent_unknown", NOW)
    with closing(open_host_private(private, shared_root=root)) as db:
        admin._write_cap(db, LITE, Decimal("15.25"), "Test cap", ADMIN.id)
    monkeypatch.setattr(admin, "datetime", Mock(now=Mock(return_value=NOW)))

    body = admin.spend_request(handler, chats, root).body
    assert body["settled_usd"] == "1.23"
    assert body["unknown_exposure_usd"] == "1.25"
    assert body["by_service"] == {
        "cpos": {"settled_usd": "1.23", "held_usd": "0", "unknown_exposure_usd": "0"},
        "iq": {"settled_usd": "0", "held_usd": "0", "unknown_exposure_usd": "0.80"},
        "signal": {"settled_usd": "0", "held_usd": "0", "unknown_exposure_usd": "0.45"},
    }
    assert body["by_analyst"] == [
        {
            "analyst_id": "1",
            "analyst_name": "Ada L",
            "settled_usd": "1.23",
            "held_usd": "0",
            "unknown_exposure_usd": "0.80",
        }
    ]
    assert {"pathway": LITE, "cap_usd": "15.25", "ruled_ceiling_usd": "20"} in body["pathway_caps"]
    assert body["unknown_iq_holds"] == [
        {"hold_id": step, "reserved_usd": "0.80", "observed_usd": "0.12"}
    ]
    assert admin.spend_request(handler, None, root).body["unknown_iq_holds"] == []


def test_step_settlement_persists_exact_usd(iq: tuple[Path, ChatStore, str]) -> None:
    path, chats, step = iq
    payload = {"usd": AMOUNT, "reason": "Reconciled against provider receipt"}
    settle = admin.handle_admin_step_hold_settle_post
    result = settle(
        PRINCIPAL, iq_db_path=path, step_hold_id=step, payload=payload, now=NOW.isoformat()
    )
    assert result == (200, {"settled": True, "step_hold_id": step, "usd": AMOUNT})
    assert settle(PRINCIPAL, iq_db_path=path, step_hold_id=step, payload=payload)[0] == 409
    assert settle(PRINCIPAL, iq_db_path=path, step_hold_id="999", payload=payload)[0] == 404
    with chats.read() as db:
        (row,) = db.execute("SELECT settlement_usd_exact, actor_id FROM step_admin_settlements")
        assert tuple(row) == (AMOUNT, ADMIN.id)
        (row,) = db.execute("SELECT state, settled_usd FROM holds")
        assert tuple(row) == ("settled", AMOUNT)


@pytest.mark.parametrize("usd", ["NaN", "Infinity", "-0.01", "1_0", "1e-2", 0.12])
def test_step_settlement_rejects_invalid_usd(usd: object) -> None:
    status, _ = admin.handle_admin_step_hold_settle_post(
        PRINCIPAL, iq_db_path=None, step_hold_id="1", payload={"usd": usd, "reason": "Review"}
    )
    assert status == 400


def test_overview_array_filters_release_and_store_copy() -> None:
    status, body = ops.handle_admin_overview_get(
        PRINCIPAL,
        store_statuses={"iq.db": "healthy", "cost": "USD 2"},
        release_commit="abc123",
        release_profile="Spend cap USD 20",
    )
    assert status == 200
    assert body["stores"] == [{"name": "iq.db", "status": "healthy"}]
    assert body["release"] == {"commit": "abc123", "profile": ""}
    assert not re.search(r"USD|spend|spent|\b(?:caps?|costs?|prices?)\b", json.dumps(body), re.I)


def test_analytics_since_filters_real_events(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    with closing(open_host_private(tmp_path)) as db, db:
        for day, duration in [("2026-12-01", 100), ("2026-12-23", 200)]:
            record_metric_event(
                db,
                event_kind="run",
                issuer_id=None,
                pathway=LITE,
                duration_ms=duration,
                status="finished",
                recorded_at=day,
            )

    def open_private() -> sqlite3.Connection:
        return open_host_private(tmp_path, read_only=True)

    result = ops.handle_admin_analytics_get(
        PRINCIPAL, open_private=open_private, since="2026-12-20"
    )
    assert result.body["turnaround"]["overall"] == {"count": 1, "p50_ms": 200, "p95_ms": 200}
    with pytest.raises(http_base.Reply) as rejected:
        ops.handle_admin_analytics_get(PRINCIPAL, open_private=open_private, since="yesterday")
    assert rejected.value.status == 400


def test_maintenance_runs_and_records_real_operations(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    private, shared = tmp_path / "private", tmp_path / "shared"
    zones = {
        name: private / name for name in ("accounts.db", "watchlists.db", "screens.db", "iq.db")
    } | {
        "host_private.db": private / "host_private.db",
        "market.sqlite": shared / "_engine/market.sqlite",
        "library.db": shared / "_engine/library/library.db",
        "shared_catalog.db": shared / "shared_catalog.db",
        "signal.db": shared / "signal/signal.db",
    }
    open_host_private(private, shared_root=shared).close()
    open_shared_catalog(shared).close()
    for path in zones.values():
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("CREATE TABLE probe (receipt TEXT)")
            db.execute("INSERT INTO probe VALUES ('original')")
    jobs = ops.handle_admin_maintenance_jobs_get
    assert jobs(PRINCIPAL, host_private_dir=private) == (200, {"schedule": [], "logs": []})
    schedule = [{"name": "backup", "schedule": "Weekly"}]
    with closing(open_host_private(private)) as db, db:
        db.execute(
            "INSERT INTO adm_settings (key, value_json, updated_at) VALUES (?, ?, ?)",
            ("maintenance.schedule", json.dumps(schedule), NOW.isoformat()),
        )
    assert ops.handle_admin_maintenance_doctor_get(PRINCIPAL, zones=zones)[1]["status"] == "ok"
    backup = tmp_path / "backups"
    for action in ("integrity-check", "wal-checkpoint", "gc", "backup", "restore-drill"):
        status, receipt = ops.handle_admin_maintenance_action_post(
            PRINCIPAL, action=action, zones=zones, backup_dir=backup
        )
        assert (status, receipt["ok"], receipt["status"]) == (200, True, "ok"), receipt
    assert len(json.loads((backup / "manifest.json").read_text(encoding="utf-8"))["stores"]) == 9
    _, history = jobs(PRINCIPAL, host_private_dir=private)
    assert history["schedule"] == schedule
    assert isinstance(logs := history["logs"], list) and logs[0]["name"] == "restore-drill"
    zones["signal.db"].write_bytes(b"not SQLite")
    _, doctor = ops.handle_admin_maintenance_doctor_get(PRINCIPAL, zones=zones)
    assert doctor["status"] == "degraded"
    status, failed = ops.handle_admin_maintenance_action_post(
        PRINCIPAL, action="integrity-check", zones=zones
    )
    assert status == 500
    assert failed["ok"] is False


@pytest.mark.parametrize(
    "principal",
    [
        Principal(replace(ADMIN, profile_type="analyst"), "account"),
        Principal(replace(ADMIN, disabled=True), "account"),
        Principal(replace(ADMIN, identity_key=LOCAL_IDENTITY_KEY), "account"),
        Principal(None, "account"),
        Principal(ADMIN, "local_user"),
        Principal(ADMIN, "preview"),
        Principal(ADMIN, "account", background=True),
    ],
)
def test_admin_refusals_precede_store_access(principal: Principal, tmp_path: Path) -> None:
    handler = _handler(tmp_path)
    handler.account = principal.account
    if principal.mode == "preview":
        handler.auth_routes = None
    handler.local_user_id = ADMIN.id if principal.mode == "local_user" else None
    handler.background = principal.background
    with pytest.raises(http_base.Reply) as rejected:
        admin.spend_request(handler, None, None)
    assert rejected.value.status == 403
    status, _ = ops.handle_admin_overview_get(
        principal, store_statuses={}, release_commit="", release_profile=""
    )
    assert status == 403
    assert ops.handle_admin_maintenance_jobs_get(principal, host_private_dir=None)[0] == 403
    assert ops.handle_admin_maintenance_doctor_get(principal, zones={})[0] == 403
    status, _ = ops.handle_admin_maintenance_action_post(
        principal, action="backup", zones={}, backup_dir=tmp_path / "must-not-create"
    )
    assert status == 403
    status, _ = admin.handle_admin_step_hold_settle_post(
        principal, iq_db_path=None, step_hold_id="1", payload={"usd": "0", "reason": "Review"}
    )
    assert status == 403
