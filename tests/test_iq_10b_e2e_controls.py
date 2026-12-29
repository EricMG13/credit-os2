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
from unittest.mock import patch

import pytest
from test_coverage_idor_http_answer_key import _mint_accounts
from test_iq_chat_http_wiring import _mint_second_admin
from test_iq_runner import NOW, Rig
from test_screens_v2_http import V2

import react_frontend
from deploy_workflow.inbox import layout
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import chat, holds, install, memory, turn_prepare, workbench_schema
from deploy_workflow.iq import selections as selections_mod
from deploy_workflow.iq.spend import Usage
from deploy_workflow.storage_core.external_authority import read_authority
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
        expected = status if isinstance(status, tuple) else (status,)
        assert int(header.split()[1]) in expected, data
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
        body = {"text": text, **fields}
        return self.post(f"/sessions/{sid}/{leaf}", body, status=status or (201 if queued else 202))

    def rows(self, sql, *args):
        with self.deps.store.read() as db:
            return [tuple(row) for row in db.execute(sql, args)]

    def restart_from_snapshot(self):
        # Preserve the committed state before shutting down the original runner.
        with closing(sqlite3.connect(":memory:")) as snapshot:
            with self.deps.store.read() as db:
                db.backup(snapshot)
            self.stack.close()
            with closing(sqlite3.connect(self.accounts / "iq.db")) as db:
                snapshot.backup(db)
        self.start()

    def retained_neutral(self, table, key, *, pending=False):
        # Seed a retained host-verified view/list. The save API cannot attest a browser display.
        with closing(sqlite3.connect(self.accounts / f"{table}.db")) as db, db:
            db.execute(
                f"UPDATE {table} SET origin_state='neutral', origin_cause='independent', "
                "pending_marker=CASE WHEN ? THEN '{}' END WHERE id=?",
                (pending, key),
            )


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


def test_chooser_omits_unlinked_and_refuses_mixed_create(wave, monkeypatch):
    monkeypatch.setitem(
        iq_seed._SCENARIOS, "unlinked", (*iq_seed._BASE, iq_seed._Run("Unlinked", None, "Dogwood"))
    )
    wave.start("unlinked")
    wave.flags(writes=True)
    offer = wave.post("/selections/chooser", {"query": ""})
    assert "name:Dogwood" not in {entry["issuerId"] for entry in offer["entries"]}
    body = CHOICE | {
        "sourceRef": offer["chooserRef"],
        "operationId": offer["operationId"],
        "memberChoices": [MEMBER, {"issuerId": "name:Dogwood", "instrumentIds": []}],
    }
    assert wave.post("/selections/create", body, status=400)["error"] == "unknown_topic"


def test_resolve_expiry_also_purges_working_payload(wave, monkeypatch):
    from dataclasses import replace

    from react_frontend import iq_selections

    wave.start("base")
    wave.flags(writes=True)
    offer = wave.post("/selections/chooser", {"query": "xp"})
    body = CHOICE | {"sourceRef": offer["chooserRef"], "operationId": offer["operationId"]}
    selected = wave.post("/selections/create", body)
    read = iq_selections.read_authority

    def future(**options):
        authority = read(**options)
        return replace(authority, now=authority.now + timedelta(days=8))

    monkeypatch.setattr(iq_selections, "read_authority", future)
    ref = {"selectionRef": selected["selectionRef"]}
    assert wave.post("/selections/resolve", ref, status=404) == NOT_FOUND
    with closing(open_host_private(wave.host)) as db:
        assert db.execute("SELECT payload FROM iq_selection_versions").fetchall() == []


def test_starters_follow_explicit_scope_then_stable_recent_ids(wave, monkeypatch):
    monkeypatch.setitem(
        iq_seed._SCENARIOS,
        "starters",
        (
            iq_seed._Run("R10", "10", "Issuer Ten"),
            iq_seed._Run("R20old", "20", "Issuer Twenty", iq_seed.JUNE, iq_seed.JULY),
            iq_seed._Run("R20", "20", "Issuer Twenty"),
        ),
    )
    wave.start("starters")
    wave.flags(writes=True)
    assert wave.call("GET", "/iq/starters") == {"starters": []}
    offer = wave.post("/selections/chooser", {"query": ""})
    selected = wave.post(
        "/selections/create",
        CONTEXT
        | {
            "sourceRef": offer["chooserRef"],
            "operationId": offer["operationId"],
            "subjectIssuerId": "20",
            "memberChoices": [{"issuerId": key, "instrumentIds": []} for key in ("20", "10")],
        },
    )
    sid = wave.session()
    binding = {key: selected[key] for key in ("selectionRef", "selectionVersion")}
    wave.send(sid, "Explicit comparison", **binding)
    complete(wave, sid)
    starters = wave.call("GET", "/iq/starters")["starters"]
    assert [s["text"] for s in starters] == [
        "Compare the selected peers",
        "Which evidence is missing?",
        "What changed?",
    ]
    assert [s["topic"]["issuerId"] for s in starters[1:]] == ["id:10", "id:20"]


def test_http_return_saved_view_and_changed_resolve(wave):
    wave.start("base")
    wave.flags(writes=True)
    op = wave.call("POST", "/screens/save-capability")["createOperationId"]
    screen = wave.call("POST", "/screens?schema=2", V2 | {"createOperationId": op})
    listed = wave.call("GET", "/screens?schema=2")["screens"][0]
    assert listed["selectionCreateOperationId"] != op
    handoff = {
        "sourceRef": screen["id"],
        "operationId": listed["selectionCreateOperationId"],
        "expectedSourceRevision": screen["revisionToken"],
        "returnContext": {"originatingRoute": "/coverage"},
    }
    assert (
        wave.post("/selections/create", CHOICE | handoff)["outcome"] == "needsIndependentSelection"
    )
    wave.retained_neutral("screens", screen["id"])
    handoff["operationId"] = wave.call("GET", "/screens?schema=2")["screens"][0][
        "selectionCreateOperationId"
    ]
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
    offer = wave.post("/selections/chooser", {"query": "xp"})
    continued = CHOICE | {
        "sourceRef": offer["chooserRef"],
        "operationId": offer["operationId"],
        "continuesRef": selected["selectionRef"],
    }
    assert wave.post("/selections/create", continued)["outcome"] == "changed"
    wave.call("DELETE", f"/screens/{screen['id']}")
    assert wave.post("/selections/create", CHOICE | handoff, status=404) == NOT_FOUND


def test_screens_listing_batches_selection_create_capabilities(wave):
    wave.start("base")
    wave.flags(writes=True)
    path = "/screens?schema=2"
    created_ids = set()
    for index in range(3):
        op = wave.call("POST", "/screens/save-capability")["createOperationId"]
        screen = wave.call("POST", path, V2 | {"name": f"Screen {index}", "createOperationId": op})
        assert screen["revisionToken"]
        created_ids.add(screen["id"])

    with (
        patch.object(
            selections_mod, "purge_iq_retention", wraps=selections_mod.purge_iq_retention
        ) as purge,
        patch.object(
            selections_mod.SelectionStore,
            "_transaction",
            autospec=True,
            side_effect=selections_mod.SelectionStore._transaction,
        ) as tx,
    ):
        listed = wave.call("GET", path)["screens"]

    assert len(listed) == 3
    issued = {screen["id"]: screen["selectionCreateOperationId"] for screen in listed}
    assert set(issued) == created_ids
    assert all(issued.values()) and len(set(issued.values())) == 3
    with closing(open_host_private(wave.host, shared_root=wave.root, read_only=True)) as db:
        rows = db.execute(
            "SELECT operation_id, actor, action, target FROM iq_operation_capabilities"
        ).fetchall()
    expected = {(operation, wave.owner.id, "create", key) for key, operation in issued.items()}
    assert set(rows) == expected
    assert purge.call_count == 1
    assert tx.call_count == 1


def test_selection_capability_batch_issues_one_token_per_target(wave):
    wave.start("base")
    auth = read_authority(authority_path=wave.authority)
    with closing(open_host_private(wave.host, shared_root=wave.root)) as db:
        selections = selections_mod.SelectionStore(db, auth, lambda *_: None)
        issued = selections.capabilities(wave.owner.id, "create", ("first", "second", "first"))
        rows = db.execute(
            "SELECT target, operation_id FROM iq_operation_capabilities ORDER BY target"
        ).fetchall()

    assert list(issued) == ["first", "second"]
    assert rows == [("first", issued["first"]), ("second", issued["second"])]


def test_selection_capability_batch_rolls_back_on_second_insert_failure(wave):
    wave.start("base")
    auth = read_authority(authority_path=wave.authority)
    targets = ("screen-1", "screen-2", "screen-3")
    query = "SELECT target FROM iq_operation_capabilities"
    with closing(open_host_private(wave.host, shared_root=wave.root)) as db:
        assert db.execute(query).fetchall() == []
        selections = selections_mod.SelectionStore(db, auth, lambda *_: None)
        issue = selections._issue_capability

        def fail_second(actor, action, target):
            if target == targets[1]:
                assert db.execute(query).fetchall() == [(targets[0],)]
                raise sqlite3.OperationalError("capability insert failed")
            return issue(actor, action, target)

        with (
            patch.object(selections, "_issue_capability", side_effect=fail_second) as insert,
            pytest.raises(sqlite3.OperationalError, match="capability insert failed"),
        ):
            selections.capabilities(wave.owner.id, "create", targets)
        assert insert.call_count == 2
        assert db.execute(query).fetchall() == []

    with closing(open_host_private(wave.host, shared_root=wave.root, read_only=True)) as db:
        assert db.execute(query).fetchall() == []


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
    wave.retained_neutral("watchlists", watch["id"], pending=True)
    wave.send(sid, "Pending scope", status=400, topicIds=["watchlist:" + watch["id"]])
    wave.retained_neutral("watchlists", watch["id"])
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
        memory.add(
            db, memory.SessionWriter(wave.owner.id, sid), "Dogwood Tiles named context", now=NOW
        )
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
    wave.send(continuation["id"], "Q")
    complete(wave, continuation["id"])
    assert wave.arrivals[-1] == "Q"
    with wave.deps.store.write() as db:
        descendant = chat.continue_into(
            db,
            continuation["id"],
            model=holds.DEFAULT_MODEL,
            base_bytes=0,
            opening="Restricted ancestor summary",
            now=NOW,
        )
    wave.send(descendant.id, "New question")
    complete(wave, descendant.id)
    assert wave.arrivals[-1] == "New question"
    assert not wave.clients[0].sessions[-1].resumed


@pytest.mark.parametrize("phase", ["direct", "followup", "queue", "unavailable"])
def test_revocation_rechecks_before_delivery_and_queue_drain(wave, phase):
    wave.start("base")
    sid = wave.session()
    if phase == "followup":
        wave.send(sid, "Basis", topicIds=["id:xp"])
        complete(wave, sid)
    wave.scripts["Pending"] = sdk.Script(
        [
            sdk.TurnStart("t"),
            sdk.Delta("Retained answer"),
            sdk.Barrier("pending"),
            sdk.Idle(),
        ]
    )
    fields = {"topicIds": ["id:xp"]} if phase == "direct" else {}
    if phase == "unavailable":
        wave.flags(writes=True)
        offer = wave.post("/selections/chooser", {"query": "xp"})
        choice = wave.post(
            "/selections/create",
            CHOICE | {"sourceRef": offer["chooserRef"], "operationId": offer["operationId"]},
        )
        fields = {key: choice[key] for key in ("selectionRef", "selectionVersion")}
    wave.send(sid, "Pending", **fields)
    until(lambda: wave.clients and "pending" in wave.clients[0]._barriers)
    if phase == "queue":
        qid = wave.send(sid, "Queued basis", queued=True, topicIds=["id:xp"])["item"]["id"]
    if phase == "unavailable":
        wave.authority.unlink()
    else:
        wave.grants("xp")
    wave.clients[0].release("pending")
    if phase == "queue":
        until(lambda: wave.rows("SELECT id FROM queued_messages WHERE state='refused'"))
        assert wave.call("GET", f"/iq/sessions/{sid}/queue/{qid}") == {
            "id": qid,
            "state": "refused",
            "message": "Couldn’t send",
        }
        assert wave.arrivals == ["Pending"]
    else:
        mid = complete(wave, sid, "failed")
        assert wave.call("GET", f"/iq/sessions/{sid}")["messages"][-1] == {
            "id": mid,
            "state": "refused",
            "message": "Couldn’t send",
        }
        assert "Retained answer" not in json.dumps(wave.call("GET", f"/iq/sessions/{sid}/events"))
        preview = wave.call("GET", "/iq/sessions")["sessions"][0]["preview"]
        assert preview == ("Basis" if phase == "followup" else None)
        assert wave.rows("SELECT state FROM holds WHERE message_id=?", mid) == [("unknown",)]


def test_flags_off_saving_needs_no_selection_authority(wave, monkeypatch):
    wave.start("base")
    monkeypatch.delenv("CREDIT_OS_IQ_AUTHORITY")
    op = wave.call("POST", "/screens/save-capability")["createOperationId"]
    screen = wave.call("POST", "/screens?schema=2", V2 | {"createOperationId": op})
    listed = wave.call("GET", "/screens?schema=2")["screens"][0]
    assert listed["revisionToken"] == screen["revisionToken"]
    assert "selectionCreateOperationId" not in listed


def test_prepared_memory_is_stripped_if_watchlist_changes_before_dispatch(wave, monkeypatch):
    wave.start("base")
    source = wave.session()
    op = wave.call("POST", "/watchlists/save-capability")["createOperationId"]
    body = {"name": "Dogwood Tiles", "kind": "issuers", "items": ["id:xp"]}
    watch = wave.call("POST", "/watchlists", body | {"createOperationId": op}, status=201)
    wave.retained_neutral("watchlists", watch["id"])
    wave.send(source, "Basis", topicIds=["watchlist:" + watch["id"]])
    complete(wave, source)
    text = "Dogwood Tiles named context"
    with closing(sqlite3.connect(wave.accounts / "iq.db")) as db:
        db.row_factory = sqlite3.Row
        memory.add(db, memory.SessionWriter(wave.owner.id, source), text, now=NOW)
    with wave.deps.store.write() as db:
        target = chat.continue_into(
            db, source, model=holds.DEFAULT_MODEL, base_bytes=0, opening=text, now=NOW
        ).id
    runner = wave.deps.runner
    with monkeypatch.context() as paused:
        paused.setattr(runner, "start", lambda *_: None)
        wave.send(target, "Q")
    mid = complete(wave, target, "saved")
    assert text in wave.rows("SELECT model_prompt FROM turn_inputs WHERE message_id=?", mid)[0][0]
    wave.call(
        "PUT",
        "/watchlists/" + watch["id"],
        body
        | {
            "expectedSourceRevision": watch["revisionToken"],
            "displayedView": {"columns": ["rv.Peer 3Y DM"]},
        },
    )
    runner.start(target, mid)
    assert complete(wave, target) == mid
    assert wave.arrivals[-1] == "Q"
    assert text not in wave.clients[0].sessions[-1].options["system_message"]["content"]
    assert wave.rows(
        "SELECT model_prompt,memory_revs FROM turn_inputs WHERE message_id=?", mid
    ) == [("Q", "[]")]


@pytest.mark.parametrize("middle_revision", [False, True])
def test_loaded_memory_checks_every_revision_origin(wave, middle_revision):
    wave.start("base")
    source, target = wave.session(), wave.session()
    wave.send(source, "Basis", topicIds=["id:xp"])
    complete(wave, source)
    restricted = memory.SessionWriter(wave.owner.id, source)
    clean = memory.PageWriter(wave.owner.id)
    text = "Dogwood Tiles named context"
    with closing(sqlite3.connect(wave.accounts / "iq.db")) as db:
        db.row_factory = sqlite3.Row
        if middle_revision:
            item = memory.add(db, clean, "Original", now=NOW)
            memory.edit(db, item.id, restricted, memory.Edit(1, "Restricted edit"), now=NOW)
            memory.edit(db, item.id, clean, memory.Edit(2, text), now=NOW)
        else:
            memory.add(db, restricted, text, now=NOW)
    wave.send(target, "First question")
    complete(wave, target)
    assert text in wave.arrivals[-1]
    prior = wave.clients[0].sessions[-1]
    wave.grants("xp")
    # A fresh chat also excludes the item, independent of SDK history isolation.
    sid = wave.session() if middle_revision else target
    wave.send(sid, "Follow-up question")
    until(lambda: len(wave.arrivals) == 3)
    assert wave.arrivals[-1] == "Follow-up question"
    fresh = wave.clients[0].sessions[-1]
    assert fresh.session_id != prior.session_id and not fresh.resumed


@pytest.mark.parametrize(
    ("case", "inherited", "refused"),
    [
        pytest.param("eligible", True, False, id="eligible_history"),
        pytest.param("revoked", True, True, id="revoked_history"),
        pytest.param("isolated", False, False, id="isolated_restart"),
        pytest.param("bound", False, True, id="isolated_selection_revoked"),
        pytest.param("unavailable", True, True, id="unavailable_history"),
        pytest.param("queued", False, False, id="queued_isolated_restart"),
        pytest.param("repeat", True, True, id="repeated_restart"),
    ],
)
def test_dispatched_followup_restart(wave, case, inherited, refused):
    wave.start("base")
    sid = wave.session()
    wave.send(sid, "Basis", topicIds=["id:xp"])
    complete(wave, sid)
    prior = wave.clients[0].sessions[-1]
    if not inherited:
        wave.grants("xp")
    fields = {}
    if case == "bound":
        wave.flags(writes=True)
        offer = wave.post("/selections/chooser", {"query": "xq"})
        choice = wave.post(
            "/selections/create",
            CONTEXT
            | {
                "sourceRef": offer["chooserRef"],
                "operationId": offer["operationId"],
                "memberChoices": [{"issuerId": "xq", "instrumentIds": []}],
                "subjectIssuerId": "xq",
            },
        )
        fields = {key: choice[key] for key in ("selectionRef", "selectionVersion")} | {
            "acceptPrivate": True
        }
    question = "Followup Dogwood" if inherited else "Explain duration in plain English"
    wave.scripts[question] = sdk.Script([sdk.TurnStart("t"), sdk.Barrier("restart"), sdk.Idle()])
    wave.send(sid, question, queued=case == "queued", **fields)
    until(lambda: "restart" in wave.clients[0]._barriers)
    mid = complete(wave, sid, "sending")
    if not inherited:
        fresh = wave.clients[0].sessions[-1]
        assert fresh.session_id != prior.session_id and not fresh.resumed
    assert wave.deps.runner._latest_of(sid).inherited_basis is inherited
    assert wave.arrivals[-1] == question
    assert wave.rows("SELECT inherited_history FROM turn_inputs WHERE message_id=?", mid) == [
        (int(inherited),)
    ]
    if case == "unavailable":
        wave.authority.unlink()
    elif case in ("revoked", "repeat"):
        wave.grants("xp")
    elif case == "bound":
        wave.grants("xp", "xq")

    wave.restart_from_snapshot()
    expected = ("failed", "selection_refused") if refused else ("interrupted", None)
    assert wave.rows("SELECT state, cause FROM messages WHERE id=?", mid) == [expected]
    assert wave.rows("SELECT body FROM messages WHERE id=?", mid - 1) == [
        ("" if refused else question,)
    ]
    assert wave.rows("SELECT model_prompt FROM turn_inputs WHERE message_id=?", mid) == [
        ("[purged]" if refused else question,)
    ]
    assert wave.rows("SELECT state FROM holds WHERE message_id=?", mid) == [("unknown",)]
    if case == "queued":
        assert wave.rows("SELECT state, body FROM queued_messages WHERE message_id=?", mid) == [
            ("dispatched", question)
        ]
    if case == "repeat":
        messages = wave.call("GET", f"/iq/sessions/{sid}")["messages"]
        assert messages.count({"id": mid, "state": "refused", "message": "Couldn’t send"}) == 1
        with wave.deps.store.read() as db:
            before = install.table_digests(db)
        wave.deps.runner.recover()
        with wave.deps.store.read() as db:
            assert install.table_digests(db) == before


@pytest.mark.parametrize("dispatched", [True, False], ids=["legacy", "saved"])
def test_recovery_purges_an_unrecorded_followup(wave, monkeypatch, dispatched):
    wave.start("base")
    sid = wave.session()
    wave.send(sid, "Basis", topicIds=["id:xp"])
    complete(wave, sid)
    with monkeypatch.context() as paused:
        paused.setattr(wave.deps.runner, "start", lambda *_: None)
        wave.send(sid, "Followup Dogwood")
    mid = complete(wave, sid, "saved")
    with wave.deps.store.write() as db:
        assert db.execute("SELECT sdk_session_id FROM sessions WHERE id=?", (sid,)).fetchone()[0]
        assert not chat.turn_pins(db, mid)
        generation = chat.acquire_generation(db, mid)
        assert generation is not None
        if dispatched:
            assert chat.begin_send(db, mid, generation, 8, now=NOW)
        assert turn_prepare.dispatch_inherited(db, mid) is None
    wave.grants("xp")
    wave.start()
    receipt = {"id": mid, "state": "refused", "message": "Couldn’t send"}
    messages = wave.call("GET", f"/iq/sessions/{sid}")["messages"]
    assert messages.count(receipt) == 1
    assert "Followup Dogwood" not in json.dumps(messages)
    assert wave.rows("SELECT model_prompt FROM turn_inputs WHERE message_id=?", mid) == [
        ("[purged]",)
    ]
    assert wave.rows("SELECT state FROM holds WHERE message_id=?", mid) == [
        ("unknown" if dispatched else "released",)
    ]


@pytest.mark.parametrize("version", [1, 2, 3, 4])
def test_workbench_upgrades_dispatch_provenance(tmp_path, version):
    family = workbench_schema.FAMILY
    prior = install.Family(family.name, version, family.migrations[version - 1].from_ddl)
    rig = Rig(tmp_path, {})
    with closing(rig.host):
        install.ensure(tmp_path, prior)
        answer = rig.ask("Question retained across upgrade")
        prompt = turn_prepare.TurnPrompt("Question retained across upgrade", "Retained model input")
        with rig.store.write() as db:
            sess = chat.session(db, answer.session_id)
            prepared = turn_prepare.prepare_turn(db, sess, prompt, include_memory=False)
            turn_prepare.commit_prepared_in_tx(db, sess.id, answer.id, prepared, now=NOW)
            assert turn_prepare.dispatch_inherited(db, answer.id) is None

        install.ensure(tmp_path, family)
        install.ensure(tmp_path, family)
        with rig.store.write() as db:
            assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            assert db.execute("PRAGMA foreign_key_check").fetchall() == []
            sql = "SELECT model_prompt, inherited_history FROM turn_inputs WHERE message_id=?"
            assert tuple(db.execute(sql, (answer.id,)).fetchone()) == ("Retained model input", None)
            with pytest.raises(sqlite3.IntegrityError, match="update refused"):
                turn_prepare.record_dispatch_basis(db, answer.id, False)
            generation = chat.acquire_generation(db, answer.id)
            assert generation is not None and chat.begin_send(db, answer.id, generation, 8, now=NOW)
            with pytest.raises(sqlite3.IntegrityError, match="update refused"):
                db.execute("UPDATE turn_inputs SET inherited_history=0, model_prompt='Replaced'")
            turn_prepare.record_dispatch_basis(db, answer.id, False)
            with pytest.raises(sqlite3.IntegrityError, match="update refused"):
                turn_prepare.record_dispatch_basis(db, answer.id, True)
            assert tuple(db.execute(sql, (answer.id,)).fetchone()) == ("Retained model input", 0)


@pytest.mark.parametrize("purge", [False, True])
def test_strip_and_refusal_purge_cannot_rewrite_dispatch_history(tmp_path, purge):
    rig = Rig(tmp_path, {})
    with closing(rig.host):
        install.ensure(tmp_path, workbench_schema.FAMILY)
        answer = rig.ask("Question")
        with rig.store.write() as db:
            db.execute(
                "INSERT INTO turn_inputs (message_id, skill_ids, memory_revs, model_prompt, "
                "input_bytes, system_delta_bytes, created_at, inherited_history) "
                "VALUES (?, '[]', '[1]', 'Memory' || char(10, 10) || 'Question', 16, 0, ?, NULL)",
                (answer.id, NOW.isoformat()),
            )
            if purge:
                db.execute(
                    "UPDATE messages SET state='failed', cause='selection_refused' WHERE id=?",
                    (answer.id,),
                )
                change = "model_prompt='[purged]', memory_revs='[]', purged_at='now'"
            else:
                change = "model_prompt='Question', memory_revs='[]', input_bytes=8"
            with pytest.raises(sqlite3.IntegrityError, match="update refused"):
                db.execute(
                    f"UPDATE turn_inputs SET {change}, inherited_history=1 WHERE message_id=?",
                    (answer.id,),
                )
            db.execute(f"UPDATE turn_inputs SET {change} WHERE message_id=?", (answer.id,))
            assert turn_prepare.dispatch_inherited(db, answer.id) is None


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
    assert complete(wave, sid, "failed") == mid
    wave.start()
    item = wave.call("GET", "/iq/sessions")["sessions"][0]
    assert item["title"] == ("My own title" if user_title else "New research")
    assert item["preview"] is None
    messages = wave.call("GET", f"/iq/sessions/{sid}")["messages"]
    assert messages == [{"id": mid, "state": "refused", "message": "Couldn’t send"}]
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


@pytest.mark.parametrize("queued", [False, True])
def test_send_rejects_forbidden_context_and_model_before_hold(wave, queued):
    wave.start("base")
    sid = wave.session()
    wave.send(sid, "Q", queued=queued, status=400, termsVersionId="client")
    reply = wave.send(sid, "Q", queued=queued, status=409, model="copilot-sol-high")
    assert reply["error"] == "model_unavailable"
    assert wave.rows("SELECT id FROM holds") == []


def test_resolve_rejects_forbidden_context(wave):
    wave.start("base")
    wave.post("/selections/resolve", {"selectionRef": "A" * 43, "termsVersionId": "x"}, status=400)


@pytest.mark.parametrize("restart", [False, True])
def test_refusal_with_recorded_charge_keeps_hold_unknown(tmp_path, restart):
    from deploy_workflow.iq.runner import _End

    rig = Rig(tmp_path, {})
    with closing(rig.host):
        answer = rig.ask("Revoked after dispatch")
        sid, mid = answer.session_id, answer.id
        with rig.store.write() as db:
            assert chat.acquire_generation(db, mid) == 1
            assert chat.begin_send(db, mid, 1, 8, now=NOW)
            usage = Usage("first", Decimal("0.40"), None, 1, 1, "stop")
            assert rig.spend.record_usage(db, sid, usage, generation=1, now=NOW) == "charge"
        rig.runner.valid_binding = lambda _db, _mid: False
        if restart:
            rig.runner.recover()
        else:
            rig.runner._last_act(mid, sid, _End("stopped", forced_unknown=True))
        with rig.store.read() as db:
            assert tuple(db.execute("SELECT state, message_id FROM holds").fetchone()) == (
                "unknown",
                mid,
            )
            assert Decimal(db.execute("SELECT usd FROM charges").fetchone()[0]) == Decimal("0.40")


def test_queue_refusal_and_restart_scrub_protected_topics(tmp_path):
    from deploy_workflow.accounts.store import utc_text
    from deploy_workflow.iq import install, queue, queue_schema

    rig = Rig(tmp_path, {})
    with closing(rig.host):
        install.ensure(tmp_path, queue_schema.FAMILY)
        install.ensure(tmp_path, queue_schema.ACTIVE_FAMILY)
        sid = rig.ask("First question").session_id
        with rig.store.write() as db:
            item = queue.NewItem("Protected prompt", ("id:xp",), False)
            qid = queue.enqueue(db, sid, 1, item, now=NOW).id
            assert queue.mark_refused(db, qid, "refused", now=NOW)
            queue.enqueue(db, sid, 1, item, now=NOW)
            queue.recover_all(db, now=NOW)
            rows = db.execute("SELECT state,body,topic_ids,binding,purged_at FROM queued_messages")
            assert [tuple(row) for row in rows] == [("refused", "", "[]", None, utc_text(NOW))] * 2


def test_refresh_degrades_saved_view_when_desk_field_or_member_missing(wave):
    wave.start("base")
    wave.flags(writes=True)
    op = wave.call("POST", "/screens/save-capability")["createOperationId"]
    screen = wave.call("POST", "/screens?schema=2", V2 | {"createOperationId": op})
    wave.retained_neutral("screens", screen["id"])
    listed = wave.call("GET", "/screens?schema=2")["screens"][0]
    handoff = {
        "sourceRef": screen["id"],
        "operationId": listed["selectionCreateOperationId"],
        "expectedSourceRevision": screen["revisionToken"],
        "returnContext": {"originatingRoute": "/coverage"},
    }
    selected = wave.post("/selections/create", CHOICE | handoff)
    assert selected["outcome"] == "ready"
    edit = V2 | {
        "columns": ["rv.Peer 3Y DM"],
        "expectedSourceRevision": screen["revisionToken"],
    }
    wave.call("PUT", f"/screens/{screen['id']}?schema=2", edit)
    ref = {"selectionRef": selected["selectionRef"]}
    changed = wave.post("/selections/resolve", ref)
    assert changed["outcome"] == "changed" and changed["canReturn"] is True
    refresh = ref | {
        "operationId": changed["refreshOperationId"],
        "expectedSelectionVersion": 1,
        "expectedViewRevision": changed["viewRevisionRef"],
    }
    degraded = wave.post("/selections/refresh", refresh)
    assert degraded["outcome"] == "needsIndependentSelection"
    assert degraded["selectionVersion"] == 2
    assert wave.post("/selections/resolve", ref)["outcome"] == "needsIndependentSelection"


def test_bound_pins_uses_deps_screens_and_starters_ignore_revoked(wave, monkeypatch):
    from dataclasses import replace

    from react_frontend import iq_selections, iq_tools

    wave.start("base")
    wave.flags(writes=True)
    assert wave.deps.screens is not None
    outside = iq_tools.authority_outside(wave.deps.tools)
    assert wave.host in outside
    op = wave.call("POST", "/screens/save-capability")["createOperationId"]
    screen = wave.call("POST", "/screens?schema=2", V2 | {"createOperationId": op})
    wave.retained_neutral("screens", screen["id"])
    listed = wave.call("GET", "/screens?schema=2")["screens"][0]
    handoff = {
        "sourceRef": screen["id"],
        "operationId": listed["selectionCreateOperationId"],
        "expectedSourceRevision": screen["revisionToken"],
        "returnContext": {"originatingRoute": "/coverage"},
    }
    selected = wave.post("/selections/create", CHOICE | handoff)
    sid = wave.session()
    binding = {key: selected[key] for key in ("selectionRef", "selectionVersion")}
    wave.send(sid, "Bound question", **binding)
    mid = complete(wave, sid)
    with wave.deps.store.read() as db:
        assert iq_selections.valid_turn(replace(wave.deps, screens=None), db, mid) is None
    monkeypatch.setattr(wave.deps.screens, "_may_see", lambda *_args: False)
    with wave.deps.store.read() as db:
        assert iq_selections.valid_turn(wave.deps, db, mid) is False
    wave.grants("xp")
    assert wave.call("GET", "/iq/starters") == {"starters": []}


def test_fork_respects_preview_send_gate(wave, monkeypatch):
    from deploy_workflow.iq import gates

    wave.start("base")
    wave.flags(preview=True)
    with closing(open_host_private(wave.host, shared_root=wave.root)) as db, db:
        db.execute(
            "UPDATE adm_settings SET value_json = 'false' WHERE key = 'iq_preview_send_enabled'"
        )
    monkeypatch.setattr(gates, "enabled", lambda part: part == "fork")
    sid = wave.session()
    reply = wave.post(
        f"/sessions/{sid}/fork", {"kind": "regenerate", "sourceMessageId": 1}, status=409
    )
    assert reply["error"] == "model_unavailable"


def test_continues_unchanged_desk_view_ready_and_chooser_refresh_preserves_members(wave):
    wave.start("base")
    wave.flags(writes=True)
    op = wave.call("POST", "/screens/save-capability")["createOperationId"]
    desk_v2 = V2 | {"columns": ["rv.Peer 3Y DM"], "createOperationId": op}
    screen = wave.call("POST", "/screens?schema=2", desk_v2)
    listed = wave.call("GET", "/screens?schema=2")["screens"][0]
    handoff = {
        "sourceRef": screen["id"],
        "operationId": listed["selectionCreateOperationId"],
        "expectedSourceRevision": screen["revisionToken"],
        "returnContext": {"originatingRoute": "/coverage"},
    }
    derived = wave.post("/selections/create", CHOICE | handoff)
    assert derived["outcome"] == "needsIndependentSelection"
    offer = wave.post("/selections/chooser", {"query": "xp"})
    continued = CHOICE | {
        "sourceRef": offer["chooserRef"],
        "operationId": offer["operationId"],
        "continuesRef": derived["selectionRef"],
    }
    created = wave.post("/selections/create", continued)
    assert created["outcome"] == "ready"
    assert [m["issuerId"] for m in created["summary"]["members"]] == ["xp"]
    edit = V2 | {
        "columns": ["rv.Peer 3Y DM"],
        "name": "Revised",
        "expectedSourceRevision": screen["revisionToken"],
    }
    wave.call("PUT", f"/screens/{screen['id']}?schema=2", edit)
    ref = {"selectionRef": created["selectionRef"]}
    changed = wave.post("/selections/resolve", ref)
    assert changed["outcome"] == "changed"
    refresh = ref | {
        "operationId": changed["refreshOperationId"],
        "expectedSelectionVersion": created["selectionVersion"],
        "expectedViewRevision": changed["viewRevisionRef"],
    }
    refreshed = wave.post("/selections/refresh", refresh)
    assert refreshed["outcome"] == "ready"
    assert refreshed["selectionVersion"] == 2
    assert [m["issuerId"] for m in refreshed["summary"]["members"]] == ["xp"]
