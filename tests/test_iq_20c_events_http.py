"""Live and saved IQ results through the real SQLite store and HTTP routes."""

import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Event
from unittest.mock import Mock

import pytest
from test_iq_20a_readiness import _attach, _check, _update_run
from test_iq_chat_v2_http import NOW, P, _j, _new, _poll, _receipts

from deploy_workflow.credit_os import library_store
from deploy_workflow.iq import chains, chat, chat_store, typed_results, workbench_schema
from deploy_workflow.signal import issuers as signal_issuers
from deploy_workflow.signal import store as signal_store
from deploy_workflow.storage_core.external_authority import AUTHORITY_ENV
from proof import iq_scripted_runtime as scripted
from proof import iq_seed
from react_frontend import iq

pytest_plugins = ["test_iq_chat_v2_http"]
A, B, C, D, E, F, OTHER = (f"id:iss-{key}" for key in ("a", "b", "c", "d", "e", "f", "other"))
SKILLS = ["earnings-quality", "liquidity"]
ANSWER = "4.35x, 4.5x, 5.1x"
DECISION = {"direction": "Review the downside."}
UNLINKED = "name:Unlinked Example"


@pytest.fixture
def service(v2_service, monkeypatch):
    case = v2_service(False)
    names = ("Ash", "Birch", "Cedar", "Dogwood Tiles", "Elm", "Fir", "Other")
    seed = tuple(
        iq_seed._Run(f"{letter}1", "ISS-OTHER" if letter == "O" else f"ISS-{letter}", name)
        for letter, name in zip("ABCDEFO", names, strict=True)
    )
    monkeypatch.setitem(iq_seed._SCENARIOS, "20c", seed)
    iq_seed.publish(case.layout, "20c")
    answer = [scripted.Delta(ANSWER), scripted.Charge("result", 10**11), scripted.Idle()]
    return case.serve(iq_client_factory=scripted.factory(lambda _: scripted.Script(answer)))


def _path(case):
    return f"/sessions/{_new(case)[0]}"


def _start(case, path, topics, skills=SKILLS):
    req = {"skills": skills, "topics": topics, "mode": "guided"} | _receipts(case, path, *topics)
    return _j(case, f"POST {path}/chains", req, 201)


def _continue(case, path, chain, *, body=None, status=200):
    return _j(
        case,
        f"POST {path}/chains/{chain['id']}/continue",
        {"rev": chain["rev"]} | (body or {}),
        status,
    )


def _finish(case, path, chain, count):
    for _ in range(count):
        sent = _continue(case, path, chain, body={"viewFirst": DECISION})
        assert sent["status"] == "running"
        chain_id = chain["id"]
        _poll(case, path, (sent["stepIdx"] + 1) * 2)
        chain = next(ch for ch in _j(case, f"GET {path}/chains")["chains"] if ch["id"] == chain_id)
    return chain


def _results(case, path):
    detail = _j(case, f"GET {path}")
    rows = [message["typedResult"] for message in detail["messages"] if "typedResult" in message]
    return rows + detail.get("pendingResults", [])


def _notices(case, path, after):
    batch = _j(case, f"GET {path}/events?after={after}")
    return [
        (event["seq"], json.loads(event["body"]))
        for event in batch["events"]
        if event["kind"] == "typed_result"
    ]


def test_shared_run_drift_commits_before_refusal_and_recovers_only_b(service):
    case = service
    digest = "b" * 64
    _update_run(case, "B1", digest, terms_version="DOC-X1")
    main, shared, outside = (_path(case) for _ in range(3))
    chain = _finish(case, main, _start(case, main, [A, B, C]), 6)
    *original, pending = _results(case, main)
    assert [row["sourcePins"][0]["issuerKey"] for row in original] == [A, B, C, A, B, C]
    assert all(len(row["sourcePins"]) == 1 for row in original)
    assert (pending["messageId"], pending["stepId"], pending["payload"]) == (
        None,
        "W-J",
        {"state": "pending"},
    )
    assert _notices(case, main, 0)[-1][1] == pending
    _finish(case, shared, _start(case, shared, [B]), 1)
    _finish(case, outside, _start(case, outside, [OTHER]), 1)
    cursor = _j(case, f"GET {main}")["lastSeq"]
    affected = {original[1]["resultId"], original[4]["resultId"], pending["resultId"]}
    for version, terms in ((2, "DOC-X2"), (3, "DOC-X3")):
        _update_run(case, "B1", digest, terms_version=terms)
        assert _continue(case, main, chain, status=409)["error"] == "readiness_stale"
        notices = _notices(case, main, cursor)
        assert {row["resultId"] for _, row in notices} == affected
        assert len(notices) == 3
        assert all(
            row["resultVersion"] == version
            and row["requiresFreshDecision"]
            and row["reviewState"] == "needs_review"
            for _, row in notices
        )
        assert _results(case, shared)[0]["resultVersion"] == version
        assert _results(case, outside)[0]["reviewState"] == "current"
        cursor = notices[-1][0]
        assert _continue(case, main, chain, status=409)["error"] == "readiness_stale"
        assert _notices(case, main, cursor) == []
    assert {
        row["resultId"] for row in _results(case, main) if row["reviewState"] == "needs_review"
    } == affected
    recovery = _start(case, main, [B])
    store = chat_store.ChatStore(case.folder)
    with store.read() as db:
        fp = db.execute(
            "SELECT DISTINCT observed_version FROM result_source_edges "
            "WHERE depends_on_key = ? AND review_state = 'needs_review'",
            ("run:id:iss-b:B1",),
        ).fetchone()[0]
        key = f"fresh_decision:{main.rsplit('/', 1)[1]}:{B}:{fp}"
        assert len(fp) == 64
        assert db.execute("SELECT 1 FROM meta WHERE key = ?", (key,)).fetchone() is None
    _j(
        case,
        f"POST {main}/view-first",
        {"chainId": recovery["id"], "point": "direction", "text": "Previous view."},
        201,
    )
    refused = _continue(case, main, recovery, status=409)
    assert refused["error"] == "view_first_required"
    assert refused["message"] == "Fresh human decision required after source change."
    assert len(_j(case, f"GET {main}")["messages"]) == 12
    sent = _continue(case, main, recovery, body={"viewFirst": DECISION})
    assert sent["stepIdx"] == 0 and sent["chain"]["steps"][0]["topicKey"] == B
    _poll(case, main, 14)
    with store.read() as db:
        assert db.execute("SELECT 1 FROM meta WHERE key = ?", (key,)).fetchone() is not None
    remaining = {row["resultId"]: row for row in _results(case, main)}
    advanced = [row for _, row in _notices(case, main, cursor) if row["resultId"] in affected]
    assert len(advanced) == 3
    assert all(
        row["resultVersion"] == 4 and row["reviewState"] == "needs_review" for row in advanced
    )
    assert all(not remaining[rid]["requiresFreshDecision"] for rid in affected)
    assert all(
        remaining[row["resultId"]] == row for row in original if row["resultId"] not in affected
    )
    assert chain in _j(case, f"GET {main}/chains")["chains"]


def test_session_file_drift_does_not_reach_another_session(service):
    case = service
    left, right = (_path(case) for _ in range(2))
    chain = _finish(case, left, _start(case, left, [B]), 2)
    _finish(case, right, _start(case, right, [B]), 2)
    baseline = _results(case, right)
    _attach(case, left.split("/")[-1], _j(case, f"GET {left}")["rev"], "public")
    assert _continue(case, left, chain, status=409)["error"] == "readiness_stale"
    assert [row["reviewState"] for row in _results(case, left)] == ["needs_review"] * 2
    assert _results(case, right) == baseline


def test_parent_only_source_reaches_second_step_and_pending_joint(service):
    case = service
    path = _path(case)
    _finish(case, path, _start(case, path, [A, B, C]), 6)
    b1, b2 = (row["resultId"] for row in _results(case, path)[1:5:3])
    joint = _results(case, path)[-1]["resultId"]
    with chat_store.ChatStore(case.folder).write() as db:
        db.execute(
            "UPDATE result_source_edges SET depends_on_kind = 'document', depends_on_key = ? "
            "WHERE result_id = ? AND depends_on_kind = 'run'",
            ("document:SRC-B1-ONLY", b1),
        )
        report = typed_results.propagate_source_change(
            db,
            source_kind="document",
            source_key="document:SRC-B1-ONLY",
            new_version="revised",
            now=NOW,
        )
        assert set(report.advanced_results) == {b1, b2, joint}
        with pytest.raises(typed_results.StaleInputError):
            typed_results.assert_inputs_current(db, [b2])
    assert {
        row["resultId"] for row in _results(case, path) if row["reviewState"] == "needs_review"
    } == {b1, b2, joint}


def _revoke_during_poll(case, path, events_url, tmp_path, monkeypatch):
    waiting = Event()
    original_wait = chat.Waiters.wait
    with monkeypatch.context() as patches, ThreadPoolExecutor(max_workers=1) as worker:

        def wait(waiters, session, seen, seconds):
            waiting.set()
            return original_wait(waiters, session, seen, seconds)

        patches.setattr(chat.Waiters, "wait", wait)
        future = worker.submit(_j, case, f"{events_url}&wait=5")
        assert waiting.wait(4)
        authority = tmp_path / "authority.json"
        authority.write_text(
            json.dumps(
                {
                    "authority_revision": "test",
                    "restore_generation": 0,
                    "dated_at": "2020-01-01T00:00:00Z",
                    "revoked_grants": [
                        {"actor_id": case.sessions[who][0].id, "issuer_id": "ISS-D"}
                        for who in ("admin", "admin2")
                    ],
                }
            ),
            encoding="utf-8",
        )
        monkeypatch.setenv(AUTHORITY_ENV, str(authority))
        deps = case.server.RequestHandlerClass._routes.iq_chat
        deps.waiters.bump(path.split("/")[-1])
        return future.result(timeout=5)


def test_revocation_erases_whole_result_on_immediate_waited_and_saved_reads(
    service,
    tmp_path,
    monkeypatch,
):
    case = service
    path, manual = (_path(case) for _ in range(2))
    sid = path.split("/")[-1]
    chain = _finish(case, path, _start(case, path, [D], ["set-up-issuer", "frame-question"]), 1)
    assistant = _results(case, path)[0]["messageId"]
    store = chat_store.ChatStore(case.folder)
    with store.write() as db:
        sibling = typed_results.record_result(
            db,
            typed_results.ResultInput(
                sid, "analysis", {"body": ANSWER}, [{"issuerKey": A}], assistant, chain["id"]
            ),
            edges=[],
            now=NOW,
        )
        rid = typed_results.record_result(
            db,
            typed_results.ResultInput(
                sid,
                "comparison",
                {"cohort": [A, B, C, D, E, F], "ratios": ANSWER},
                [{"issuerKey": key} for key in (A, B, C, D, E, F)],
                assistant,
                chain["id"],
            ),
            edges=[],
            now=NOW,
        )
        workbench_schema.set_title(db, sid, "Dogwood Tiles review", source="auto", now=NOW)
    _j(case, f"PATCH {manual}", {"title": "My own title"})
    before = _j(case, f"GET {path}")
    assert before["titleSource"] == "auto" and "Dogwood" in json.dumps(before)
    cursor = before["lastSeq"]
    events_url = f"GET {path}/events?after={cursor}"
    waited = _revoke_during_poll(case, path, events_url, tmp_path, monkeypatch)
    for batch in (waited, _j(case, events_url), _j(case, f"{events_url}&wait=5")):
        assert batch["refreshRequired"] and {rid, sibling} <= set(batch["withheldResultIds"])
        assert batch["withheldMessageIds"] == sorted(msg["id"] for msg in before["messages"])
        assert (batch["events"], batch["lastSeq"]) == ([], cursor)
    history = _j(case, f"GET {path}/events?after=0")
    sibling_records = [row for _, row in _notices(case, path, 0) if row["resultId"] == sibling]
    assert sibling_records == [
        {
            "schemaVersion": 1,
            "resultId": sibling,
            "resultVersion": 1,
            "available": False,
            "status": "unavailable",
        }
    ]
    deltas = [ev["body"] for ev in history["events"] if ev["kind"] == "delta"]
    assert deltas and all(body == "" for body in deltas)
    entries = {item["id"]: item for item in _j(case, "GET /sessions")["sessions"]}
    assert entries[sid]["title"] == entries[sid]["preview"] == "Unavailable"
    assert entries[manual.split("/")[-1]]["title"] == "My own title"
    with store.write() as db:
        _, safe = chat.add_turn(
            db,
            chat.session(db, sid),
            text="Later safe message",
            pins=(),
            raise_private=False,
            now=NOW,
        )
        db.execute("UPDATE messages SET state = 'complete' WHERE id = ?", (safe.id,))
    entries = {item["id"]: item for item in _j(case, "GET /sessions")["sessions"]}
    assert (entries[sid]["title"], entries[sid]["preview"]) == ("Unavailable", "Later safe message")
    detail = _j(case, f"GET {path}")
    conflict = _j(case, f"POST {path}/messages", {"rev": 1, "text": "Safe"}, 409)
    audit = _j(case, f"POST {path}/read", {"reason": "Audit"}, who="admin2")
    assert conflict["error"] == "revision_conflict"
    for view in (detail, audit, conflict["current"]):
        assert view["title"] == "Unavailable"
        assert [msg["body"] for msg in view["messages"][:2]] == ["Unavailable"] * 2
        assert all(
            not msg["pins"] and not msg["cites"] and msg["skillTopicId"] is None
            for msg in view["messages"][:2]
        )
        assert view["messages"][1]["typedResult"]["available"] is False
    chains = _j(case, f"GET {path}/chains")
    current = _continue(case, path, chain, status=409)
    stale = _continue(case, path, chain | {"rev": 1}, status=409)
    assert chains == {"chains": []}
    assert current["error"] == stale["error"] == "issuer_access_revoked"
    payload = json.dumps(
        [detail, history, entries, conflict, audit, chains, current, stale]
    ).lower()
    for forbidden in ("Dogwood", "ISS-D", "4.35x", "4.5x", "5.1x"):
        assert forbidden.lower() not in payload
    _j(case, f"PATCH {path}", {"title": "Committee review"})
    manual_title = _j(case, f"GET {path}")
    assert (manual_title["title"], manual_title["titleSource"]) == ("Committee review", "user")


def test_empty_reads_survive_missing_library(v2_service, tmp_path, monkeypatch):
    case = v2_service()
    path = _path(case)
    library_store.db_path(case.layout.engine / "library").unlink()
    monkeypatch.setenv(AUTHORITY_ENV, str(tmp_path / "missing-authority.json"))
    lookup = Mock(wraps=iq._library)
    monkeypatch.setattr(iq, "_library", lookup)
    assert len(_j(case, "GET /sessions")["sessions"]) == 1
    assert _j(case, f"GET {path}")["messages"] == []
    assert _j(case, f"GET {path}/events?after=0")["events"] == []
    assert _j(case, f"GET {path}/tool-events?after=0")["toolEvents"] == []
    assert _j(case, f"GET {path}/chains") == {"chains": []}
    lookup.assert_not_called()


def test_results_and_chains_are_withheld_after_authority_loss(service, tmp_path, monkeypatch):
    case = service
    path, empty = (_path(case) for _ in range(2))
    chain = _finish(case, path, _start(case, path, [D]), 1)
    authority = tmp_path / "authority.json"
    authority.write_text(
        '{"authority_revision":"test","restore_generation":0,'
        '"dated_at":"2020-01-01T00:00:00Z","revoked_grants":[]}',
        encoding="utf-8",
    )
    monkeypatch.setenv(AUTHORITY_ENV, str(authority))
    before = _j(case, f"GET {path}")
    result = before["messages"][-1]["typedResult"]
    assert result["available"] is True
    authority.unlink()

    assert _j(case, f"GET {empty}")["messages"] == []
    assert len(_j(case, "GET /sessions")["sessions"]) == 2
    answer = _j(case, f"GET {path}")["messages"][-1]
    assert answer["body"] == "Unavailable" and answer["typedResult"]["available"] is False
    cursor = before["lastSeq"]
    batch = _j(case, f"GET {path}/events?after={cursor}")
    assert batch["refreshRequired"] is True and batch["withheldResultIds"] == [result["resultId"]]
    assert (batch["events"], batch["lastSeq"]) == ([], cursor)
    assert _j(case, f"GET {path}/chains") == {"chains": []}
    assert _continue(case, path, chain | {"rev": 1}, status=409)["error"] == "issuer_access_revoked"


def test_typed_results_share_live_and_saved_projection(v2_service, tmp_path, monkeypatch):
    case = v2_service()
    sid, _ = _new(case)
    path = f"/sessions/{sid}"
    with chat_store.ChatStore(case.folder).write() as db:
        _, answer = chat.add_turn(
            db,
            chat.session(db, sid),
            text="Review this issuer",
            pins=(),
            raise_private=False,
            now=NOW,
        )
        cursor = chat.last_seq(db, sid)
        rid = typed_results.record_result(
            db,
            typed_results.ResultInput(
                sid, "analysis", {"value": "4.35x"}, [{"issuerKey": P}], message_id=answer.id
            ),
            edges=[],
            now=NOW,
        )
    detail = _j(case, f"GET {path}")
    assert "typedResult" not in detail["messages"][0]
    assert "pendingResults" not in detail
    saved = detail["messages"][1]["typedResult"]
    assert "typedResults" not in detail["messages"][1]
    assert (saved["resultId"], saved["payload"]) == (rid, {"value": "4.35x"})
    for after, replayed in ((0, True), (cursor, False)):
        events = _j(case, f"GET {path}/events?after={after}")["events"]
        event = next(event for event in events if event["kind"] == "typed_result")
        assert event["replayed"] is replayed
        assert json.loads(event["body"]) == saved
    with chat_store.ChatStore(case.folder).write() as db:
        sibling = typed_results.record_result(
            db,
            typed_results.ResultInput(sid, "analysis", {"sibling": True}, message_id=answer.id),
            edges=[],
            now=NOW,
        )
    for revoked in (("XP",), ()):
        _set_authority(case, tmp_path, monkeypatch, *revoked)
        message = _j(case, f"GET {path}")["messages"][1]
        assert {row["resultId"]: row["available"] for row in message["typedResults"]} == {
            rid: not revoked,
            sibling: not revoked,
        }


def _set_authority(case, tmp_path, monkeypatch, *keys):
    path = tmp_path / "authority.json"
    path.write_text(
        json.dumps(
            {
                "authority_revision": "test",
                "restore_generation": 0,
                "dated_at": "2020-01-01T00:00:00Z",
                "revoked_grants": [
                    {"actor_id": case.sessions["admin"][0].id, "issuer_id": key} for key in keys
                ],
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv(AUTHORITY_ENV, str(path))


def test_idle_replacement_marks_completed_step_before_dispatch(service):
    case = service
    path = _path(case)
    digest = "b" * 64
    skills = ["set-up-issuer", "frame-question"]
    _update_run(case, "B1", digest, terms_version="DOC-X1")
    original = _finish(case, path, _start(case, path, [B], skills), 1)
    unbound = {"skills": skills, "topics": [B], "mode": "guided"}
    assert _j(case, f"POST {path}/chains", unbound, 409)["error"] == "readiness_stale"
    before = _j(case, f"GET {path}")["lastSeq"]
    _update_run(case, "B1", digest, terms_version="DOC-X2")
    replacement = _start(case, path, [B], skills)
    assert original["id"] != replacement["id"]
    result = _results(case, path)[0]
    assert result["reviewState"] == "needs_review" and result["resultVersion"] == 2
    assert _notices(case, path, before)[0][1] == result
    assert _continue(case, path, replacement, status=409)["error"] == "view_first_required"


@pytest.mark.parametrize("has_run", [False, True])
def test_idle_outcome_variant_drift(service, tmp_path, monkeypatch, has_run):
    case = service
    path = _path(case)
    topic = B if has_run else _add_unlinked(case, tmp_path)
    query = {"period": "FY2025"} if has_run else {}
    req = {"skills": SKILLS, "topics": [topic], "mode": "guided"}
    if has_run:
        _update_run(case, "B1", "b" * 64, period="FY2025")
    first = _check(case, path, topic, **query)
    assert first["outcome"] == ("use_run" if has_run else "draft_run")
    original = _j(
        case, f"POST {path}/chains", req | {"readinessReceiptId": first["readinessReceiptId"]}, 201
    )
    original = _finish(case, path, original, 1)
    if has_run:
        gap = _check(case, path, topic, period="FY2023")
        _j(
            case,
            f"POST {path}/chains",
            req | {"readinessReceiptId": gap["readinessReceiptId"]},
            201,
        )
        assert len(_j(case, f"GET {path}/chains")["chains"]) == 2
        _update_run(case, "B1", "b" * 64, period="FY2024")
    else:
        _attach(case, path.split("/")[-1], _j(case, f"GET {path}")["rev"], "public")
    fresh = _check(case, path, topic, **query)
    assert fresh["outcome"] == ("use_run_with_gap" if has_run else "use_files")
    replacement = _j(
        case, f"POST {path}/chains", req | {"readinessReceiptId": fresh["readinessReceiptId"]}, 201
    )
    assert _results(case, path)[0]["reviewState"] == "needs_review"
    assert _continue(case, path, replacement, status=409)["error"] == "view_first_required"
    variants = {row["id"]: row["state"] for row in _j(case, f"GET {path}/chains")["chains"]}
    assert variants[original["id"]] == "failed"


def test_fresh_decision_is_required_for_unobserved_version_and_unbound_chain(service):
    case = service
    path = _path(case)
    digest = "b" * 64
    _update_run(case, "B1", digest, terms_version="DOC-X1")
    old = _finish(case, path, _start(case, path, [B], ["earnings-quality"]), 1)
    _update_run(case, "B1", digest, terms_version="DOC-X2")
    assert _continue(case, path, old, status=409)["error"] == "readiness_stale"
    req = {"skills": ["set-up-issuer"], "topics": [B], "mode": "auto"}
    unbound = _j(case, f"POST {path}/chains", req, 201)
    assert _continue(case, path, unbound, status=409)["error"] == "view_first_required"
    _finish(case, path, unbound, 1)
    _update_run(case, "B1", digest, terms_version="DOC-X3")
    another = _j(case, f"POST {path}/chains", req, 201)
    assert _continue(case, path, another, status=409)["error"] == "view_first_required"
    bound = _start(case, path, [B], ["earnings-quality"])
    _j(
        case,
        f"POST {path}/view-first",
        {"chainId": bound["id"], "point": "direction", "text": "Previous view."},
        201,
    )
    assert _continue(case, path, bound, status=409)["error"] == "view_first_required"
    recovery = _finish(case, path, bound, 1)
    assert _continue(case, path, old, status=409)["error"] == "readiness_stale"
    old_result, _, fresh_result = _results(case, path)
    assert recovery["state"] == "ready"
    assert old_result["reviewState"] == "needs_review" and not old_result["requiresFreshDecision"]
    assert fresh_result["reviewState"] == "current" and not fresh_result["requiresFreshDecision"]
    with chat_store.ChatStore(case.folder).read() as db:
        assert (
            db.execute("SELECT 1 FROM meta WHERE key LIKE 'fresh_decision:%:unbound'").fetchone()
            is None
        )


def test_budget_refusal_keeps_fingerprint_decision_pending(service):
    case = service
    path = _path(case)
    digest = "b" * 64
    _update_run(case, "B1", digest, terms_version="DOC-X1")
    old = _finish(case, path, _start(case, path, [B], ["earnings-quality"]), 1)
    _update_run(case, "B1", digest, terms_version="DOC-X2")
    assert _continue(case, path, old, status=409)["error"] == "readiness_stale"
    recovery = _start(case, path, [B], ["earnings-quality"])
    result = _results(case, path)[0]
    aid = case.sessions["admin"][0].id
    deps = case.server.RequestHandlerClass._routes.iq_chat
    with deps.store.write() as db:
        model = chat.session(db, path.rsplit("/", 1)[1]).model
        limit = deps.spend.hold_amount(db, model)
        deps.spend.set_budget(db, aid, limit, model, actor_id=aid, now=deps.clock())
    response = _continue(case, path, recovery, body={"viewFirst": DECISION}, status=402)
    assert _results(case, path) == [result]
    assert result["requiresFreshDecision"]
    assert _continue(case, path, response["chain"], status=409)["error"] == "view_first_required"


@pytest.mark.parametrize("parent_only", [True, False])
def test_finishing_step_records_transitions_after_dispatch(service, monkeypatch, parent_only):
    case = service
    path = _path(case)
    original = _finish(case, path, _start(case, path, [B]), 1)
    mid1 = original["steps"][0]["messageId"]
    deps = case.server.RequestHandlerClass._routes.iq_chat
    dispatch = Mock()
    monkeypatch.setattr(deps.runner, "start", dispatch)
    sent = _continue(case, path, original, body={"viewFirst": DECISION})
    mid2 = sent["messageId"]
    dispatch.assert_called_once_with(path.rsplit("/", 1)[1], mid2)
    with deps.store.write() as db:
        if parent_only:
            source_key = "document:parent-evidence"
            db.execute(
                "UPDATE result_source_edges SET depends_on_kind='document', depends_on_key=? "
                "WHERE depends_on_kind='run' AND result_id IN "
                "(SELECT id FROM typed_results WHERE message_id=?)",
                (source_key, mid1),
            )
        else:
            source_key = "run:id:iss-b:B1"
        typed_results.propagate_source_change(
            db,
            source_kind="document" if parent_only else "run",
            source_key=source_key,
            new_version="observed-version",
            now=NOW,
        )
        db.execute("UPDATE messages SET body=?, state='complete' WHERE id=?", (ANSWER, mid2))
        assert chains.on_step_finished(db, mid2, "complete", now=NOW).state == "ready"
        state = db.execute(
            "SELECT review_reason FROM typed_results WHERE message_id=?", (mid2,)
        ).fetchone()
        assert state["review_reason"] == "Source or upstream step changed during execution."
        if parent_only:
            parent = db.execute(
                "SELECT pinned_version, observed_version FROM result_source_edges "
                "WHERE depends_on_kind='result' AND result_id IN "
                "(SELECT id FROM typed_results WHERE message_id=?)",
                (mid2,),
            ).fetchone()
            assert tuple(parent) == ("1", "2")
    late = _results(case, path)[-1]
    assert late["reviewState"] == "needs_review" and late["requiresFreshDecision"]
    assert late["resultVersion"] == 1 and late["payload"] == {"body": ANSWER}
    assert _notices(case, path, 0)[-1][1] == late


def test_first_step_settles_after_source_observation(service, monkeypatch):
    case = service
    path = _path(case)
    chain = _start(case, path, [B])
    deps = case.server.RequestHandlerClass._routes.iq_chat
    monkeypatch.setattr(deps.runner, "start", Mock())
    sent = _continue(case, path, chain, body={"viewFirst": DECISION})
    mid = sent["messageId"]
    _update_run(case, "B1", "b" * 64, terms_version="DOC-X2")
    assert _continue(case, path, sent["chain"], status=409)["error"] == "readiness_stale"
    with deps.store.write() as db:
        assert db.execute("SELECT COUNT(*) FROM typed_results").fetchone()[0] == 0
        observed = db.execute(
            "SELECT value FROM meta WHERE key='source_observed:run:run:id:iss-b:B1'"
        ).fetchone()[0]
        db.execute("UPDATE messages SET body=?, state='complete' WHERE id=?", (ANSWER, mid))
        chains.on_step_finished(db, mid, "complete", now=NOW)
        assert (
            db.execute(
                "SELECT observed_version FROM result_source_edges WHERE depends_on_kind='run'"
            ).fetchone()[0]
            == observed
        )
    (result,) = _results(case, path)
    assert result["reviewState"] == "needs_review" and result["requiresFreshDecision"]
    assert _notices(case, path, 0)[-1][1] == result


@pytest.mark.parametrize("round_trip", [False, True])
def test_recovery_reaches_other_sessions_and_keeps_later_reversions(
    service, monkeypatch, round_trip
):
    case, digest = service, "b" * 64
    main, shared = (_path(case) for _ in range(2))
    _update_run(case, "B1", digest, terms_version="DOC-X1")
    old = _finish(case, main, _start(case, main, [B], ["earnings-quality"]), 1)
    _update_run(case, "B1", digest, terms_version="DOC-X2")
    assert _continue(case, main, old, status=409)["error"] == "readiness_stale"
    other = _finish(case, shared, _start(case, shared, [B], ["earnings-quality"]), 1)
    assert _results(case, shared)[0]["reviewState"] == "current"
    _update_run(case, "B1", digest, terms_version="DOC-X3")
    recovery = _start(case, main, [B])
    deps = case.server.RequestHandlerClass._routes.iq_chat
    monkeypatch.setattr(deps.runner, "start", Mock())
    bumped, bump = [], chat.Waiters.bump
    monkeypatch.setattr(
        chat.Waiters, "bump", lambda self, sid: (bumped.append(sid), bump(self, sid))[1]
    )
    sent = _continue(case, main, recovery, body={"viewFirst": DECISION})
    if not round_trip:
        (stale,) = _results(case, shared)
        assert stale["reviewState"] == "needs_review" and stale["requiresFreshDecision"]
        assert shared.rsplit("/", 1)[1] in bumped
        assert not _results(case, main)[0]["requiresFreshDecision"]
    _update_run(case, "B1", digest, terms_version="DOC-X2")
    assert _continue(case, main, sent["chain"], status=409)["error"] == "readiness_stale"
    if round_trip:
        _update_run(case, "B1", digest, terms_version="DOC-X3")
        assert _continue(case, shared, other, status=409)["error"] == "readiness_stale"
    mid = sent["messageId"]
    with deps.store.write() as db:
        db.execute("UPDATE messages SET body=?, state='complete' WHERE id=?", (ANSWER, mid))
        chains.on_step_finished(db, mid, "complete", now=NOW)
    late = _results(case, main)[-1]
    assert late["reviewState"] == "needs_review" and late["requiresFreshDecision"]


def test_revocation_withholds_partial_step_and_draft(service, tmp_path, monkeypatch):
    case = service
    path = _path(case)
    _finish(case, path, _start(case, path, [A], ["set-up-issuer"]), 1)
    chain = _start(case, path, [D], ["set-up-issuer"])
    draft = _j(case, f"POST {path}/run-drafts", {"issuerKey": D, "purpose": "credit_snapshot"}, 201)
    deps = case.server.RequestHandlerClass._routes.iq_chat
    monkeypatch.setattr(deps.runner, "start", Mock())
    sent = _continue(case, path, chain, body={"viewFirst": DECISION})
    mid = sent["messageId"]
    sid = path.rsplit("/", 1)[1]
    with deps.store.write() as db:
        db.execute("UPDATE messages SET body=? WHERE id=?", (ANSWER, mid))
        chat._append_event(db, sid, (mid, "delta", ANSWER), "2026-12-20T12:00:00Z")
        workbench_schema.set_title(db, sid, "Dogwood Tiles review", source="auto", now=NOW)
        assert not db.execute("SELECT 1 FROM typed_results WHERE message_id=?", (mid,)).fetchone()
    _set_authority(case, tmp_path, monkeypatch, "ISS-D")
    detail = _j(case, f"GET {path}")
    pair = detail["messages"][-2:]
    assert [msg["body"] for msg in pair] == ["Unavailable"] * 2
    assert detail["title"] == "Unavailable"
    history = _j(case, f"GET {path}/events?after=0")
    assert history["refreshRequired"] and history["withheldResultIds"] == []
    assert history["withheldMessageIds"] == sorted(msg["id"] for msg in pair)
    tail = _j(case, f"GET {path}/events?after={history['lastSeq']}")
    assert tail == history | {"events": []}
    assert [
        e["body"] for e in history["events"] if e["kind"] == "delta" and e["messageId"] == mid
    ] == [""]
    assert all(row["id"] != chain["id"] for row in _j(case, f"GET {path}/chains")["chains"])
    assert _j(case, f"GET {path}/run-drafts") == {"drafts": []}
    assert _j(case, f"GET {path}/drafts") == {"drafts": []}
    assert _j(case, f"GET /run-drafts/{draft['id']}", want=404)["error"] == "not_found"


def _add_unlinked(case, tmp_path):
    deps = case.server.RequestHandlerClass._routes.iq_chat
    root = tmp_path / "signal-root"
    with closing(signal_store.open_db(root)) as db, db:
        signal_issuers.add_issuer(db, signal_issuers.Form("Unlinked Example"), "admin")
    object.__setattr__(deps, "signal_root", root)
    return UNLINKED


def test_authority_allows_unlinked_signal_issuer(service, tmp_path, monkeypatch):
    case = service
    path = _path(case)
    topic = _add_unlinked(case, tmp_path)
    _set_authority(case, tmp_path, monkeypatch)
    req = {"skills": ["set-up-issuer"], "topics": [topic], "mode": "auto"}
    chain = _j(case, f"POST {path}/chains", req, 201)
    assert _j(case, f"GET {path}/chains")["chains"] == [chain]
    _set_authority(case, tmp_path, monkeypatch, topic)
    assert _j(case, f"GET {path}/chains") == {"chains": []}


def test_revocation_covers_name_linked_after_settlement(service, tmp_path, monkeypatch):
    case = service
    path = _path(case)
    topic = _add_unlinked(case, tmp_path)
    _set_authority(case, tmp_path, monkeypatch)
    _finish(case, path, _start(case, path, [topic], ["set-up-issuer"]), 1)
    _j(case, f"POST {path}/run-drafts", {"issuerKey": topic, "purpose": "credit_snapshot"}, 201)
    monkeypatch.setitem(
        iq_seed._SCENARIOS, "linked", (iq_seed._Run("U1", "ISS-U", "unlinked example"),)
    )
    iq_seed.publish(case.layout, "linked")
    assert _j(case, f"GET {path}")["messages"][-1]["body"] == ANSWER
    _set_authority(case, tmp_path, monkeypatch, "ISS-U")
    assert [msg["body"] for msg in _j(case, f"GET {path}")["messages"]] == ["Unavailable"] * 2
    assert _j(case, f"GET {path}/chains") == {"chains": []}
    assert _j(case, f"GET {path}/run-drafts") == {"drafts": []}
