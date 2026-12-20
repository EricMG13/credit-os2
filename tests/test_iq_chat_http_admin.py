"""Task 36 acceptance examples: GET budget and Admin budget/stop/settings routes."""

from __future__ import annotations

import os
import time
from collections.abc import Callable, Iterator
from contextlib import ExitStack
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import pytest
from test_iq_chat_http_wiring import Case

from deploy_workflow.accounts import store as accounts
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import chat, holds
from deploy_workflow.iq import runtime as iq_runtime
from deploy_workflow.iq import store as iq_store
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.spend import Spend
from proof import iq_scripted_runtime as scripted
from proof import iq_seed
from react_frontend import iq_chat

LUNA = "copilot-luna-xhigh"
OPUS = "copilot-opus-high"
FIVE_MODELS = (
    "copilot-luna-xhigh",
    "copilot-sol-medium",
    "copilot-sol-high",
    "copilot-opus-medium",
    "copilot-opus-high",
)
NANO_ONE = 100_000_000_000
FORBIDDEN_KEYS = frozenset(
    {"usd", "amount", "dollar", "cost", "price", "charge", "spent", "limit", "balance"}
)


def _make_factory(scripts: dict[str, scripted.Script] | None = None) -> iq_runtime.ClientFactory:
    chosen = scripts or {}
    return scripted.factory(lambda text: chosen.get(text, scripted.Script([])))


@pytest.fixture
def admin_service(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[..., Case]]:
    web = tmp_path / "web"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_text(
        '<html><head><meta http-equiv="Content-Security-Policy" '
        "content=\"connect-src 'none'\"></head><body></body></html>",
        encoding="utf-8",
    )
    with ExitStack() as cleanup:

        def start(
            *,
            listen: bool = True,
            test_price: bool = False,
            clock_ref: list[datetime] | None = None,
            iq_client_factory: iq_runtime.ClientFactory | None = None,
        ) -> Case:
            if test_price:
                monkeypatch.setattr(holds, "worst_case_call", lambda _m: Decimal("1.00"))
            if clock_ref is not None:
                monkeypatch.setattr(iq_chat, "_now", lambda: clock_ref[0])
            temp_dir = None if os.name == "nt" else "/tmp"
            base = cleanup.enter_context(TemporaryDirectory(dir=temp_dir))
            folder = tmp_path / f"accounts-{Path(base).name}"
            case = Case(Layout(Path(base)), folder, web, cleanup.enter_context(ExitStack()))
            iq_seed.publish(case.layout, "base")
            if listen:
                case.serve(iq_client_factory=iq_client_factory or _make_factory())
            return case

        yield start


def _seed_budget(
    case: Case,
    account_id: int,
    limit: Decimal,
    *,
    model: str = LUNA,
    now: datetime | None = None,
) -> None:
    at = now or datetime.now(UTC)
    iq_store.Store(case.folder)
    spend = Spend(call=lambda _m: Decimal("1.00"))
    with ChatStore(case.folder).write() as db:
        spend.set_budget(db, account_id, limit, model, actor_id=account_id, now=at)


def _seed_settled(
    case: Case,
    account_id: int,
    amount: str,
    *,
    now: datetime | None = None,
    hold_usd: str = "16.00",
) -> None:
    at = now or datetime.now(UTC)
    at_text = at.isoformat()
    iq_store.Store(case.folder)
    with ChatStore(case.folder).write() as db:
        sess = chat.new_session(db, account_id, LUNA, context_bytes=0, now=at)
        (msg_id,) = db.execute(
            "INSERT INTO messages (session_id, seq, role, kind, body, state, "
            "host_requests, generation, created_at) "
            "VALUES (?, 1, 'assistant', 'turn', '', 'complete', 1, 1, ?) RETURNING id",
            (sess.id, at_text),
        ).fetchone()
        (hold_id,) = db.execute(
            "INSERT INTO holds (account_id, message_id, month, model, cap, allowance, "
            "context_tokens, usd, settled_usd, first_settled_at, state) "
            "VALUES (?, ?, ?, ?, 8, 2, 1050000, ?, ?, ?, 'settled') RETURNING id",
            (account_id, msg_id, at_text[:7], LUNA, hold_usd, amount, at_text),
        ).fetchone()
        db.execute("UPDATE messages SET hold_id = ? WHERE id = ?", (hold_id, msg_id))
        db.execute(
            "INSERT INTO charges (session_id, hold_id, request_id, nano_aiu, usd, "
            "reported_at, late, month) VALUES (?, ?, ?, '100000000000', ?, ?, 0, ?)",
            (sess.id, hold_id, f"seed-{msg_id}", amount, at_text, at_text[:7]),
        )


def _send(
    case: Case, sid: str, rev: int, text: str, **extra: Any
) -> tuple[int, dict[str, Any], str]:
    body = {"rev": rev, "text": text, **extra}
    return case.call("POST", f"/sessions/{sid}/messages", body, who="admin")


def _wait_complete(case: Case, sid: str) -> dict[str, Any]:
    for _ in range(250):
        st, payload, raw = case.call("GET", f"/sessions/{sid}", who="admin")
        assert st == 200, raw
        if payload["messages"] and all(m["state"] not in chat.RUNNING for m in payload["messages"]):
            return payload
        time.sleep(0.02)
    raise AssertionError("message did not finish in time")


def _analyst_row(payload: dict[str, Any], account_id: int) -> dict[str, Any]:
    rows = [r for r in payload["analysts"] if r["account"]["id"] == account_id]
    assert len(rows) == 1
    return rows[0]


def _assert_no_dollars(raw_text: str, node: Any) -> None:
    assert "$" not in raw_text and "USD" not in raw_text and "usd" not in raw_text.lower()
    if isinstance(node, dict):
        for key, value in node.items():
            assert not any(bad in str(key).lower() for bad in FORBIDDEN_KEYS), key
            _assert_no_dollars(raw_text, value)
    elif isinstance(node, list):
        for item in node:
            _assert_no_dollars(raw_text, item)


def test_budget_reply_has_no_dollars(admin_service: Callable[..., Case]) -> None:
    case = admin_service(listen=False, test_price=True)
    admin_id = case.sessions["admin"][0].id
    _seed_budget(case, admin_id, Decimal("100.00"))
    _seed_settled(case, admin_id, "90.00")
    case.serve()
    st, payload, raw = case.call("GET", "/budget", who="admin")
    assert st == 200, raw
    assert payload == {
        "percent": 90,
        "state": "Stopped",
        "cause": "monthly budget",
        "since": None,
        "remedy": "raise",
    }
    _assert_no_dollars(raw, payload)


def test_a_stored_monthly_stop_says_clear(admin_service: Callable[..., Case]) -> None:
    scripts = {
        "Spend 16": scripted.Script(
            [scripted.Delta("Done."), scripted.Charge("r1", 16 * NANO_ONE), scripted.Idle()]
        )
    }
    case = admin_service(listen=False, test_price=True)
    admin_id = case.sessions["admin"][0].id
    _seed_budget(case, admin_id, Decimal("100.00"))
    _seed_settled(case, admin_id, "84.00")
    case.serve(iq_client_factory=_make_factory(scripts))
    sid = case.call("POST", "/sessions", {}, who="admin")[1]["id"]
    assert _send(case, sid, 1, "Spend 16")[0] == 202
    _wait_complete(case, sid)
    with ChatStore(case.folder).read() as db:
        (stop,) = Spend(call=lambda _m: Decimal("1.00")).open_stops(db, admin_id)
    st, payload, raw = case.call("GET", "/budget", who="admin")
    assert st == 200, raw
    assert payload == {
        "percent": 100,
        "state": "Stopped",
        "cause": "monthly budget",
        "since": stop.opened_at,
        "remedy": "clear",
    }


def test_1a_5_the_admin_row(admin_service: Callable[..., Case]) -> None:
    scripts = {
        "Secret Example Q covenant text": scripted.Script(
            [
                scripted.Delta("Answer on Example P"),
                scripted.Charge("r1", 1_750_000_000_000),
                scripted.Idle(),
            ]
        )
    }
    case = admin_service(listen=False, test_price=True)
    admin = case.sessions["admin"][0]
    _seed_budget(case, admin.id, Decimal("100.00"))
    case.serve(iq_client_factory=_make_factory(scripts))
    sid = case.call("POST", "/sessions", {}, who="admin")[1]["id"]
    assert _send(case, sid, 1, "Secret Example Q covenant text", topicIds=["id:xp"])[0] == 202
    _wait_complete(case, sid)
    with ChatStore(case.folder).read() as db:
        row = db.execute("SELECT state, settled_usd FROM holds").fetchone()
    assert (row[0], Decimal(row[1])) == ("settled", Decimal("17.50"))

    st, payload, raw = case.call("GET", "/admin/stops", who="admin2")
    assert st == 200, raw
    _assert_no_dollars(raw, payload)
    assert all(s not in raw for s in ("Secret Example Q", "Example P", "Answer on"))
    assert len(payload["stops"]) == 1
    stop = payload["stops"][0]
    expected_name = accounts.effective_analyst_name(admin) or admin.display_name
    assert set(stop) == {"id", "account", "cause", "month", "at", "action"}
    assert stop["account"] == {"id": admin.id, "name": expected_name}
    assert stop["cause"] == "charge above its hold"
    assert stop["month"] is None and stop["action"] == "clear"
    datetime.fromisoformat(stop["at"])

    clear_ep = f"/admin/stops/{stop['id']}/clear"
    empty = case.call("POST", clear_ep, {"reason": ""}, who="admin2")
    assert empty[0] == 400 and empty[1]["error"] == "reason_required"
    cleared = case.call("POST", clear_ep, {"reason": "Reviewed"}, who="admin2")
    assert cleared[0] == 200, cleared[2]
    assert case.call("GET", "/admin/stops", who="admin2")[1]["stops"] == []
    assert case.call("POST", clear_ep, {"reason": "x"}, who="admin2")[0] == 404
    assert _send(case, sid, 3, "Follow up")[0] == 202


def test_two_months_stops_are_listed_with_their_months(admin_service: Callable[..., Case]) -> None:
    jan = datetime(2026, 1, 20, 12, tzinfo=UTC)
    feb = datetime(2026, 2, 5, 12, tzinfo=UTC)
    clock = [jan]
    scripts = {
        "Spend 16": scripted.Script(
            [scripted.Delta("Done."), scripted.Charge("r1", 16 * NANO_ONE), scripted.Idle()]
        ),
        "Spend 16 feb": scripted.Script(
            [scripted.Delta("Done."), scripted.Charge("r2", 16 * NANO_ONE), scripted.Idle()]
        ),
    }
    case = admin_service(listen=False, test_price=True, clock_ref=clock)
    admin_id = case.sessions["admin"][0].id
    _seed_budget(case, admin_id, Decimal("100.00"), now=jan)
    _seed_settled(case, admin_id, "84.00", now=jan)
    case.serve(iq_client_factory=_make_factory(scripts))

    sid = case.call("POST", "/sessions", {}, who="admin")[1]["id"]
    assert _send(case, sid, 1, "Spend 16")[0] == 202
    _wait_complete(case, sid)

    clock[0] = feb
    _seed_settled(case, admin_id, "84.00", now=feb)
    assert _send(case, sid, 3, "Spend 16 feb")[0] == 202
    _wait_complete(case, sid)

    st, payload, raw = case.call("GET", "/admin/stops", who="admin2")
    assert st == 200, raw
    stops = payload["stops"]
    assert [(s["cause"], s["month"]) for s in stops] == [
        ("monthly budget", "2026-01"),
        ("monthly budget", "2026-02"),
    ]
    jan_ep = f"/admin/stops/{stops[0]['id']}/clear"
    assert case.call("POST", jan_ep, {"reason": "jan ok"}, who="admin2")[0] == 200
    feb_send = _send(case, sid, 5, "More")
    assert feb_send[0] == 402 and feb_send[1]["cause"] == "monthly budget"


def test_an_unaffordable_hold_lists_no_stop(admin_service: Callable[..., Case]) -> None:
    case = admin_service(listen=False, test_price=True)
    analyst_id = case.sessions["a"][0].id
    _seed_budget(case, analyst_id, Decimal("100.00"))
    _seed_settled(case, analyst_id, "90.00")
    case.serve()
    st, payload, raw = case.call("GET", "/admin/stops", who="admin")
    assert st == 200, raw
    assert payload["stops"] == []
    row = _analyst_row(payload, analyst_id)
    assert row["state"] == "Stopped" and row["cause"] == "monthly budget" and row["percent"] == 90


def test_put_budget(admin_service: Callable[..., Case]) -> None:
    case = admin_service()
    analyst_id = case.sessions["a"][0].id
    ep = f"/admin/budgets/{analyst_id}"
    st, payload, raw = case.call("PUT", ep, {"limitUsd": "100.00"}, who="admin")
    assert st == 200, raw
    assert "100.00" not in raw
    _assert_no_dollars(raw, payload)

    bad_num = case.call("PUT", ep, {"limitUsd": 100.0}, who="admin")
    assert bad_num[0] == 400 and bad_num[1]["error"] == "invalid_amount"
    low = case.call("PUT", ep, {"limitUsd": "5.73"}, who="admin")
    assert low[0] == 400 and low[1]["error"] == "budget_below_one_hold"
    bad_model = case.call(
        "PUT", ep, {"limitUsd": "200.00", "model": "copilot-terra-high"}, who="admin"
    )
    assert bad_model[0] == 409 and bad_model[1]["error"] == "model_unavailable"
    for bad_amt in ("0", "-1", "1.005"):
        res = case.call("PUT", ep, {"limitUsd": bad_amt}, who="admin")
        assert res[0] == 400 and res[1]["error"] == "invalid_amount", bad_amt
    assert case.call("PUT", ep, {"limitUsd": "100.00", "extra": 1}, who="admin")[0] == 400
    assert case.call("PUT", "/admin/budgets/01", {"limitUsd": "100.00"}, who="admin")[0] == 404

    with ChatStore(case.folder).read() as db:
        assert Spend().budget(db, analyst_id, datetime.now(UTC).isoformat()[:7]) == (
            Decimal("100.00"),
            LUNA,
        )


def test_each_of_the_five_models_round_trips(admin_service: Callable[..., Case]) -> None:
    case = admin_service()
    analyst_id = case.sessions["a"][0].id
    for model in FIVE_MODELS:
        st, _, raw = case.call(
            "PUT",
            f"/admin/budgets/{analyst_id}",
            {"limitUsd": "200.00", "model": model},
            who="admin",
        )
        assert st == 200, (model, raw)
        stops = case.call("GET", "/admin/stops", who="admin")[1]
        assert _analyst_row(stops, analyst_id)["model"] == model


def test_a_model_change_can_stop_the_analyst(admin_service: Callable[..., Case]) -> None:
    case = admin_service(listen=False)
    analyst_id = case.sessions["a"][0].id
    _seed_settled(case, analyst_id, "30.00", hold_usd="30.00")
    case.serve()

    ep = f"/admin/budgets/{analyst_id}"
    assert case.call("PUT", ep, {"limitUsd": "200.00", "model": LUNA}, who="admin")[0] == 200
    before = _analyst_row(case.call("GET", "/admin/stops", who="admin")[1], analyst_id)
    assert before["state"] == "OK" and before["cause"] is None and before["percent"] == 15

    assert case.call("PUT", ep, {"limitUsd": "200.00", "model": OPUS}, who="admin")[0] == 200
    stops_after = case.call("GET", "/admin/stops", who="admin")[1]
    assert stops_after["stops"] == []
    after = _analyst_row(stops_after, analyst_id)
    assert after["state"] == "Stopped" and after["cause"] == "monthly budget"
    assert after["model"] == OPUS


def test_a_dearer_session_is_refused_while_the_account_is_ok(
    admin_service: Callable[..., Case],
) -> None:
    case = admin_service(listen=False)
    admin_id = case.sessions["admin"][0].id
    _seed_budget(case, admin_id, Decimal("200.00"), model=OPUS)
    _seed_settled(case, admin_id, "30.00", hold_usd="30.00")
    case.serve()

    sid = case.call("POST", "/sessions", {}, who="admin")[1]["id"]
    put_res = case.call(
        "PUT", f"/admin/budgets/{admin_id}", {"limitUsd": "200.00", "model": LUNA}, who="admin2"
    )
    assert put_res[0] == 200
    refused = _send(case, sid, 1, "Hello")
    assert refused[0] == 402
    assert set(refused[1]) == {"error", "cause", "message"}
    assert refused[1]["error"] == "stopped" and refused[1]["cause"] == "monthly budget"

    budget = case.call("GET", "/budget", who="admin")
    assert budget[0] == 200
    assert budget[1]["state"] == "OK" and budget[1]["remedy"] is None and budget[1]["percent"] == 15


def test_put_settings(admin_service: Callable[..., Case]) -> None:
    case = admin_service()
    st, _, raw = case.call("PUT", "/admin/settings", {"cap": 4, "allowance": 3}, who="admin")
    assert st == 200, raw
    assert case.call("GET", "/admin/stops", who="admin")[1]["settings"] == {
        "cap": 4,
        "allowance": 3,
    }
    for bad in (
        {"cap": 1, "allowance": 2},
        {"cap": 8, "allowance": 0},
        {"cap": "4", "allowance": 2},
        {"cap": 4.5, "allowance": 2},
        {"cap": True, "allowance": 2},
        {"cap": 4, "allowance": False},
    ):
        res = case.call("PUT", "/admin/settings", bad, who="admin")
        assert res[0] == 400 and res[1]["error"] == "invalid_settings", bad

    assert case.call("PUT", "/admin/settings", {"cap": 6, "allowance": 2}, who="admin2")[0] == 200
    with ChatStore(case.folder).read() as db:
        rows = db.execute(
            "SELECT cap, allowance, actor_id, at FROM iq_settings ORDER BY rowid"
        ).fetchall()
    assert [(r["cap"], r["allowance"], r["actor_id"]) for r in rows] == [
        (4, 3, case.sessions["admin"][0].id),
        (6, 2, case.sessions["admin2"][0].id),
    ]
    for r in rows:
        datetime.fromisoformat(r["at"])


def test_a_budget_below_the_newly_effective_hold(admin_service: Callable[..., Case]) -> None:
    case = admin_service()
    analyst_id = case.sessions["a"][0].id
    put_res = case.call(
        "PUT", f"/admin/budgets/{analyst_id}", {"limitUsd": "6.00", "model": LUNA}, who="admin"
    )
    assert put_res[0] == 200
    assert case.call("PUT", "/admin/settings", {"cap": 16, "allowance": 2}, who="admin")[0] == 200
    stops = case.call("GET", "/admin/stops", who="admin")[1]
    assert stops["stops"] == []
    row = _analyst_row(stops, analyst_id)
    assert row["state"] == "Stopped" and row["cause"] == "monthly budget"


def test_admin_routes_are_403_for_everyone_else(admin_service: Callable[..., Case]) -> None:
    case = admin_service()
    analyst_id = case.sessions["a"][0].id
    requests = (
        ("GET", "/admin/stops", None),
        ("POST", "/admin/stops/1/clear", {"reason": "audit"}),
        ("POST", "/admin/stops/bad/clear", {"reason": ""}),
        ("PUT", f"/admin/budgets/{analyst_id}", {"limitUsd": "100.00"}),
        ("PUT", "/admin/budgets/bad", {"limitUsd": 1}),
        ("PUT", "/admin/settings", {"cap": 8, "allowance": 2}),
    )
    for who in ("a", "b", "reader"):
        for method, endpoint, body in requests:
            st, payload, raw = case.call(method, endpoint, body, who=who)
            assert st == 403 and payload["error"] == "forbidden", (who, method, endpoint, raw)


def test_highest_ratio_is_shown_rounded_up(admin_service: Callable[..., Case]) -> None:
    case = admin_service(listen=False, test_price=True)
    admin_id = case.sessions["admin"][0].id
    _seed_settled(case, admin_id, "17.50", hold_usd="16.00")
    case.serve()
    st, payload, raw = case.call("GET", "/admin/stops", who="admin")
    assert st == 200, raw
    assert payload["highestRatio"] == "1.10"


def test_the_unattributed_count_is_shown(admin_service: Callable[..., Case]) -> None:
    first = {
        "First": scripted.Script(
            [scripted.TurnStart("t1"), scripted.Charge("r1", NANO_ONE), scripted.Idle()]
        )
    }
    case = admin_service(listen=False, test_price=True)
    admin_id = case.sessions["admin"][0].id
    _seed_budget(case, admin_id, Decimal("100.00"))
    case.serve(iq_client_factory=_make_factory(first))
    sid = case.call("POST", "/sessions", {}, who="admin")[1]["id"]
    assert _send(case, sid, 1, "First")[0] == 202
    _wait_complete(case, sid)
    case.close()

    second = {
        "": scripted.Script([], on_resume=[scripted.Charge("r-new", NANO_ONE // 2)]),
        "Second": scripted.Script(
            [scripted.TurnStart("t2"), scripted.Charge("r2", NANO_ONE), scripted.Idle()]
        ),
    }
    case.serve(iq_client_factory=_make_factory(second))
    assert _send(case, sid, 3, "Second")[0] == 202
    _wait_complete(case, sid)
    st, payload, raw = case.call("GET", "/admin/stops", who="admin")
    assert st == 200, raw
    assert payload["unattributed"] == 1
