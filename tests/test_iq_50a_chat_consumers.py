"""EX-50A-04 and EX-50A-11b [CONTROLLED-OFFLINE-FIXTURE]."""

import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from functools import partial
from types import SimpleNamespace

import pytest
from test_ae8_storage_isolation_backup_answer_key import _make_nine, _zones
from test_coverage_idor_http_answer_key import _Client
from test_iq_30b_keep_compare import MEMBERS, UNAVAILABLE, _sealed_comparison_body
from test_iq_50a_observations import NOW, POLICY, SAMPLE, _approve, _draft, _pin
from test_iq_50a_registry_rights import DEFINITION, _change
from test_iq_50a_schema_migration import _write_authority
from test_iq_chat_http_files import _disk_files, _std_headers, _upload, _wait_complete
from test_iq_chat_http_wiring import _serve
from test_iq_chat_http_wiring import iq_service as iq_service

from deploy_workflow.accounts.store import utc_text
from deploy_workflow.iq import chains, chat, connector_observations, connectors, holds, install
from deploy_workflow.iq import queue, runner, spend
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.storage_core.external_authority import AUTHORITY_ENV, read_authority
from deploy_workflow.storage_core.host_private import open_host_private
from proof import iq_scripted_runtime as scripted
from proof import iq_seed
from react_frontend import iq_chat, iq_chat_v2, iq_selections
from tools.backup_stores import backup, restore

MARKER = "Pinned connector marker 4.25x"
BEFORE = NOW - timedelta(seconds=1)
MISSING = {"error": "not_found", "message": "Not found."}


@pytest.fixture
def pinned_chat(iq_service, tmp_path, monkeypatch):
    case = iq_service(listen=False)
    runs = tuple(iq_seed._Run(f"{key}1", f"ISS-{key}", key) for key in "ABCDEF")
    monkeypatch.setitem(iq_seed._SCENARIOS, "connector-chat", (*iq_seed._BASE, *runs))
    iq_seed.publish(case.layout, "connector-chat")
    private, authority = tmp_path / "host", tmp_path / "authority.json"
    _write_authority(authority, revoked_grants=[])
    monkeypatch.setenv(AUTHORITY_ENV, str(authority))
    clock = SimpleNamespace(now=BEFORE)
    monkeypatch.setattr(iq_chat, "_now", lambda: clock.now)
    case.arrivals = []

    def script(text):
        if text:
            case.arrivals.append(text)
        steps = [scripted.TurnStart("turn"), scripted.Delta(MARKER), scripted.Idle()]
        return scripted.Script(steps)

    case.server = case.stack.enter_context(
        _serve(
            case.layout.root,
            case.web,
            environ={},
            sign_in=True,
            accounts_dir=case.folder,
            host_private_dir=private,
            iq_client_factory=scripted.factory(script),
        )
    )
    case.clients = {key: _Client(case.server, token) for key, (_, token) in case.sessions.items()}
    owner = case.sessions["admin"][0]
    store = ChatStore(case.folder)
    with install.connect(case.iq_path) as db:
        note = _draft(db, owner)
    with store.write() as db:
        budget = spend.Spend(call=holds.worst_case_call)
        budget.set_budget(
            db, owner.id, Decimal("100"), holds.DEFAULT_MODEL, actor_id=owner.id, now=BEFORE
        )
    with install.connect(case.iq_path) as db, closing(open_host_private(private)) as host:
        _approve(host, owner, rights=POLICY | {"retention_expires_at": NOW.isoformat()})
        saved = connector_observations.record_observation(
            host, actor=owner, observation=SAMPLE, now=BEFORE
        )
        _pin(db, host, owner, note, saved, now=BEFORE)
    status, created, raw = case.call("POST", "/sessions", {"noteId": note}, who="admin")
    assert status == 201, raw
    return case, clock, store, private, note, created["id"]


def _request(case, method, endpoint, body=None, *, status=200):
    code, payload, raw = case.call(method, endpoint, body, who="admin")
    assert code == status, raw
    return payload


def _snapshot(store):
    with store.read() as db:
        return tuple(db.iterdump())


def _dep(case):
    return case.server.RequestHandlerClass._routes.iq_chat


def _turn(case, sid):
    path = f"/sessions/{sid}"
    body = {"rev": 1, "text": MARKER, "operationId": "first-turn"}
    sent = _request(case, "POST", path + "/messages", body, status=202)
    assert _wait_complete(case, sid)["messages"][-1]["state"] == "complete"
    return body, sent


def _narrow(case, host, **rights):
    with closing(open_host_private(host)) as db:
        _approve(db, case.sessions["admin"][0], initial=3, version=2, rights=POLICY | rights)


def _suspend(case, host):
    with closing(open_host_private(host)) as db:
        _change(
            db,
            case.sessions["admin"][0],
            connectors.suspend_connector,
            3,
            connector_id=SAMPLE.connector_id,
        )


def test_chat_reopens_until_the_exact_retention_boundary(pinned_chat):
    case, clock, store, _, _, sid = pinned_chat
    body, sent = _turn(case, sid)
    endpoint = f"/sessions/{sid}"
    assert MARKER in str(_request(case, "GET", endpoint)["messages"])
    assert _request(case, "POST", endpoint + "/messages", body, status=202) == sent
    clock.now = NOW
    status, reply, _ = case.call("GET", endpoint, who="admin")
    assert (status, reply) == (404, MISSING)
    before, dispatched = _snapshot(store), list(case.arrivals)
    for suffix, data in (("/messages", body), ("", {"title": MARKER})):
        method = "POST" if suffix else "PATCH"
        status, reply, _ = case.call(method, endpoint + suffix, data, who="admin")
        assert (status, reply["error"]) == (422, "retention_not_permitted")
    assert _snapshot(store) == before and case.arrivals == dispatched


@pytest.mark.parametrize(
    ("method", "leaf", "data", "positive"),
    [
        ("GET", "", None, 200),
        ("GET", "/events?after=0", None, 200),
        ("GET", "/tool-events", None, 200),
        ("GET", "/queries", None, 200),
        ("GET", "/drafts", None, 200),
        ("GET", "/queue", None, 200),
        ("POST", "/messages", {"rev": 1, "text": "Stale request"}, 409),
        ("PATCH", "", {"title": MARKER}, 200),
    ],
)
def test_same_route_with_and_without_display(pinned_chat, method, leaf, data, positive):
    case, _, store, private, _, sid = pinned_chat
    _, sent = _turn(case, sid)
    with store.write() as db:
        runner._append_tool_activity(
            db, (sid, sent["messageId"], "50a-tool", "test_connector"), None, utc_text(BEFORE)
        )
    endpoint = f"/sessions/{sid}{leaf}"
    payload = _request(case, method, endpoint, data, status=positive)
    if leaf == "/tool-events":
        assert payload["toolEvents"][0]["toolName"] == "test_connector"
    if leaf in ("", "/messages"):
        assert MARKER in str(payload)
    _suspend(case, private)
    before = _snapshot(store)
    assert _request(case, method, endpoint, data, status=404) == MISSING
    assert _snapshot(store) == before


def test_audited_read_uses_the_requesting_admin_and_list_omits_the_session(pinned_chat):
    case, _, store, private, _, sid = pinned_chat
    _turn(case, sid)
    path = f"/sessions/{sid}"
    other = case.sessions["admin2"][0]
    status, payload, _ = case.call("POST", path + "/read", {"reason": "Audit"}, who="admin2")
    assert status == 200 and MARKER in str(payload)
    assert _request(case, "GET", "/sessions")["sessions"][0]["id"] == sid
    authority = private.parent / "authority.json"
    _write_authority(authority, revoked_grants=[{"actor_id": other.id, "issuer_id": "issuer"}])
    before = _snapshot(store)
    status, payload, _ = case.call("POST", path + "/read", {"reason": "Audit"}, who="admin2")
    assert (status, payload) == (404, MISSING)
    assert _snapshot(store) == before
    assert MARKER in str(_request(case, "GET", path))
    _suspend(case, private)
    assert _request(case, "GET", "/sessions") == {"sessions": []}


def test_second_long_poll_read_rechecks_rights(pinned_chat, monkeypatch):
    case, clock, store, _, _, sid = pinned_chat
    _turn(case, sid)
    path = f"/sessions/{sid}"
    cursor = _request(case, "GET", path)["lastSeq"]
    endpoint = f"{path}/events?after={cursor}&wait=1"
    waits = []
    waiters = _dep(case).waiters
    original = waiters.wait

    def cross_boundary(session_id, generation, _seconds):
        waits.append(session_id)
        if len(waits) == 2:
            clock.now = NOW
        return original(session_id, generation, 0)

    monkeypatch.setattr(waiters, "wait", cross_boundary)
    assert _request(case, "GET", endpoint)["events"] == []
    before = _snapshot(store)
    assert _request(case, "GET", endpoint, status=404) == MISSING
    assert waits == [sid, sid] and _snapshot(store) == before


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
    result = _request(case, "POST", "/sessions", {"ideaId": note}, status=422)
    assert result["error"] == "retention_not_permitted"
    assert _snapshot(store) == before and _disk_files(case) == disk


def test_starter_activation_and_safe_discard(pinned_chat):
    case, clock, store, _, _, sid = pinned_chat
    path = f"/sessions/{sid}"
    _request(
        case,
        "POST",
        path + "/messages",
        {"rev": 1, "text": MARKER, "topicIds": ["id:xp"]},
        status=202,
    )
    _wait_complete(case, sid)
    starter = _request(case, "GET", "/starters")["starters"][0]["starterHandle"]
    body = {"sessionId": sid, "starterHandle": starter}
    assert _request(case, "POST", "/starters/activate", body) == {"starterHandle": starter}
    clock.now = NOW
    before = _snapshot(store)
    assert _request(case, "POST", "/starters/activate", body, status=422)["error"] == (
        "retention_not_permitted"
    )
    assert _snapshot(store) == before
    assert _request(case, "POST", "/starters/discard", {"sessionId": sid}) == {"discarded": True}
    with store.read() as db:
        assert not db.execute(
            "SELECT 1 FROM meta WHERE key=?", (f"chat_pending_starter:{sid}",)
        ).fetchone()


def test_queue_writes_and_safe_cancel(pinned_chat):
    case, clock, store, _, _, sid = pinned_chat
    path = f"/sessions/{sid}/queue"
    with store.write() as db:
        queue.set_paused(db, sid, "stopped", now=BEFORE)
    body = {"text": MARKER}
    first = _request(case, "POST", path, body, status=201)["item"]
    _request(case, "POST", path + "/resume")
    _wait_complete(case, sid)
    with store.write() as db:
        queue.set_paused(db, sid, "stopped", now=BEFORE)
    second = _request(case, "POST", path, body, status=201)["item"]
    item = f"{path}/{second['id']}"
    assert _request(case, "PATCH", item, body)["item"]["id"] == second["id"] != first["id"]
    assert MARKER in str(_request(case, "GET", path))
    clock.now = NOW
    before, dispatched = _snapshot(store), list(case.arrivals)
    for method, endpoint, data in (
        ("POST", path, body),
        ("PATCH", item, body),
        ("POST", path + "/resume", None),
    ):
        assert _request(case, method, endpoint, data, status=422)["error"] == (
            "retention_not_permitted"
        )
    assert _snapshot(store) == before and case.arrivals == dispatched
    assert _request(case, "DELETE", item) == {"cancelled": True}


def _park_turn(case, sid, monkeypatch):
    path = f"/sessions/{sid}"
    rev = _request(case, "GET", path)["rev"]
    body = {"rev": rev, "text": MARKER, "operationId": f"turn-{rev}"}
    scheduled = []
    with monkeypatch.context() as patch:
        patch.setattr(_dep(case).runner, "start", lambda *args: scheduled.append(args))
        sent = _request(case, "POST", path + "/messages", body, status=202)
    assert scheduled == [(sid, sent["messageId"])]
    return body, sent["messageId"]


def test_processing_narrowing_applies_to_continuations_replay_and_worker(pinned_chat, monkeypatch):
    case, _, store, private, _, root = pinned_chat
    with store.write() as db:
        leaf = chat.continue_into(
            db, root, model=holds.DEFAULT_MODEL, base_bytes=0, opening=MARKER, now=BEFORE
        )
    assert _request(case, "POST", f"/sessions/{root}/continue", {"rev": 2}, status=201)
    sid, host = leaf.id, _dep(case).runner
    _, first = _park_turn(case, sid, monkeypatch)
    host.runtime.run(host._run(sid, first)).result(timeout=5)
    assert MARKER in str(_wait_complete(case, sid))
    body, pending = _park_turn(case, sid, monkeypatch)
    path = f"/sessions/{sid}"
    _narrow(case, private, model_processing=False)
    shown = _request(case, "GET", path)
    assert MARKER in str(shown) and shown["ideaId"] is None
    before, dispatched = _snapshot(store), list(case.arrivals)
    for suffix, data in (
        ("/messages", body),
        ("/messages", {"rev": shown["rev"], "text": "New question"}),
        ("/continue", {"rev": shown["rev"]}),
    ):
        denied = _request(case, "POST", path + suffix, data, status=422)
        assert denied["error"] == "model_processing_not_permitted" and MARKER not in str(denied)
    assert _snapshot(store) == before
    host.runtime.run(host._run(sid, pending)).result(timeout=5)
    with store.read() as db:
        last = chat.transcript(db, sid)[-1]
        assert (last.id, last.cause) == (pending, chat.REFUSED_CAUSE)
    assert case.arrivals == dispatched


@pytest.mark.parametrize("expired", [False, True])
def test_stop_still_cancels_the_pending_turn(pinned_chat, monkeypatch, expired):
    case, clock, store, _, _, sid = pinned_chat
    _, mid = _park_turn(case, sid, monkeypatch)
    clock.now = NOW if expired else BEFORE
    path = f"/sessions/{sid}/stop"
    assert _request(case, "POST", path, {"messageId": mid}) == {"stopped": True}
    with store.read() as db:
        assert chat.transcript(db, sid)[-1].stop_requested
    assert not case.arrivals


def test_v2_comparison_and_export_recheck_their_own_rights(pinned_chat):
    case, clock, store, private, _, sid = pinned_chat
    path, body = f"/sessions/{sid}", _sealed_comparison_body()
    result = _request(case, "POST", path + "/compare", body, status=201)
    detail = f"{path}/results/{result['resultId']}"
    assert _request(case, "GET", path + "/results")["results"]
    assert _request(case, "GET", detail + "/export") == _request(case, "GET", detail)
    _narrow(case, private, export=False)
    before = _snapshot(store)
    assert _request(case, "GET", detail)["resultId"] == result["resultId"]
    assert _request(case, "GET", detail + "/export", status=422)["error"] == "export_not_permitted"
    clock.now = NOW
    for endpoint in (path + "/results", detail, detail + "/export"):
        assert _request(case, "GET", endpoint, status=404) == UNAVAILABLE
    assert _request(case, "POST", path + "/compare", body, status=422)["error"] == (
        "retention_not_permitted"
    )
    assert _snapshot(store) == before


def test_v2_run_drafts_create_open_replay_attach_and_list(pinned_chat):
    case, clock, store, _, _, sid = pinned_chat
    path = f"/sessions/{sid}/run-drafts"
    body = {"issuerKey": "id:xp", "purpose": "credit_snapshot"}
    draft = _request(case, "POST", path, body, status=201)
    detail = f"/run-drafts/{draft['id']}"
    attach = f"{path}/{draft['id']}/attach"
    with closing(sqlite3.connect(case.layout.engine / "library" / "library.db")) as db:
        digest = db.execute("SELECT delivery_sha256 FROM runs WHERE folder='P2'").fetchone()[0]
    binding = {"runId": "P2", "deliveryDigest": digest}
    assert _request(case, "GET", detail)["id"] == draft["id"]
    assert _request(case, "GET", path)["drafts"][0]["id"] == draft["id"]
    assert _request(case, "POST", attach, binding)["deliveryDigest"] == digest
    clock.now = NOW
    before = _snapshot(store)
    for endpoint in (path, detail):
        assert _request(case, "GET", endpoint, status=404) == MISSING
    for endpoint, data in ((path, body), (attach, binding)):
        assert _request(case, "POST", endpoint, data, status=422)["error"] == (
            "retention_not_permitted"
        )
    assert _snapshot(store) == before


def _make_chain(case, sid):
    call = partial(_request, case, "POST")
    path = f"/sessions/{sid}"
    members = MEMBERS[:3]
    receipts = {
        member: call(path + "/evidence-check", {"issuerKey": member})["readinessReceiptId"]
        for member in members
    }
    body = {
        "skills": ["earnings-quality", "liquidity"],
        "topics": members,
        "mode": "auto",
        "readinessReceiptIds": receipts,
    }
    assert call(path + "/chains/plan", body)["steps"]
    chain = call(path + "/chains", body, status=201)
    for member in members:
        decision = {"chainId": chain["id"], "point": "direction", "text": MARKER}
        call(path + "/view-first", decision | {"subjectKey": member}, status=201)
    assert _request(case, "GET", path + "/chains")["chains"][0]["id"] == chain["id"]
    return chain


@pytest.mark.parametrize("revoked", [False, True])
def test_v2_manual_and_auto_chain_admission(pinned_chat, monkeypatch, revoked):
    case, clock, store, private, _, sid = pinned_chat
    chain = _make_chain(case, sid)
    path = f"/sessions/{sid}"
    endpoint = f"{path}/chains/{chain['id']}/continue"
    deps = _dep(case)
    scheduled = []
    monkeypatch.setattr(deps.runner, "start", lambda *args: scheduled.append(args))
    mid = _request(case, "POST", endpoint, {"rev": chain["rev"]})["messageId"]
    with store.write() as db:
        assert chat.begin_send(db, mid, chat.acquire_generation(db, mid), 8, now=BEFORE)
        chat.append_text(db, mid, MARKER, now=BEFORE)
        deps.spend.finish(db, mid, "complete", now=BEFORE)
        chains.on_step_finished(db, mid, "complete", now=BEFORE)
    if revoked:
        _narrow(case, private, model_processing=False)
    before = _snapshot(store)
    advance = deps.runtime.run(iq_chat_v2.auto_advance_after_step(deps, sid, mid))
    advanced = advance.result(timeout=5)
    if revoked:
        assert advanced is None and scheduled == [(sid, mid)]
        assert _request(case, "POST", endpoint, {"rev": chain["rev"]}, status=422)["error"] == (
            "model_processing_not_permitted"
        )
        clock.now = NOW
        assert _request(case, "GET", path + "/chains", status=404) == MISSING
        for leaf, body in (
            ("view-first", {"point": "direction", "text": MARKER}),
            ("evidence-check", {"issuerKey": MEMBERS[0]}),
        ):
            assert _request(case, "POST", f"{path}/{leaf}", body, status=422)["error"] == (
                "retention_not_permitted"
            )
        assert _snapshot(store) == before
    else:
        assert advanced is not None and scheduled == [(sid, mid), (sid, advanced)]


def _restore_suspended(case, private, tmp_path):
    owner = case.sessions["admin"][0]
    state = (
        "SELECT status, rev, policy_epoch, invalidation_seq "
        "FROM connector_state WHERE connector_id=?"
    )
    with closing(open_host_private(private)) as host:
        change = partial(_change, host, owner, connector_id="retired")
        change(connectors.register_connector, 0, definition=DEFINITION)
        change(connectors.retire_connector, 1)
        active_before = host.execute(state, (SAMPLE.connector_id,)).fetchone()
        retired_before = host.execute(state, ("retired",)).fetchone()
    files = _make_nine(tmp_path / "other-stores").files()
    files.update(
        {
            "accounts.db": case.folder / "accounts.db",
            "iq.db": case.iq_path,
            "host_private.db": private / "host_private.db",
        }
    )
    target, archived = _zones(tmp_path / "drill"), tmp_path / "backup"
    backup(files, archived)
    authority = private.parent / "authority.json"
    _write_authority(authority, suspended_connectors=[SAMPLE.connector_id, "retired"])
    restore(archived, target.files(), authority_path=authority)
    assert read_authority(authority_path=authority).generation == 8
    _write_authority(authority, restore_generation=8, revoked_grants=[])
    with closing(open_host_private(target.private_dir)) as host:
        assert host.execute(state, (SAMPLE.connector_id,)).fetchone() == (
            "suspended",
            active_before[1] + 1,
            active_before[2] + 1,
            active_before[3] + 2,
        )
        expected = (*retired_before[:3], retired_before[3] + 1)
        assert host.execute(state, ("retired",)).fetchone() == expected
    return target


def test_ae8_restore_blocks_chat_reads_and_dispatch(pinned_chat, tmp_path, monkeypatch):
    case, _, _, private, _, sid = pinned_chat
    body, sent = _turn(case, sid)
    path = f"/sessions/{sid}"
    assert _request(case, "POST", path + "/messages", body, status=202) == sent
    pending, mid = _park_turn(case, sid, monkeypatch)
    target = _restore_suspended(case, private, tmp_path)
    deps = _dep(case)
    store = ChatStore(target.accounts_dir)
    host = replace(deps.runner, store=store, on_complete=None, on_auto_advance=None)
    restored = replace(deps, store=store, runner=host, host_private_dir=target.private_dir)
    host.valid_binding = partial(iq_selections.valid_turn, restored)
    handler = case.server.RequestHandlerClass
    monkeypatch.setattr(handler, "_routes", handler._routes._replace(iq_chat=restored))
    before, dispatched = _snapshot(store), list(case.arrivals)
    assert _request(case, "GET", path, status=404) == MISSING
    for data in (body, pending | {"operationId": "new"}):
        assert _request(case, "POST", path + "/messages", data, status=404) == MISSING
    assert _snapshot(store) == before
    deps.runtime.run(host._run(sid, mid)).result(timeout=5)
    with store.read() as db:
        assert chat.transcript(db, sid)[-1].cause == chat.REFUSED_CAUSE
    assert case.arrivals == dispatched
