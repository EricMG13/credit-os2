"""Sealed answer key K2 (RUN-06, `AE-2`): two cap functions, the Admin USD projection, step holds.

Every USD figure is typed by hand from `master-spec-v3.md` sections 3 and 9; none is read from
production code. The `c2`, `c4` and `control` tests cover landed contracts and carry no `xfail`. The
others are sealed for `P2-08` and `P2-09`: a builder removes the `xfail` mark and nothing else.

No landed code names two of the seams, so this key does: `CAP_EDIT` with `CAP_BODY` (a live cap
edit, written to the `host_private_dir` that the scheduler's settings name) and
`Spend.admin_settle_step` (the exact USD settlement of one unknown step).
"""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from decimal import Decimal
from http.client import HTTPConnection
from pathlib import Path
from typing import Any

import pytest
from account_fixtures import make_account
from signal_app import local_user_dirs, served

import react_frontend
from deploy_workflow import http_base
from deploy_workflow.accounts import sessions
from deploy_workflow.accounts import store as acct_store
from deploy_workflow.inbox import activity, runs
from deploy_workflow.iq import chat, install, step_holds_schema
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.spend import Sent, Spend, Usage
from deploy_workflow.model.budget import Budget
from deploy_workflow.signal import ai_ledger
from deploy_workflow.signal.store import open_db
from deploy_workflow.storage_core.caps import (
    RULED_CAPS_USD,
    CapResolutionError,
    admitted_run_ceiling,
    new_run_cap,
)
from deploy_workflow.storage_core.host_private import HOST_PRIVATE_FILE, open_host_private

type Dirs = tuple[Path, Path, Path]
type App = tuple[Any, Path, dict[str, str]]
type Route = tuple[str, str]

LITE = "lite_credit_assessment"
CAP_KEY = f"cap_usd.{LITE}"
MODEL = "copilot-luna-xhigh"
RUN = "ae2-cpos"
ROLES = ("admin", "analyst", "reader")

SPEND_READ = ("GET", "/admin/api/spend")
CAP_EDIT = ("PUT", f"/admin/api/caps/{LITE}")
CAP_BODY = {"cap_usd": "15", "reason": "Lower the Lite cap"}

# The frozen AE-2 projection: 12.40 + 3.10 + 2.00; 0.45; 1.20 + 1.50; 25.00 - 3.10 - 0.45 - 1.20;
# 5.00 - 2.00 - 1.50. The 0.80 crash sent no request, so it appears in none of them.
PROJECTION = {
    "settled_usd": Decimal("17.50"),
    "held_usd": Decimal("0.45"),
    "unknown_exposure_usd": Decimal("2.70"),
    "iq_budget_remaining_usd": Decimal("20.25"),
    "signal_budget_remaining_usd": Decimal("1.50"),
}

SPEND_FIELDS: dict[str, Any] = {
    "submission_caps_usd": {LITE: "20"},
    "settled_spent": "12.40",
    "estimated_remaining": "7.60",
    "previous_spent": "12.40",
    "previous_unsettled": "0.45",
    "nano_aiu": 22_000_000_000,
    "cap_ceiling": "20",
    "cap_usd": "15",
    "provider_cost_usd": "3.10",
    "hold_usd": "0.45",
    "step_holds": [{"reserved_usd": "1.20"}],
}
ISSUER_FIELDS: dict[str, Any] = {
    "revenue": "USD 1,250m",
    "covenants": [{"name": "Restricted payments basket", "cap": 50}],
    "recommendation": "hold",
    "votes": {"hold": 3, "held": 1, "estimate": "USD 1,250m"},
}
SANITIZED = {**ISSUER_FIELDS, "modules": [{"figures": {"debt": "USD 1,250m"}}]}

# Each working page, the reply that feeds it, and where that reply carries the planted payload.
ROUTES: dict[str, tuple[str, tuple[str, ...]]] = {
    "/report": ("/connected/snapshot", ("workspace", "runs", "r1", "analysis")),
    "/start": ("/connected/context", ("pathway_profiles",)),
    "/iq": ("/connected/iq/marks", ()),
}


@dataclass(frozen=True)
class _Seed:
    """One IQ answer with its parent hold and its single step hold."""

    usd: str
    message: str
    hold: str
    step: str
    settled: str | None = None
    observed: str | None = None
    cause: str | None = None
    requests: int = 1


SETTLED = _Seed("3.10", "complete", "settled", "settled", settled="3.10", observed="3.10")
ACTIVE = _Seed("0.45", "sending", "held", "dispatched")
ZERO_DISPATCH = _Seed("0.80", "failed", "released", "released", cause="not sent", requests=0)
AMBIGUOUS = _Seed("1.20", "interrupted", "unknown", "unknown", observed="0.22")


@pytest.fixture
def private(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A host folder that does not exist yet, so the store creates it with its own private mode."""
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    return tmp_path / "private"


@pytest.fixture
def dirs() -> Iterator[Dirs]:
    yield from local_user_dirs()


@pytest.fixture
def app(dirs: Dirs) -> Iterator[App]:
    """The service with sign-in on, and a live session per role; the Admin is account 1."""
    root, web, accounts = dirs
    with served(root, web, sign_in=True, accounts_dir=accounts) as server:
        folder = accounts.resolve()
        yield server, folder, {role: _cookie(folder, role) for role in ROLES}


def _cookie(accounts: Path, role: str) -> str:
    """Make an account of this role and return the cookie of its new session."""
    now = datetime.now(UTC)
    with closing(acct_store.open_db(accounts)) as db:
        account = make_account(db, f"Test {role.title()}", f"{role}@example.org", role, now=now)
        return f"credit_os_session={sessions.mint_session(db, account.id, now=now)}"


def _call(server: Any, route: Route, cookie: str | None = None) -> tuple[int, Any]:
    """Send one same-origin request; a write carries the cap edit."""
    method, path = route
    own = f"127.0.0.1:{server.server_address[1]}"
    headers = {"Host": own}
    data: str | None = None
    if method != "GET":
        headers |= {"Origin": f"http://{own}", "Content-Type": "application/json"}
        data = json.dumps(CAP_BODY)
    if cookie is not None:
        headers["Cookie"] = cookie
    with closing(HTTPConnection(own, timeout=20)) as connection:
        connection.request(method, path, body=data, headers=headers)
        reply = connection.getresponse()
        raw, kind = reply.read(), reply.getheader("Content-Type") or ""
    return reply.status, json.loads(raw) if "json" in kind else raw


def _override_cap(folder: Path, usd: int) -> None:
    """An Admin's cap edit: the setting and its audit row commit together."""
    at = "2026-12-23T00:00:00Z"
    with closing(open_host_private(folder)) as db, db:
        db.execute(
            "INSERT INTO adm_settings (key, value_json, updated_by, updated_at) "
            "VALUES (?, ?, 1, ?)",
            (CAP_KEY, json.dumps(usd), at),
        )
        db.execute(
            "INSERT INTO adm_audit_log (actor_id, action, target, before_json, after_json, reason, "
            "created_at) VALUES (1, 'set_cap', ?, '20', ?, 'Lower the Lite cap', ?)",
            (CAP_KEY, json.dumps(usd), at),
        )


def _seed(db: sqlite3.Connection, seed: _Seed, now: datetime) -> tuple[str, int, int]:
    """Write the answer, its hold, its charge and its step; return session, hold and step ids."""
    at, month = now.isoformat(), ai_ledger.month_of(now)
    session = chat.new_session(db, 1, MODEL, context_bytes=0, now=now).id
    db.execute("UPDATE sessions SET generation = 1 WHERE id = ?", (session,))
    usage = int(seed.observed is not None)
    (message_id,) = db.execute(
        """INSERT INTO messages (session_id, seq, role, kind, body, state, cause, host_requests,
                                 usage_events, generation, created_at)
           VALUES (?, 1, 'assistant', 'turn', '', ?, ?, ?, ?, 1, ?) RETURNING id""",
        (session, seed.message, seed.cause, seed.requests, usage, at),
    ).fetchone()
    first_settled = None if seed.settled is None else at
    (hold_id,) = db.execute(
        """INSERT INTO holds (account_id, message_id, month, model, cap, allowance,
                              context_tokens, usd, settled_usd, first_settled_at, state)
           VALUES (1, ?, ?, ?, 8, 2, 1050000, ?, ?, ?, ?) RETURNING id""",
        (message_id, month, MODEL, seed.usd, seed.settled, first_settled, seed.hold),
    ).fetchone()
    db.execute("UPDATE messages SET hold_id = ? WHERE id = ?", (hold_id, message_id))
    if seed.requests:
        db.execute("INSERT INTO authorisations VALUES (?, 1, 0)", (hold_id,))
    if seed.observed is not None:
        db.execute(
            """INSERT INTO charges (session_id, hold_id, request_id, usd, reported_at, late, month)
               VALUES (?, ?, 'seeded', ?, ?, 0, ?)""",
            (session, hold_id, seed.observed, at, month),
        )
    (step_id,) = db.execute(
        """INSERT INTO step_holds (message_id, step_index, reserved_usd, observed_usd, state,
                                   created_at, updated_at)
           VALUES (?, 0, ?, ?, ?, ?, ?) RETURNING id""",
        (message_id, seed.usd, seed.observed, seed.step, at, at),
    ).fetchone()
    return session, hold_id, step_id


def _seed_ae2(app: App, now: datetime) -> None:
    """The frozen AE-2 fixture in the three stores the running service reads."""
    server, accounts, _ = app
    layout, at = server.scheduler.layout, now.strftime("%Y-%m-%dT%H:%M:%SZ")
    record = runs.Record(RUN, LITE, RUN, "finished", at, started_at=at, ended_at=at, cap="20")
    runs.save(layout, record)
    budget = Budget(Decimal(20), layout.runs / RUN / "live")
    budget.reserve("call-1", Decimal("12.40"), config_id="sol-medium")
    budget.settle("call-1", Decimal("12.40"))

    # The one-cent call price only satisfies the landed rule that a budget covers one hold.
    cheap = Spend(call=lambda _model: Decimal("0.01"))
    with ChatStore(accounts).write() as db:
        cheap.set_budget(db, 1, Decimal(25), MODEL, actor_id=1, now=now)
        for seed in (SETTLED, ACTIVE, ZERO_DISPATCH, AMBIGUOUS):
            _seed(db, seed, now)

    with closing(open_db(server.signal.loop.root)) as db:
        ai_ledger.set_cap(db, Decimal(5), now)
        for reserved, actual in ((Decimal(2), Decimal(2)), (Decimal("1.50"), None)):
            call = ai_ledger.reserve(db, "stories", MODEL, reserved, now, ruled_cap=Decimal(5))
            ai_ledger.settle(db, call, actual, "ok", now)


def _signal_month(app: App, now: datetime) -> ai_ledger.Month:
    with closing(open_db(app[0].signal.loop.root)) as db:
        return ai_ledger.totals(db, ai_ledger.month_of(now))


def _plant(server: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """Put provider spend beside issuer figures in the data behind each working page."""

    def payload(*_args: object) -> dict[str, Any]:
        nested = {"figures": {**SPEND_FIELDS, "debt": "USD 1,250m"}}
        return {**ISSUER_FIELDS, **SPEND_FIELDS, "modules": [nested]}

    run = {"folder": "r1", "pathway": LITE, "analysis": payload()}
    library = server.scheduler.layout.engine / "library"
    library.mkdir(parents=True, exist_ok=True)
    data = {"catalogue": {"real": []}, "workspace": {"runs": {"r1": run}}}
    text = json.dumps({**data, "activity": {}, "chips": {}})
    (library / "data.js").write_text(f"window.CREDIT_OS_DATA={text};\n", encoding="utf-8")
    monkeypatch.setattr(react_frontend.pathway_profile, "profiles", payload)
    monkeypatch.setattr(
        react_frontend.iq_routes, "_get_marks", lambda *_args: http_base.Reply(200, payload())
    )


def _read_planted(server: Any, page: str, cookie: str | None = None) -> Any:
    path, keys = ROUTES[page]
    status, body = _call(server, ("GET", path), cookie)
    assert status == 200, body
    for key in keys:
        body = body[key]
    return body


def _crash(
    dirs: Dirs, seed: _Seed, now: datetime, charge: Usage | None = None
) -> tuple[ChatStore, int]:
    """Leave one unfinished answer in the store, then start the service over it."""
    root, web, accounts = dirs
    with served(root, web, local_user="Eric Green", accounts_dir=accounts):
        pass  # the first start installs the stores
    chats = ChatStore(accounts.resolve())
    with chats.write() as db:
        session, hold_id, _ = _seed(db, seed, now)
        if charge is not None:
            assert Spend().record_usage(db, session, charge, generation=1, now=now) == "charge"
    with served(root, web, local_user="Eric Green", accounts_dir=accounts):
        pass  # the second start recovers the unfinished answer
    return chats, hold_id


def _ledger(db: sqlite3.Connection, hold_id: int) -> tuple[str, str, Decimal, Decimal | None]:
    """The parent's state, then the step's state, reservation and observed charge."""
    hold, step, reserved, observed = db.execute(
        """SELECT h.state, s.state, s.reserved_usd, s.observed_usd
           FROM holds AS h JOIN step_holds AS s ON s.message_id = h.message_id WHERE h.id = ?""",
        (hold_id,),
    ).fetchone()
    return hold, step, Decimal(reserved), None if observed is None else Decimal(observed)


def _month_total(db: sqlite3.Connection, now: datetime) -> Decimal:
    return Spend().month_total(db, 1, ai_ledger.month_of(now))


def _send(spend: Spend, db: sqlite3.Connection, now: datetime) -> Sent:
    session = chat.new_session(db, 1, MODEL, context_bytes=0, now=now)
    sent = spend.send(
        db,
        session,
        rev=session.rev,
        text="Example question",
        pins=(),
        private_pick=False,
        accept_private=False,
        seat_tokens=None,
        now=now,
    )
    assert isinstance(sent, Sent)
    return sent


# --- Landed contracts: C2 caps, C4 stores ----------------------------------------------------


def test_c2_the_ruled_lite_cap_is_usd_20() -> None:
    assert RULED_CAPS_USD[LITE] == 20


def test_c2_an_audited_override_prices_new_runs_and_keeps_a_pinned_run(private: Path) -> None:
    _override_cap(private, 15)
    assert new_run_cap(LITE, host_private_dir=private) == Decimal(15)
    assert admitted_run_ceiling(Decimal(20), LITE) == Decimal(20)
    with closing(open_host_private(private, read_only=True)) as db:
        rows = db.execute("SELECT target, before_json, after_json FROM adm_audit_log").fetchall()
    assert [tuple(row) for row in rows] == [(CAP_KEY, "20", "15")]


@pytest.mark.parametrize("damage", ["corrupt_file", "missing_table", "not_an_amount"])
def test_c2_unreadable_settings_refuse_a_new_run(private: Path, damage: str) -> None:
    _override_cap(private, 15)
    if damage == "corrupt_file":
        path = private / HOST_PRIVATE_FILE
        path.unlink()
        path.write_bytes(b"not a SQLite database")
        path.chmod(0o600)
    else:
        broken = {
            "missing_table": "DROP TABLE adm_settings",
            "not_an_amount": "UPDATE adm_settings SET value_json = '\"fifteen\"'",
        }
        with closing(open_host_private(private)) as db, db:
            db.execute(broken[damage])
    with pytest.raises(CapResolutionError):
        new_run_cap(LITE, host_private_dir=private)
    assert admitted_run_ceiling(Decimal(20), LITE) == Decimal(20)


def test_c4_step_tables_store_exact_usd_and_leave_the_frozen_holds_table_alone(app: App) -> None:
    accounts = app[1]
    with ChatStore(accounts).write() as db:
        assert install.installed(db, accounts / "iq.db", step_holds_schema.FAMILY)
        _, hold_id, step_id = _seed(db, AMBIGUOUS, datetime.now(UTC))
        db.execute(
            """INSERT INTO step_admin_settlements (step_hold_id, settlement_usd_exact, actor_id,
                                                   reason, settled_at)
               VALUES (?, '0.37', 1, 'Provider invoice', 'now')""",
            (step_id,),
        )
        stored = db.execute("SELECT settlement_usd_exact FROM step_admin_settlements").fetchall()
        assert [row[0] for row in stored] == ["0.37"]
        assert _ledger(db, hold_id) == ("unknown", "unknown", Decimal("1.20"), Decimal("0.22"))
        # The indexes SQLite makes for the table's own UNIQUE constraints carry no SQL.
        added = db.execute(
            "SELECT name FROM sqlite_schema WHERE tbl_name = 'holds' "
            "AND type IN ('trigger', 'index') AND sql IS NOT NULL"
        )
        assert added.fetchall() == []


def test_c4_the_frozen_fixture_reconciles_on_the_landed_ledgers(app: App) -> None:
    """Checks the seeds the sealed projection reads, so a seeding fault cannot hide as an xfail."""
    now = datetime.now(UTC)
    _seed_ae2(app, now)
    assert activity.spent(app[0].scheduler.layout.runs / RUN) == Decimal("12.40")
    with ChatStore(app[1]).read() as db:
        # 3.10 + 0.45 + 1.20; the released 0.80 is free.
        assert _month_total(db, now) == Decimal("4.75")
    month = _signal_month(app, now)
    assert (month.total, month.unknown_calls) == (Decimal("3.50"), 1)


def test_control_issuer_figures_reach_every_working_page(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    server, _, cookies = app
    _plant(server, monkeypatch)
    for role in ROLES:
        for page in ROUTES:
            found = _read_planted(server, page, cookies[role])
            assert {key: found[key] for key in ISSUER_FIELDS} == ISSUER_FIELDS, (role, page)


# --- Sealed: P2-08, the route-based sanitizer and /admin/api/spend ---------------------------


@pytest.mark.xfail(strict=True, reason="AE-2 awaits P2-08")
@pytest.mark.parametrize("page", ROUTES)
@pytest.mark.parametrize("role", ROLES)
def test_p2_08_working_pages_strip_spend_and_keep_issuer_figures(
    app: App, monkeypatch: pytest.MonkeyPatch, role: str, page: str
) -> None:
    server, _, cookies = app
    _plant(server, monkeypatch)
    assert _read_planted(server, page, cookies[role]) == SANITIZED


@pytest.mark.xfail(strict=True, reason="AE-2 awaits P2-08")
@pytest.mark.parametrize("page", ROUTES)
def test_p2_08_working_pages_strip_spend_with_sign_in_off(
    dirs: Dirs, monkeypatch: pytest.MonkeyPatch, page: str
) -> None:
    root, web, accounts = dirs
    with served(root, web, local_user="Eric Green", accounts_dir=accounts) as server:
        _plant(server, monkeypatch)
        assert _read_planted(server, page) == SANITIZED


@pytest.mark.xfail(strict=True, reason="AE-2 awaits P2-08")
@pytest.mark.parametrize("route", [SPEND_READ, CAP_EDIT], ids=["read", "edit"])
@pytest.mark.parametrize("role", ["analyst", "reader"])
def test_p2_08_admin_spend_routes_refuse_a_non_admin(app: App, role: str, route: Route) -> None:
    server, _, cookies = app
    status, body = _call(server, route, cookies[role])
    assert status == 403, body
    assert not PROJECTION.keys() & body.keys()


@pytest.mark.xfail(strict=True, reason="AE-2 awaits P2-08")
@pytest.mark.parametrize("route", [SPEND_READ, CAP_EDIT], ids=["read", "edit"])
@pytest.mark.parametrize("local_user", [None, "Eric Green"], ids=["no_accounts", "local_user"])
def test_p2_08_admin_spend_routes_fail_closed_with_sign_in_off(
    dirs: Dirs, local_user: str | None, route: Route
) -> None:
    """The local user holds the Admin role but never signed in, so section 3.1 refuses them too."""
    root, web, accounts = dirs
    folder = accounts if local_user else None
    with served(root, web, local_user=local_user, accounts_dir=folder) as server:
        status, body = _call(server, route)
    assert status == 403, body
    assert body["error"] == "auth_required"


@pytest.mark.xfail(strict=True, reason="AE-2 awaits P2-08")
def test_p2_08_an_admin_cap_edit_prices_new_runs_and_is_audited(app: App) -> None:
    server, accounts, cookies = app
    private, scheduler = accounts.with_name("private"), server.scheduler
    _override_cap(private, 20)  # an explicit USD 20, so the edit has one earlier value to record
    scheduler.settings = replace(scheduler.settings, host_private_dir=private)
    status, body = _call(server, CAP_EDIT, cookies["admin"])
    assert status == 200, body
    assert new_run_cap(LITE, host_private_dir=private) == Decimal(15)
    with closing(open_host_private(private, read_only=True)) as db:
        rows = db.execute(
            "SELECT actor_id, target, reason, before_json, after_json FROM adm_audit_log "
            "ORDER BY id"
        ).fetchall()
    assert len(rows) == 2
    actor, target, reason, before, after = rows[1]
    assert (actor, target, reason) == (1, CAP_KEY, CAP_BODY["reason"])
    assert [Decimal(json.loads(value)) for value in (before, after)] == [Decimal(20), Decimal(15)]


@pytest.mark.xfail(strict=True, reason="AE-2 awaits P2-08")
def test_p2_08_admin_projection_matches_the_frozen_fixture(app: App) -> None:
    now = datetime.now(UTC)
    _seed_ae2(app, now)
    status, body = _call(app[0], SPEND_READ, app[2]["admin"])
    assert status == 200, body
    # Decimal() of a JSON float keeps its binary error, so only exact amounts compare equal.
    assert {key: Decimal(body[key]) for key in PROJECTION} == PROJECTION
    # The projection splits unknown spend out; admission still counts it.
    assert _signal_month(app, now).total == Decimal("3.50")


# --- Sealed: P2-09, per-step holds and exact USD settlement ----------------------------------


@pytest.mark.xfail(strict=True, reason="AE-2 awaits P2-09")
def test_p2_09_parent_hold_is_the_sum_of_its_active_steps_in_one_transaction(app: App) -> None:
    now = datetime.now(UTC)
    spend = Spend(call=lambda _model: Decimal("0.01"))
    with ChatStore(app[1]).write() as db:
        spend.set_budget(db, 1, Decimal(25), MODEL, actor_id=1, now=now)
        sent = _send(spend, db, now)
        steps = db.execute(
            "SELECT reserved_usd FROM step_holds WHERE message_id = ? "
            "AND state IN ('reserved', 'dispatched')",
            (sent.answer.id,),
        ).fetchall()
        assert steps, "the send reserved no step hold"
        active = sum((Decimal(row[0]) for row in steps), Decimal(0))
        (parent,) = db.execute("SELECT usd FROM holds WHERE id = ?", (sent.hold.id,)).fetchone()
        assert active > 0
        assert Decimal(parent) == active == _month_total(db, now)

        # A step that cannot be written takes its parent with it.
        db.execute(
            "CREATE TEMP TRIGGER refuse_step BEFORE INSERT ON main.step_holds "
            "BEGIN SELECT RAISE(ABORT, 'step refused'); END"
        )
        with pytest.raises(sqlite3.IntegrityError, match="step refused"):
            _send(spend, db, now)
        assert db.execute("SELECT count(*) FROM holds").fetchone()[0] == 1


@pytest.mark.xfail(strict=True, reason="AE-2 awaits P2-09")
def test_p2_09_a_zero_dispatch_crash_releases_its_step_and_uses_no_budget(dirs: Dirs) -> None:
    now = datetime.now(UTC)
    chats, hold_id = _crash(dirs, _Seed("0.80", "saved", "held", "reserved", requests=0), now)
    with chats.read() as db:
        assert _ledger(db, hold_id) == ("released", "released", Decimal("0.80"), None)
        assert _month_total(db, now) == 0


@pytest.mark.xfail(strict=True, reason="AE-2 awaits P2-09")
def test_p2_09_an_ambiguous_crash_keeps_the_reservation_and_the_observed_charge(dirs: Dirs) -> None:
    now, charge = datetime.now(UTC), Usage("req-1", Decimal("0.22"), 22_000_000_000, 10, 5, "stop")
    chats, hold_id = _crash(dirs, _Seed("1.20", "streaming", "held", "dispatched"), now, charge)
    with chats.read() as db:
        assert _ledger(db, hold_id) == ("unknown", "unknown", Decimal("1.20"), Decimal("0.22"))
        assert _month_total(db, now) == Decimal("1.20")


@pytest.mark.xfail(strict=True, reason="AE-2 awaits P2-09")
def test_p2_09_an_unknown_step_settles_at_the_exact_usd_given(app: App) -> None:
    """No two-place percent of 1.20 is 0.37: 30.83% is 0.36996 and 30.84% is 0.37008."""
    now = datetime.now(UTC)
    spend: Any = Spend()
    with ChatStore(app[1]).write() as db:
        _, hold_id, step_id = _seed(db, AMBIGUOUS, now)
        spend.admin_settle_step(
            db, step_id, Decimal("0.37"), actor_id=1, reason="Provider invoice", now=now
        )
        rows = db.execute(
            "SELECT step_hold_id, settlement_usd_exact, actor_id, reason "
            "FROM step_admin_settlements"
        ).fetchall()
        assert [tuple(row) for row in rows] == [(step_id, "0.37", 1, "Provider invoice")]
        assert _ledger(db, hold_id)[:2] == ("settled", "settled")
        assert _month_total(db, now) == Decimal("0.37")
