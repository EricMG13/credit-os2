"""Frozen EX-20C-01 through EX-20C-03(c), at the typed store boundary."""

import json
from datetime import UTC, datetime

import pytest
from iq_install_fixtures import make_slice_0

from deploy_workflow.iq import chat, install, thesis, workbench_schema
from deploy_workflow.iq import typed_results as results
from deploy_workflow.iq.chat_store import ChatStore

NOW = datetime(2026, 12, 27, tzinfo=UTC)
B = "id:iss-b"
B_RUN = "run:id:iss-b:B1"
CHAIN = "wave"


@pytest.fixture
def db(tmp_path):
    make_slice_0(tmp_path)
    chats = ChatStore(tmp_path)
    install.ensure(tmp_path, thesis.FAMILY)
    install.ensure(tmp_path, workbench_schema.FAMILY)
    with chats.write() as db:
        yield db


def _session(db):
    return chat.new_session(db, 1, "copilot-luna-xhigh", context_bytes=0, now=NOW)


def _step(db, sid, step, issuer, dependencies):
    edges = [results.SourceEdge("step", step, *dependency) for dependency in dependencies]
    pins = [{"issuerKey": issuer}]
    draft = results.ResultInput(sid, "step_output", {}, pins, chain_id=CHAIN, step_id=step)
    return results.record_result(db, draft, edges=edges, now=NOW)


def _graph(db, source, version):
    sid = _session(db).id
    first, second = {}, {}
    for letter in "ABC":
        issuer = f"id:iss-{letter.lower()}"
        step = f"W-{letter}1"
        own = source if issuer == B else f"run:{issuer}:{letter}1"
        first[letter] = _step(db, sid, step, issuer, [("run", own, version)])
        parent = ("result", f"{first[letter]}:step:{step}", "1")
        direct = [("run", own, version)] if source == B_RUN else []
        second[letter] = _step(db, sid, f"W-{letter}2", issuer, [parent, *direct])
    joint = results.record_pending_joint_dependency(db, sid, CHAIN, tuple(second.values()), now=NOW)
    return sid, first, second, joint


def _versions(db):
    return dict(db.execute("SELECT id, result_version FROM typed_results").fetchall())


def _notices(db):
    return [
        (row["session_id"], row["seq"], row["message_id"], json.loads(row["body"]))
        for row in db.execute("SELECT * FROM events WHERE kind = 'notice' ORDER BY session_id, seq")
    ]


def _change(db, kind, key, version):
    return results.propagate_source_change(
        db, source_kind=kind, source_key=key, new_version=version, now=NOW
    )


def test_shared_run_drift_and_fingerprint_bound_decision(db):
    meta = {"folder": "B1", "digest": "unchanged", "as_of": "2026-01-31", "label": "public"}
    fp1, fp2, fp3 = [
        results.run_snapshot_fingerprint({**meta, "terms_version": terms})
        for terms in ("DOC-X1", "DOC-X2", "DOC-X3")
    ]
    assert len({fp1, fp2, fp3}) == 3
    sid, first, second, joint = _graph(db, B_RUN, fp1)
    shared = _step(db, _session(db).id, "W-B1", B, [("run", B_RUN, fp1)])
    other_issuer = "id:iss-other"
    _step(db, _session(db).id, "W-B1", other_issuer, [("run", f"run:{other_issuer}:O1", fp1)])
    affected = {first["B"], second["B"], joint, shared}
    initial = _versions(db)
    for version, fingerprint in ((2, fp2), (3, fp3)):
        before = _notices(db)
        assert set(_change(db, "run", B_RUN, fingerprint).advanced_results) == affected
        after = _notices(db)
        additions = [entry for entry in after if entry not in before]
        assert len(additions) == 4
        assert {item[3]["resultId"] for item in additions} == affected
        assert all(item[3]["resultVersion"] == version for item in additions)
        assert _change(db, "run", B_RUN, fingerprint) == results.StaleReport()
        assert after == _notices(db)
        assert _versions(db) == initial | dict.fromkeys(affected, version)
    pending = results.project_for_actor(db, joint, entitled_issuers=None)
    assert pending["stepId"] == "W-J" and pending["messageId"] is None
    assert pending["payload"] == {"state": "pending"}
    assert pending["reviewState"] == "needs_review" and pending["requiresFreshDecision"]
    assert results.needs_fresh_decision(db, sid, B, fp3)
    results.clear_fresh_decision_for_fingerprint(db, sid, "id:iss-a", fp3, NOW)
    results.clear_fresh_decision_for_fingerprint(db, sid, B, fp2, NOW)
    assert results.needs_fresh_decision(db, sid, B, fp3)
    results.clear_fresh_decision_for_fingerprint(db, sid, B, fp3, NOW)
    assert not results.needs_fresh_decision(db, sid, B, fp3)
    key = f"fresh_decision:{sid}:{B}:{fp3}"
    assert db.execute("SELECT 1 FROM meta WHERE key = ?", (key,)).fetchone()
    assert not results.project_for_actor(db, joint, entitled_issuers=None)["requiresFreshDecision"]
    for upstream in (second["B"], joint, "missing"):
        with pytest.raises(results.StaleInputError):
            results.assert_inputs_current(db, [upstream])


def test_attachment_drift_is_session_scoped(db):
    one, two = _session(db).id, _session(db).id
    attachment = {"id": 10, "mark": "public", "state": "attached", "sha256": "before"}
    old = results.files_snapshot_fingerprint([attachment])
    new = results.files_snapshot_fingerprint([{**attachment, "sha256": "after"}])
    assert old != new
    first, second = [
        _step(db, sid, "W-B1", B, [("run", B_RUN, "same"), ("file", f"session_files:{sid}", old)])
        for sid in (one, two)
    ]
    assert _change(db, "file", f"session_files:{one}", new).advanced_results == (first,)
    assert _versions(db) == {first: 2, second: 1}


def test_parent_only_change_reaches_joint(db):
    source = "run:id:iss-b:SRC-B1-ONLY"
    _, first, second, joint = _graph(db, source, "before")
    affected = (first["B"], second["B"], joint)
    initial = _versions(db)
    assert _change(db, "run", source, "after").advanced_results == affected
    assert _versions(db) == initial | dict.fromkeys(affected, 2)


def test_document_change_marks_only_reachable_nodes(db):
    edge = results.SourceEdge
    sid = _session(db).id
    draft = results.ResultInput(sid, "analysis", {"N-15": "Note text", "c1": "4.35x"})
    rid = results.record_result(
        db,
        draft,
        now=NOW,
        edges=[
            edge("cell", "c1", "document", "document:DOC-T", "1"),
            edge("cell", "c2", "document", "document:DOC-T", "1"),
            edge("cell", "c3", "document", "document:DOC-U", "1"),
            edge("claim", "CL-15", "cell", "c1", "1", local_dependency=True),
            edge("scenario", "SC-15", "claim", "CL-15", "1", local_dependency=True),
            edge("note", "N-15", "claim", "CL-15", "1", local_dependency=True),
            edge("note", "N-16", "cell", "c3", "1", local_dependency=True),
        ],
    )
    report = _change(db, "document", "document:DOC-T", "2")
    assert report.advanced_results == (rid,)
    nodes = ("cell:c1", "cell:c2", "claim:CL-15", "scenario:SC-15", "note:N-15")
    assert report.marked_nodes == tuple(f"{rid}:{node}" for node in nodes)
    current = db.execute(
        "SELECT node_id FROM result_source_edges WHERE review_state = 'current' ORDER BY id"
    )
    assert [row[0] for row in current] == ["c3", "N-16"]
    assert results.project_for_actor(db, rid, entitled_issuers=None)["payload"] == draft.payload


def test_ucoll_receives_only_unavailable_identity(db):
    session = _session(db)
    _, answer = chat.add_turn(
        db, session, text="Compare leverage", pins=(), raise_private=False, now=NOW
    )
    issuers = {f"ISS-{letter}" for letter in "ABCDEF"}
    pins = [{"issuerKey": key} for key in sorted(issuers)]
    payload = {"memberCount": 6, "values": ["4.35x", "4.5x", "5.1x"], "members": ["Dogwood"]}
    draft = results.ResultInput(session.id, "comparison", payload, pins, message_id=answer.id)
    rid = results.record_result(db, draft, edges=(), now=NOW)
    assert results.project_for_actor(db, rid, entitled_issuers=issuers)["payload"] == payload
    revoked = issuers - {"ISS-D"}
    identity = {"schemaVersion": 1, "resultId": rid, "resultVersion": 1}
    projected = results.project_for_actor(db, rid, entitled_issuers=revoked)
    assert projected == {**identity, "available": False, "status": "unavailable"}
    assert results.withheld_result_ids_for_session(db, session.id, entitled_issuers=revoked) == (
        rid,
    )
    withheld = results.withheld_message_ids_for_session(db, session.id, entitled_issuers=revoked)
    assert withheld == {answer.id}


@pytest.mark.parametrize("indices", [(), (0, 1), (0, 1, 1), (0, 1, 2, 2)])
def test_pending_joint_requires_three_distinct_parents(db, indices):
    sid = _session(db).id
    parents = [_step(db, sid, f"W-{key}2", f"id:iss-{key.lower()}", []) for key in "ABC"]
    with pytest.raises(ValueError, match="three distinct"):
        results.record_pending_joint_dependency(
            db, sid, CHAIN, [parents[index] for index in indices], now=NOW
        )


def test_pending_decision_survives_unobserved_version_and_clear_advances_notice(db):
    sid = _session(db).id
    rid = _step(db, sid, "W-B1", B, [("run", B_RUN, "fp1")])
    _change(db, "run", B_RUN, "fp2")
    assert results.needs_fresh_decision(db, sid, B, "fp3")
    assert results.needs_fresh_decision(db, sid, B, "unbound")
    assert not results.needs_fresh_decision(db, sid, "id:iss-a", "fp3")
    before = _notices(db)
    results.clear_fresh_decision_for_fingerprint(db, sid, B, "fp2", NOW)
    assert _versions(db) == {rid: 3}
    assert len(_notices(db)) == len(before) + 1
    assert _notices(db)[-1][3]["resultVersion"] == 3
    assert (
        results.project_for_actor(db, rid, entitled_issuers=None)["reviewState"] == "needs_review"
    )
    results.clear_fresh_decision_for_fingerprint(db, sid, B, "fp2", NOW)
    assert len(_notices(db)) == len(before) + 1


@pytest.mark.parametrize("both", [True, False])
def test_recovery_clears_only_its_verified_run_folder(db, both):
    sid, other = _session(db).id, "run:id:iss-b:B2"
    first = _step(db, sid, "W-B1", B, [("run", B_RUN, "old")])
    second = _step(db, sid, "W-B2", B, [("run", other, "old")])
    _change(db, "run", B_RUN, "b1-new")
    if both:
        _change(db, "run", other, "b2-new")
    lookup = {"fingerprints": {"run": "b2-new"}, "run_key": other}
    (decision,) = results.fresh_decisions(db, sid, B, **lookup)
    results.accept_dispatched_decision(db, sid, decision, NOW)
    required = [
        results.project_for_actor(db, rid, entitled_issuers=None)["requiresFreshDecision"]
        for rid in (first, second)
    ]
    assert required == [True, False]
    assert results.needs_fresh_decision(db, sid, B, "b1-new")
    assert results.fresh_decisions(db, sid, B, **lookup) == ()


def test_joint_recovery_checks_the_stale_parent_folder(db):
    sid = _session(db).id
    parent = results.record_result(
        db,
        results.ResultInput(
            sid,
            "step_output",
            {},
            [{"issuerKey": B, "folder": "B1"}],
            chain_id=CHAIN,
            step_id="W-B2",
        ),
        edges=[results.SourceEdge("step", "W-B2", "run", B_RUN, "old")],
        now=NOW,
    )
    a = _step(db, sid, "W-A2", "id:iss-a", [])
    c = _step(db, sid, "W-C2", "id:iss-c", [])
    _change(db, "run", B_RUN, "b1-new")
    joint = results.record_pending_joint_dependency(db, sid, CHAIN, (a, parent, c), now=NOW)
    for folder, required in [("B2", True), ("B1", False)]:
        (decision,) = results.fresh_decisions(
            db, sid, B, fingerprints={"run": f"{folder.lower()}-new"}, run_key=f"run:{B}:{folder}"
        )
        results.accept_dispatched_decision(db, sid, decision, NOW)
        assert (
            results.project_for_actor(db, joint, entitled_issuers=None)["requiresFreshDecision"]
            is required
        )


def test_source_generations_detect_reversions_and_accept_legacy_baselines(db):
    edge = results.SourceEdge("step", "W-B1", "run", B_RUN, "fp3")
    assert not results.observation_moved(db, "run", B_RUN, "fp3")
    baseline = results.source_generations(db, [edge])
    _change(db, "run", B_RUN, "fp3")
    assert results.observed_source_changes(db, [edge], baseline) == []
    assert results.observed_source_changes(db, [edge], {B_RUN: "fp3"}) == []
    _change(db, "run", B_RUN, "fp2")
    _change(db, "run", B_RUN, "fp3")
    assert results.observed_source_changes(db, [edge], baseline) == [
        results.SourceTransition("run", B_RUN, "fp3")
    ]
