"""HTTP checks for the frozen EX-20A source-mode examples."""

import json
import sqlite3
from contextlib import closing
from unittest.mock import Mock

import pytest
from test_ae5_classifier_outbound_matrix_answer_key import _pdf
from test_iq_10b_e2e_controls import CHOICE, complete, until
from test_iq_10d_http_and_10c_return import _enable
from test_iq_signal_tools import NOW as SIGNAL_NOW
from test_iq_signal_tools import _source, _story

from deploy_workflow.inbox.scheduler import Scheduler
from deploy_workflow.iq import (
    chat,
    files,
    gates,
    holds,
    memory,
    outbound_policy,
    runner,
    web_search,
)
from deploy_workflow.signal import store as signal_store
from deploy_workflow.storage_core.external_authority import read_authority
from deploy_workflow.storage_core.host_private import open_host_private
from deploy_workflow.storage_core.reconciler import _reconcile_restore
from proof import iq_scripted_runtime as sdk
from proof import iq_seed

pytest_plugins = ["test_iq_10b_e2e_controls"]


@pytest.fixture(autouse=True)
def no_external_execution(wave, monkeypatch):
    wave.root.mkdir()
    submit = Mock(side_effect=AssertionError("Unexpected CP-OS submission"))
    search = Mock(side_effect=AssertionError("Unexpected external web search"))
    monkeypatch.setattr(Scheduler, "submit", submit)
    monkeypatch.setattr(web_search, "engine", search)
    yield
    cp_os_submissions, external_web_searches = submit.call_count, search.call_count
    assert cp_os_submissions == 0 and external_web_searches == 0


def _settings(wave, value, *, corrupt=False):
    with closing(open_host_private(wave.host, shared_root=wave.root)) as db, db:
        if corrupt:
            db.execute("PRAGMA ignore_check_constraints = ON")
        db.execute(
            "INSERT OR REPLACE INTO adm_settings VALUES ('iq.capability.web_search', ?, NULL, ?)",
            (value, wave.deps.clock().isoformat()),
        )


def _attach(wave, sid, name, data, *, mark="public"):
    (rev,) = wave.rows("SELECT rev FROM sessions WHERE id = ?", sid)[0]
    return files.attach(
        wave.deps.store,
        wave.deps.files,
        sid,
        rev=rev,
        name=name,
        data=data,
        mark=mark,
        replaces=None,
        accept_private=True,
        now=wave.deps.clock(),
    )


def _no_turn(wave, sid):
    assert wave.rows("SELECT state FROM messages WHERE session_id = ?", sid) == []
    assert wave.arrivals == []


def _remember(wave):
    with closing(sqlite3.connect(wave.accounts / "iq.db")) as db:
        db.row_factory = sqlite3.Row
        memory.add(db, memory.PageWriter(wave.owner.id), "Saved recall", now=wave.deps.clock())


def _private_session(wave):
    sid = wave.session()
    with wave.deps.store.write() as db:
        assert chat.raise_label(db, sid, now=wave.deps.clock())
    return sid


@pytest.mark.parametrize("cos_enabled", [True, False], ids=["desk", "clean"])
def test_ex_20a_02_03_pinned_gate_never_resends_internally(wave, cos_enabled):
    wave.start()
    sid = wave.session()
    _settings(wave, "true")
    assert gates.enabled("web_search") is False
    _remember(wave)
    assert wave.send(
        sid, "Explain duration", cosEnabled=cos_enabled, webEnabled=True, status=409
    ) == {
        "error": "web_search_unavailable",
        "reason": "web_search_disabled",
        "message": "Web search is not enabled in this workbench.",
        "allowInternalOnly": cos_enabled,
    }
    _no_turn(wave, sid)
    if cos_enabled:
        wave.send(sid, "Explain duration", cosEnabled=True, webEnabled=False)
        complete(wave, sid)
        assert len(wave.arrivals) == 1 and wave.arrivals[0].endswith("Explain duration")


def test_ex_20a_04_clean_send_uses_question_and_explicit_attachment(wave):
    wave.start()
    sid = wave.session()
    _remember(wave)
    attachment = _attach(wave, sid, "report.txt", b"Annual report")
    response = wave.send(sid, "Explain", cosEnabled=False, topicIds=["id:xp"], status=400)
    assert response == {
        "error": "clean_mode_topics_disallowed",
        "message": "Topics cannot be used when Credit OS is off.",
    }
    _no_turn(wave, sid)
    wave.send(sid, "/attach report.txt\nExplain", cosEnabled=False)
    mid = complete(wave, sid)
    expected = f"Use read_attached_file with these selected file IDs: {attachment.id}.\n\nExplain"
    assert wave.arrivals == [expected]
    assert wave.rows("SELECT model_prompt,memory_revs FROM turn_inputs") == [(expected, "[]")]
    assert wave.rows("SELECT pins FROM messages WHERE id=?", mid) == [("[]",)]
    offered = {tool.name for tool in wave.clients[0].sessions[-1].options["tools"]}
    assert "read_attached_file" in offered
    assert not (offered & (runner._COS_TOOLS | runner._WEB_TOOLS))


def test_ex_20a_05_retained_scope_is_visible_and_private_after_reload(wave):
    wave.start()
    sid = _private_session(wave)
    wave.send(sid, "First question")
    first = complete(wave, sid)
    assert wave.send(sid, "Follow up", cosEnabled=False, status=409) == {
        "error": "clean_mode_choice_required",
        "defaultAction": "start_clean",
        "message": "This conversation contains Credit OS history. "
        "Start a clean chat or confirm keeping prior history.",
    }
    assert wave.arrivals == ["First question"]
    accepted = wave.send(sid, "Follow up", cosEnabled=False, retainHistory=True)
    mid = accepted["messageId"]
    assert accepted["retainedHistoryScope"] is True and mid != first
    assert wave.rows("SELECT memory_revs FROM turn_inputs WHERE message_id=?", mid) == [("[]",)]
    loaded = wave.call("GET", f"/iq/sessions/{sid}")
    assert loaded["label"] == "private" and loaded["retainedHistoryScope"] is True
    assert [m["id"] for m in loaded["messages"] if m.get("retainedHistoryScope")] == [mid]


@pytest.mark.parametrize(
    ("protect_history", "followup"),
    [
        (True, "Explain eXAMPLE p leverage"),
        (True, "Explain ID:XP leverage"),
        (True, "Explain XP leverage"),
        (False, "Explain leverage"),
    ],
    ids=["issuer-name", "issuer-key", "issuer-id", "unprotected-history"],
)
def test_ex_20a_06_revoked_pinned_issuer_refuses_without_cached_context(
    wave, protect_history, followup
):
    wave.start("base")
    wave.deps.runner.protect_history = protect_history
    sid = wave.session()
    wave.send(sid, "Check Example P", topicIds=["id:xp"])
    complete(wave, sid)
    wave.grants("xp")
    assert wave.send(sid, followup, status=409) == {
        "error": "issuer_access_revoked",
        "message": "Access to a referenced issuer is no longer available.",
    }
    assert wave.arrivals == ["Check Example P"]
    assert len(wave.rows("SELECT message_id FROM turn_inputs")) == 1


def test_ex_20a_07_settings_failure_precedes_private_and_gate(wave):
    wave.start()
    sid = _private_session(wave)
    _settings(wave, "malformed JSON", corrupt=True)
    assert wave.send(sid, "Explain", webEnabled=True, status=409) == {
        "error": "settings_unreadable",
        "reason": "settings_unreadable",
        "message": "Web search is unavailable because workspace settings could not be verified.",
        "allowInternalOnly": False,
    }
    _no_turn(wave, sid)
    _settings(wave, "true")
    assert wave.send(sid, "Explain", webEnabled=True, status=409) == {
        "error": "web_search_locked",
        "reason": "private_session",
        "message": "Web search is locked in private chats",
        "allowInternalOnly": True,
    }


def test_ex_20a_08_incomplete_warning_without_a_matched_figure(wave):
    wave.start()
    other, sid = wave.session(), wave.session()
    _attach(wave, other, "unsupported.jpg", b"not a scan", mark="private")
    denied = wave.send(
        sid, "Check 12.34", acknowledgePrivateWarning=True, webEnabled=True, status=409
    )
    assert denied["error"] == "web_search_locked"
    assert denied["reason"] == "file_scan_incomplete" and denied["allowInternalOnly"] is False
    _no_turn(wave, sid)


def test_ex_20a_08_unrecorded_attachment_wins_over_private_label(wave):
    wave.start()
    sid = wave.session()
    _attach(wave, sid, "memo.txt", b"Private file", mark="private")
    denied = wave.send(sid, "Explain", webEnabled=True, status=409)
    assert denied["error"] == "web_search_locked"
    assert denied["reason"] == "attachment_scan_not_recorded"
    assert denied["allowInternalOnly"] is False
    _no_turn(wave, sid)


@pytest.mark.parametrize(
    ("data", "reason"),
    [(b"CONFIDENTIAL MNPI", "mnpi_marker_hit"), (b"invalid PDF", "file_scan_unreadable")],
)
def test_ex_20a_08_note_scan_wins_over_private_label(wave, data, reason):
    wave.start()
    _enable(wave)
    note = wave.post("/notes/bound", {"operation_id": "OP-20A"}, status=201)["note"]
    sid = note["session_id"]
    raw = _pdf(data.decode()) if reason == "mnpi_marker_hit" else data
    _attach(wave, sid, "evidence.pdf", raw, mark="private")
    with wave.deps.store.read() as db:
        assert outbound_policy.policy_for(db, sid).deny_reason == reason
    denied = wave.send(sid, "Explain", acknowledgePrivateWarning=True, webEnabled=True, status=409)
    assert denied["error"] == "web_search_locked"
    assert denied["reason"] == reason and denied["allowInternalOnly"] is False
    _no_turn(wave, sid)


def test_ex_20a_09_restricted_signal_is_absent_from_turn_and_refusal(wave):
    wave.start("base")
    question, restricted = "Explain the Example P refinancing", "Restricted refinancing headline"
    with closing(signal_store.open_db(wave.root)) as db:
        source = _source(db, "restricted-20a")
        signal_store.set_source_policy(db, source, ai_permitted=False)
        _story(db, source, restricted, SIGNAL_NOW, "Restricted refinancing summary")
    sid = wave.session()
    wave.send(sid, question, topicIds=["id:xp"], webEnabled=False)
    complete(wave, sid)
    assert wave.arrivals == [question]
    assert wave.rows("SELECT model_prompt FROM turn_inputs") == [(question,)]
    offered = {tool.name for tool in wave.clients[0].sessions[-1].options["tools"]}
    assert not ({"signal_search", "signal_item"} & offered)
    detail = wave.call("GET", f"/iq/sessions/{sid}")
    assert detail["title"] == question
    assert detail["toolEvents"] == []
    assert wave.send(sid, "Search refinancing news", webEnabled=True, status=409) == {
        "error": "web_search_unavailable",
        "reason": "web_search_disabled",
        "message": "Web search is not enabled in this workbench.",
        "allowInternalOnly": True,
    }


def test_ex_20a_16_ambiguous_issuer_is_entitlement_filtered(wave, monkeypatch):
    monkeypatch.setitem(
        iq_seed._SCENARIOS,
        "alder",
        tuple(
            iq_seed._Run(f"A{index}", f"ISS-{index}", name)
            for index, name in enumerate(
                (
                    "Alder Foods",
                    "Alder Packaging",
                    "Alder Trading",
                    "Birch Holdings",
                    "North Energy",
                    "South Energy",
                    "Energy Partners",
                    "Energy Group",
                    "US Bank",
                    "US Steel",
                )
            )
        ),
    )
    wave.grants("iss-2")
    wave.start("alder")
    sid = wave.session()
    text = "What is Alder's 2027 guidance?"
    expected = {
        "error": "ambiguous_issuer",
        "message": "Multiple issuers match that name. Choose the specific issuer to continue.",
        "candidates": [
            {"issuerKey": "id:iss-0", "name": "Alder Foods"},
            {"issuerKey": "id:iss-1", "name": "Alder Packaging"},
        ],
    }
    for question in (text, "What is Alde's leverage?", "Compare Birch Holdings with Alder"):
        assert wave.send(sid, question, status=409) == expected
    _no_turn(wave, sid)
    for question, fields in (
        ("What is Alder Foods' guidance?", {}),
        (text, {"topicIds": ["id:iss-0"]}),
        ("What is the leverage?", {}),
        ("Compare Alder Foods with Alder Packaging", {}),
        ("How do energy prices affect spreads?", {}),
        ("What is the US default rate?", {}),
    ):
        fresh = wave.session()
        wave.send(fresh, question, **fields)
        complete(wave, fresh)
        assert wave.arrivals[-1] == question


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("What is GE's leverage?", ["GE Aerospace", "GE Vernova"]),
        ("what is ge leverage", ["GE Aerospace", "GE Vernova"]),
        ("What is GE Aerospace leverage?", []),
        ("How was leverage per covenant on the bond?", []),
        ("Is HO a risk?", []),
    ],
)
def test_two_letter_issuer_shorthand(wave, monkeypatch, text, expected):
    names = (
        "GE Aerospace",
        "GE Vernova",
        "Howden",
        "Howmet",
        "Perrigo",
        "Performance Food",
        "Waste Connections",
        "Washington Gas",
        "ON Semiconductor",
        "ON Running",
    )
    runs = tuple(iq_seed._Run(f"R{i}", f"X{i}", name) for i, name in enumerate(names))
    monkeypatch.setitem(iq_seed._SCENARIOS, "short-leads", runs)
    wave.start("short-leads")
    sid = wave.session()
    if expected:
        denied = wave.send(sid, text, status=409)
        assert denied["error"] == "ambiguous_issuer"
        assert [item["name"] for item in denied["candidates"]] == expected
        _no_turn(wave, sid)
    else:
        wave.send(sid, text)
        complete(wave, sid)
        assert wave.arrivals == [text]


def test_clean_continuation_summary_requires_choice(wave):
    wave.start("base")
    source = wave.session()
    wave.send(source, "Check Example P", topicIds=["id:xp"])
    complete(wave, source)
    summary = "Example P retained issuer summary"
    with wave.deps.store.write() as db:
        sid = chat.continue_into(
            db,
            source,
            model=holds.DEFAULT_MODEL,
            base_bytes=0,
            opening=summary,
            now=wave.deps.clock(),
        ).id
    refused = wave.send(sid, "Continue", cosEnabled=False, status=409)
    assert refused["error"] == "clean_mode_choice_required"
    assert wave.arrivals == ["Check Example P"]
    accepted = wave.send(sid, "Continue", cosEnabled=False, retainHistory=True)
    assert accepted["retainedHistoryScope"] is True
    complete(wave, sid)
    assert summary in str(wave.clients[0].sessions[-1].options["system_message"])
    fresh = wave.session()
    wave.send(fresh, "Start over", cosEnabled=False)
    complete(wave, fresh)
    assert summary not in str(wave.clients[0].sessions[-1].options["system_message"])


def test_clean_second_turn_succeeds_without_false_desk_history(wave):
    wave.start()
    sid = wave.session()
    wave.send(sid, "Explain duration", cosEnabled=False)
    complete(wave, sid)
    assert wave.call("GET", f"/iq/sessions/{sid}")["deskHistory"] is False
    second = wave.send(sid, "Give an example", cosEnabled=False)
    assert not second.get("retainedHistoryScope")
    until(lambda: wave.arrivals == ["Explain duration", "Give an example"])


def test_session_with_sdk_history_and_no_messages_discloses_desk_history(wave):
    wave.start()
    sid = wave.session()
    assert "deskHistory" not in wave.call("GET", f"/iq/sessions/{sid}")
    with wave.deps.store.write() as db:
        chat.set_fork_sdk_session(db, sid, "retained-sdk-session")
    detail = wave.call("GET", f"/iq/sessions/{sid}")
    assert detail["messages"] == [] and detail["deskHistory"] is True


def test_revoked_explicit_reselection_returns_409(wave):
    wave.start("base")
    wave.flags(writes=True)
    offer = wave.post("/selections/chooser", {"query": "xp"})
    chosen = wave.post(
        "/selections/create",
        CHOICE | {"sourceRef": offer["chooserRef"], "operationId": offer["operationId"]},
    )
    bound = {k: chosen[k] for k in ("selectionRef", "selectionVersion")}
    sid = wave.session()
    wave.send(sid, "Check Example P", **bound)
    complete(wave, sid)
    wave.grants("ID:XP")
    for fields in ({"topicIds": ["id:xp"]}, bound):
        response = wave.send(sid, "Another question", status=409, **fields)
        assert response["error"] == "issuer_access_revoked"
    assert (
        wave.send(sid, "Unknown", topicIds=["id:unknown"], status=400)["error"] == "unknown_topic"
    )
    assert wave.arrivals == ["Check Example P"]


def test_mixed_case_revocation_isolates_history_and_ambiguity(wave, monkeypatch):
    monkeypatch.setitem(
        iq_seed._SCENARIOS,
        "mixed-case-grant",
        (
            iq_seed._Run("P2", "XP", "Alder Trading"),
            iq_seed._Run("A1", "XA", "Alder Foods"),
            iq_seed._Run("A2", "XB", "Alder Packaging"),
        ),
    )
    wave.start("mixed-case-grant")
    sid = wave.session()
    wave.send(sid, "Check leverage", topicIds=["id:xp"])
    complete(wave, sid)
    with wave.deps.store.read() as db:
        assert [p.run for p in wave.deps.runner.readable_pins(db, chat.session(db, sid))] == ["P2"]
    wave.grants("ID:XP")
    with wave.deps.store.read() as db:
        sess = chat.session(db, sid)
        assert wave.deps.runner.unproven_history(db, sess)
        assert wave.deps.runner.readable_pins(db, sess) == ()
    wave.send(sid, "Explain duration")
    complete(wave, sid)
    denied = wave.send(wave.session(), "What is Alder's leverage?", status=409)
    assert denied["error"] == "ambiguous_issuer"
    assert [c["name"] for c in denied["candidates"]] == ["Alder Foods", "Alder Packaging"]


def test_mixed_case_revocation_still_removes_case_sensitive_host_grant(wave):
    wave.grants("id:XP")
    with closing(open_host_private(wave.host, shared_root=wave.root)) as db, db:
        db.execute(
            "INSERT INTO deal_entitlements VALUES ('XP', ?, 'private_read', NULL, '2026-12-27')",
            (wave.owner.id,),
        )
        _reconcile_restore(db, read_authority())
        assert db.execute("SELECT issuer_id FROM deal_entitlements").fetchall() == []


def test_clean_mode_refuses_desk_measure(wave):
    wave.start()
    sid = wave.session()
    denied = wave.send(sid, "Compare peer 3Y DM", cosEnabled=False, status=400)
    assert denied["message"] == "Desk measures stay in Coverage"
    _no_turn(wave, sid)


def test_ex_20a_01_internal_dated_record_and_gap(wave):
    wave.start("base")
    sid = wave.session()
    question = "What is the latest assessment confidence and what terms version is recorded?"
    # The model response is scripted. The tool reads the retained Library publication.
    answer = "Medium confidence as of 2025-09-30. Terms version is missing from the retained run."
    wave.scripts[question] = sdk.Script(
        [
            sdk.TurnStart("t"),
            sdk.Call("findings", "run_findings", {"folder": "P2"}),
            sdk.Call("gap", "check_evidence", {"issuer_key": "id:xp", "terms_version": "DOC-2025"}),
            sdk.Delta(answer),
            sdk.Idle(),
        ]
    )
    wave.send(sid, question, topicIds=["id:xp"], cosEnabled=True, webEnabled=False)
    complete(wave, sid)
    replied = wave.clients[0].sessions[0].answered
    dated, gap = json.loads(replied["findings"]), json.loads(replied["gap"])
    assert dated["asOf"] == "2025-09-30"
    assert any(
        (fact["label"], fact["text"]) == ("Confidence", "Medium") for fact in dated["findings"]
    )
    assert {"field": "terms_version", "reason": "not_recorded_in_run"} in gap["gaps"]
    assert wave.call("GET", f"/iq/sessions/{sid}")["messages"][-1]["body"] == answer
