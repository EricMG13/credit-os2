"""Task 34 acceptance examples: GET /connected/iq/sessions/<id>/events?after&wait."""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing, contextmanager
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import pytest
from test_coverage_idor_http_answer_key import _Client
from test_iq_chat_http_wiring import NOW, Case, _serve

from deploy_workflow.accounts import sessions
from deploy_workflow.accounts import store as accounts
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import chat, holds
from deploy_workflow.iq import runner as iq_runner
from deploy_workflow.iq import runtime as iq_runtime
from deploy_workflow.iq import store as iq_store
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.spend import Spend
from proof import iq_scripted_runtime as scripted
from proof import iq_seed

LUNA = "copilot-luna-xhigh"
NANO_ONE = 100_000_000_000


def _make_factory(
    scripts: dict[str, scripted.Script] | None = None,
    *,
    clients: list[scripted.ScriptedClient] | None = None,
) -> iq_runtime.ClientFactory:
    chosen = scripts or {}
    inner = scripted.factory(lambda text: chosen.get(text, scripted.Script([])))

    def make(request: iq_runtime.ClientRequest) -> iq_runtime.IqClient:
        client = inner(request)
        if clients is not None:
            assert isinstance(client, scripted.ScriptedClient)
            clients.append(client)
        return client

    return make


@pytest.fixture
def events_service(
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
            iq_client_factory: iq_runtime.ClientFactory | None = None,
        ) -> Case:
            monkeypatch.setattr(holds, "worst_case_call", lambda _model: Decimal("1.00"))
            temp_dir = None if os.name == "nt" else "/tmp"
            base = cleanup.enter_context(TemporaryDirectory(dir=temp_dir))
            folder = tmp_path / f"accounts-{Path(base).name}"
            case = Case(Layout(Path(base)), folder, web, cleanup.enter_context(ExitStack()))
            iq_seed.publish(case.layout, "base")
            if listen:
                case.serve(iq_client_factory=iq_client_factory or _make_factory())
            return case

        yield start


def _seed_budget(case: Case, limit: Decimal = Decimal("100.00")) -> None:
    now, admin_id = datetime.now(UTC), case.sessions["admin"][0].id
    iq_store.Store(case.folder)
    spend = Spend(call=lambda _model: Decimal("1.00"))
    with ChatStore(case.folder).write() as db:
        spend.set_budget(db, admin_id, limit, LUNA, actor_id=admin_id, now=now)


def _boot(
    events_service: Callable[..., Case],
    *,
    factory: iq_runtime.ClientFactory | None = None,
    limit: Decimal = Decimal("100.00"),
) -> tuple[Case, str]:
    case = events_service(listen=False)
    _seed_budget(case, limit=limit)
    case.serve(iq_client_factory=factory or _make_factory())
    st, payload, raw = case.call("POST", "/sessions", {}, who="admin")
    assert st == 201, raw
    return case, str(payload["id"])


def _send(case: Case, sid: str, rev: int, text: str) -> tuple[int, dict[str, Any], str]:
    return case.call("POST", f"/sessions/{sid}/messages", {"rev": rev, "text": text}, who="admin")


def _wait_until(predicate: Callable[[], bool]) -> None:
    for _ in range(250):
        if predicate():
            return
        time.sleep(0.02)
    raise AssertionError("condition did not hold in time")


def _wait_complete(case: Case, sid: str) -> dict[str, Any]:
    for _ in range(250):
        st, payload, raw = case.call("GET", f"/sessions/{sid}", who="admin")
        assert st == 200, raw
        if payload["messages"] and all(m["state"] not in chat.RUNNING for m in payload["messages"]):
            return payload
        time.sleep(0.02)
    raise AssertionError("message did not finish in time")


def _events(case: Case, sid: str, *, after: int = 0, wait: int = 0) -> dict[str, Any]:
    ep = f"/sessions/{sid}/events?after={after}&wait={wait}"
    st, payload, raw = case.call("GET", ep, who="admin")
    assert st == 200, raw
    return payload


def _has_delta(case: Case, sid: str, after: int, text: str) -> bool:
    with ChatStore(case.folder).read() as db:
        batch = chat.events_after(db, sid, after)
    return any(e.kind == "delta" and e.body == text for e in batch.events)


def test_1a_19_events_after_the_last_seq(
    events_service: Callable[..., Case], monkeypatch: pytest.MonkeyPatch
) -> None:
    clients: list[scripted.ScriptedClient] = []
    first_chunk, second_chunk = "A" * 520, "B" * 520
    steps: list[scripted.Step] = [
        scripted.Delta(first_chunk),
        scripted.Barrier("p1"),
        scripted.Delta(second_chunk),
        scripted.Barrier("p2"),
        scripted.Idle(),
    ]
    factory = _make_factory({"Two chunks": scripted.Script(steps)}, clients=clients)
    case, sid = _boot(events_service, factory=factory)

    try:
        assert _send(case, sid, 1, "Two chunks")[0] == 202
        _wait_until(lambda: _has_delta(case, sid, 0, first_chunk))
        drawn = _events(case, sid, after=0, wait=0)
        last_drawn = int(drawn["lastSeq"])
        assert drawn["events"][-1]["kind"] == "delta"
        assert drawn["events"][-1]["body"] == first_chunk

        clients[0].release("p1")
        _wait_until(lambda: _has_delta(case, sid, last_drawn, second_chunk))

        missed = _events(case, sid, after=last_drawn, wait=0)
        seqs = [int(e["seq"]) for e in missed["events"]]
        assert seqs == sorted(seqs) and all(seq > last_drawn for seq in seqs)
        assert [e["body"] for e in missed["events"] if e["kind"] == "delta"] == [second_chunk]
        assert missed["lastSeq"] == seqs[-1] and missed["more"] is False
        assert _events(case, sid, after=last_drawn, wait=0) == missed

        crashed = threading.Event()
        original_last_act = iq_runner.Runner._last_act

        def skip_last_act(*_args: object, **_kwargs: object) -> None:
            crashed.set()

        monkeypatch.setattr(iq_runner.Runner, "_last_act", skip_last_act)
        clients[0].release("p2")
        assert crashed.wait(timeout=5.0)
        case.close()
        monkeypatch.setattr(iq_runner.Runner, "_last_act", original_last_act)

        case.serve(iq_client_factory=factory)
        st_sess, sess_payload, sess_raw = case.call("GET", f"/sessions/{sid}", who="admin")
        assert st_sess == 200, sess_raw
        assert sess_payload["messages"][1]["state"] == "interrupted"
        assert sess_payload["messages"][1]["body"] == first_chunk + second_chunk

        restarted = _events(case, sid, after=last_drawn, wait=0)
        assert [e["body"] for e in restarted["events"] if e["kind"] == "delta"] == [second_chunk]
        tail = restarted["events"][-1]
        assert tail["kind"] == "state" and json.loads(tail["body"])["state"] == "interrupted"
        assert restarted["lastSeq"] == tail["seq"] and restarted["more"] is False
    finally:
        if clients:
            clients[0].release("p1")
            clients[0].release("p2")


def test_events_wait_returns_on_a_write_and_at_its_bound(
    events_service: Callable[..., Case], monkeypatch: pytest.MonkeyPatch
) -> None:
    entered, read_lock, open_reads = threading.Event(), threading.Lock(), 0
    reads_at_wait: list[int] = []
    orig_read = ChatStore.read
    orig_wait = chat.Waiters.wait

    @contextmanager
    def tracked_read(self_store: ChatStore) -> Iterator[sqlite3.Connection]:
        nonlocal open_reads
        with read_lock:
            open_reads += 1
        try:
            with orig_read(self_store) as db:
                yield db
        finally:
            with read_lock:
                open_reads -= 1

    def observed_wait(waiters: chat.Waiters, session_id: str, seen: int, seconds: float) -> int:
        with read_lock:
            reads_at_wait.append(open_reads)
        entered.set()
        return orig_wait(waiters, session_id, seen, seconds)

    monkeypatch.setattr(ChatStore, "read", tracked_read)
    monkeypatch.setattr(chat.Waiters, "wait", observed_wait)
    case, sid = _boot(events_service)

    bad_queries = (
        "wait=26",
        "wait=-1",
        "wait=abc",
        "after=-1",
        "after=abc",
        "after=1.5",
        "wait=1.5",
        "after=" + "9" * 5000,
        "wait=" + "0" * 5000,
        "after=1&after=2",
        "wait=1&wait=2",
        "after=",
        "wait=",
        f"after={1 << 63}",
        "&".join(f"k{i}=1" for i in range(17)),
    )
    for bad in bad_queries:
        bad_st, bad_payload, _ = case.call("GET", f"/sessions/{sid}/events?{bad}", who="admin")
        assert bad_st == 400 and bad_payload["error"] == "invalid_request", bad

    t0 = time.monotonic()
    bound_st, bound_payload, bound_raw = case.call(
        "GET", f"/sessions/{sid}/events?after=3&wait=1", who="admin"
    )
    bound_elapsed = time.monotonic() - t0
    assert bound_st == 200 and bound_elapsed >= 0.8, (bound_elapsed, bound_raw)
    assert bound_payload == {"events": [], "lastSeq": 3, "more": False}

    entered.clear()
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(
            case.call, "GET", f"/sessions/{sid}/events?after=0&wait=25", None, who="admin"
        )
        assert entered.wait(timeout=5.0)
        wrote_at = time.monotonic()
        send_st, _, send_raw = _send(case, sid, 1, "Wake poll")
        assert send_st == 202, send_raw
        wake_st, wake_payload, wake_raw = pending.result(timeout=5.0)
        wake_elapsed = time.monotonic() - wrote_at
    assert reads_at_wait == [0, 0]
    assert wake_st == 200 and wake_elapsed < 2.0, (wake_elapsed, wake_raw)
    assert wake_payload["events"] and wake_payload["events"][0]["seq"] == 1
    assert wake_payload["lastSeq"] == wake_payload["events"][-1]["seq"]


def test_the_read_and_wait_race(
    events_service: Callable[..., Case], monkeypatch: pytest.MonkeyPatch
) -> None:
    waiters_box: list[chat.Waiters] = []
    orig_init = chat.Waiters.__init__

    def capture_waiters(self_waiters: chat.Waiters) -> None:
        orig_init(self_waiters)
        waiters_box.append(self_waiters)

    monkeypatch.setattr(chat.Waiters, "__init__", capture_waiters)
    case, sid = _boot(events_service)

    orig_events_after = chat.events_after
    raced = False

    def racing_events_after(
        db: sqlite3.Connection, session_id: str, after: int, limit: int = 500
    ) -> chat.Batch:
        nonlocal raced
        batch = orig_events_after(db, session_id, after, limit=limit)
        if not raced and session_id == sid:
            raced = True
            with ChatStore(case.folder).write() as wdb:
                chat.raise_label(wdb, sid, now=NOW)
            waiters_box[0].bump(sid)
        return batch

    monkeypatch.setattr(chat, "events_after", racing_events_after)
    started = time.monotonic()
    st, payload, raw = case.call("GET", f"/sessions/{sid}/events?after=0&wait=25", who="admin")
    elapsed = time.monotonic() - started
    assert raced is True and st == 200 and elapsed < 2.0, (elapsed, raw)
    assert payload == {
        "events": [
            {"seq": 1, "messageId": None, "kind": "notice", "body": "This chat is now private."}
        ],
        "lastSeq": 1,
        "more": False,
    }


def test_a_501_event_replay(events_service: Callable[..., Case]) -> None:
    case, sid = _boot(events_service)
    with ChatStore(case.folder).write() as db:
        db.executemany(
            "INSERT INTO events (session_id, seq, kind, body, at) VALUES (?, ?, 'notice', ?, ?)",
            [(sid, seq, f"Notice {seq}", NOW.isoformat()) for seq in range(1, 502)],
        )

    page1 = _events(case, sid, after=0, wait=0)
    assert [e["seq"] for e in page1["events"]] == list(range(1, 501))
    assert (page1["lastSeq"], page1["more"]) == (500, True)
    assert set(page1["events"][0]) == {"seq", "messageId", "kind", "body"}

    page2 = _events(case, sid, after=500, wait=0)
    assert page2 == {
        "events": [{"seq": 501, "messageId": None, "kind": "notice", "body": "Notice 501"}],
        "lastSeq": 501,
        "more": False,
    }


def test_two_tabs_replay_the_same_sequence(events_service: Callable[..., Case]) -> None:
    script = scripted.Script(
        [
            scripted.Delta("One " * 130),
            scripted.Delta("Two " * 130),
            scripted.Charge("r1", NANO_ONE),
            scripted.Idle(),
        ]
    )
    case, sid = _boot(events_service, factory=_make_factory({"Replay": script}))
    assert _send(case, sid, 1, "Replay")[0] == 202
    _wait_complete(case, sid)

    token = case.clients["admin"].token
    tab1, tab2 = _Client(case.server, token), _Client(case.server, token)
    st1, batch1, raw1 = tab1.send("GET", f"/connected/iq/sessions/{sid}/events?after=0&wait=0")
    st2, batch2, raw2 = tab2.send("GET", f"/connected/iq/sessions/{sid}/events?after=0&wait=0")
    assert st1 == 200 and st2 == 200, (raw1, raw2)
    assert batch1 == batch2 and len(batch1["events"]) >= 4
    mid_seq = batch1["events"][1]["seq"]
    st1_mid, tail1, _ = tab1.send(
        "GET", f"/connected/iq/sessions/{sid}/events?after={mid_seq}&wait=0"
    )
    st2_mid, tail2, _ = tab2.send(
        "GET", f"/connected/iq/sessions/{sid}/events?after={mid_seq}&wait=0"
    )
    assert st1_mid == 200 and st2_mid == 200 and tail1 == tail2
    assert tail1["events"] == batch1["events"][2:]
    joined = "".join(e["body"] for e in batch1["events"] if e["kind"] == "delta")
    assert joined == ("One " * 130) + ("Two " * 130)


def test_switching_sessions_wakes_nothing(
    events_service: Callable[..., Case], monkeypatch: pytest.MonkeyPatch
) -> None:
    entered = threading.Event()
    orig_wait = chat.Waiters.wait

    def observed_wait(waiters: chat.Waiters, session_id: str, seen: int, seconds: float) -> int:
        entered.set()
        return orig_wait(waiters, session_id, seen, seconds)

    monkeypatch.setattr(chat.Waiters, "wait", observed_wait)
    reply = "Second reply."
    script = scripted.Script([scripted.Delta(reply), scripted.Idle()])
    case, sid1 = _boot(events_service, factory=_make_factory({"Second session": script}))
    st2, p2, raw2 = case.call("POST", "/sessions", {}, who="admin")
    assert st2 == 201, raw2
    sid2 = str(p2["id"])

    with ThreadPoolExecutor(max_workers=1) as pool:
        t0 = time.monotonic()
        pending = pool.submit(
            case.call, "GET", f"/sessions/{sid1}/events?after=0&wait=2", None, who="admin"
        )
        assert entered.wait(timeout=5.0)
        send_st, _, send_raw = _send(case, sid2, 1, "Second session")
        assert send_st == 202, send_raw
        answer = _wait_complete(case, sid2)["messages"][-1]
        assert (answer["state"], answer["body"]) == ("complete", reply)
        assert not pending.done()
        st1, payload1, raw1 = pending.result(timeout=5.0)
        elapsed = time.monotonic() - t0
    assert st1 == 200 and elapsed >= 1.8, (elapsed, raw1)
    assert payload1 == {"events": [], "lastSeq": 0, "more": False}
    assert len(_events(case, sid2, after=0, wait=0)["events"]) >= 1


def test_a_fifth_waiting_request_answers_at_once(
    events_service: Callable[..., Case], monkeypatch: pytest.MonkeyPatch
) -> None:
    clients: list[scripted.ScriptedClient] = []
    steps: list[scripted.Step] = [scripted.Barrier("hold-open"), scripted.Idle()]
    factory = _make_factory({"Hold": scripted.Script(steps)}, clients=clients)
    lock, wait_count, four_waiting = threading.Lock(), 0, threading.Event()
    orig_wait = chat.Waiters.wait

    def counting_wait(waiters: chat.Waiters, session_id: str, seen: int, seconds: float) -> int:
        nonlocal wait_count
        with lock:
            wait_count += 1
            if wait_count == 4:
                four_waiting.set()
        return orig_wait(waiters, session_id, seen, seconds)

    monkeypatch.setattr(chat.Waiters, "wait", counting_wait)
    case, sid = _boot(events_service, factory=factory)
    st2, p2, raw2 = case.call("POST", "/sessions", {}, who="admin")
    assert st2 == 201, raw2
    sid2 = str(p2["id"])

    try:
        assert _send(case, sid, 1, "Hold")[0] == 202
        _wait_until(lambda: bool(clients and clients[0].sessions and clients[0].sessions[0].sent))
        base_seq = int(_events(case, sid, after=0, wait=0)["lastSeq"])

        with ThreadPoolExecutor(max_workers=4) as pool:
            held = [
                pool.submit(
                    case.call,
                    "GET",
                    f"/sessions/{sid}/events?after={base_seq}&wait=25",
                    None,
                    who="admin",
                )
                for _ in range(4)
            ]
            assert four_waiting.wait(timeout=5.0)

            t0 = time.monotonic()
            fifth_st, fifth_payload, fifth_raw = case.call(
                "GET", f"/sessions/{sid}/events?after={base_seq}&wait=25", who="admin"
            )
            assert time.monotonic() - t0 < 1.0 and fifth_st == 200, fifth_raw
            assert fifth_payload == {"events": [], "lastSeq": base_seq, "more": False}

            assert _send(case, sid2, 1, "Other")[0] == 202
            stop_st, stop_payload, stop_raw = case.call(
                "POST", f"/sessions/{sid}/stop", {}, who="admin"
            )
            assert stop_st == 200 and stop_payload == {"stopped": True}, stop_raw

            clients[0].release("hold-open")
            results = [fut.result(timeout=5.0) for fut in held]
        for st, payload, raw in results:
            assert st == 200, raw
            assert any(e["kind"] == "state" for e in payload["events"])
        _wait_complete(case, sid)
        tail_seq = int(_events(case, sid, after=0, wait=0)["lastSeq"])
        t1 = time.monotonic()
        follow_st, follow_payload, follow_raw = case.call(
            "GET", f"/sessions/{sid}/events?after={tail_seq}&wait=1", who="admin"
        )
        assert follow_st == 200 and time.monotonic() - t1 >= 0.8, follow_raw
        assert follow_payload == {"events": [], "lastSeq": tail_seq, "more": False}
    finally:
        if clients:
            clients[0].release("hold-open")


def test_global_waiter_ceiling_answers_at_once(
    events_service: Callable[..., Case], monkeypatch: pytest.MonkeyPatch
) -> None:
    waiters_box: list[chat.Waiters] = []
    orig_init = chat.Waiters.__init__

    def capture_waiters(self_waiters: chat.Waiters) -> None:
        orig_init(self_waiters)
        waiters_box.append(self_waiters)

    monkeypatch.setattr(chat.Waiters, "__init__", capture_waiters)
    case, sid = _boot(events_service)
    waiters = waiters_box[0]
    assert [waiters.enter(acct) for acct in range(101, 104) for _ in range(4)] == [True] * 12

    t0 = time.monotonic()
    st, payload, raw = case.call("GET", f"/sessions/{sid}/events?after=0&wait=25", who="admin")
    assert st == 200 and time.monotonic() - t0 < 1.0, raw
    assert payload == {"events": [], "lastSeq": 0, "more": False}

    waiters.leave(101)
    t1 = time.monotonic()
    st2, payload2, raw2 = case.call("GET", f"/sessions/{sid}/events?after=0&wait=1", who="admin")
    assert st2 == 200 and time.monotonic() - t1 >= 0.8, raw2
    assert payload2 == {"events": [], "lastSeq": 0, "more": False}


def _observe_waiters(
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[list[chat.Waiters], threading.Event]:
    waiters_box: list[chat.Waiters] = []
    entered = threading.Event()
    orig_init = chat.Waiters.__init__
    orig_wait = chat.Waiters.wait

    def capture_waiters(self_waiters: chat.Waiters) -> None:
        orig_init(self_waiters)
        waiters_box.append(self_waiters)

    def observed_wait(waiters: chat.Waiters, session_id: str, seen: int, seconds: float) -> int:
        entered.set()
        return orig_wait(waiters, session_id, seen, seconds)

    monkeypatch.setattr(chat.Waiters, "__init__", capture_waiters)
    monkeypatch.setattr(chat.Waiters, "wait", observed_wait)
    return waiters_box, entered


def _wait_and_mutate(
    client: _Client,
    sid: str,
    entered: threading.Event,
    waiters: chat.Waiters,
    mutate: Callable[[], None],
) -> tuple[int, dict[str, Any], str]:
    entered.clear()
    with ThreadPoolExecutor(max_workers=1) as pool:
        ep = f"/connected/iq/sessions/{sid}/events?after=0&wait=25"
        pending = pool.submit(client.send, "GET", ep)
        assert entered.wait(timeout=5.0)
        mutate()
        waiters.bump(sid)
        return pending.result(timeout=5.0)


def test_mid_wait_demotion_sign_out_and_disable_are_refused(
    events_service: Callable[..., Case], monkeypatch: pytest.MonkeyPatch
) -> None:
    waiters_box, entered = _observe_waiters(monkeypatch)
    case, sid = _boot(events_service)
    waiters = waiters_box[0]
    admin_id = case.sessions["admin"][0].id
    client = case.clients["admin"]

    def demote() -> None:
        with closing(accounts.open_db(case.folder, create=False)) as db:
            accounts.set_profile_type(db, admin_id, "analyst")

    st_demote, body_demote, raw_demote = _wait_and_mutate(client, sid, entered, waiters, demote)
    assert st_demote == 404 and body_demote["error"] == "not_found", raw_demote

    with closing(accounts.open_db(case.folder, create=False)) as db:
        accounts.set_profile_type(db, admin_id, "admin")
        token = client.token
        assert token is not None

    def sign_out() -> None:
        with closing(accounts.open_db(case.folder, create=False)) as db:
            sessions.end_session(db, token)

    st_out, body_out, raw_out = _wait_and_mutate(client, sid, entered, waiters, sign_out)
    assert st_out == 401 and body_out["error"] == "unauthorized", raw_out

    with closing(accounts.open_db(case.folder, create=False)) as db:
        client.token = sessions.mint_session(db, admin_id, now=datetime.now(UTC))

    def disable() -> None:
        with closing(accounts.open_db(case.folder, create=False)) as db:
            accounts.disable_account(db, admin_id)

    st_dis, body_dis, raw_dis = _wait_and_mutate(client, sid, entered, waiters, disable)
    assert st_dis == 401 and body_dis["error"] == "unauthorized", raw_dis


def test_mid_wait_local_user_disable_is_401(
    events_service: Callable[..., Case], monkeypatch: pytest.MonkeyPatch
) -> None:
    waiters_box, entered = _observe_waiters(monkeypatch)
    case = events_service(listen=False)
    cli = case.web.parent / "copilot-runtime"
    cli.touch()
    env = {"COPILOT_GITHUB_TOKEN": "fixture-credential", "COPILOT_CLI_PATH": str(cli)}
    with _serve(
        case.layout.root,
        case.web,
        environ=env,
        accounts_dir=case.folder,
        local_user="Local Admin",
        iq_client_factory=_make_factory(),
    ) as server:
        waiters = waiters_box[-1]
        client = _Client(server)
        st, created, raw = client.send("POST", "/connected/iq/sessions", {})
        assert st == 201, raw
        sid = str(created["id"])
        with closing(accounts.open_db(case.folder, create=False)) as db:
            row = db.execute(
                "SELECT id FROM accounts WHERE identity_key = ?", (accounts.LOCAL_IDENTITY_KEY,)
            ).fetchone()
            assert row is not None
            local_id = int(row["id"])

        def disable_local() -> None:
            with closing(accounts.open_db(case.folder, create=False)) as db:
                accounts.disable_account(db, local_id)

        st_dis, body_dis, raw_dis = _wait_and_mutate(client, sid, entered, waiters, disable_local)
        assert st_dis == 401 and body_dis["error"] == "unauthorized", raw_dis
