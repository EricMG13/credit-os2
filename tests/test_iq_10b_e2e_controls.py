"""Offline Wave 1 HTTP, persistence and outbound acceptance examples."""

import json
import sqlite3
import time
from contextlib import ExitStack, closing
from datetime import timedelta
from decimal import Decimal
from functools import partial
from io import BytesIO
from types import SimpleNamespace

import pytest
from test_coverage_idor_http_answer_key import _mint_accounts
from test_iq_chat_http_wiring import _mint_second_admin
from test_iq_runner import NOW, Rig
from test_screens_v2_http import V2

import react_frontend
from deploy_workflow.inbox import layout
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import chat, holds, memory
from deploy_workflow.iq.spend import Usage
from deploy_workflow.storage_core.host_private import open_host_private
from proof import iq_scripted_runtime as sdk
from proof import iq_seed


class Wave:
    def __init__(self, tmp, stack):
        self.stack, self.root, self.host = stack, tmp / "shared", tmp / "host"
        self.host.mkdir(mode=0o700)
        self.accounts, self.web, self.authority = tmp / "accounts", tmp / "web", tmp / "rights.json"
        self.web.mkdir()
        (self.web / "index.html").write_text("<html><head>connect-src 'none'</head></html>")
        self.cli = self.web / "copilot"
        self.cli.touch()
        self.owner, self.token = _mint_accounts(self.accounts)["admin"]
        _, self.other = _mint_second_admin(self.accounts)
        self.arrivals, self.clients, self.scripts = [], [], {}
        self.grants()

    def grants(self, *revoked):
        self.authority.write_text(
            json.dumps(
                {
                    "authority_revision": str(len(revoked)),
                    "restore_generation": 0,
                    "dated_at": NOW.isoformat(),
                    "revoked_grants": [
                        {"actor_id": self.owner.id, "issuer_id": key} for key in revoked
                    ],
                }
            )
        )

    def start(self, scenario=None):
        self.stack.close()
        if scenario:
            iq_seed.publish(Layout(self.root), scenario)

        def script(text):
            self.arrivals.append(text)
            return self.scripts.get(text, sdk.Script([sdk.TurnStart("t"), sdk.Idle()]))

        def factory(request):
            client = sdk.factory(script)(request)
            self.clients.append(client)
            return client

        env = {"COPILOT_GITHUB_TOKEN": "offline-fixture", "COPILOT_CLI_PATH": str(self.cli)}
        self.server = self.stack.enter_context(
            react_frontend.make_server(
                self.root,
                web=self.web,
                port=8042,
                host_private_dir=self.host,
                iq_client_factory=factory,
                environ=env,
                sign_in=True,
                accounts_dir=self.accounts,
            )
        )
        self.deps = self.server.RequestHandlerClass._routes.iq_chat
        with self.deps.store.write() as db:
            self.deps.spend.set_budget(
                db,
                self.owner.id,
                Decimal(1000),
                holds.DEFAULT_MODEL,
                actor_id=self.owner.id,
                now=self.deps.clock(),
            )

    def flags(self, *, preview=False, writes=False):
        with closing(open_host_private(self.host, shared_root=self.root)) as db, db:
            if preview:
                db.execute(
                    "INSERT INTO user_feature_grants VALUES (?, 'iq_workspace_preview', 1,NULL,?)",
                    (self.owner.id, NOW.isoformat()),
                )
            for key, value in (("preview_send", preview), ("selection_writes", writes)):
                db.execute(
                    "INSERT OR REPLACE INTO adm_settings VALUES (?, ?, NULL, ?)",
                    (f"iq_{key}_enabled", json.dumps(value), NOW.isoformat()),
                )

    def call(self, method, path, body=None, *, status=200, token=None):
        raw = b"" if body is None else json.dumps(body).encode()
        headers = (
            f"{method} /connected{path} HTTP/1.1\r\nHost: 127.0.0.1:8042\r\n"
            f"Origin: http://127.0.0.1:8042\r\nCookie: credit_os_session={token or self.token}\r\n"
            f"Content-Type: application/json\r\nContent-Length: {len(raw)}\r\n"
            "Connection: close\r\n\r\n"
        )
        # Only the socket is replaced. The production HTTP handler reads and writes the bytes.
        response = BytesIO()
        wire = SimpleNamespace(
            makefile=lambda *_: BytesIO(headers.encode() + raw),
            settimeout=lambda _: None,
            sendall=response.write,
        )
        self.server.RequestHandlerClass(wire, ("127.0.0.1", 50000), self.server)
        header, _, body = response.getvalue().partition(b"\r\n\r\n")
        data = json.loads(body)
        assert int(header.split()[1]) == status, data
        assert b"\r\nCache-Control: no-store" in header
        return data

    def post(self, path, body, **options):
        return self.call("POST", "/iq" + path, body, **options)

    def session(self):
        return self.post("/sessions", {}, status=201)["id"]

    def send(self, sid, text, *, queued=False, status=None, **fields):
        leaf = "queue" if queued else "messages"
        if not queued:
            fields["rev"] = self.call("GET", f"/iq/sessions/{sid}")["rev"]
        return self.post(
            f"/sessions/{sid}/{leaf}",
            {"text": text, **fields},
            status=status or (201 if queued else 202),
        )

    def rows(self, sql, *args):
        with self.deps.store.read() as db:
            return [tuple(row) for row in db.execute(sql, args)]


@pytest.fixture
def wave(tmp_path, monkeypatch):
    monkeypatch.setattr(layout, "MAX_ROOT", 250)
    monkeypatch.setattr(react_frontend.Server, "server_bind", lambda _server: None)
    monkeypatch.setattr(react_frontend.Server, "server_activate", lambda _server: None)
    with ExitStack() as stack:
        case = Wave(tmp_path, stack)
        monkeypatch.setenv("CREDIT_OS_IQ_AUTHORITY", str(case.authority))
        yield case


def until(read):
    deadline = time.monotonic() + 5
    while not (result := read()):
        assert time.monotonic() < deadline
        time.sleep(0.01)
    return result


def complete(wave, sid, state="complete"):
    sql = "SELECT id FROM messages WHERE session_id=? AND role='assistant' AND state=?"
    return until(lambda: wave.rows(sql, sid, state))[-1][0]


NOT_FOUND = {"error": "not_found", "message": "Not found."}
MEMBER = {"issuerId": "xp", "instrumentIds": []}
CONTEXT = {"metric": "leverage", "periodKind": "LTM", "cutOff": "2026-12-17T00:00:00Z"}
CHOICE = CONTEXT | {"memberChoices": [MEMBER], "subjectIssuerId": "xp"}


def test_http_selection_capabilities_and_unchanged_refresh(wave):
    wave.start("base")
    choose = wave.post("/selections/chooser", {"query": " ＥＸＡＭＰＬＥ   P "})
    assert choose["entries"] == [{"issuerId": "xp", "displayName": "Example P", "instruments": []}]
    chooser = {"query": "", "chooserRef": choose["chooserRef"]}
    assert wave.post("/selections/chooser", chooser, token=wave.other, status=404) == NOT_FOUND
    body = CHOICE | {"sourceRef": choose["chooserRef"], "operationId": choose["operationId"]}
    assert wave.post("/selections/create", body, status=409)["error"] == "library_unavailable"
    wave.flags(writes=True)
    assert wave.post("/selections/create", body | {"termsVersionId": "client"}, status=400) == {
        "error": "invalid_request",
        "message": "Check the selection",
    }
    result = wave.post("/selections/create", body)
    assert result["outcome"] == "ready"
    assert wave.post("/selections/create", body) == result
    ref = {"selectionRef": result["selectionRef"]}
    ready = wave.post("/selections/resolve", ref)
    refresh = ref | {
        "operationId": ready["refreshOperationId"],
        "expectedSelectionVersion": 1,
        "expectedViewRevision": ready["viewRevisionRef"],
    }
    with closing(open_host_private(wave.host)) as db:
        sql = "SELECT * FROM iq_selections JOIN iq_selection_versions USING(ref)"
        rows = db.execute(sql).fetchall()
        assert wave.post("/selections/refresh", refresh) == result
        assert wave.post("/selections/refresh", refresh) == result
        assert db.execute(sql).fetchall() == rows
        assert db.execute(
            "SELECT action,version FROM iq_selection_receipts ORDER BY action"
        ).fetchall() == [("create", 1), ("refresh", 1)]


def test_http_return_saved_view_and_changed_resolve(wave):
    wave.start("base")
    wave.flags(writes=True)
    op = wave.call("POST", "/screens/save-capability")["createOperationId"]
    screen = wave.call("POST", "/screens?schema=2", V2 | {"createOperationId": op})
    listed = wave.call("GET", "/screens?schema=2")["screens"][0]
    handoff = {
        "sourceRef": screen["id"],
        "operationId": listed["selectionCreateOperationId"],
        "expectedSourceRevision": screen["revisionToken"],
        "returnContext": {"originatingRoute": "/coverage"},
    }
    selected = wave.post("/selections/create", CHOICE | handoff)
    assert selected["outcome"] == "ready"
    ref = {"selectionRef": selected["selectionRef"]}
    first = wave.post("/selections/return", ref)
    assert not first["viewChanged"] and first["returnView"]["selectedRows"] == ["id:xp"]
    assert "screenRevision" not in first["returnView"]
    assert wave.post("/selections/return", ref, token=wave.other, status=404) == NOT_FOUND
    edit = V2 | {"name": "Revised", "expectedSourceRevision": screen["revisionToken"]}
    wave.call("PUT", f"/screens/{screen['id']}?schema=2", edit)
    changed = wave.post("/selections/resolve", ref)
    assert changed["outcome"] == "changed" and changed["refreshOperationId"]
    assert changed["viewRevisionRef"] != selected["viewRevisionRef"]
    current = wave.post("/selections/return", ref)
    assert current["viewChanged"] and current["viewLabel"] == "Revised"
    assert current["returnView"]["selectedRows"] == []


@pytest.mark.parametrize("preview", [False, True], ids=["current", "preview"])
@pytest.mark.parametrize("queued", [False, True], ids=["immediate", "queued"])
def test_outbound_controls(wave, preview, queued):
    wave.start("base")
    wave.flags(preview=preview)
    sid = wave.session()
    wave.send(sid, "What changed this quarter?", queued=queued, topicIds=["id:xp"])
    complete(wave, sid)
    starter = wave.call("GET", "/iq/starters")["starters"][0]["starterHandle"]
    wave.post("/starters/activate", {"sessionId": sid, "starterHandle": starter})
    wave.grants("xp")
    lost = wave.send(sid, "Lost basis", queued=queued, status=400, starterHandle=starter)
    assert lost["message"] == "Choose a different starting point"
    wave.post("/starters/discard", {"sessionId": sid})
    desk = wave.send(sid, "Compare peer 3Y DM", queued=queued, status=400)
    assert desk["message"] == "Desk measures stay in Coverage"
    assert wave.arrivals == ["What changed this quarter?"]


@pytest.mark.parametrize("preview", [False, True], ids=["current", "preview"])
def test_ch_old_and_ch_n(wave, monkeypatch, preview):
    runs = [iq_seed._Run(f"D{n}", f"D{n}", f"Dogwood {n}") for n in range(6)]
    monkeypatch.setitem(iq_seed._SCENARIOS, "six", runs)
    wave.start("six")
    wave.flags(preview=preview)
    sid = wave.session()
    op = wave.call("POST", "/watchlists/save-capability")["createOperationId"]
    body = {"name": "Dogwood Tiles", "kind": "issuers", "items": [f"id:d{n}" for n in range(6)]}
    watch = wave.call("POST", "/watchlists", body | {"createOperationId": op}, status=201)
    wave.send(sid, "First authorised question", topicIds=["watchlist:" + watch["id"]])
    complete(wave, sid)
    read = f"/iq/sessions/{sid}"
    neutral = wave.call("GET", read)["messages"]
    assert {pin["run"] for m in neutral for pin in m["pins"]} == {f"D{n}" for n in range(6)}
    edit = {"displayedView": {"columns": ["rv.Peer 3Y DM"]}}
    edit["expectedSourceRevision"] = watch["revisionToken"]
    wave.call("PUT", "/watchlists/" + watch["id"], body | edit)
    with wave.deps.store.write() as db:
        db.execute(
            "UPDATE messages SET pins=json_remove(pins, '$[0].sourceKind') WHERE session_id=?",
            (sid,),
        )
    with closing(sqlite3.connect(wave.accounts / "iq.db")) as db:
        db.row_factory = sqlite3.Row
        memory.add(db, memory.SessionWriter(wave.owner.id, sid), "Dogwood private context", now=NOW)
    old = wave.call("GET", read)["messages"]
    assert old[0]["body"] == "First authorised question"
    assert not any(m["pins"] for m in old)
    facts = sdk.Call("facts", "run_findings", {"folder": "D0"})
    wave.scripts["Fresh follow-up"] = sdk.Script([sdk.TurnStart("t"), facts, sdk.Idle()])
    wave.send(sid, "Fresh follow-up")
    until(lambda: len(wave.clients[0].sessions) == 2 and wave.clients[0].sessions[-1].answered)
    fresh = wave.clients[0].sessions[-1]
    assert not fresh.resumed and fresh.sent == ["Fresh follow-up"]
    assert fresh.answered == {"facts": "That run is not pinned to this chat."}
    completed = "SELECT id FROM messages WHERE state='complete' AND role='assistant'"
    until(lambda: len(wave.rows(completed)) == 2)
    rev = wave.call("GET", read)["rev"]
    continuation = wave.post(f"/sessions/{sid}/continue", {"rev": rev}, status=201)
    assert not wave.call("GET", "/iq/sessions/" + continuation["id"])["messages"]
    assert wave.arrivals == ["First authorised question", "Fresh follow-up"]


@pytest.mark.parametrize("user_title", [False, True])
def test_http_refusal_after_restart(wave, user_title):
    wave.start("base")
    wave.flags(writes=True)
    sid = wave.session()
    text, partial = "Distinctive Dogwood rejected prompt", "Distinctive refused partial output"
    wave.scripts[text] = sdk.Script(
        [sdk.TurnStart("t"), sdk.Delta(partial), sdk.Barrier("refuse"), sdk.Idle()]
    )
    offer = wave.post("/selections/chooser", {"query": "xp"})
    create = CHOICE | {"sourceRef": offer["chooserRef"], "operationId": offer["operationId"]}
    choice = wave.post("/selections/create", create)
    binding = {key: choice[key] for key in ("selectionRef", "selectionVersion")}
    wave.send(sid, text, queued=True, **binding)
    until(lambda: wave.clients and "refuse" in wave.clients[0]._barriers)
    mid = complete(wave, sid, "sending")
    with wave.deps.store.write() as db:
        chat.append_text(db, mid, partial, now=NOW)  # Simulate a retained delta from an older host.
    if user_title:
        wave.call("PATCH", f"/iq/sessions/{sid}", {"title": "My own title"})
    wave.grants("xp")
    wave.clients[0].release("refuse")
    assert complete(wave, sid, "refused") == mid
    wave.start()
    item = wave.call("GET", "/iq/sessions")["sessions"][0]
    assert item["title"] == ("My own title" if user_title else "New research")
    assert item["preview"] is None
    messages = wave.call("GET", f"/iq/sessions/{sid}")["messages"]
    assert messages[-1] == {"id": mid, "state": "refused", "message": "Couldn’t send"}
    assert wave.rows("SELECT body,topic_ids FROM queued_messages") == [("", "[]")]
    assert wave.rows("SELECT model_prompt,memory_revs FROM turn_inputs") == [("[purged]", "[]")]
    assert wave.rows("SELECT body FROM events WHERE kind='delta'") == [("",)]
    assert wave.rows("SELECT body,pins FROM messages") == [("", "[]"), ("", "[]")]
    assert wave.rows("SELECT state,message_id FROM holds") == [("unknown", mid)]


def test_late_usage_stays_with_refused_turn(tmp_path):
    rig = Rig(tmp_path, {})
    with closing(rig.host):
        answer = rig.ask("Question with usage after refusal")
        with rig.store.write() as db:
            record = partial(rig.spend.record_usage, db, answer.session_id, generation=1)
            assert chat.acquire_generation(db, answer.id) == 1
            assert chat.begin_send(db, answer.id, 1, 8, now=NOW)
            earlier = Usage("early", Decimal("0.40"), None, 1, 1, "stop")
            assert record(earlier, now=NOW) == "charge"
            rig.spend.finish(db, answer.id, "stopped", now=NOW)
            chat.purge_refused_turn(db, answer.id, now=NOW)
            late = Usage("late", Decimal("0.60"), None, 2, 3, "stop")
            booked = NOW + timedelta(days=20)
            assert record(late, now=booked) == "late"
            assert record(late, now=booked) == "replay"
            hold_id, state = db.execute("SELECT id, state FROM holds").fetchone()
            assert state == "settled"
            charges = db.execute(
                "SELECT hold_id, late, month, usd FROM charges ORDER BY request_id"
            ).fetchall()
            assert [(r[0], r[1], r[2], Decimal(r[3])) for r in charges] == [
                (hold_id, 0, "2026-12", Decimal("0.40")),
                (hold_id, 1, "2027-01", Decimal("0.60")),
            ]
            assert rig.spend.cumulative(db, hold_id) == Decimal("1.00")
            assert rig.spend.unattributed(db) == 0
