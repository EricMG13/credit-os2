"""Task 32 acceptance examples: POST /connected/iq/sessions/<id>/messages."""

from __future__ import annotations

import copy
import json
import os
import re
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import ExitStack
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from unittest.mock import Mock

import copilot
import pytest
from test_iq_chat_http_wiring import Case

from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import chat, holds
from deploy_workflow.iq import runtime as iq_runtime
from deploy_workflow.iq import store as iq_store
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.spend import Sent, Spend, Usage, month_of
from deploy_workflow.model import adapter
from proof import iq_scripted_runtime as scripted
from proof import iq_seed
from react_frontend import iq_chat

LUNA = "copilot-luna-xhigh"
SOL = "copilot-sol-medium"
OPUS = "copilot-opus-high"
NANO_ONE = 100_000_000_000


def _ok_script(text: str = "ok", req_id: str = "r1") -> scripted.Script:
    return scripted.Script(
        [scripted.Delta(text), scripted.Charge(req_id, NANO_ONE), scripted.Idle()]
    )


def _make_factory(
    scripts: dict[str, scripted.Script] | None = None,
    *,
    catalogue: list[dict[str, Any]] | None = None,
    clients: list[scripted.ScriptedClient] | None = None,
) -> iq_runtime.ClientFactory:
    chosen = scripts or {}
    cat = scripted.DEFAULT_CATALOGUE if catalogue is None else catalogue
    inner = scripted.factory(lambda text: chosen.get(text, scripted.Script([])), catalogue=cat)

    def make(request: iq_runtime.ClientRequest) -> iq_runtime.IqClient:
        client = inner(request)
        if clients is not None:
            clients.append(client)
        return client

    return make


@pytest.fixture
def answer_service(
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
            test_price: bool = True,
        ) -> Case:
            if test_price:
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


def _seed_spend(
    case: Case, limit: Decimal, *, model: str = LUNA, spent: Decimal = Decimal(0)
) -> None:
    now, admin_id = datetime.now(UTC), case.sessions["admin"][0].id
    iq_store.Store(case.folder)
    spend = Spend(call=lambda _model: Decimal("1.00"))
    with ChatStore(case.folder).write() as db:
        spend.set_budget(db, admin_id, limit, model, actor_id=admin_id, now=now)
        remaining, idx = spent, 0
        while remaining > Decimal(0):
            chunk = min(remaining, Decimal("16.00"))
            sess = chat.new_session(db, admin_id, model, context_bytes=100, now=now)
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
            assert isinstance(sent, Sent)
            gen = chat.acquire_generation(db, sent.answer.id)
            assert gen is not None and chat.begin_send(db, sent.answer.id, gen, 8, now=now)
            usage = Usage(f"seed-{idx}", chunk, int(chunk * NANO_ONE), 10, 10, "stop")
            spend.record_usage(db, sess.id, usage, generation=gen, now=now)
            spend.finish(db, sent.answer.id, "complete", now=now)
            remaining -= chunk
            idx += 1


def _boot(
    answer_service: Callable[..., Case],
    *,
    limit: Decimal = Decimal("100.00"),
    model: str = LUNA,
    spent: Decimal = Decimal(0),
    factory: iq_runtime.ClientFactory | None = None,
) -> tuple[Case, str]:
    case = answer_service(listen=False)
    _seed_spend(case, limit, model=model, spent=spent)
    case.serve(iq_client_factory=factory or _make_factory())
    return case, _new_session(case)


def _new_session(case: Case) -> str:
    status, payload, raw = case.call("POST", "/sessions", {}, who="admin")
    assert status == 201, raw
    return str(payload["id"])


def _send(
    case: Case, sid: str, rev: int, text: str, **extra: Any
) -> tuple[int, dict[str, Any], str]:
    body: dict[str, Any] = {"rev": rev, "text": text, **extra}
    return case.call("POST", f"/sessions/{sid}/messages", body, who="admin")


def _wait_complete(case: Case, sid: str) -> dict[str, Any]:
    for _ in range(250):
        st, payload, raw = case.call("GET", f"/sessions/{sid}", who="admin")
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


def _session_counts(case: Case, sid: str) -> tuple[int, int, int]:
    with ChatStore(case.folder).read() as db:
        msgs = db.execute("SELECT count(*) FROM messages WHERE session_id = ?", (sid,)).fetchone()
        hds = db.execute(
            "SELECT count(*) FROM holds WHERE message_id IN "
            "(SELECT id FROM messages WHERE session_id = ?)",
            (sid,),
        ).fetchone()
        evts = db.execute("SELECT count(*) FROM events WHERE session_id = ?", (sid,)).fetchone()
        return int(msgs[0]), int(hds[0]), int(evts[0])


def _transcript(case: Case, sid: str) -> tuple[chat.Message, ...]:
    with ChatStore(case.folder).read() as db:
        return chat.transcript(db, sid)


def _turn_holds(case: Case, msg_ids: tuple[int, int]) -> int:
    with ChatStore(case.folder).read() as db:
        q = "SELECT count(*) FROM holds WHERE message_id IN (?, ?)"
        return int(db.execute(q, msg_ids).fetchone()[0])


def _patch_ruling(monkeypatch: pytest.MonkeyPatch, path: Path) -> None:
    original = adapter.check_ruling
    monkeypatch.setattr(adapter, "LIVE_RULINGS_ROOT", path.parent)

    def check(config: str, ruling_path: Path, **kwargs: Any) -> Any:
        target = path if ruling_path == iq_runtime.IQ_RULING else ruling_path
        return original(config, target, **kwargs)

    monkeypatch.setattr(adapter, "check_ruling", check)


def _write_ruling(path: Path, *configs: str) -> None:
    path.write_text(
        f"lifts: live-provider-pause\nby: user\ndate: 2026-12-18\nconfigs: {', '.join(configs)}\n",
        encoding="utf-8",
    )


def _set_opus_limit(
    case: Case, clients: list[scripted.ScriptedClient], catalogue: list[dict[str, Any]], extra: int
) -> None:
    sid0 = _new_session(case)
    assert _send(case, sid0, 1, "probe")[0] == 202
    _wait_complete(case, sid0)
    opts = clients[0].sessions[0].options
    defs = [
        {"name": t.name, "description": t.description, "parameters": t.parameters}
        for t in opts["tools"]
    ]
    tools_json = json.dumps(defs, sort_keys=True, separators=(",", ":"))
    sys_bytes = len(str(opts["system_message"]["content"]).encode("utf-8"))
    x = sys_bytes + len(tools_json.encode("utf-8"))
    opus_row = next(row for row in catalogue if row["id"] == "claude-opus-5.5")
    opus_row["capabilities"]["limits"]["max_prompt_tokens"] = x + 4096 + extra


def test_1a_1_plain_chat(answer_service: Callable[..., Case]) -> None:
    answer_text = "A covenant is a promise in a credit agreement."
    factory = _make_factory({"What is a covenant?": _ok_script(answer_text)})
    case, sid = _boot(answer_service, factory=factory)

    status, reply, raw = _send(case, sid, 1, "What is a covenant?")
    assert status == 202 and set(reply) == {"rev", "messageId", "lastSeq"}, raw
    session_reply = _wait_complete(case, sid)
    assert session_reply["messages"][1]["body"] == answer_text
    assert session_reply["messages"][1]["state"] == "complete"
    assert not (_all_keys(session_reply) & {"stage", "idea", "issuer", "publish", "viewFirst"})


def test_1a_2_budget_refusal(answer_service: Callable[..., Case]) -> None:
    clients: list[scripted.ScriptedClient] = []
    case, sid = _boot(
        answer_service, spent=Decimal("90.00"), factory=_make_factory(clients=clients)
    )
    status, payload, raw = _send(case, sid, 1, "What is a covenant?")
    assert status == 402 and payload == {
        "error": "stopped",
        "cause": "monthly budget",
        "message": iq_chat.CODES["stopped"][1],
    }, raw
    msgs = _transcript(case, sid)
    assert [(m.state, m.cause, m.hold_id) for m in msgs] == [
        ("refused", "monthly budget", None),
        ("refused", "monthly budget", None),
    ]
    assert _turn_holds(case, (msgs[0].id, msgs[1].id)) == 0
    assert all(not s.sent for client in clients for s in client.sessions)


def test_1a_3_two_tabs_send_at_once(answer_service: Callable[..., Case]) -> None:
    clients: list[scripted.ScriptedClient] = []
    steps: list[scripted.Step] = [
        scripted.Delta("ok"),
        scripted.Barrier("hold-open"),
        scripted.Charge("r1", NANO_ONE),
        scripted.Idle(),
    ]
    factory = _make_factory({"Tab send": scripted.Script(steps)}, clients=clients)
    case, sid1 = _boot(answer_service, spent=Decimal("70.00"), factory=factory)
    sid2 = _new_session(case)
    gate, results, lock = threading.Barrier(2), [], threading.Lock()

    def send_tab(sid: str) -> None:
        gate.wait(timeout=5.0)
        res = _send(case, sid, 1, "Tab send")
        with lock:
            results.append((sid, *res))

    threads = [threading.Thread(target=send_tab, args=(s,)) for s in (sid1, sid2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10.0)
    try:
        assert sorted(st for _, st, _, _ in results) == [202, 402], results
        admin_id = case.sessions["admin"][0].id
        with ChatStore(case.folder).read() as db:
            held = db.execute(
                "SELECT usd, state FROM holds WHERE account_id = ? AND state = 'held'", (admin_id,)
            ).fetchall()
            total = Spend(call=lambda _m: Decimal("1.00")).month_total(
                db, admin_id, month_of(datetime.now(UTC))
            )
        assert [(Decimal(r["usd"]), r["state"]) for r in held] == [(Decimal("16.00"), "held")]
        assert total == Decimal("86.00")
    finally:
        if clients:
            clients[0].release("hold-open")
        if winners := [sid for sid, st, _, _ in results if st == 202]:
            _wait_complete(case, winners[0])


def test_1a_7_private_issuer(answer_service: Callable[..., Case]) -> None:
    clients: list[scripted.ScriptedClient] = []
    steps: list[scripted.Step] = [
        scripted.TurnStart("t1"),
        scripted.Call("c1", "find_issuer", {}),
        scripted.Barrier("after-call"),
        scripted.Charge("r1", NANO_ONE),
        scripted.Idle(),
    ]
    factory = _make_factory({"Check Q": scripted.Script(steps)}, clients=clients)
    case, sid = _boot(answer_service, factory=factory)

    status, payload, raw = _send(case, sid, 1, "Check Q", topicIds=["id:xq"])
    assert status == 409 and payload == {
        "error": "label_would_rise",
        "message": (
            "Reading this will turn the chat private, and it cannot be made public again. "
            "You can start a separate chat instead."
        ),
    }, raw
    assert _session_counts(case, sid) == (0, 0, 0)
    with ChatStore(case.folder).read() as db:
        sess = chat.session(db, sid)
        assert sess.label == "public" and sess.rev == 1

    st2, p2, raw2 = _send(case, sid, 1, "Check Q", topicIds=["id:xq"], acceptPrivate=True)
    assert st2 == 202 and p2["rev"] == 2, raw2
    try:
        _wait_until(
            lambda: bool(clients and clients[0].sessions and clients[0].sessions[0].answered)
        )
        assert "Example Q" in clients[0].sessions[0].answered["c1"]
        with ChatStore(case.folder).read() as db:
            assert chat.session(db, sid).label == "private"
    finally:
        if clients:
            clients[0].release("after-call")
    _wait_complete(case, sid)


def test_a_stale_private_acceptance(answer_service: Callable[..., Case]) -> None:
    case, sid = _boot(answer_service, factory=_make_factory({"First": _ok_script("Done.")}))
    assert _send(case, sid, 1, "First")[0] == 202
    _wait_complete(case, sid)

    status, payload, raw = _send(case, sid, 1, "Check Q", topicIds=["id:xq"], acceptPrivate=True)
    assert status == 409 and payload["error"] == "revision_conflict", raw
    with ChatStore(case.folder).read() as db:
        sess = chat.session(db, sid)
        assert sess.label == "public" and sess.rev == 3


def test_1a_10_old_rev_is_409_with_the_transcript(answer_service: Callable[..., Case]) -> None:
    case, sid = _boot(answer_service, factory=_make_factory({"First": _ok_script("Done.")}))
    assert _send(case, sid, 1, "First")[0] == 202
    _wait_complete(case, sid)
    before_counts = _session_counts(case, sid)

    expected_status, expected_current, _ = case.call("GET", f"/sessions/{sid}", who="admin")
    assert expected_status == 200
    status, payload, raw = _send(case, sid, 1, "Stale send")
    assert status == 409 and payload["error"] == "revision_conflict", raw
    assert payload["current"] == expected_current and _session_counts(case, sid) == before_counts


def test_1a_12_models(answer_service: Callable[..., Case]) -> None:
    case = answer_service(listen=False, test_price=False)
    _seed_spend(case, Decimal("1000.00"), model=LUNA)
    case.serve(iq_client_factory=_make_factory({"Ping": _ok_script()}))
    admin_id, now = case.sessions["admin"][0].id, datetime.now(UTC)

    models = ((LUNA, Decimal("5.736")), (SOL, Decimal("114.72")), (OPUS, Decimal("175.36")))
    for model, expected in models:
        with ChatStore(case.folder).write() as db:
            Spend().set_budget(db, admin_id, Decimal("1000.00"), model, actor_id=admin_id, now=now)
        sid = _new_session(case)
        status, reply, raw = _send(case, sid, 1, "Ping")
        assert status == 202, raw
        with ChatStore(case.folder).read() as db:
            hold = db.execute(
                "SELECT usd FROM holds WHERE message_id = ?", (reply["messageId"],)
            ).fetchone()
        assert Decimal(hold["usd"]) == expected
        _wait_complete(case, sid)

    with ChatStore(case.folder).write() as db:
        terra = chat.new_session(db, admin_id, "copilot-terra-high", context_bytes=100, now=now)
    st, err, raw_err = _send(case, terra.id, 1, "Ping")
    assert st == 409 and err["error"] == "model_unavailable", raw_err
    assert _session_counts(case, terra.id) == (0, 0, 0)


def test_a_paused_configuration_is_refused_before_reserving(
    answer_service: Callable[..., Case], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ruling_path = tmp_path / "ruling.md"
    _write_ruling(ruling_path, LUNA)
    _patch_ruling(monkeypatch, ruling_path)
    clients: list[scripted.ScriptedClient] = []
    case, luna_sid = _boot(
        answer_service,
        limit=Decimal("1000.00"),
        factory=_make_factory({"Hi": _ok_script()}, clients=clients),
    )
    assert _send(case, luna_sid, 1, "Hi")[0] == 202
    _wait_complete(case, luna_sid)

    admin_id = case.sessions["admin"][0].id
    with ChatStore(case.folder).write() as db:
        opus = chat.new_session(db, admin_id, OPUS, context_bytes=100, now=datetime.now(UTC))
        db.execute("UPDATE sessions SET sdk_session_id = 's-opus' WHERE id = ?", (opus.id,))

    st, payload, raw = _send(case, opus.id, 1, "Hi")
    assert st == 409 and payload["error"] == "runtime_unavailable", raw
    assert _session_counts(case, opus.id) == (0, 0, 0) and clients[0].resumed == 0
    with ChatStore(case.folder).read() as db:
        assert chat.session(db, opus.id).state == "open"

    _write_ruling(ruling_path, LUNA, OPUS)
    assert _send(case, opus.id, 1, "Hi")[0] == 202
    _wait_complete(case, opus.id)


def test_a_model_the_seat_does_not_list(answer_service: Callable[..., Case]) -> None:
    catalogue = [row for row in scripted.DEFAULT_CATALOGUE if row["id"] != "claude-opus-5.5"]
    case, sid = _boot(answer_service, model=OPUS, factory=_make_factory(catalogue=catalogue))
    status, payload, raw = _send(case, sid, 1, "Hello")
    assert status == 409 and payload["error"] == "model_unavailable", raw
    assert _session_counts(case, sid) == (0, 0, 0)


def test_a_seat_with_dearer_default_prices(answer_service: Callable[..., Case]) -> None:
    catalogue = copy.deepcopy(scripted.DEFAULT_CATALOGUE)
    catalogue[0]["billing"] = {
        "tokenPrices": {
            "batchSize": 1_000_000,
            "inputPrice": 26.0,
            "cacheReadPrice": 1.0,
            "outputPrice": 76.0,
        }
    }
    case, sid = _boot(answer_service, factory=_make_factory(catalogue=catalogue))
    status, payload, raw = _send(case, sid, 1, "Hello")
    assert status == 409 and set(payload) == {"error", "message"}, raw
    assert payload["error"] == "model_unavailable" and re.search(r"\d", raw) is None
    assert _session_counts(case, sid) == (0, 0, 0)


def test_a_first_send_that_fits_by_text_alone(answer_service: Callable[..., Case]) -> None:
    catalogue = copy.deepcopy(scripted.DEFAULT_CATALOGUE)
    clients: list[scripted.ScriptedClient] = []
    factory = _make_factory(
        {"probe": _ok_script("k"), "aaa": _ok_script("k")}, catalogue=catalogue, clients=clients
    )
    case, _ = _boot(answer_service, model=OPUS, factory=factory)
    _set_opus_limit(case, clients, catalogue, 3)

    sid1 = _new_session(case)
    assert _send(case, sid1, 1, "aaa")[0] == 202
    _wait_complete(case, sid1)

    sid2 = _new_session(case)
    status, payload, raw = _send(case, sid2, 1, "aaaa")
    assert status == 413 and payload == {
        "error": "will_not_fit",
        "message": "This chat is too long for its model. Continue in a new chat.",
    }, raw
    msgs = _transcript(case, sid2)
    assert [m.state for m in msgs] == ["refused", "refused"]
    assert _turn_holds(case, (msgs[0].id, msgs[1].id)) == 0


def test_a_chat_too_long_for_its_model_is_413(answer_service: Callable[..., Case]) -> None:
    catalogue = copy.deepcopy(scripted.DEFAULT_CATALOGUE)
    clients: list[scripted.ScriptedClient] = []
    scripts = {"probe": _ok_script("k"), "hello": _ok_script("0123456789abcdef", "r2")}
    factory = _make_factory(scripts, catalogue=catalogue, clients=clients)
    case, _ = _boot(answer_service, model=OPUS, factory=factory)
    _set_opus_limit(case, clients, catalogue, 20)

    sid = _new_session(case)
    assert _send(case, sid, 1, "hello")[0] == 202
    _wait_complete(case, sid)
    status, payload, raw = _send(case, sid, 3, "a")
    assert status == 413 and payload["error"] == "will_not_fit", raw
    assert payload["message"] == iq_chat.CODES["will_not_fit"][1]
    msgs = _transcript(case, sid)
    assert [(m.state, m.cause) for m in msgs[2:]] == [("refused", "too long for its model")] * 2
    assert _turn_holds(case, (msgs[2].id, msgs[3].id)) == 0


def test_the_real_runtime_is_refused_without_a_ruling(
    answer_service: Callable[..., Case], monkeypatch: pytest.MonkeyPatch
) -> None:
    recorder = Mock(side_effect=AssertionError("CopilotClient was constructed"))
    monkeypatch.setattr(copilot, "CopilotClient", recorder)
    case = answer_service(listen=False)
    _seed_spend(case, Decimal("100.00"))
    case.serve(environ={}, iq_client_factory=None)
    sid = _new_session(case)

    status, payload, raw = _send(case, sid, 1, "What is a covenant?")
    assert status == 409 and payload["error"] == "runtime_unavailable", raw
    assert _session_counts(case, sid) == (0, 0, 0)
    recorder.assert_not_called()


def test_a_wrapped_real_factory_is_refused_too(
    answer_service: Callable[..., Case], monkeypatch: pytest.MonkeyPatch
) -> None:
    recorder = Mock(side_effect=AssertionError("CopilotClient was constructed"))
    monkeypatch.setattr(copilot, "CopilotClient", recorder)
    _patch_ruling(monkeypatch, Path(__file__))
    case, sid = _boot(answer_service, factory=lambda req: iq_runtime.real_client(req))

    status, payload, raw = _send(case, sid, 1, "What is a covenant?")
    assert status == 409 and payload["error"] == "runtime_unavailable", raw
    assert _session_counts(case, sid) == (0, 0, 0)
    recorder.assert_not_called()


def test_an_unusable_runtime_refuses_sends(
    answer_service: Callable[..., Case], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(iq_runtime, "_FORCE_S", 0.05)
    monkeypatch.setattr(iq_runtime, "_STOP_S", 0.05)
    runtimes: list[iq_runtime.Runtime] = []
    original_init = iq_runtime.Runtime.__init__

    def tracked_init(self_rt: iq_runtime.Runtime, *args: Any, **kwargs: Any) -> None:
        original_init(self_rt, *args, **kwargs)
        runtimes.append(self_rt)

    monkeypatch.setattr(iq_runtime.Runtime, "__init__", tracked_init)
    clients: list[scripted.ScriptedClient] = []
    scripts = {
        "hang": scripted.Script([scripted.Barrier("hang")], ack="never", force_stop_hangs=True)
    }
    case, sid1 = _boot(answer_service, factory=_make_factory(scripts, clients=clients))
    sid2 = _new_session(case)
    assert _send(case, sid1, 1, "hang")[0] == 202
    _wait_until(lambda: bool(clients and clients[0].created >= 1))
    admin_id = case.sessions["admin"][0].id
    assert runtimes[0].run(runtimes[0].terminate(admin_id)).result(5.0) is False
    assert runtimes[0].unusable(admin_id) is True

    status, payload, raw = _send(case, sid2, 1, "After failure")
    assert status == 409 and payload["error"] == "runtime_unavailable", raw
    assert _session_counts(case, sid2) == (0, 0, 0)


def test_the_reply_carries_the_new_rev(answer_service: Callable[..., Case]) -> None:
    factory = _make_factory({"First": _ok_script(req_id="r1"), "Second": _ok_script(req_id="r2")})
    case, sid = _boot(answer_service, factory=factory)

    st1, rep1, raw1 = _send(case, sid, 1, "First")
    assert st1 == 202 and rep1["rev"] == 2, raw1
    assert isinstance(rep1["messageId"], int) and rep1["lastSeq"] >= 1
    _wait_complete(case, sid)

    st2, rep2, raw2 = _send(case, sid, 3, "Second", topicIds=["id:xq"], acceptPrivate=True)
    assert st2 == 202 and rep2["rev"] == 4 and rep2["lastSeq"] > rep1["lastSeq"], raw2
    done = _wait_complete(case, sid)
    assert done["rev"] == 5 and done["label"] == "private"
