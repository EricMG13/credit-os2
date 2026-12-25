"""Task 37 acceptance examples: POST /admin/holds/<id>/settle and PD-1a-08 walk."""

from __future__ import annotations

import json
import os
import re
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import ExitStack, closing
from datetime import UTC, datetime
from decimal import Decimal
from http.client import HTTPConnection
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
from deploy_workflow.iq.spend import Spend, Usage
from proof import iq_scripted_runtime as scripted
from proof import iq_seed

IQ = "/connected/iq"
LUNA = "copilot-luna-xhigh"
NANO_ONE = 100_000_000_000
FORBIDDEN_KEYS = frozenset(
    {"usd", "amount", "dollar", "cost", "price", "charge", "spent", "limit", "balance"}
)
SPENDING_AMOUNTS = ("16.00", "17.50", "17.5", "1.60", "1.6", "100.00", "90.00")
AMOUNT_RE = re.compile(
    "|".join(rf"(?<![\d.]){re.escape(amt)}(?![\d.])" for amt in SPENDING_AMOUNTS)
)
_SESSION_LIST_KEYS = frozenset(
    {"id", "label", "state", "rev", "createdAt", "updatedAt", "title", "preview", "messageCount"}
)
_OWNER_DETAIL_BASE = frozenset(
    {"id", "label", "state", "rev", "lastSeq", "messages", "files", "budget", "adminReads"}
)
_OWNER_DETAIL_KEYS = _OWNER_DETAIL_BASE | {"title", "capabilities"}
_OWNER_DETAIL_ALLOWED = _OWNER_DETAIL_KEYS | {
    "toolEvents",
    "memoryNotice",
    "queued",
    "ideaId",
    "cosDefault",
    "webLocked",
    "webLockReason",
}


def _make_factory(
    scripts: dict[str, scripted.Script] | None = None,
    *,
    clients: list[scripted.ScriptedClient] | None = None,
    create_barrier: dict[str, str] | None = None,
) -> iq_runtime.ClientFactory:
    chosen = scripts or {}
    inner = scripted.factory(
        lambda text: chosen.get(text, scripted.Script([])), create_barrier=create_barrier
    )

    def make(request: iq_runtime.ClientRequest) -> iq_runtime.IqClient:
        client = inner(request)
        if clients is not None:
            assert isinstance(client, scripted.ScriptedClient)
            clients.append(client)
        return client

    return make


@pytest.fixture
def settle_service(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Callable[..., Case]]:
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
            test_price: bool = True,
            iq_client_factory: iq_runtime.ClientFactory | None = None,
        ) -> Case:
            if test_price:
                monkeypatch.setattr(holds, "worst_case_call", lambda _m: Decimal("1.00"))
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
    case: Case, account_id: int, limit: Decimal, *, now: datetime | None = None
) -> None:
    at = now or datetime.now(UTC)
    iq_store.Store(case.folder)
    spend = Spend(call=lambda _m: Decimal("1.00"))
    with ChatStore(case.folder).write() as db:
        spend.set_budget(db, account_id, limit, LUNA, actor_id=account_id, now=at)


def _seed_settled(case: Case, account_id: int, amount: str) -> None:
    at = datetime.now(UTC)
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
            "VALUES (?, ?, ?, ?, 8, 2, 1050000, '16.00', ?, ?, 'settled') RETURNING id",
            (account_id, msg_id, at_text[:7], LUNA, amount, at_text),
        ).fetchone()
        db.execute("UPDATE messages SET hold_id = ? WHERE id = ?", (hold_id, msg_id))
        db.execute(
            "INSERT INTO charges (session_id, hold_id, request_id, nano_aiu, usd, "
            "reported_at, late, month) VALUES (?, ?, ?, '100000000000', ?, ?, 0, ?)",
            (sess.id, hold_id, f"seed-{msg_id}", amount, at_text, at_text[:7]),
        )


def _new_session(case: Case, *, who: str = "admin") -> str:
    st, payload, raw = case.call("POST", "/sessions", {}, who=who)
    assert st == 201, raw
    return str(payload["id"])


def _send(
    case: Case, sid: str, rev: int, text: str, **extra: Any
) -> tuple[int, dict[str, Any], str]:
    who = str(extra.pop("who", "admin"))
    body = {"rev": rev, "text": text, **extra}
    return case.call("POST", f"/sessions/{sid}/messages", body, who=who)


def _wait_complete(case: Case, sid: str, *, who: str = "admin") -> dict[str, Any]:
    for _ in range(250):
        st, payload, raw = case.call("GET", f"/sessions/{sid}", who=who)
        assert st == 200, raw
        if payload["messages"] and all(m["state"] not in chat.RUNNING for m in payload["messages"]):
            return payload
        time.sleep(0.02)
    raise AssertionError("message did not finish in time")


def _wait_until(predicate: Callable[[], bool]) -> None:
    for _ in range(250):
        if predicate():
            return
        time.sleep(0.02)
    raise AssertionError("condition did not hold in time")


def _all_keys(node: Any) -> set[str]:
    if isinstance(node, dict):
        return set(node).union(*(_all_keys(v) for v in node.values()))
    if isinstance(node, list):
        return set().union(*(_all_keys(item) for item in node))
    return set()


def _assert_no_dollars(raw_text: str, node: Any) -> None:
    assert "$" not in raw_text and "USD" not in raw_text and "usd" not in raw_text.lower()
    for key in _all_keys(node):
        assert not any(bad in str(key).lower() for bad in FORBIDDEN_KEYS), key


def _is_iso_timestamp(value: str) -> bool:
    try:
        datetime.fromisoformat(value)
    except ValueError:
        return False
    return True


def _is_exempt_body_holder(node: Mapping[str, Any]) -> bool:
    if node.get("role") in ("analyst", "assistant") or node.get("kind") == "opening":
        return True
    return "role" not in node and node.get("kind") == "delta"


def _exempt_currency(node: Mapping[str, Any], key: str, value: object) -> bool:
    if key == "body" and _is_exempt_body_holder(node):
        return True
    if not isinstance(value, str):
        return False
    return (key in ("title", "preview") and node.keys() == _SESSION_LIST_KEYS) or (
        key == "title" and _OWNER_DETAIL_KEYS <= node.keys() <= _OWNER_DETAIL_ALLOWED
    )


def _walk_no_spending_dollars(node: Any, *, exempt_currency: bool = False) -> None:
    if isinstance(node, dict):
        for key, value in node.items():
            assert not any(bad in str(key).lower() for bad in FORBIDDEN_KEYS), key
            _walk_no_spending_dollars(value, exempt_currency=_exempt_currency(node, key, value))
        return
    if isinstance(node, list):
        for item in node:
            _walk_no_spending_dollars(item, exempt_currency=exempt_currency)
        return
    if isinstance(node, str):
        if _is_iso_timestamp(node):
            return
        if not exempt_currency:
            assert "$" not in node and "USD" not in node and "usd" not in node.lower(), node
        assert AMOUNT_RE.search(node) is None, node
        return
    if isinstance(node, float):
        assert AMOUNT_RE.search(str(node)) is None, node


def _check_walk(
    reply: tuple[int, dict[str, Any], str], expected_status: int | None = None
) -> dict[str, Any]:
    status, payload, raw = reply
    if expected_status is not None:
        assert status == expected_status, raw
    _walk_no_spending_dollars(payload)
    return payload


def _setup_1a_16(settle_service: Callable[..., Case]) -> tuple[Case, str, int]:
    scripts = {
        "Unknown hold": scripted.Script(
            [
                scripted.Delta("Draft answer."),
                scripted.Charge("r1", NANO_ONE),
                scripted.Charge("r2", NANO_ONE, status="partial"),
                scripted.Idle(),
            ]
        )
    }
    case = settle_service(listen=False, test_price=True)
    admin_id = case.sessions["admin"][0].id
    _seed_budget(case, admin_id, Decimal("100.00"))
    case.serve(iq_client_factory=_make_factory(scripts))
    sid = _new_session(case)
    assert _send(case, sid, 1, "Unknown hold")[0] == 202
    _wait_complete(case, sid)
    with ChatStore(case.folder).read() as db:
        (row,) = db.execute("SELECT id, state FROM holds").fetchall()
    assert row["state"] == "unknown"
    return case, sid, int(row["id"])


def test_1a_16_the_unknown_hold_is_listed(settle_service: Callable[..., Case]) -> None:
    case, _, hold_id = _setup_1a_16(settle_service)
    admin = case.sessions["admin"][0]
    expected_name = accounts.effective_analyst_name(admin) or admin.display_name

    st, payload, raw = case.call("GET", "/admin/stops", who="admin2")
    assert st == 200, raw
    _assert_no_dollars(raw, payload)
    assert "settle" not in _all_keys(payload)
    assert len(payload["unknown"]) == 1
    entry = payload["unknown"][0]
    assert set(entry) == {"holdId", "account", "at", "seenPercent"}
    assert entry["holdId"] == hold_id
    assert entry["account"] == {"id": admin.id, "name": expected_name}
    assert entry["seenPercent"] == "6.25"
    datetime.fromisoformat(entry["at"])

    bst, budget, braw = case.call("GET", "/budget", who="admin")
    assert bst == 200, braw
    _assert_no_dollars(braw, budget)
    assert budget["percent"] == 16 and budget["state"] == "OK"


def test_1a_16_the_admin_settles_it(settle_service: Callable[..., Case]) -> None:
    case, _, hold_id = _setup_1a_16(settle_service)
    ep = f"/admin/holds/{hold_id}/settle"

    for bad_reason in ({"percent": "10"}, {"reason": "   ", "percent": "10"}):
        st, payload, raw = case.call("POST", ep, bad_reason, who="admin2")
        assert st == 400 and payload["error"] == "reason_required", raw
        _assert_no_dollars(raw, payload)

    for bad_pct in ("6.24", 10, 10.5, True, None, "0", "-5", "01", "6.255", "10 ", "NaN"):
        body: dict[str, Any] = {"reason": "check", "percent": bad_pct}
        st, payload, raw = case.call("POST", ep, body, who="admin2")
        assert st == 400 and payload["error"] == "invalid_amount", (bad_pct, raw)
        _assert_no_dollars(raw, payload)

    extra_st, extra_payload, extra_raw = case.call(
        "POST", ep, {"reason": "check", "percent": "10", "extra": 1}, who="admin2"
    )
    assert extra_st == 400 and extra_payload["error"] == "invalid_request", extra_raw
    _assert_no_dollars(extra_raw, extra_payload)

    ok_st, ok_payload, ok_raw = case.call(
        "POST", ep, {"reason": "Estimated usage", "percent": "10"}, who="admin2"
    )
    assert ok_st == 200 and ok_payload == {"holdId": hold_id, "state": "settled"}, ok_raw
    _assert_no_dollars(ok_raw, ok_payload)

    stops_st, stops_payload, stops_raw = case.call("GET", "/admin/stops", who="admin2")
    assert stops_st == 200 and stops_payload["unknown"] == [], stops_raw
    _assert_no_dollars(stops_raw, stops_payload)

    with ChatStore(case.folder).read() as db:
        hold_q = "SELECT state, settled_usd FROM holds WHERE id = ?"
        hold_row = db.execute(hold_q, (hold_id,)).fetchone()
        settle_row = db.execute(
            "SELECT hold_id, percent, usd, actor_id, reason FROM admin_settlements"
        ).fetchone()
    assert (hold_row[0], Decimal(hold_row[1])) == ("settled", Decimal("1.60"))
    assert tuple(settle_row[:2]) == (hold_id, "10")
    assert Decimal(settle_row[2]) == Decimal("1.60")
    assert tuple(settle_row[3:]) == (case.sessions["admin2"][0].id, "Estimated usage")

    bst, budget, braw = case.call("GET", "/budget", who="admin")
    assert bst == 200 and budget["percent"] == 1 and budget["state"] == "OK", braw
    _assert_no_dollars(braw, budget)


def test_a_settlement_above_the_hold_stops_the_analyst(
    settle_service: Callable[..., Case],
) -> None:
    case, sid, hold_id = _setup_1a_16(settle_service)
    st, payload, raw = case.call(
        "POST",
        f"/admin/holds/{hold_id}/settle",
        {"reason": "Actual above hold", "percent": "110"},
        who="admin2",
    )
    assert st == 200 and payload == {"holdId": hold_id, "state": "settled"}, raw

    stops_st, stops, stops_raw = case.call("GET", "/admin/stops", who="admin2")
    assert stops_st == 200 and stops["unknown"] == [], stops_raw
    assert len(stops["stops"]) == 1
    stop = stops["stops"][0]
    assert stop["account"]["id"] == case.sessions["admin"][0].id
    assert stop["cause"] == "charge above its hold"
    assert stop["month"] is None and stop["action"] == "clear"

    bst, budget, braw = case.call("GET", "/budget", who="admin")
    assert bst == 200 and budget["state"] == "Stopped", braw
    assert budget["cause"] == "charge above its hold" and budget["remedy"] == "clear"
    assert budget["percent"] == 17

    refused = _send(case, sid, 3, "Follow up")
    assert refused[0] == 402 and refused[1]["cause"] == "charge above its hold"


def test_a_reopened_admin_settled_hold_keeps_its_percent(
    settle_service: Callable[..., Case],
) -> None:
    case, sid, hold_id = _setup_1a_16(settle_service)
    st, payload, raw = case.call(
        "POST",
        f"/admin/holds/{hold_id}/settle",
        {"reason": "Overrun settlement", "percent": "110"},
        who="admin2",
    )
    assert st == 200 and payload == {"holdId": hold_id, "state": "settled"}, raw

    with ChatStore(case.folder).write() as db:
        gen = chat.session(db, sid).generation
        recorded = Spend(call=lambda _m: Decimal("1.00")).record_usage(
            db,
            sid,
            Usage("late-unreadable", None, None, None, None, "stop"),
            generation=gen,
            now=datetime.now(UTC),
        )
    assert recorded == "reopened"

    bst, budget, braw = case.call("GET", "/budget", who="admin")
    assert bst == 200 and budget["percent"] == 17, braw

    stops_st, stops, stops_raw = case.call("GET", "/admin/stops", who="admin2")
    assert stops_st == 200, stops_raw
    assert [(u["holdId"], u["seenPercent"]) for u in stops["unknown"]] == [(hold_id, "6.25")]


def test_settle_is_for_unknown_holds_only(settle_service: Callable[..., Case]) -> None:
    clients: list[scripted.ScriptedClient] = []
    scripts = {
        "Released": scripted.Script([scripted.Delta("Never"), scripted.Idle()]),
        "Settled": scripted.Script(
            [scripted.Delta("Done"), scripted.Charge("s1", NANO_ONE), scripted.Idle()]
        ),
        "Held": scripted.Script(
            [
                scripted.Delta("Working"),
                scripted.Barrier("keep-held"),
                scripted.Charge("h1", NANO_ONE),
                scripted.Idle(),
            ]
        ),
    }
    factory = _make_factory(scripts, clients=clients, create_barrier={"s1": "open-s1"})
    case = settle_service(listen=False, test_price=True)
    _seed_budget(case, case.sessions["admin"][0].id, Decimal("200.00"))
    case.serve(iq_client_factory=factory)

    sid_rel, sid_set, sid_held = _new_session(case), _new_session(case), _new_session(case)
    try:
        assert _send(case, sid_rel, 1, "Released")[0] == 202
        _wait_until(lambda: bool(clients and clients[0].created >= 1))
        assert case.call("POST", f"/sessions/{sid_rel}/stop", {}, who="admin")[0] == 200
    finally:
        if clients:
            clients[0].release("open-s1")
    _wait_complete(case, sid_rel)

    assert _send(case, sid_set, 1, "Settled")[0] == 202
    _wait_complete(case, sid_set)

    try:
        assert _send(case, sid_held, 1, "Held")[0] == 202

        def _is_streaming() -> bool:
            _, data, _ = case.call("GET", f"/sessions/{sid_held}", who="admin")
            return bool(data["messages"][1]["state"] == "streaming")

        _wait_until(_is_streaming)
        with ChatStore(case.folder).read() as db:
            by_state = {
                row["state"]: int(row["id"])
                for row in db.execute("SELECT id, state FROM holds").fetchall()
            }
        assert set(by_state) == {"released", "settled", "held"}
        body = {"reason": "audit", "percent": "100"}
        unk_st, _, unk_raw = case.call("POST", "/admin/holds/999999/settle", body, who="admin2")
        assert unk_st == 404
        targets = (by_state["held"], by_state["settled"], by_state["released"], "bad", "0", "01")
        for target in targets:
            st, payload, raw = case.call(
                "POST", f"/admin/holds/{target}/settle", body, who="admin2"
            )
            assert (st, payload["error"], raw) == (404, "not_found", unk_raw), target
    finally:
        if clients:
            clients[0].release("keep-held")
    _wait_complete(case, sid_held)

    with ChatStore(case.folder).read() as db:
        assert db.execute("SELECT count(*) FROM admin_settlements").fetchone()[0] == 0


def test_settle_is_403_for_everyone_but_an_admin(settle_service: Callable[..., Case]) -> None:
    case, _, hold_id = _setup_1a_16(settle_service)
    for who in ("a", "b", "reader"):
        for endpoint, body in (
            (f"/admin/holds/{hold_id}/settle", {"reason": "audit", "percent": "10"}),
            ("/admin/holds/bad/settle", {"reason": "", "percent": 10}),
        ):
            st, payload, raw = case.call("POST", endpoint, body, who=who)
            assert st == 403 and payload["error"] == "forbidden", (who, endpoint, raw)
    with ChatStore(case.folder).read() as db:
        state_row = db.execute("SELECT state FROM holds WHERE id = ?", (hold_id,)).fetchone()
        assert state_row[0] == "unknown"
        assert db.execute("SELECT count(*) FROM admin_settlements").fetchone()[0] == 0


def _upload_file(
    client: Any, sid: str, rev: int, *, mark: str | None = "public"
) -> tuple[int, dict[str, Any], str]:
    data = b"issuer memo"
    with closing(HTTPConnection("127.0.0.1", client.port, timeout=10)) as conn:
        ep = f"{IQ}/sessions/{sid}/files"
        conn.putrequest("POST", ep, skip_host=True, skip_accept_encoding=True)
        conn.putheader("Host", client.host)
        conn.putheader("Origin", f"http://{client.host}")
        conn.putheader("Content-Type", "text/plain")
        conn.putheader("Content-Length", str(len(data)))
        conn.putheader("X-IQ-File-Name", "memo.txt")
        if mark is not None:
            conn.putheader("X-IQ-File-Mark", mark)
        conn.putheader("X-IQ-Rev", str(rev))
        if client.token is not None:
            conn.putheader("Cookie", f"credit_os_session={client.token}")
        conn.endheaders(data)
        reply = conn.getresponse()
        raw_text = reply.read().decode("utf-8")
        return reply.status, json.loads(raw_text), raw_text


def _setup_no_dollar_scenario(settle_service: Callable[..., Case]) -> tuple[Case, str, int, int]:
    scripts = {
        "Compare $310m cash vs USD 1,250m debt.": scripted.Script(
            [
                scripted.TurnStart("t1"),
                scripted.Charge("r0", NANO_ONE // 2),
                scripted.Call("c1", "run_findings", {"folder": "P2"}),
                scripted.Delta("Example P carries USD 1,250m "),
                scripted.Delta("of debt and $310m of cash."),
                scripted.Charge("r1", NANO_ONE // 2),
                scripted.Idle(),
            ]
        ),
        "Unknown hold": scripted.Script(
            [
                scripted.Delta("Partial"),
                scripted.Charge("u1", NANO_ONE),
                scripted.Charge("u2", NANO_ONE, status="partial"),
                scripted.Idle(),
            ]
        ),
        "Overrun": scripted.Script(
            [scripted.Delta("Heavy"), scripted.Charge("o1", 175 * NANO_ONE // 10), scripted.Idle()]
        ),
    }
    case = settle_service(listen=False, test_price=True)
    admin_id, admin2_id = case.sessions["admin"][0].id, case.sessions["admin2"][0].id
    _seed_budget(case, admin_id, Decimal("100.00"))
    _seed_budget(case, admin2_id, Decimal("100.00"))
    _seed_settled(case, admin2_id, "90.00")
    case.serve(iq_client_factory=_make_factory(scripts))

    sid1 = _new_session(case)
    prompt = "Compare $310m cash vs USD 1,250m debt."
    _check_walk(_send(case, sid1, 1, prompt, topicIds=["id:xp"]), 202)
    _wait_complete(case, sid1)
    _check_walk(_upload_file(case.clients["admin"], sid1, 3), 201)

    sid2 = _new_session(case)
    _check_walk(_send(case, sid2, 1, "Unknown hold"), 202)
    _wait_complete(case, sid2)
    stops_before = _check_walk(case.call("GET", "/admin/stops", who="admin2"), 200)
    settled_id = int(stops_before["unknown"][0]["holdId"])
    _check_walk(
        case.call(
            "POST",
            f"/admin/holds/{settled_id}/settle",
            {"reason": "Approved estimate", "percent": "10"},
            who="admin2",
        ),
        200,
    )

    sid_open_unknown = _new_session(case)
    _check_walk(_send(case, sid_open_unknown, 1, "Unknown hold"), 202)
    _wait_complete(case, sid_open_unknown)

    sid3 = _new_session(case)
    _check_walk(_send(case, sid3, 1, "Overrun"), 202)
    _wait_complete(case, sid3)
    _check_walk(_send(case, sid1, 4, "Follow up while stopped"), 402)
    sid_adm2 = _new_session(case, who="admin2")
    _check_walk(_send(case, sid_adm2, 1, "Monthly budget refusal", who="admin2"), 402)

    stops = _check_walk(case.call("GET", "/admin/stops", who="admin2"), 200)
    return case, sid1, int(stops["stops"][0]["id"]), settled_id


def _walk_session_and_chat_routes(case: Case, sid1: str) -> None:
    for who in ("admin", "admin2", "a"):
        _check_walk(case.call("GET", "/sessions", who=who))
        _check_walk(case.call("POST", "/sessions", {}, who=who))
        _check_walk(case.call("GET", f"/sessions/{sid1}", who=who))
        read_ep = f"/sessions/{sid1}/read"
        _check_walk(case.call("POST", read_ep, {"reason": "Audit review"}, who=who))
        _check_walk(case.call("GET", f"/sessions/{sid1}/events?after=0&wait=0", who=who))
        _check_walk(
            case.call("POST", f"/sessions/{sid1}/messages", {"rev": 1, "text": "Stale"}, who=who)
        )
        _check_walk(case.call("POST", f"/sessions/{sid1}/stop", {}, who=who))
        _check_walk(_upload_file(case.clients[who], sid1, 1))
        _check_walk(case.call("GET", "/picker?q=P", who=who))
        _check_walk(case.call("GET", "/budget", who=who))

    _check_walk(_send(case, sid1, 5, "Private topic", topicIds=["id:xq"]), 409)
    _check_walk(_send(case, sid1, 5, "Bad topic", topicIds=["id:missing"]), 400)
    _check_walk(_upload_file(case.clients["admin"], sid1, 5, mark=None), 400)
    _check_walk(case.call("GET", f"/sessions/{sid1}/events?after=0&wait=26", who="admin"), 400)

    session_reply = _check_walk(case.call("GET", f"/sessions/{sid1}", who="admin"), 200)
    answer = next(m for m in session_reply["messages"] if m["role"] == "assistant" and m["cites"])
    assert "USD 1,250m" in answer["body"] and "$310m" in answer["body"]
    events_reply = _check_walk(
        case.call("GET", f"/sessions/{sid1}/events?after=0&wait=0", who="admin"), 200
    )
    deltas = [
        e["body"]
        for e in events_reply["events"]
        if e["kind"] == "delta" and e["messageId"] == answer["id"]
    ]
    joined = "".join(deltas)
    assert joined == answer["body"] and "USD 1,250m" in joined and "$310m" in joined


def _walk_admin_routes(case: Case, stop_id: int, settled_id: int) -> None:
    analyst_id = case.sessions["a"][0].id
    for who in ("admin", "admin2", "a"):
        _check_walk(case.call("GET", "/admin/stops", who=who))
        _check_walk(
            case.call("PUT", f"/admin/budgets/{analyst_id}", {"limitUsd": "100.00"}, who=who)
        )
        _check_walk(case.call("PUT", "/admin/settings", {"cap": 8, "allowance": 2}, who=who))
        _check_walk(
            case.call(
                "POST",
                f"/admin/holds/{settled_id}/settle",
                {"reason": "Re-check", "percent": "10"},
                who=who,
            )
        )
        _check_walk(
            case.call(
                "POST", f"/admin/stops/{stop_id}/clear", {"reason": "Cleared review"}, who=who
            )
        )

    bad_budget = f"/admin/budgets/{analyst_id}"
    _check_walk(case.call("PUT", bad_budget, {"limitUsd": "5.73"}, who="admin"), 400)
    _check_walk(case.call("PUT", bad_budget, {"limitUsd": 100.0}, who="admin"), 400)
    _check_walk(
        case.call(
            "PUT", bad_budget, {"limitUsd": "200.00", "model": "copilot-terra-high"}, who="admin"
        ),
        409,
    )
    _check_walk(case.call("PUT", "/admin/settings", {"cap": 1, "allowance": 2}, who="admin"), 400)
    clear_ep = f"/admin/stops/{stop_id}/clear"
    _check_walk(case.call("POST", clear_ep, {"reason": ""}, who="admin"), 400)


def test_no_reply_carries_a_dollar_figure(settle_service: Callable[..., Case]) -> None:
    case, sid1, stop_id, settled_id = _setup_no_dollar_scenario(settle_service)
    _walk_session_and_chat_routes(case, sid1)
    _walk_admin_routes(case, stop_id, settled_id)
