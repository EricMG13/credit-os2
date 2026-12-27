"""Frozen 30B examples for structured keeps and immutable claim bindings."""

import json
from contextlib import closing
from dataclasses import asdict, replace
from functools import partial
from unittest.mock import Mock

import pytest
import test_iq_chat_http_wiring
from test_iq_10d_http_and_10c_return import _answer, _enable, _grant, _host
from test_iq_20c_events_http import _continue, _set_authority
from test_iq_30a_cohort_compare import (
    FX6_FORBIDDEN_TOKENS,
    MEMBERS,
    PERIOD,
    UNAVAILABLE,
    VALUES,
    _body,
    _cohort,
)
from test_iq_30a_k14_cohort_step import ORDER, _deps, _order, _parent_requests, _started
from test_iq_40a_publication_authority import _ACTIVATION, configure
from test_iq_40a_resolver_and_publish import _AT, _library, seal_indexed_runs
from test_iq_chat_v2_http import _j, _poll

from deploy_workflow.accounts import entitlements
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import chat, typed_results
from deploy_workflow.storage_core.host_private import open_host_private
from deploy_workflow.storage_core.shared_catalog import open_shared_catalog
from proof import iq_seed
from react_frontend import iq, iq_chat_v2

pytest_plugins = ["test_iq_10b_e2e_controls", "test_iq_20c_events_http"]


@pytest.fixture
def compare_wave(wave, monkeypatch):
    runs = tuple(iq_seed._Run(f"{letter}1", f"ISS-{letter}", letter) for letter in "ABCDEF")
    monkeypatch.setitem(iq_seed._SCENARIOS, "30b-keep", runs)
    wave.start("30b-keep")
    _enable(wave)
    return wave


def _sealed_comparison_body():
    body = _body()
    for observation in body["observations"]:
        observation["source_ref"] = f"{observation['issuer_name']}1#net_leverage"
    return body


def _direct(wave, sid, *, body=None):
    created = wave.post(
        f"/sessions/{sid}/compare", _sealed_comparison_body() if body is None else body, status=201
    )
    return created, {
        "source_session_id": sid,
        "source_result_id": created["resultId"],
        "source_result_version": 1,
        "operation_id": "keep:" + created["resultId"],
    }


def _kept(wave, req):
    receipt = wave.post("/notes/keep", req, status=201)
    note = receipt["note"]
    assert wave.call("GET", f"/iq/notes/{note['id']}") == note
    [entry] = note["entries"]
    return receipt, entry["typed_result"]


def _assert_binding(saved, matrix, rid, *, members=MEMBERS):
    assert saved["claimBinding"] == {
        "resultId": rid,
        "resultVersion": 1,
        "kind": "comparison",
        "stepId": None,
        "variant": "direct",
        "order": "neutral",
        "cohortMembers": sorted(members),
        "basis": matrix["basis"],
        "subjectIncluded": matrix["subjectIncluded"],
        "peersOnly": matrix["peersOnly"],
        "rowCount": len(members),
        "sourcePins": saved["sourcePins"],
        "claims": [
            {
                key: row[key]
                for key in (
                    "issuerId",
                    "issuerName",
                    "value",
                    "display",
                    "eligible",
                    "exclusionReason",
                    "flag",
                    "sourceRef",
                )
            }
            for row in matrix["rows"]
        ],
    }


@pytest.mark.parametrize(
    ("metric", "label"), [("net_leverage", "Net leverage"), ("Net Leverage", "Net Leverage")]
)
def test_direct_keep_prose_omits_result_audit_pins(compare_wave, metric, label):
    wave = compare_wave
    sid = wave.session()
    body = _body()
    body["target"]["metric"] = metric
    for observation in body["observations"]:
        observation["metric"] = metric
    created = wave.post(f"/sessions/{sid}/compare", body, status=201)
    rid, version = created["resultId"], created["resultVersion"]
    receipt, saved = _kept(
        wave,
        {
            "source_session_id": sid,
            "source_result_id": rid,
            "source_result_version": version,
            "operation_id": "keep-reader-prose",
        },
    )
    note = receipt["note"]
    [entry] = note["entries"]
    for prose in (note["text"], entry["body"]):
        assert rid not in prose and f"v{version}" not in prose
        assert prose == f"Kept cohort comparison: {label} (LTM 2026-09-30)."
    assert saved["claimBinding"]["resultId"] == rid
    assert saved["claimBinding"]["resultVersion"] == version == 1


def seal_comparison_facts(wave, catalog, *, subject_basis=("net_leverage", PERIOD)):
    seal_indexed_runs(wave)
    with _library(wave) as library, closing(open_shared_catalog(catalog)) as db, db:
        digests = dict(library.execute("SELECT folder, manifest_sha256 FROM runs"))
        db.executemany(
            """INSERT INTO public_lib_facts (issuer_id, run_folder, run_digest, module,
               metric_key, period, value_exact, unit, currency, lifecycle, source_locator,
               updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, 'x', ?, 'published', ?, ?)""",
            (
                (
                    f"ISS-{letter}",
                    f"{letter}1",
                    digests[f"{letter}1"],
                    "CP-2G" if letter == "A" else "CP-1",
                    *(subject_basis if letter == "A" else ("net_leverage", PERIOD)),
                    value,
                    "EUR" if letter == "C" else "USD",
                    f"{letter}1#net_leverage",
                    _AT,
                )
                for letter, value in zip("ABCDEF", VALUES, strict=True)
                if value is not None
            ),
        )


def _activate_comparison_publication(wave, monkeypatch, *, subject_basis=("net_leverage", PERIOD)):
    catalog = wave.root.parent / "catalog"
    key = configure(wave, monkeypatch, catalog=catalog)
    wave.post(_ACTIVATION, key.envelope([wave.owner.id], [wave.owner.id]))
    seal_comparison_facts(wave, catalog, subject_basis=subject_basis)


def _publish_eligible(wave, path, rev, *, expect_median=True):
    payload = {"rev": rev, "operation_id": "publish:" + path}
    if expect_median:
        blocked = wave.call("POST", path + "/publish", payload, status=422)
        assert blocked["error"] == "unsupported_operation"
        assert blocked["canPreviewEligibleRowsOnly"]
    return wave.call("POST", path + "/publish", payload | {"eligible_rows_only": True})


def _eligible_attachment(saved):
    matrix, binding = saved["structured"].copy(), saved["claimBinding"].copy()
    for group in ("subjectIncluded", "peersOnly"):
        matrix[group] = matrix[group] | {
            "median": None,
            "withheld": True,
            "withheldReason": (
                "Omitted from eligible-rows-only publication (median is outside v2 policy)"
            ),
        }
        binding[group] = {key: value for key, value in binding[group].items() if key != "median"}
    return saved | {
        "structured": matrix,
        "claimBinding": binding | {"omittedOperations": ["median"]},
    }


def _publish_and_revise(
    wave, note, monkeypatch, *, expect_median=True, subject_basis=("net_leverage", PERIOD)
):
    _activate_comparison_publication(wave, monkeypatch, subject_basis=subject_basis)
    path = f"/iq/notes/{note['id']}"
    published = _publish_eligible(wave, path, note["rev"], expect_median=expect_median)
    successor = wave.post(
        "/notes",
        {"title": "Revised cohort", "text": note["text"], "supersedes_id": note["id"]},
        status=201,
    )
    return published, successor


def _without_subject():
    body = _sealed_comparison_body()
    body["target"]["subject_issuer_id"] = MEMBERS[1]
    del body["target"]["expected_instruments"][MEMBERS[0]]
    body["observations"] = [row for row in body["observations"] if row["issuer_id"] != MEMBERS[0]]
    return body


@pytest.mark.parametrize("remove_before_append", [True, False], ids=["replace", "simultaneous"])
def test_removing_comparison_preserves_same_basis_replacement(
    compare_wave, monkeypatch, remove_before_append
):
    wave = compare_wave
    first, first_request = _direct(wave, wave.session())
    original, _ = _kept(wave, first_request)
    note = original["note"]
    original_entry_id = note["entries"][0]["id"]
    path = f"/iq/notes/{note['id']}"
    if remove_before_append:
        note = wave.call("PATCH", path, {"rev": note["rev"], "text": "Analyst context."})
        assert note["entries"] == []
        assert wave.rows("SELECT id, body FROM note_entries") == [(original_entry_id, "")]
        assert wave.rows("SELECT entry_id FROM note_entry_results") == []
    second_sid = wave.session()
    second, second_request = _direct(wave, second_sid, body=_without_subject())
    rid = second["resultId"]
    assert rid != first["resultId"]
    appended = wave.call("POST", path + "/keep", second_request | {"expected_rev": note["rev"]})[
        "note"
    ]
    replacement = appended["entries"][-1]
    assert replacement["id"] > original_entry_id
    base = "Kept cohort comparison: Net Leverage (LTM 2026-09-30)."
    if remove_before_append:
        assert replacement["body"] == base
    else:
        assert [entry["body"] for entry in appended["entries"]] == [
            base,
            "Kept cohort comparison (2): Net Leverage (LTM 2026-09-30).",
        ]
        appended = wave.call("PATCH", path, {"rev": appended["rev"], "text": replacement["body"]})
    result = wave.call("GET", f"/iq/sessions/{second_sid}/results/{rid}")
    successor_id = _assert_only_replacement(wave, appended, replacement, result, monkeypatch)
    assert wave.post("/notes/keep", first_request) == original | {"replayed": True}
    wave.grants("ISS-A")
    expected = replacement | {"typed_result": _eligible_attachment(replacement["typed_result"])}
    assert wave.call("GET", path)["entries"] == [expected]
    assert wave.post("/notes/keep", first_request, status=404) == {"error": "not_found"}
    wave.grants("ISS-A", "ISS-F")
    assert wave.call("GET", path, status=404) == {"error": "not_found"}
    assert wave.call("GET", f"/iq/notes/{successor_id}", status=404) == {"error": "not_found"}


def _assert_only_replacement(wave, note, entry, result, monkeypatch):
    rid = result["resultId"]
    attachment = entry["typed_result"]
    assert attachment["resultId"] == rid
    assert attachment["structured"] == result["comparison"]
    assert attachment["sourcePins"] == result["sourcePins"]
    members = MEMBERS[1:]
    assert [pin["issuerKey"] for pin in attachment["sourcePins"]] == list(members)
    _assert_binding(attachment, result["comparison"], rid, members=members)
    assert wave.rows("SELECT result_id FROM note_entry_results") == [(rid,)]
    assert wave.call("GET", f"/iq/notes/{note['id']}")["entries"] == [entry]
    published, successor = _publish_and_revise(wave, note, monkeypatch)
    entry = entry | {"typed_result": _eligible_attachment(attachment)}
    assert published["entries"] == [entry]
    [copy] = wave.call("GET", f"/iq/notes/{successor['id']}")["entries"]
    assert copy == entry | {"id": copy["id"]}
    return successor["id"]


def test_comparison_summary_skips_ordinal_already_in_draft_text(compare_wave):
    wave = compare_wave
    sid = wave.session()
    _, first_request = _direct(wave, sid)
    receipt, _ = _kept(wave, first_request)
    note = receipt["note"]
    path = f"/iq/notes/{note['id']}"
    existing = "Kept cohort comparison (2): Net Leverage (LTM 2026-09-30)."
    text = note["text"] + "\n\n" + existing
    edited = wave.call("PATCH", path, {"rev": note["rev"], "text": text})
    _, second_request = _direct(wave, sid)
    saved = wave.call("POST", path + "/keep", second_request | {"expected_rev": edited["rev"]})
    summary = "Kept cohort comparison (3): Net Leverage (LTM 2026-09-30)."
    assert saved["note"]["entries"][-1]["body"] == summary
    assert saved["note"]["text"] == text + "\n\n" + summary


@pytest.mark.parametrize(
    ("metric", "period", "summary"),
    [
        ("Net\t\x1b leverage", "FY\x1b2025", "Kept cohort comparison: Net leverage (FY2025)."),
        ("\x1b", "FY2025", "Kept cohort comparison."),
        ("Net leverage", "FY" + "X" * 20_000, "Kept cohort comparison."),
    ],
    ids=["control-characters", "empty-label", "overlong-summary"],
)
def test_generated_comparison_text_can_be_saved_and_revised(
    compare_wave, monkeypatch, metric, period, summary
):
    wave = compare_wave
    body = _sealed_comparison_body()
    body["target"].update(metric=metric, period=period)
    for observation in body["observations"]:
        if observation["issuer_id"] == body["target"]["subject_issuer_id"]:
            observation.update(metric=metric, period=period)
    created, request = _direct(wave, wave.session(), body=body)
    receipt, saved = _kept(wave, request)
    note = receipt["note"]
    assert note["text"] == summary == note["entries"][0]["body"]
    assert saved["structured"] == created["comparison"]
    assert created["resultId"] not in note["text"] and "\t" not in note["text"]
    text = summary + "\n\nAnalyst context."
    edited = wave.call("PATCH", f"/iq/notes/{note['id']}", {"rev": note["rev"], "text": text})
    published, successor = _publish_and_revise(
        wave, edited, monkeypatch, expect_median=False, subject_basis=(metric, period)
    )
    assert published["text"] == successor["text"] == text
    assert successor["entries"][0]["typed_result"] == saved


def test_direct_claim_binding_and_replay_after_version_drift(compare_wave):
    wave = compare_wave
    sid = wave.session()
    created, req = _direct(wave, sid)
    rid = created["resultId"]
    path = f"/iq/sessions/{sid}/results"
    result = wave.call("GET", f"{path}/{rid}")
    assert result["messageId"] is None and result["reviewReason"] is None
    assert result["variant"] == "direct"
    assert result["payload"] == result["comparison"] == result["matrix"] == created["comparison"]
    assert wave.call("GET", path) == {"results": [result]}
    assert wave.call("GET", f"{path}/{rid}/export") == result
    receipt, saved = _kept(wave, req | {"source_message_id": None})
    assert (saved["resultId"], saved["resultVersion"], saved["variant"]) == (rid, 1, "direct")
    matrix = saved["structured"]
    assert matrix == created["comparison"]
    assert [row["issuerName"] for row in matrix["rows"]] == list("ABCDEF")
    included, peers = matrix["subjectIncluded"], matrix["peersOnly"]
    assert (included["median"], included["includedCount"]) == ("4.35", 4)
    assert (peers["median"], peers["includedCount"]) == ("4.5", 3)
    assert matrix["rows"][4]["display"] == "Not recorded"
    assert matrix["rows"][5]["display"] == "3.6x"
    assert matrix["rows"][5]["flag"] == "Definition mismatch"
    assert saved["sourcePins"] == result["sourcePins"]
    _assert_binding(saved, matrix, rid)
    assert not any(token in json.dumps(saved) for token in FX6_FORBIDDEN_TOKENS)
    with wave.deps.store.write() as db:
        db.execute("UPDATE typed_results SET result_version=2 WHERE id=?", (rid,))
    assert wave.post("/notes/keep", req) == receipt | {"replayed": True}
    _reject_keep(wave, req | {"operation_id": "stale"})
    assert wave.post("/notes/keep", req | {"text": "different request"}, status=409) == {
        "error": "operation_conflict"
    }
    wave.grants("ISS-D")
    assert wave.post("/notes/keep", req, status=404) == {"error": "not_found"}
    assert wave.rows("SELECT COUNT(*) FROM note_entries") == [(1,)]
    assert wave.rows("SELECT COUNT(*) FROM research_notes") == [(1,)]


def _record(
    wave,
    source,
    payload,
    *,
    result_type: tuple[typed_results.ResultKind, str | None] = ("comparison", None),
    members=MEMBERS,
):
    kind, step = result_type
    with wave.deps.store.write() as db:
        result = typed_results.ResultInput(
            source["source_session_id"],
            kind,
            payload,
            [{"issuerKey": key} for key in members],
            message_id=source.get("source_message_id"),
            step_id=step,
        )
        return typed_results.record_result(db, result, edges=(), now=wave.deps.clock())


def _reject_keep(wave, req):
    assert wave.post("/notes/keep", req, status=400) == {"error": "invalid_request"}


def test_message_result_mismatch_and_pending_leave_no_note(compare_wave):
    wave = compare_wave
    source = _answer(wave)
    _, req = _direct(wave, source["source_session_id"])
    _reject_keep(wave, req | source)
    pending = _record(wave, source, {"state": "pending"}, result_type=("comparison", "W-J"))
    path = f"/iq/sessions/{source['source_session_id']}/results"
    detail = wave.call("GET", f"{path}/{pending}")
    assert detail["variant"] == "pending"
    assert detail["payload"] == detail["comparison"] == {"state": "pending"}
    assert detail["matrix"] is None
    assert wave.call("GET", f"{path}/{pending}/export", status=404) == UNAVAILABLE
    _reject_keep(wave, source | {"operation_id": "pending-transcript"})
    _reject_keep(wave, req | source | {"source_result_id": pending})
    assert wave.rows("SELECT COUNT(*) FROM research_notes") == [(0,)]
    assert wave.rows("SELECT COUNT(*) FROM note_entries") == [(0,)]


def test_private_keep_checks_every_member_and_target_scope(compare_wave, monkeypatch):
    wave = compare_wave
    sid = wave.session()
    with wave.deps.store.write() as db:
        chat.raise_label(db, sid, now=wave.deps.clock())
    for key in MEMBERS[:-1]:
        _grant(wave, key.removeprefix("id:"))
    _, req = _direct(wave, sid)
    assert wave.post("/notes/keep", req, status=404) == {"error": "not_found"}
    _grant(wave, MEMBERS[-1].removeprefix("id:"))
    draft = wave.post(
        "/notes",
        {"title": "Issuer A only", "issuer_id": "iss-a", "text": "Scope", "mnpi_label": "private"},
        status=201,
    )
    assert wave.post(
        f"/notes/{draft['id']}/keep", req | {"expected_rev": draft["rev"]}, status=422
    ) == {"error": "audience_restriction"}
    receipt, saved = _kept(wave, req)
    assert saved["resultId"] == req["source_result_id"]
    assert receipt["note"]["entries"][0]["source_label"] == "private"
    assert wave.rows("SELECT COUNT(*) FROM note_entry_results") == [(1,)]

    note = receipt["note"]
    path = f"/iq/notes/{note['id']}"
    edited = wave.call("PATCH", path, {"rev": note["rev"], "title": "Renamed draft"})
    assert edited["rev"] > note["rev"]
    stale = wave.call("PATCH", path, {"rev": note["rev"]}, status=409)
    assert stale["current_text"] == note["text"]
    _activate_comparison_publication(wave, monkeypatch)
    other = wave.post("/notes/keep", req | {"operation_id": "publish-cohort"}, status=201)["note"]
    published_path = f"/iq/notes/{other['id']}"
    published = _publish_eligible(wave, published_path, other["rev"])
    with monkeypatch.context() as patch:
        lookup = Mock(wraps=iq_chat_v2.comparison_access)
        patch.setattr(iq_chat_v2, "comparison_access", lookup)
        assert wave.call("GET", "/iq/notes") == {
            "notes": [
                {key: value for key, value in published.items() if key != "replayed"},
                edited,
                draft,
            ]
        }

    with _host(wave) as db, db:
        entitlements.revoke_entitlement(db, "iss-f", wave.owner.id)
    denied = {"error": "not_found"}
    assert wave.call("GET", "/iq/notes") == {"notes": [draft]}
    for method, endpoint, payload in (
        ("GET", path, None),
        ("PATCH", path, {"rev": edited["rev"], "title": "Denied"}),
        ("PATCH", path, {"rev": note["rev"]}),
        (
            "POST",
            path + "/keep",
            req | {"operation_id": "denied-stale-append", "expected_rev": note["rev"]},
        ),
        ("POST", path + "/publish", {"rev": edited["rev"]}),
        ("POST", published_path + "/withdraw", {"rev": published["rev"]}),
        (
            "POST",
            "/iq/notes",
            {"supersedes_id": other["id"], "title": "Revise", "text": published["text"]},
        ),
    ):
        assert wave.call(method, endpoint, payload, status=404) == denied
    assert wave.post("/notes/keep", req, status=404) == denied
    assert wave.rows("SELECT COUNT(*) FROM research_notes") == [(3,)]
    assert wave.rows("SELECT COUNT(*) FROM note_entry_results") == [(2,)]
    lookup.assert_called_once_with(wave.deps, wave.owner.id)


def test_private_comparison_replay_survives_run_redelivery(compare_wave, monkeypatch):
    wave = compare_wave
    sid = wave.session()
    with wave.deps.store.write() as db:
        chat.raise_label(db, sid, now=wave.deps.clock())
    for key in MEMBERS:
        _grant(wave, key.removeprefix("id:"))
    _, req = _direct(wave, sid)
    receipt, saved = _kept(wave, req)
    original = next(pin for pin in saved["sourcePins"] if pin["issuerKey"] == MEMBERS[0])
    runs = iq_seed._SCENARIOS["30b-keep"]
    monkeypatch.setitem(
        iq_seed._SCENARIOS,
        "30b-redelivered",
        (replace(runs[0], published_at="2026-11-02T09:00:00Z"), *runs[1:]),
    )
    layout = Layout(wave.root)
    iq_seed.publish(layout, "30b-redelivered")
    run = next(run for run in iq._library(layout).runs if run.folder == original["folder"])
    assert run.digest != original["digest"]
    with wave.deps.store.write() as db:
        db.execute("UPDATE typed_results SET result_version=2 WHERE id=?", (saved["resultId"],))
    detail = wave.call("GET", f"/iq/sessions/{sid}/results/{saved['resultId']}")
    assert detail["resultVersion"] == 2
    assert wave.post("/notes/keep", req) == receipt | {"replayed": True}
    _reject_keep(wave, req | {"operation_id": "stale-after-redelivery"})

    with _host(wave) as db, db:
        entitlements.revoke_entitlement(db, "iss-a", wave.owner.id)
    assert wave.post("/notes/keep", req, status=404) == {"error": "not_found"}
    _grant(wave, "iss-a")
    wave.grants("ISS-A")
    assert wave.post("/notes/keep", req, status=404) == {"error": "not_found"}
    assert wave.rows("SELECT COUNT(*) FROM note_entry_results") == [(1,)]
    assert wave.rows("SELECT COUNT(*) FROM note_operations") == [(1,)]


def test_comparison_keep_refuses_desk_fields_and_preserves_verbatim_exclusions(compare_wave):
    wave = compare_wave
    sid = wave.session()
    body = _body()
    row = next(item for item in body["observations"] if item["issuer_id"] == MEMBERS[1])
    row.update(period="LTM 2026-06-30", instrument_scope="second_lien_loan")
    created = wave.post(f"/sessions/{sid}/compare", body, status=201)
    rid = created["resultId"]
    req = {"source_session_id": sid, "source_result_id": rid, "operation_id": "verbatim"}
    _, saved = _kept(wave, req)
    reason = "period mismatch, instrument scope mismatch"
    assert saved["structured"]["rows"][1]["exclusionReason"] == reason
    assert saved["claimBinding"]["claims"][1]["exclusionReason"] == reason
    with wave.deps.store.write() as db:
        db.execute(
            "UPDATE typed_results SET payload_json=json_set(payload_json, '$.hostRank', 1) "
            "WHERE id=?",
            (rid,),
        )
    _reject_keep(wave, req | {"operation_id": "contaminated"})
    assert wave.rows("SELECT COUNT(*) FROM note_entry_results") == [(1,)]


@pytest.fixture
def joint_service(request, tmp_path, monkeypatch):
    host = tmp_path / "host"
    host.mkdir(mode=0o700)
    monkeypatch.setattr(
        test_iq_chat_http_wiring,
        "make_server",
        partial(test_iq_chat_http_wiring.make_server, host_private_dir=host),
    )
    service = request.getfixturevalue("service")
    _set_authority(service, tmp_path, monkeypatch)
    with closing(open_host_private(host, shared_root=service.layout.root)) as db, db:
        db.execute("INSERT INTO adm_settings VALUES ('iq_note_writes_enabled', 'true', NULL, '')")
    return service


def _supply_observations(service, parents):
    target, rows = _cohort(MEMBERS)
    target = replace(
        target,
        expected_instruments={key: target.expected_instruments[key] for key in MEMBERS[:3]},
    )
    values = [
        (json.dumps({"target": asdict(target), "observation": asdict(row)}), parent["resultId"])
        for row, parent in zip(rows[:3], parents, strict=True)
    ]
    with _deps(service).store.write() as db:
        db.executemany(
            "UPDATE typed_results SET payload_json=json_set("
            "payload_json, '$.verifiedCohortObservation', json(?)) WHERE id=?",
            values,
        )


def _finish_joint(service, *, numerical):
    session, chain = _started(service)
    path = f"{session}/results"
    assert _j(service, f"GET {path}") == {"results": []}
    parents = _parent_requests(service, session)
    if numerical:
        _supply_observations(service, parents)
    entry_id = _order(service, session, chain)
    sent = _continue(service, session, chain)
    _poll(service, session, 14)
    [result] = _j(service, f"GET {path}")["results"]
    assert (result["variant"], result["stepId"], result["messageId"]) == (
        "joint",
        "W-J",
        sent["messageId"],
    )
    assert result["payload"]["orderOfNames"] == {"entryId": entry_id, "text": ORDER}
    assert [
        {"resultId": parent["resultId"], "resultVersion": parent["resultVersion"]}
        for parent in result["payload"]["parentResults"]
    ] == parents
    return session, result


@pytest.mark.parametrize("numerical", [False, True])
def test_completed_joint_round_trips_explicit_and_transcript_keep(
    joint_service, tmp_path, monkeypatch, numerical
):
    service = joint_service
    session, result = _finish_joint(service, numerical=numerical)
    rid, mid = result["resultId"], result["messageId"]
    path = f"{session}/results/{rid}"
    assert _j(service, f"GET {path}") == _j(service, f"GET {path}/export") == result
    matrix, payload = result["matrix"], result["payload"]
    assert result["comparison"] == payload
    assert payload["cohortMembers"] == list(MEMBERS[:3])
    assert payload["comparison"] == matrix
    if numerical:
        assert matrix["cohortMembers"] == list(MEMBERS[:3])
        assert matrix["subjectIncluded"]["median"] == "4.2"
        assert matrix["peersOnly"]["includedCount"] == 2
    else:
        assert matrix is None
    transcript = {
        "operation_id": "wj-transcript",
        "source_session_id": session.rsplit("/", 1)[-1],
        "source_message_id": mid,
    }
    explicit = transcript | {
        "operation_id": "wj-explicit",
        "source_result_id": rid,
        "source_result_version": result["resultVersion"],
    }
    bad = explicit | {"source_message_id": mid - 2}
    assert _j(service, "POST /notes/keep", bad, 400) == {"error": "invalid_request"}
    with _deps(service).store.read() as db:
        assert db.execute("SELECT COUNT(*) FROM research_notes").fetchone()[0] == 0
    paths = []
    for req in (transcript, explicit):
        kept = _j(service, "POST /notes/keep", req, 201)["note"]
        note_path = f"/notes/{kept['id']}"
        paths.append(note_path)
        assert _j(service, f"GET {note_path}") == kept
        [entry] = kept["entries"]
        assert kept["text"] == entry["body"] == "Kept joint cohort synthesis."
        saved = entry["typed_result"]
        assert saved["structured"] == payload
        assert saved["sourcePins"] == result["sourcePins"]
        assert (saved["resultId"], saved["resultVersion"], saved["variant"]) == (
            rid,
            result["resultVersion"],
            "joint",
        )
        binding = saved["claimBinding"]
        assert binding["order"] == "neutral"
        assert binding["parentResults"] == payload["parentResults"]
        assert binding["orderOfNames"] == payload["orderOfNames"]
        assert binding["cohortMembers"] == payload["cohortMembers"]
        assert binding["rowCount"] == (3 if numerical else 0)
        if not numerical:
            assert binding["basis"] is binding["subjectIncluded"] is binding["peersOnly"] is None
            assert binding["claims"] == []
    _set_authority(service, tmp_path, monkeypatch, "ISS-C")
    for note_path in paths:
        assert _j(service, f"GET {note_path}", want=404) == {"error": "not_found"}
    assert _j(service, "POST /notes/keep", transcript, 404) == {"error": "not_found"}
