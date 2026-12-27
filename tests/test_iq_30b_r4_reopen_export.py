"""Frozen R4 refusal parity across kept notes, revisions, replays, and exports."""

import json
from decimal import Decimal

import pytest
from test_iq_10d_http_and_10c_return import _answer
from test_iq_30a_cohort_compare import MEMBERS, UNAVAILABLE
from test_iq_30a_k14_cohort_step import SKILLS
from test_iq_30b_keep_compare import (
    _activate_comparison_publication,
    _direct,
    _eligible_attachment,
    _kept,
    _publish_eligible,
    _record,
    _reject_keep,
)

from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import chains, chains_plan, install, typed_results, workbench_schema
from proof import iq_seed
from react_frontend import iq_chat

pytest_plugins = ["test_iq_30b_keep_compare"]
NOT_FOUND = {"error": "not_found"}
LEGACY = {"memberCount": 6, "values": ["4.35x", "4.5x", "5.1x"], "members": ["Dogwood"]}


def _denial(wave, cause, member="D"):
    if cause == "revoke":
        wave.grants(f"ISS-{member}")
    elif cause == "remove":
        iq_seed.hide(Layout(wave.root), f"{member}1")
    else:
        wave.authority.unlink()


def _append(wave, note, request):
    return wave.call(
        "POST", f"/iq/notes/{note['id']}/keep", request | {"expected_rev": note["rev"]}
    )


def _protected_note_calls(wave, note, source):
    path = f"/iq/notes/{note['id']}"
    rev = {"rev": 1}
    keep = source | {"operation_id": "failed-append", "expected_rev": 1}
    for method, suffix, body in (
        ("GET", "", None),
        ("PATCH", "", rev),
        ("POST", "/publish", rev),
        ("POST", "/publish-preview", rev),
        ("GET", "/publish-preview?rev=1", None),
        ("POST", "/withdraw", rev),
        ("POST", "/keep", keep),
    ):
        assert wave.call(method, path + suffix, body, status=404) == NOT_FOUND
    assert wave.call("GET", "/iq/notes?optional=1") == {"notes": []}


@pytest.mark.parametrize("cause", ["revoke", "remove", "unavailable"])
def test_kept_cohort_fails_closed_on_every_note_path(compare_wave, cause):
    wave = compare_wave
    sid = wave.session()
    created, first = _direct(wave, sid)
    original, _ = _kept(wave, first)
    source = _answer(wave)
    mixed = source | {"operation_id": "append-prose", "expected_rev": original["note"]["rev"]}
    receipt = _append(wave, original["note"], mixed)
    note = receipt["note"]
    note_path = f"/iq/notes/{note['id']}"
    assert wave.call("POST", note_path + "/keep", mixed) == receipt | {"replayed": True}
    assert len(note["entries"]) == 2 and "typed_result" not in note["entries"][-1]
    _denial(wave, cause)
    _protected_note_calls(wave, note, source)
    assert wave.post("/notes/keep", first, status=404) == NOT_FOUND
    assert wave.call("POST", note_path + "/keep", mixed, status=404) == NOT_FOUND
    denied_keep = first | {"operation_id": "denied-new"}
    assert wave.post("/notes/keep", denied_keep, status=404) == NOT_FOUND
    revision = {"title": "Revision", "text": note["text"], "supersedes_id": note["id"]}
    assert wave.post("/notes", revision, status=404) == NOT_FOUND
    if cause == "unavailable":
        assert wave.post("/notes/keep", source | {"operation_id": "plain"}, status=409) == {
            "error": "library_unavailable"
        }
    _assert_unavailable_results(wave, sid, created["resultId"])
    assert wave.rows("SELECT COUNT(*) FROM note_entries") == [(2,)]
    assert wave.rows("SELECT COUNT(*) FROM research_notes") == [(1,)]
    assert wave.rows("SELECT COUNT(*) FROM note_operations") == [(2,)]


def _assert_unavailable_results(wave, sid, rid):
    path = f"/iq/sessions/{sid}/results"
    assert wave.call("GET", path) == {"results": []}
    assert wave.call("GET", f"{path}/{rid}", status=404) == UNAVAILABLE
    for result in (rid, "missing"):
        assert wave.call("GET", f"{path}/{result}/export", status=404) == UNAVAILABLE


def _legacy_v7(wave):
    family = workbench_schema.FAMILY
    prior = next(migration for migration in family.migrations if migration.from_version == 7)
    with wave.deps.store.write() as db:
        db.execute("DROP TABLE note_entry_results")
        db.executemany(
            "UPDATE meta SET value=? WHERE key=?",
            (("7", family.version_key), (prior.from_sha256, family.hash_key)),
        )


@pytest.mark.parametrize("key", ["ISS-A", "id:ISS-A"])
@pytest.mark.parametrize("cause", ["revoke", "remove", "unavailable"])
def test_migrated_legacy_message_keep_uses_live_admission(compare_wave, key, cause):
    wave = compare_wave
    _legacy_v7(wave)
    source = _answer(wave, body="Retained historical comparison.")
    req = source | {"operation_id": "pre-v8-operation"}
    receipt = wave.post("/notes/keep", req, status=201)
    rid = _record(wave, source, LEGACY, members=(key,))
    with wave.deps.store.read() as db:
        before = install.table_digests(db)
    install.ensure(wave.accounts, workbench_schema.FAMILY)
    with wave.deps.store.read() as db:
        after = install.table_digests(db)
        old_tables = before.keys() - {"meta", "sqlite_master"}
        assert all(after[table] == before[table] for table in old_tables)
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        assert workbench_schema.has_note_entry_result_table(db)
    note = receipt["note"]
    path = f"/iq/sessions/{source['source_session_id']}/results"
    detail = wave.call("GET", f"{path}/{rid}")
    assert detail["payload"] == detail["comparison"] == LEGACY
    assert detail["variant"] == "legacy" and detail["matrix"] is None
    assert detail["sourcePins"] == [{"issuerKey": key}]
    assert wave.call("GET", path) == {"results": []}
    assert wave.call("GET", f"{path}/{rid}/export", status=404) == UNAVAILABLE
    _reject_keep(wave, req | {"operation_id": "new-legacy", "source_result_id": rid})
    assert wave.call("GET", f"/iq/notes/{note['id']}") == note
    assert wave.call("GET", "/iq/notes") == {"notes": [note]}
    assert wave.post("/notes/keep", req) == receipt | {"replayed": True}
    assert wave.rows("SELECT source_pins_json FROM typed_results WHERE id=?", rid) == [
        (json.dumps([{"issuerKey": key}], separators=(",", ":")),)
    ]
    _denial(wave, cause, "A")
    _protected_note_calls(wave, note, source)
    assert wave.post("/notes/keep", req, status=404) == NOT_FOUND


def _joint_messages(wave):
    sid = wave.session()
    parents = []
    for index, member in enumerate(MEMBERS[:3], start=3):
        answer = f"Retained issuer answer {index}."
        step = f"step-{index}"
        message = _answer(wave, sid=sid, body=answer)
        rid = _record(
            wave,
            message,
            {"body": answer},
            result_type=("step_output", step),
            members=(member,),
        )
        parents.append(
            {
                "stepId": step,
                "resultId": rid,
                "resultVersion": 1,
                "topicKey": member,
                "answer": answer,
            }
        )
    return _answer(wave, sid=sid, body="Review the cohort on the same basis."), parents


def _archived_joint(wave, source, parents):
    members = MEMBERS[:3]
    payload = {
        "cohortMembers": list(members),
        "parentResults": parents,
        "orderOfNames": {"entryId": 1, "text": "A, B, C"},
        "answer": "Review the cohort on the same basis.",
    }
    return _record(wave, source, payload, result_type=("comparison", "W-J"), members=members)


@pytest.mark.parametrize(
    ("cause", "status"), [(None, 400), ("revoke", 404), ("remove", 404), ("unavailable", 404)]
)
def test_failed_joint_step_cannot_be_kept_as_prose(compare_wave, cause, status):
    wave = compare_wave
    source = _answer(wave, body="Peer 3Y DM: 417.25. Desk rank: 1.")
    mid = source["source_message_id"]
    spec = chains_plan.ChainSpec(
        SKILLS, MEMBERS[:3], "guided", Decimal(1), Decimal(100), include_cohort_step=True
    )
    now = wave.deps.clock()
    with wave.deps.store.write() as db:
        chain = chains.start_chain(
            db,
            session_id=source["source_session_id"],
            owner_id=wave.owner.id,
            plan=chains_plan.plan_chain(spec),
            now=now,
        ).chain
        db.execute(
            "UPDATE iq_chain_steps SET state='running', message_id=? WHERE chain_id=? AND idx=?",
            (mid, chain.id, chain.steps[-1].idx),
        )
        settled = chains.on_step_finished(db, mid, "complete", now=now)
        assert settled.steps[-1].cause == "invalid_parent_pins"
    assert wave.rows("SELECT state FROM messages WHERE id=?", mid) == [("complete",)]
    assert wave.rows("SELECT id FROM typed_results WHERE message_id=?", mid) == []
    if cause is not None:
        _denial(wave, cause, "B")
    expected = NOT_FOUND if status == 404 else {"error": "invalid_request"}
    refused = wave.post("/notes/keep", source | {"operation_id": "failed-joint"}, status=status)
    assert refused == expected
    if cause is None:
        wrong_session = source | {
            "source_session_id": wave.session(),
            "operation_id": "foreign-joint-message",
        }
        assert wave.post("/notes/keep", wrong_session, status=404) == NOT_FOUND
    assert wave.rows("SELECT COUNT(*) FROM note_entries") == [(0,)]
    assert wave.call("GET", "/iq/notes") == {"notes": []}


def test_withheld_prose_message_cannot_be_kept(compare_wave):
    wave = compare_wave
    source = _answer(wave, body="Withheld issuer commentary.")
    with wave.deps.store.write() as db:
        pins = [{"key": MEMBERS[3], "run": "", "digest": "", "label": "public"}]
        db.execute(
            "UPDATE messages SET pins=? WHERE id=?", (json.dumps(pins), source["source_message_id"])
        )
    wave.grants("ISS-D")
    assert wave.post("/notes/keep", source | {"operation_id": "withheld-prose"}, status=404) == (
        NOT_FOUND
    )
    assert wave.rows("SELECT COUNT(*) FROM note_entries") == [(0,)]
    assert wave.call("GET", "/iq/notes") == {"notes": []}


@pytest.mark.parametrize(
    ("variant", "members", "cause"),
    [
        ("legacy", MEMBERS, "remove"),
        ("legacy", MEMBERS, "unavailable"),
        ("legacy", (), "unavailable"),
        ("pending", MEMBERS, "remove"),
        ("pending", MEMBERS, "unavailable"),
    ],
)
def test_historical_comparison_detail_rechecks_live_admission(
    compare_wave, variant, members, cause
):
    wave = compare_wave
    source = {"source_session_id": wave.session()}
    payload, step = (LEGACY, None) if variant == "legacy" else ({"state": "pending"}, "W-J")
    rid = _record(wave, source, payload, result_type=("comparison", step), members=members)
    path = f"/iq/sessions/{source['source_session_id']}/results/{rid}"
    detail = wave.call("GET", path)
    assert detail["variant"] == variant
    assert detail["payload"] == detail["comparison"] == payload and detail["matrix"] is None
    assert detail["sourcePins"] == [{"issuerKey": key} for key in members]
    _denial(wave, cause)
    assert wave.call("GET", path, status=404) == UNAVAILABLE


def test_migrated_joint_message_keep_preserves_and_rechecks_prose(compare_wave):
    wave = compare_wave
    _legacy_v7(wave)
    source, parents = _joint_messages(wave)
    req = source | {"operation_id": "v7-joint"}
    receipt = wave.post("/notes/keep", req, status=201)
    _archived_joint(wave, source, parents)
    install.ensure(wave.accounts, workbench_schema.FAMILY)
    note = receipt["note"]
    assert "typed_result" not in note["entries"][0]
    assert wave.call("GET", f"/iq/notes/{note['id']}") == note
    assert wave.post("/notes/keep", req) == receipt | {"replayed": True}
    iq_seed.hide(Layout(wave.root), "C1")
    _protected_note_calls(wave, note, source)
    assert wave.post("/notes/keep", req, status=404) == NOT_FOUND


def test_message_withholding_denies_otherwise_visible_result_and_note(compare_wave):
    wave = compare_wave
    source, parents = _joint_messages(wave)
    sid, mid = source["source_session_id"], source["source_message_id"]
    rid = _archived_joint(wave, source, parents)
    req = source | {"operation_id": "kept-joint"}
    kept, _ = _kept(wave, req)
    with wave.deps.store.write() as db:
        pins = [{"key": MEMBERS[3], "run": "", "digest": "", "label": "public"}]
        db.execute("UPDATE messages SET pins=? WHERE id=?", (json.dumps(pins), mid))
    wave.grants("ISS-D")
    with wave.deps.store.read() as db:
        projected = typed_results.project_for_actor(
            db,
            rid,
            entitled_issuers=iq_chat._read_entitled_issuers(wave.deps, wave.owner.id),
            admitted_issuers=iq_chat._admitted_issuers(wave.deps),
            expected_session_id=sid,
        )
        assert projected["available"]
    _assert_unavailable_results(wave, sid, rid)
    _protected_note_calls(wave, kept["note"], source)
    assert wave.post("/notes/keep", req, status=404) == NOT_FOUND
    assert wave.post("/notes/keep", req | {"operation_id": "new"}, status=404) == NOT_FOUND


def test_generic_result_detail_and_cross_session_export(compare_wave):
    wave = compare_wave
    source = _answer(wave)
    sid = source["source_session_id"]
    payload = {"body": "Step result."}
    rid = _record(wave, source, payload, result_type=("step_output", "step-0"))
    path = f"/iq/sessions/{sid}/results"
    assert wave.call("GET", f"{path}/{rid}") == {
        "schemaVersion": 1,
        "resultId": rid,
        "resultVersion": 1,
        "kind": "step_output",
        "stepId": "step-0",
        "chainId": None,
        "messageId": source["source_message_id"],
        "reviewState": "current",
        "reviewReason": None,
        "requiresFreshDecision": False,
        "available": True,
        "sourcePins": [{"issuerKey": key} for key in MEMBERS],
        "payload": payload,
    }
    assert wave.call("GET", path) == {"results": []}
    assert wave.call("GET", f"{path}/{rid}/export", status=404) == UNAVAILABLE
    _reject_keep(wave, source | {"source_result_id": rid, "operation_id": "not-comparison"})
    created, _ = _direct(wave, sid)
    foreign = f"/iq/sessions/{wave.session()}/results/{created['resultId']}/export"
    assert wave.call("GET", foreign, status=404) == UNAVAILABLE
    assert (
        wave.call("GET", f"{path}/{created['resultId']}/export", token=wave.other, status=404)
        == UNAVAILABLE
    )


def test_revision_copies_only_retained_entries_and_reauthorizes(compare_wave, monkeypatch):
    wave = compare_wave
    _activate_comparison_publication(wave, monkeypatch)
    _, kept = _direct(wave, wave.session())
    receipt, _ = _kept(wave, kept)
    note = receipt["note"]
    assert note["issuer_id"] is None
    permanent = _answer(wave, body="Retained supporting passage.")
    removed = _answer(wave, body="Removed supporting passage.")
    _, removed_result = _direct(wave, wave.session())
    for request in (
        permanent | {"operation_id": "retain-prose"},
        removed | {"operation_id": "remove-prose"},
        removed_result,
    ):
        note = _append(wave, note, request)["note"]
    retained = note["entries"][:2]
    text = "\n\n".join(entry["body"] for entry in retained)
    path = f"/iq/notes/{note['id']}"
    edited = wave.call("PATCH", path, {"rev": note["rev"], "text": text})
    published = _publish_eligible(wave, path, edited["rev"])
    retained[0] = retained[0] | {"typed_result": _eligible_attachment(retained[0]["typed_result"])}
    assert published["entries"] == retained
    revision = {"supersedes_id": note["id"], "title": "Revised cohort", "text": text}
    successor = wave.post("/notes", revision, status=201)
    new_path = f"/iq/notes/{successor['id']}"
    assert successor["issuer_id"] is None and successor["supersedes_id"] == note["id"]
    assert successor["entries"] == [
        prior | {"id": copy["id"]}
        for prior, copy in zip(retained, successor["entries"], strict=True)
    ]
    assert {entry["id"] for entry in successor["entries"]}.isdisjoint(
        entry["id"] for entry in note["entries"]
    )
    assert wave.call("GET", new_path) == successor
    wave.grants("ISS-D")
    assert wave.post("/notes", revision, status=404) == NOT_FOUND
    assert wave.call("GET", new_path, status=404) == NOT_FOUND
    assert wave.call("PATCH", new_path, {"rev": 1, "text": text}, status=404) == NOT_FOUND
    assert wave.call("POST", path + "/withdraw", {"rev": published["rev"]}, status=404) == NOT_FOUND
    assert wave.rows("SELECT COUNT(*) FROM research_notes") == [(2,)]
