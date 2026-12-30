"""EX-50A-04 and EX-50A-11b [CONTROLLED-OFFLINE-FIXTURE]."""

import asyncio
import json
import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
import test_iq_chat_http_wiring as wiring
from p7_storage_fixtures import make_current_stores as _make_nine
from test_ae8_storage_isolation_backup_answer_key import _zones, _Zones
from test_iq_30b_keep_compare import MEMBERS, UNAVAILABLE, _sealed_comparison_body
from test_iq_50a_observations import NOW, POLICY, SAMPLE, _approve, _draft
from test_iq_50a_registry_rights import DEFINITION, _change
from test_iq_50a_schema_migration import _write_authority
from test_iq_chat_http_files import _disk_files, _std_headers, _upload, _wait_complete
from test_iq_chat_http_wiring import iq_service
from test_iq_continue import _dest_of

from deploy_workflow.accounts import sessions
from deploy_workflow.accounts import store as accounts
from deploy_workflow.accounts.store import Account, utc_text
from deploy_workflow.iq import (
    chains,
    chat,
    drafts,
    forks,
    gates,
    holds,
    install,
    outbound,
    queue,
    runner,
)
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.connector_observations import (
    evaluate_session_connector_rights,
    pin_observation_to_note,
    record_observation,
)
from deploy_workflow.iq.connectors import (
    ConnectorConflict,
    ConnectorRights,
    register_connector,
    retire_connector,
    suspend_connector,
)
from deploy_workflow.storage_core.external_authority import AUTHORITY_ENV, read_authority
from deploy_workflow.storage_core.host_private import open_host_private
from proof import iq_scripted_runtime as scripted
from proof import iq_seed
from react_frontend import _handler, iq_admission, iq_chat, iq_chat_v2, iq_selections
from react_frontend.auth_routes import AuthRoutes
from tools.backup_stores import backup, restore

__all__ = ["iq_service"]

MARKER = "Pinned connector marker 4.25x"
BEFORE = NOW - timedelta(seconds=1)
MISSING = {"error": "not_found", "message": "Not found."}


@pytest.fixture
def pinned_chat(iq_service, tmp_path, monkeypatch):
    case = iq_service(listen=False)
    runs = tuple(iq_seed._Run(f"{k}1", f"ISS-{k}", MARKER if k == "G" else k) for k in "ABCDEFG")
    monkeypatch.setitem(iq_seed._SCENARIOS, "connector", iq_seed._BASE + runs)
    iq_seed.publish(case.layout, "connector")
    private, authority = tmp_path / "host", tmp_path / "authority.json"
    _write_authority(authority, revoked_grants=[])
    monkeypatch.setenv(AUTHORITY_ENV, str(authority))
    clock = SimpleNamespace(now=BEFORE)
    monkeypatch.setattr(iq_chat, "_now", lambda: clock.now)
    case.arrivals = []
    case.script_steps = []

    def script(text):
        if text:
            case.arrivals.append(text)
            if case.script_steps:
                return scripted.Script(case.script_steps)
        return scripted.Script([scripted.TurnStart("t1"), scripted.Delta(MARKER), scripted.Idle()])

    with patch.object(wiring, "make_server", partial(wiring.make_server, host_private_dir=private)):
        case.serve(iq_client_factory=scripted.factory(script))
    owner = _admin(case)
    deps = _dep(case)
    with deps.store.write() as db:
        deps.spend.set_budget(
            db, owner.id, Decimal(100), holds.DEFAULT_MODEL, actor_id=owner.id, now=BEFORE
        )
    with install.connect(case.iq_path) as db, closing(open_host_private(private)) as host:
        note = _draft(db, owner)
        _approve(host, owner, rights=POLICY | {"retention_expires_at": NOW.isoformat()})
        saved = record_observation(host, actor=owner, observation=SAMPLE, now=BEFORE)
        pin_observation_to_note(
            db,
            host,
            actor=owner,
            note_id=note,
            observation=saved,
            now=BEFORE,
            authority=partial(read_authority, clock=lambda: clock.now),
            clock=lambda: clock.now,
        )
    created = _request(case, "POST", "/sessions", {"noteId": note}, status=201)
    return case, clock, deps.store, private, note, created["id"]


def _request(case, method, endpoint, body=None, *, status=200):
    code, payload, raw = case.call(method, endpoint, body, who="admin")
    assert code == status, raw
    return payload


def _snapshot(store):
    with store.read() as db:
        return tuple(db.iterdump())


def _dep(case):
    return case.server.RequestHandlerClass._routes.iq_chat


def _admin(case: wiring.Case) -> Account:
    _, token = case.sessions["admin"]
    with closing(accounts.open_db(case.folder, create=False)) as db:
        admin = sessions.session_account(db, token, now=datetime.now(UTC))
    assert admin is not None and admin.profile_type == "admin"
    return admin


def _turn(case, sid):
    body = {"rev": 1, "text": MARKER, "operationId": "first-turn"}
    sent = _request(case, "POST", f"/sessions/{sid}/messages", body, status=202)
    message = _wait_complete(case, sid)["messages"][-1]
    assert message["state"] == "complete" and MARKER in message["body"]
    return body, sent


def _change_policy(case, host, *, version=2, **rights):
    owner, initial = _admin(case), 3 * (version - 1)
    with closing(open_host_private(host)) as db:
        _approve(db, owner, initial=initial, version=version, rights=POLICY | rights)


def _suspend(case, host):
    owner = _admin(case)
    with closing(open_host_private(host)) as db:
        _change(
            db, owner, suspend_connector, 3, connector_id=SAMPLE.connector_id, clock=lambda: NOW
        )


def _refuses_retention(case, method, path, body=None):
    assert _request(case, method, path, body, status=422)["error"] == "retention_not_permitted"


def test_legacy_store_can_link_note(iq_service, monkeypatch):
    monkeypatch.delenv(AUTHORITY_ENV, raising=False)
    case = iq_service()
    with install.connect(case.iq_path) as db:
        note = _draft(db, case.sessions["admin"][0])
    assert _request(case, "POST", "/sessions", {"noteId": note}, status=201)["ideaId"] == note


def test_same_routes_with_and_without_display(pinned_chat, tmp_path):
    case, _, store, private, _, sid = pinned_chat
    _, sent = _turn(case, sid)
    path, stale = f"/sessions/{sid}", {"rev": 1}
    reads = ("", "/events?after=0", "/tool-events", "/queries", "/drafts", "/queue")
    posts = (("/messages", stale | {"text": "Stale request"}), ("/continue", stale))
    turn = outbound.Turn(sid, sent["messageId"], "50a-query")
    with install.connect(case.iq_path) as db:
        query = outbound.Query("web_search", "web_search", MARKER, None, None)
        policy = outbound.Policy(outbound.Guard(), None)
        with pytest.raises(outbound.OutboundRefused, match="private_session"):
            outbound.authorise(db, turn, query, now=BEFORE, policy=policy)
        place = drafts.Place(db, lambda key: tmp_path / key, turn)
        drafts.write(place, drafts.NewDraft(f"{MARKER}.md", MARKER.encode(), "model"), now=BEFORE)
    with store.write() as db:
        tool = (sid, sent["messageId"], "50a-tool", "test_connector")
        runner._append_tool_activity(db, tool, None, utc_text(BEFORE))
    for leaf in reads:
        payload = _request(case, "GET", path + leaf)
        if leaf != "/queue":
            assert ("test_connector" if leaf == "/tool-events" else MARKER) in str(payload)
    for leaf, body in posts:
        assert MARKER in str(_request(case, "POST", path + leaf, body, status=409)["current"])
    client = case.clients["admin"]
    status, payload, _ = _upload(client, sid)
    assert status == 409 and MARKER in str(payload["current"])
    assert _request(case, "PATCH", path, {"title": MARKER})
    _suspend(case, private)
    before = _snapshot(store)
    for leaf in reads:
        assert _request(case, "GET", path + leaf, status=404) == MISSING
    for leaf, body in posts:
        assert _request(case, "POST", path + leaf, body, status=404) == MISSING
    assert _upload(client, sid)[:2] == (404, MISSING)
    assert _request(case, "PATCH", path, {"title": MARKER}, status=404) == MISSING
    assert _snapshot(store) == before


def test_audited_read_uses_the_requesting_admin_and_list_omits_the_session(pinned_chat):
    case, _, store, private, _, sid = pinned_chat
    _turn(case, sid)
    path = f"/sessions/{sid}"
    other = case.sessions["admin2"][0]
    read = partial(case.call, "POST", path + "/read", {"reason": "Audit"}, who="admin2")
    status, payload, _ = read()
    assert status == 200 and MARKER in str(payload)
    assert _request(case, "GET", "/sessions")["sessions"][0]["id"] == sid
    authority = private.parent / "authority.json"
    _write_authority(authority, revoked_grants=[{"actor_id": other.id, "issuer_id": "issuer"}])
    before = _snapshot(store)
    assert read()[:2] == (404, MISSING)
    assert _snapshot(store) == before
    assert MARKER in str(_request(case, "GET", path))
    _suspend(case, private)
    assert _request(case, "GET", "/sessions") == {"sessions": []}


def test_second_long_poll_read_rechecks_rights(pinned_chat, monkeypatch):
    case, clock, store, _, _, sid = pinned_chat
    _turn(case, sid)
    cursor = _request(case, "GET", f"/sessions/{sid}")["lastSeq"]
    endpoint = f"/sessions/{sid}/events?after={cursor}&wait=1"
    waiters = _dep(case).waiters
    assert _request(case, "GET", endpoint)["events"] == []
    wait = waiters.wait

    def cross_boundary(session_id, generation, _seconds):
        clock.now = NOW
        return wait(session_id, generation, 0)

    monkeypatch.setattr(waiters, "wait", cross_boundary)
    before = _snapshot(store)
    assert _request(case, "GET", endpoint, status=404) == MISSING
    assert clock.now == NOW and _snapshot(store) == before


def test_binding_and_upload_recheck_before_any_file_byte(pinned_chat, monkeypatch):
    case, clock, store, _, note, sid = pinned_chat
    assert _request(case, "POST", "/sessions", {"ideaId": note}, status=201)["ideaId"] == note
    client = case.clients["admin"]
    status, file, _ = _upload(client, sid, MARKER.encode())
    assert status == 201
    original = iq_chat.file_classifier.classify_bytes

    def expire_during_scan(name, data):
        scan = original(name, data)
        clock.now = NOW
        return scan

    monkeypatch.setattr(iq_chat.file_classifier, "classify_bytes", expire_during_scan)
    before, disk = _snapshot(store), _disk_files(case)
    meta = _std_headers({"X-IQ-Rev": str(file["rev"])})
    status, denied, _ = _upload(client, sid, b"Never store this upload", meta)
    assert (status, denied["error"]) == (422, "retention_not_permitted")
    _refuses_retention(case, "POST", "/sessions", {"ideaId": note})
    assert _snapshot(store) == before and _disk_files(case) == disk


def test_starter_activation_and_safe_discard(pinned_chat):
    case, clock, store, _, _, sid = pinned_chat
    turn = {"rev": 1, "text": MARKER, "topicIds": ["id:xp"]}
    _request(case, "POST", f"/sessions/{sid}/messages", turn, status=202)
    _wait_complete(case, sid)
    starter = _request(case, "GET", "/starters")["starters"][0]["starterHandle"]
    body = {"sessionId": sid, "starterHandle": starter}
    assert _request(case, "POST", "/starters/activate", body) == {"starterHandle": starter}
    clock.now = NOW
    before = _snapshot(store)
    _refuses_retention(case, "POST", "/starters/activate", body)
    assert _snapshot(store) == before
    assert _request(case, "POST", "/starters/discard", {"sessionId": sid}) == {"discarded": True}
    assert f"chat_pending_starter:{sid}" not in str(_snapshot(store))


def test_queue_writes_and_safe_cancel(pinned_chat, monkeypatch):
    case, clock, store, _, _, sid = pinned_chat
    path = f"/sessions/{sid}/queue"
    with store.write() as db:
        queue.set_paused(db, sid, "stopped", now=BEFORE)
    body = {"text": MARKER}
    first = _request(case, "POST", path, body, status=201)["item"]
    host = _dep(case).runner
    with patch.object(host, "start") as start:
        mid = _request(case, "POST", path + "/resume")["dispatchedMessageId"]
    assert mid is not None
    start.assert_called_once_with(sid, mid)
    host.runtime.run(host._run(sid, mid)).result(timeout=5)
    _wait_complete(case, sid)
    with store.write() as db:
        queue.set_paused(db, sid, "stopped", now=BEFORE)
    second = _request(case, "POST", path, body, status=201)["item"]
    item = f"{path}/{second['id']}"
    assert _request(case, "PATCH", item, body)["item"]["id"] == second["id"] != first["id"]
    other = _request(case, "POST", path, {"text": "Another queued question"}, status=201)["item"]
    assert MARKER in str(_request(case, "GET", path))
    with store.write() as db:
        queue.set_paused(db, sid, None, now=BEFORE)
    send = iq_chat._send_in_tx

    def expire_at_admission(*args):
        clock.now = NOW
        return send(*args)

    monkeypatch.setattr(iq_chat, "_send_in_tx", expire_at_admission)
    with store.read() as db:
        before_admission = install.table_digests(db)
    dispatched = list(case.arrivals)
    assert iq_admission.drain_from_request(_dep(case), sid) is None
    assert clock.now == NOW
    paused = {"paused": True, "pauseCause": "connector_restricted"}
    with store.read() as db:
        after_admission = install.table_digests(db)
        assert queue.list_payload(db, sid) == {"items": [second, other], **paused}
    assert after_admission.pop("queue_pause") != before_admission.pop("queue_pause")
    assert after_admission == before_admission
    before = _snapshot(store)
    _refuses_retention(case, "POST", path, body)
    _refuses_retention(case, "PATCH", item, body)
    _refuses_retention(case, "POST", path + "/resume")
    assert _snapshot(store) == before and case.arrivals == dispatched
    assert _request(case, "DELETE", item) == {"cancelled": True}
    with store.read() as db:
        assert queue.list_payload(db, sid) == {"items": [other], **paused}
    clock.now = BEFORE
    assert _request(case, "DELETE", f"{path}/{other['id']}") == {
        "items": [],
        "paused": False,
        "pauseCause": None,
    }


def test_queue_can_resume_after_connector_rights_return(pinned_chat):
    case, clock, store, _, _, sid = pinned_chat
    host = _dep(case).runner
    mid = _park_turn(case, sid)
    host.runtime.run(host._run(sid, mid)).result(timeout=5)
    assert _wait_complete(case, sid)["messages"][-1]["state"] == "complete"
    path = f"/sessions/{sid}/queue"
    with store.write() as db:
        queue.set_paused(db, sid, "stopped", now=BEFORE)
    text = "Queued follow-up"
    item = _request(case, "POST", path, {"text": text}, status=201)["item"]
    clock.now = NOW
    with store.write() as db:
        queue.set_paused(db, sid, None, now=BEFORE)

    arrivals = list(case.arrivals)
    live = SimpleNamespace(session_id=sid, message_id=mid)
    asyncio.run(host._after_complete(live))
    assert case.arrivals == arrivals
    clock.now = BEFORE
    assert _request(case, "GET", path) == {
        "items": [item],
        "paused": True,
        "pauseCause": "refused",
    }
    resumed = _request(case, "POST", path + "/resume")
    assert resumed["dispatchedMessageId"] is not None
    _wait_complete(case, sid)
    assert case.arrivals == [*arrivals, text]
    assert _request(case, "GET", path) == {
        "items": [],
        "paused": False,
        "pauseCause": None,
    }


@pytest.mark.parametrize("restriction", ["suspended", "expired", "expires_in_write"])
def test_fork_refuses_restricted_context(pinned_chat, monkeypatch, restriction):
    case, clock, store, private, _, sid = pinned_chat
    monkeypatch.setattr(gates, "ON", frozenset({"fork"}))
    _turn(case, sid)
    with store.read() as db:
        assert chat.session(db, sid).sdk_session_id is not None
        messages = chat.transcript(db, sid)
        mid = next(message.id for message in messages if message.role == "analyst")
        request = forks.ForkRequest(sid, "edit", source_message_id=mid)
        assert forks.boundary_of(db, request)
    if restriction == "suspended":
        _suspend(case, private)
    elif restriction == "expired":
        clock.now = NOW
    else:
        create_pending = forks._create_pending

        def expire_before_write(*args):
            clock.now = NOW
            return create_pending(*args)

        monkeypatch.setattr(forks, "_create_pending", expire_before_write)

    before = _snapshot(store)
    endpoint = f"/sessions/{sid}/fork"
    observe = patch.object(scripted.ScriptedClient, "fork_session", new_callable=AsyncMock)
    with observe as sdk:
        body = {"kind": "edit", "sourceMessageId": mid}
        if restriction == "suspended":
            assert _request(case, "POST", endpoint, body, status=404) == MISSING
        else:
            _refuses_retention(case, "POST", endpoint, body)
            assert clock.now == NOW
        sdk.assert_not_called()
    assert _snapshot(store) == before


@pytest.mark.parametrize("revoke_during", ["client_for", "fork_session"])
def test_fork_rechecks_processing_at_sdk_boundaries(pinned_chat, monkeypatch, revoke_during):
    case, _, store, private, _, sid = pinned_chat
    monkeypatch.setattr(gates, "ON", frozenset({"fork"}))
    _turn(case, sid)
    with store.read() as db:
        mid = next(message.id for message in chat.transcript(db, sid) if message.role == "analyst")
    runtime = _dep(case).runner.runtime
    client_for = runtime.client_for
    sdk_fork = scripted.ScriptedClient.fork_session
    forked = []

    async def acquire(*args):
        client = await client_for(*args)
        if revoke_during == "client_for":
            _change_policy(case, private, model_processing=False)
        return client

    async def fork_client(*args, **kwargs):
        session = await sdk_fork(*args, **kwargs)
        forked.append(session)
        if revoke_during == "fork_session":
            _change_policy(case, private, model_processing=False)
        return session

    monkeypatch.setattr(runtime, "client_for", acquire)
    monkeypatch.setattr(scripted.ScriptedClient, "fork_session", fork_client)
    body = {"kind": "edit", "sourceMessageId": mid}
    denied = _request(case, "POST", f"/sessions/{sid}/fork", body, status=422)
    assert denied["error"] == "model_processing_not_permitted"
    assert len(forked) == int(revoke_during == "fork_session")
    assert all(session.disconnected for session in forked)
    with store.read() as db:
        sql = "SELECT target_session_id, state, error_code FROM forks WHERE source_session_id = ?"
        [(target, state, error)] = db.execute(sql, (sid,)).fetchall()
        assert (state, error) == ("failed", "fork_failed")
        assert chat.session(db, target).sdk_session_id is None
        assert not forks.is_offered(db, target)


def _park_turn(case, sid):
    path = f"/sessions/{sid}"
    body = {"rev": _request(case, "GET", path)["rev"], "text": MARKER, "operationId": "parked"}
    with patch.object(_dep(case).runner, "start") as start:
        sent = _request(case, "POST", path + "/messages", body, status=202)
    start.assert_called_once_with(sid, sent["messageId"])
    return sent["messageId"]


def test_processing_narrowing_applies_to_continuations_replay_and_worker(pinned_chat, monkeypatch):
    case, _, store, private, _, root = pinned_chat
    body, _ = _turn(case, root)
    rev = _request(case, "GET", f"/sessions/{root}")["rev"]
    _request(case, "POST", f"/sessions/{root}/continue", {"rev": rev}, status=202)
    assert _wait_complete(case, root)["messages"][-1]["state"] == "complete"
    sid, host = _dest_of(case, root), _dep(case).runner
    pending = _park_turn(case, sid)
    sdk_open = AsyncMock(wraps=host._open_session)
    prepare_client = host.runtime.client_for

    async def revoke_after_acquisition(*args):
        client = await prepare_client(*args)
        live = host._latest[sid]
        assert not live.protected and live.opening == MARKER
        _change_policy(case, private, model_processing=False)
        return client

    monkeypatch.setattr(host.runtime, "client_for", revoke_after_acquisition)
    monkeypatch.setattr(host, "_open_session", sdk_open)
    dispatched = list(case.arrivals)
    host.runtime.run(host._run(sid, pending)).result(timeout=5)
    with store.read() as db:
        answer = chat.transcript(db, sid)[-1]
        assert (answer.id, answer.cause) == (pending, chat.REFUSED_CAUSE)
    sdk_open.assert_not_awaited()
    path = f"/sessions/{sid}"
    shown = _request(case, "GET", path)
    assert MARKER in str(shown) and shown["ideaId"] is None
    before = _snapshot(store)
    for endpoint, data in (
        (f"/sessions/{root}/messages", body),
        (path + "/messages", {"rev": shown["rev"], "text": "New question"}),
        (path + "/continue", {"rev": shown["rev"]}),
    ):
        denied = _request(case, "POST", endpoint, data, status=422)
        assert denied["error"] == "model_processing_not_permitted" and MARKER not in str(denied)
    assert _snapshot(store) == before and case.arrivals == dispatched


def test_tool_completion_rechecks_processing_on_unprotected_continuation(pinned_chat, monkeypatch):
    case, _, store, private, _, root = pinned_chat
    _turn(case, root)
    rev = _request(case, "GET", f"/sessions/{root}")["rev"]
    _request(case, "POST", f"/sessions/{root}/continue", {"rev": rev}, status=202)
    assert _wait_complete(case, root)["messages"][-1]["state"] == "complete"
    sid, host = _dest_of(case, root), _dep(case).runner
    pending = _park_turn(case, sid)
    calls = []

    def run_tool(_args, context):
        _change_policy(case, private, model_processing=False)
        calls.append((context.session_id, host._latest[sid].protected))
        return chat.Labelled("Tool output withheld after revocation", "public")

    tool = runner.Tool("connector_test", "Test release boundary", {}, True, run_tool)
    monkeypatch.setattr(host, "tools", (tool,))
    case.script_steps = [
        scripted.TurnStart("t2"),
        scripted.Call("c1", tool.name, {}),
        scripted.Idle(),
    ]
    release = patch.object(host, "_reserve_follow_up", wraps=host._reserve_follow_up)
    with release as reserve:
        host.runtime.run(host._run(sid, pending)).result(timeout=5)
        reserve.assert_not_called()
    assert calls == [(sid, False)]
    with store.read() as db:
        answer = chat.transcript(db, sid)[-1]
        assert (answer.id, answer.cause, answer.host_requests) == (pending, chat.REFUSED_CAUSE, 1)


@pytest.mark.parametrize("expired", [False, True])
def test_stop_still_cancels_the_pending_turn(pinned_chat, expired):
    case, clock, store, _, _, sid = pinned_chat
    mid = _park_turn(case, sid)
    clock.now = NOW if expired else BEFORE
    assert _request(case, "POST", f"/sessions/{sid}/stop", {"messageId": mid}) == {"stopped": True}
    with store.read() as db:
        assert chat.transcript(db, sid)[-1].stop_requested
    assert not case.arrivals


def test_chat_replay_and_comparison_export_recheck_their_own_rights(pinned_chat):
    case, clock, store, private, _, sid = pinned_chat
    send, sent = _turn(case, sid)
    path, body = f"/sessions/{sid}", _sealed_comparison_body()
    assert _request(case, "POST", path + "/messages", send, status=202) == sent
    result = _request(case, "POST", path + "/compare", body, status=201)
    detail = f"{path}/results/{result['resultId']}"
    assert _request(case, "GET", path + "/results")["results"]
    assert _request(case, "GET", detail + "/export") == _request(case, "GET", detail)
    _change_policy(case, private, export=False)
    before, dispatched = _snapshot(store), list(case.arrivals)
    assert _request(case, "GET", detail)["resultId"] == result["resultId"]
    assert _request(case, "GET", detail + "/export", status=422)["error"] == "export_not_permitted"
    clock.now = NOW
    assert _request(case, "GET", path, status=404) == MISSING
    _refuses_retention(case, "POST", path + "/messages", send)
    _refuses_retention(case, "PATCH", path, {"title": MARKER})
    for endpoint in (path + "/results", detail, detail + "/export"):
        assert _request(case, "GET", endpoint, status=404) == UNAVAILABLE
    _refuses_retention(case, "POST", path + "/compare", body)
    assert _snapshot(store) == before and case.arrivals == dispatched


def test_v2_run_drafts_create_open_replay_attach_and_list(pinned_chat):
    case, clock, store, _, _, sid = pinned_chat
    path = f"/sessions/{sid}/run-drafts"
    body = {"issuerKey": "id:xp", "purpose": "credit_snapshot"}
    draft = _request(case, "POST", path, body, status=201)
    attach = f"{path}/{draft['id']}/attach"
    with closing(sqlite3.connect(case.layout.engine / "library" / "library.db")) as db:
        digest = db.execute("SELECT delivery_sha256 FROM runs WHERE folder='P2'").fetchone()[0]
    binding = {"runId": "P2", "deliveryDigest": digest}
    assert _request(case, "GET", path)["drafts"][0]["id"] == draft["id"]
    assert _request(case, "POST", attach, binding)["deliveryDigest"] == digest
    second = _request(case, "POST", path, body | {"issuerKey": "id:iss-g"}, status=201)
    detail = f"/run-drafts/{second['id']}"
    assert _request(case, "GET", detail)["issuerName"] == MARKER
    clock.now = NOW
    before = _snapshot(store)
    for endpoint in (path, detail):
        assert _request(case, "GET", endpoint, status=404) == MISSING
    _refuses_retention(case, "POST", path, body)
    _refuses_retention(case, "POST", attach, binding)
    assert _snapshot(store) == before


def _make_chain(case, sid):
    call = partial(_request, case, "POST")
    path = f"/sessions/{sid}"
    members = MEMBERS[:3]
    body = {"skills": ["earnings-quality", "liquidity"], "topics": members, "mode": "auto"}
    body["readinessReceiptIds"] = {
        member: call(path + "/evidence-check", {"issuerKey": member})["readinessReceiptId"]
        for member in members
    }
    assert call(path + "/chains/plan", body)["steps"]
    chain = call(path + "/chains", body, status=201)
    decision = {"chainId": chain["id"], "point": "direction", "text": MARKER}
    for member in members:
        call(path + "/view-first", decision | {"subjectKey": member}, status=201)
    assert _request(case, "GET", path + "/chains")["chains"][0]["id"] == chain["id"]
    return chain, body


@pytest.mark.parametrize("revoked", [False, True])
def test_v2_manual_and_auto_chain_admission(pinned_chat, monkeypatch, revoked):
    case, clock, store, private, _, sid = pinned_chat
    chain, plan = _make_chain(case, sid)
    path = f"/sessions/{sid}"
    endpoint = f"{path}/chains/{chain['id']}/continue"
    deps = _dep(case)
    scheduled = []
    monkeypatch.setattr(deps.runner, "start", lambda *args: scheduled.append(args))
    body = {"rev": chain["rev"]}
    mid = _request(case, "POST", endpoint, body)["messageId"]
    queued = _request(case, "POST", path + "/queue", {"text": MARKER}, status=201)["item"]
    with store.write() as db:
        assert chat.begin_send(db, mid, chat.acquire_generation(db, mid), 8, now=BEFORE)
        chat.append_text(db, mid, MARKER, now=BEFORE)
        deps.spend.finish(db, mid, "complete", now=BEFORE)
        chains.on_step_finished(db, mid, "complete", now=BEFORE)
    if revoked:
        _change_policy(case, private, model_processing=False)
    advanced = deps.runtime.run(iq_chat_v2.auto_advance_after_step(deps, sid, mid)).result(5)
    if revoked:
        assert advanced is None and scheduled == [(sid, mid)]
        denied = _request(case, "POST", endpoint, body, status=422)
        assert denied["error"] == "model_processing_not_permitted"
        with store.read() as db:
            assert not chains.auto_completion_pending(db, sid)
            assert queue.head(db, sid).id == queued["id"]
        _change_policy(case, private, version=3)
        resumed = _request(case, "POST", path + "/queue/resume")["dispatchedMessageId"]
        assert resumed is not None and scheduled == [(sid, mid), (sid, resumed)]
        before = _snapshot(store)
        clock.now = NOW
        assert _request(case, "GET", path + "/chains", status=404) == MISSING
        decision = {"point": "direction", "text": MARKER}
        _refuses_retention(case, "POST", path + "/view-first", decision)
        _refuses_retention(case, "POST", path + "/evidence-check", {"issuerKey": MEMBERS[0]})
        _refuses_retention(case, "POST", path + "/chains/plan", plan)
        _refuses_retention(case, "POST", path + "/chains", plan)
        assert _snapshot(store) == before
    else:
        assert advanced is not None and scheduled == [(sid, mid), (sid, advanced)]


def _restore_suspended(case: wiring.Case, private: Path, tmp_path: Path) -> _Zones:
    owner = _admin(case)
    state = "SELECT status, rev, policy_epoch, invalidation_seq FROM connector_state ORDER BY 1"
    with closing(open_host_private(private)) as host:
        change = partial(_change, host, owner, connector_id="retired")
        change(register_connector, 0, definition=DEFINITION)
        change(retire_connector, 1)
        active, retired = host.execute(state).fetchall()
    files = _make_nine(tmp_path / "other-stores").files() | {
        "accounts.db": case.folder / "accounts.db",
        "iq.db": case.iq_path,
        "host_private.db": private / "host_private.db",
    }
    with closing(sqlite3.connect(case.iq_path)) as iq:
        assert iq.execute("PRAGMA journal_mode").fetchone() == ("wal",)
    target, archived = _zones(tmp_path / "drill"), tmp_path / "backup"
    manifest = backup(files, archived)
    archived_iq = archived / manifest["stores"]["iq.db"]["file"]
    with (
        closing(sqlite3.connect(case.iq_path)) as source,
        closing(sqlite3.connect(archived_iq)) as copy,
    ):
        assert source.execute("PRAGMA journal_mode").fetchone() == ("wal",)
        assert copy.execute("PRAGMA journal_mode").fetchone() == ("delete",)
    authority = private.parent / "authority.json"
    _write_authority(
        authority,
        suspended_connectors=[SAMPLE.connector_id, "retired"],
        reconciliation_complete=True,
    )
    restore(archived, target.files(), authority_path=authority)
    assert read_authority(authority_path=authority).generation == 8
    _write_authority(authority, restore_generation=8, revoked_grants=[])
    with closing(open_host_private(target.private_dir)) as host:
        retired_row, active_row = host.execute(state).fetchall()
        assert retired_row == (*retired[:3], retired[3] + 1)
        assert active_row == ("suspended", active[1] + 1, active[2] + 1, active[3] + 2)
    return target


@pytest.mark.parametrize("restored", [False, True])
def test_reopened_store_blocks_reads_and_dispatch(pinned_chat, tmp_path, monkeypatch, restored):
    case, _, _, private, _, sid = pinned_chat
    body, sent = _turn(case, sid)
    path = f"/sessions/{sid}"
    assert _request(case, "POST", path + "/messages", body, status=202) == sent
    result = _request(case, "POST", path + "/compare", _sealed_comparison_body(), status=201)
    export = f"{path}/results/{result['resultId']}/export"
    assert _request(case, "GET", export)["resultId"] == result["resultId"]
    mid = _park_turn(case, sid)
    fresh = {"rev": _request(case, "GET", path)["rev"], "text": "New question"}
    target = _restore_suspended(case, private, tmp_path) if restored else None
    if not restored:
        monkeypatch.delenv(AUTHORITY_ENV)
    deps = _dep(case)
    accounts = target.accounts_dir if target else case.folder
    private_dir = target.private_dir if target else None
    store = ChatStore(accounts)
    tools = replace(
        deps.tools, accounts=accounts, chats=store, files=accounts, host_private_dir=private_dir
    )
    host = replace(deps.runner, store=store, files=accounts, on_complete=None, on_auto_advance=None)
    live = replace(
        deps, store=store, runner=host, tools=tools, files=accounts, host_private_dir=private_dir
    )
    host.valid_binding = partial(iq_selections.valid_turn, live)
    # GET and POST close over the routes passed to _handler. Keep the parked turn for _run.
    routes = case.server.RequestHandlerClass._routes
    handler = _handler(routes._replace(iq_chat=live, iq_chat_v2=live, host_private_dir=private_dir))
    handler.accounts = accounts
    handler.auth_routes = AuthRoutes(accounts, None, {})
    monkeypatch.setattr(case.server, "RequestHandlerClass", handler)
    before, dispatched = _snapshot(store), list(case.arrivals)
    assert _request(case, "GET", path, status=404) == MISSING
    assert _request(case, "GET", export, status=404) == UNAVAILABLE
    assert _request(case, "POST", path + "/messages", fresh, status=404) == MISSING
    assert _request(case, "POST", path + "/messages", body, status=404) == MISSING
    assert _snapshot(store) == before
    deps.runtime.run(host._run(sid, mid)).result(timeout=5)
    with store.read() as db:
        answer = chat.transcript(db, sid)[-1]
        assert (answer.id, answer.cause) == (mid, chat.REFUSED_CAUSE)
    assert case.arrivals == dispatched


def _install_wrong_role_after_host_commit_fails(case, private, note):
    def authorize(event, statement, *_):
        commit = event == sqlite3.SQLITE_TRANSACTION and statement == "COMMIT"
        return sqlite3.SQLITE_DENY if commit else sqlite3.SQLITE_OK

    owner = _admin(case)
    with install.connect(case.iq_path) as iq, closing(open_host_private(private)) as host:
        sample = replace(SAMPLE, observation_id="another-basis")
        saved = record_observation(host, actor=owner, observation=sample, now=BEFORE)
        pin = partial(
            pin_observation_to_note,
            iq,
            host,
            actor=owner,
            note_id=note,
            observation=saved,
            now=BEFORE,
            authority=partial(read_authority, clock=lambda: BEFORE),
            clock=lambda: BEFORE,
        )
        host.set_authorizer(authorize)
        try:
            with pytest.raises(sqlite3.DatabaseError, match="not authorized"):
                pin()
        finally:
            host.set_authorizer(None)
        with pytest.raises(ConnectorConflict) as refused:
            pin(role="historical_comparison")
        assert (refused.value.status, refused.value.code) == (409, "pin_role_conflict")
        sql = "SELECT role FROM note_connector_pins WHERE note_id=? AND observation_version=?"
        assert host.execute(sql, (note, saved.observation_version)).fetchone() is None
        key = (note, saved.connector_id, saved.descriptor_version, saved.observation_id)
        row = (*key, saved.observation_version, "historical_comparison", owner.id, utc_text(BEFORE))
        with accounts.write_transaction(host):
            sql = "INSERT INTO note_connector_pins VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
            host.execute(sql, row)


@pytest.mark.parametrize("role_bound", [False, True])
def test_missing_durable_pin_marker_blocks_chat_and_dispatch(pinned_chat, role_bound):
    case, _, store, private, note, sid = pinned_chat
    body, _ = _turn(case, sid)
    path = f"/sessions/{sid}"
    mid = _park_turn(case, sid)
    fresh = {"rev": _request(case, "GET", path)["rev"], "text": "New question"}
    if role_bound:
        _install_wrong_role_after_host_commit_fails(case, private, note)
    else:
        with store.write() as db:
            db.execute(
                "REPLACE INTO meta VALUES (?, ?)",
                (f"connector_pins_required:{note}", json.dumps(["missing-host-commit-version"])),
            )
    with store.read() as iq, closing(open_host_private(private, read_only=True)) as host:
        authority = partial(read_authority, clock=lambda: BEFORE)
        rights = evaluate_session_connector_rights(
            iq, host, sid, actor_id=_admin(case).id, now=BEFORE, authority=authority
        )
        assert rights == ConnectorRights()
    before, dispatched = _snapshot(store), list(case.arrivals)
    assert _request(case, "GET", path, status=404) == MISSING
    assert _request(case, "POST", path + "/messages", fresh, status=404) == MISSING
    assert _request(case, "POST", path + "/messages", body, status=404) == MISSING
    assert _snapshot(store) == before
    deps = _dep(case)
    deps.runtime.run(deps.runner._run(sid, mid)).result(timeout=5)
    with store.read() as db:
        answer = chat.transcript(db, sid)[-1]
        assert (answer.id, answer.cause) == (mid, chat.REFUSED_CAUSE)
    assert case.arrivals == dispatched
